"""One unit's mem0 store, driven over JSON lines on stdin/stdout (see ``benchmarks/public/arena.py``).

    <mem0 venv>/bin/python -I mem0_backend.py <store dir> <ingest model> <embedding model>

Runs in a venv of its own (``mem0ai``, ``sentence-transformers``), never Cicada's. mem0's own pipeline, unchanged: one
extraction call per ``add`` (its additive prompt), hybrid search (vectors, BM25, entity links) over a local Qdrant
folder. Three things are the harness's:

- its model calls go through ``claude -p`` on the plan (``ClaudeCLI``; the process is started with the plan's
  environment and no provider key), every call's usage appended to ``<store>/llm_calls.jsonl``;
- its clock is the dataset's: ``datetime`` in mem0's prompt and store modules reads the session's date while that
  session is added (the prompt's "Current Date", a memory's ``created_at``) and the question's date at search;
- LoCoMo has two people, so, as mem0's own LoCoMo evaluation does, each session is added once per speaker with that
  speaker as the user, and a search reads both people's memories (``kept_for`` names whose store a memory is in).

Requests: ``{"op":"ingest","sessions":[{"id","date","turns":[{"role","text","speaker"}]}],"people":[...]}``,
``{"op":"open",...}`` -> the tool, ``{"op":"call","name":"search_memories","arguments":{"query","limit"},"now":...}``.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import datetime as _dt, timezone
from pathlib import Path

STORE = Path(sys.argv[1])
INGEST_MODEL = sys.argv[2]
EMBEDDER = sys.argv[3]
EMBED_DIMS = int(sys.argv[4]) if len(sys.argv) > 4 else 768
STORE.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MEM0_DIR", str(STORE / "mem0-home"))
os.environ["MEM0_TELEMETRY"] = "False"

_NOW = threading.local()


class FrozenDatetime(_dt):
    @classmethod
    def now(cls, tz=None):
        fixed = getattr(_NOW, "value", None)
        if fixed is None:
            return _dt.now(tz)
        return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        fixed = getattr(_NOW, "value", None)
        return fixed.replace(tzinfo=None) if fixed else _dt.utcnow()


import mem0.configs.prompts as _prompts  # noqa: E402
import mem0.memory.main as _main  # noqa: E402
from mem0 import Memory  # noqa: E402
from mem0.llms.base import LLMBase  # noqa: E402
from mem0.utils.factory import LlmFactory  # noqa: E402

for _mod in (_prompts, _main):
    if getattr(_mod, "datetime", None) is _dt:
        _mod.datetime = FrozenDatetime

_LOG_LOCK = threading.Lock()


class ClaudeCLI(LLMBase):
    """mem0's LLM, as ``claude -p`` on the plan: no tools, no settings, no session kept."""

    def generate_response(self, messages, response_format=None, tools=None, tool_choice="auto", **kwargs):
        system = "\n\n".join(m["content"] for m in messages if m.get("role") == "system")
        user = "\n\n".join(m["content"] for m in messages if m.get("role") != "system")
        if response_format and response_format.get("type") == "json_object":
            system += "\n\nReply with one JSON object only, no prose and no code fence."
        argv = ["claude", "-p", "--output-format", "json", "--model", self.config.model or INGEST_MODEL,
                "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
                "--disable-slash-commands", "--no-session-persistence", f"--system-prompt={system}"]
        last = None
        for _attempt in range(3):
            proc = subprocess.run(argv, input=user, text=True, capture_output=True, timeout=300, check=False,
                                  cwd=str(STORE))
            try:
                env = json.loads(proc.stdout)
            except ValueError:
                last = f"claude exited {proc.returncode}: {proc.stderr[-300:]}"
                continue
            usage = env.get("usage") or {}
            with _LOG_LOCK, (STORE / "llm_calls.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ok": not env.get("is_error"), "ms": env.get("duration_ms"),
                                     **{k: int(usage.get(k) or 0) for k in (
                                         "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                                         "output_tokens")}}) + "\n")
            if env.get("is_error"):
                last = f"claude error: {str(env.get('result'))[:300]}"
                if "limit" in str(env.get("result")).lower():
                    raise RuntimeError("PlanLimit: " + last)
                continue
            return str(env.get("result") or "")
        raise RuntimeError(last or "claude failed")


# mem0's config accepts only its own provider names: "openai" passes the check, and every LLM mem0 builds is this one.
LlmFactory.create = classmethod(lambda cls, provider_name, config=None, **kw: ClaudeCLI({"model": INGEST_MODEL}))

config = {
    "llm": {"provider": "openai", "config": {"model": INGEST_MODEL}},
    "embedder": {"provider": "huggingface", "config": {"model": EMBEDDER, "embedding_dims": EMBED_DIMS}},
    "vector_store": {"provider": "qdrant", "config": {"path": str(STORE / "qdrant"), "on_disk": True,
                                                       "collection_name": "bench", "embedding_model_dims": EMBED_DIMS}},
    "history_db_path": str(STORE / "history.db"),
}
memory = Memory.from_config(config)
PEOPLE: list[str] = json.loads((STORE / "people.json").read_text()) if (STORE / "people.json").is_file() else []

TOOL = {
    "name": "search_memories",
    "description": "Search the memories mem0 extracted from past conversations, by meaning and keywords. Returns the "
                   "best-matching memories with the date of the conversation each came from.",
    "inputSchema": {"type": "object", "properties": {
        "query": {"type": "string", "description": "What to look for"},
        "limit": {"type": "integer", "description": "How many memories (default 20, at most 50)"}},
        "required": ["query"]},
}


def _uid(person: str | None) -> str:
    return "bench" if not person else "p-" + "".join(c for c in person.lower() if c.isalnum())


def ingest(sessions: list[dict], people: list[str]) -> dict:
    global PEOPLE
    PEOPLE = people
    (STORE / "people.json").write_text(json.dumps(people))
    done = STORE / "ingested.txt"
    seen = set(done.read_text().split()) if done.is_file() else set()
    errors = 0

    def add_for(person: str | None, sess: list[dict]):
        nonlocal errors
        for s in sess:
            key = f"{s['id']}|{_uid(person)}"
            if key in seen:
                continue
            _NOW.value = _dt.fromisoformat(s["date"]).astimezone(timezone.utc)
            if person is None:
                msgs = [{"role": t["role"], "content": t["text"]} for t in s["turns"]]
            else:   # this speaker is the user; the other is the assistant (mem0's LoCoMo evaluation)
                msgs = [{"role": "user" if t.get("speaker") == person else "assistant",
                         "content": f"{t.get('speaker')}: {t['text']}"} for t in s["turns"]]
            try:
                memory.add(msgs, user_id=_uid(person), metadata={"session": s["id"], "said_on": s["date"][:10]})
            except Exception as exc:  # noqa: BLE001
                if "PlanLimit" in str(exc):
                    raise
                errors += 1
                print(f"add failed {key}: {exc}", file=sys.stderr, flush=True)
                continue
            finally:
                _NOW.value = None
            with _LOG_LOCK, done.open("a") as fh:
                fh.write(key + "\n")

    # Serial: mem0's history store is one SQLite connection, and each person's adds must stay in date order.
    for person in (people or [None]):
        add_for(person, sessions)
    return {"ingested": len(sessions), "errors": errors}


def search(arguments: dict, now: str | None) -> dict:
    query = str(arguments.get("query") or "").strip()
    limit = max(1, min(int(arguments.get("limit") or 20), 50))
    if not query:
        return {"text": "Error: query is required", "isError": True}
    _NOW.value = _dt.fromisoformat(now).astimezone(timezone.utc) if now else None
    try:
        out = []
        for person in (PEOPLE or [None]):
            res = memory.search(query, filters={"user_id": _uid(person)}, top_k=limit)
            for r in res.get("results", res) if isinstance(res, dict) else res:
                meta = r.get("metadata") or {}
                out.append({"memory": r.get("memory"), "kept_for": person, "said_on": meta.get("said_on"),
                            "score": round(float(r.get("score") or 0), 4)})
    finally:
        _NOW.value = None
    out.sort(key=lambda r: -r["score"])
    out = out[:limit]
    return {"text": json.dumps({"results": [{k: v for k, v in r.items() if v is not None} for r in out]},
                               ensure_ascii=False), "isError": False}


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            if req["op"] == "ingest":
                reply = ingest(req["sessions"], req.get("people") or [])
            elif req["op"] == "open":
                reply = {"tools": [TOOL], "context": ""}
            elif req["op"] == "call" and req.get("name") == "search_memories":
                reply = search(req.get("arguments") or {}, req.get("now"))
            else:
                reply = {"text": f"Error: unknown tool {req.get('name')}", "isError": True}
        except Exception as exc:  # noqa: BLE001
            reply = {"error": f"{type(exc).__name__}: {exc}"[:500]}
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
