"""The ``arena-*`` paths: other memory systems on the same questions, model, loop and judge as Cicada's own.

Each arm is one memory system, run as its authors ship it, behind the same ``claude -p`` loop as the ``loop-*`` paths
(``agent_loop``): the same model, the same cap on tool calls, the same generic instruction, the same judge. Only the
tools differ. The system's own session-start text (its memory guidance, its identity) is appended to the instruction,
as a one-line drop-in would inject it.

- ``arena-openclaw``, ``arena-hermes``: bettermemory's ``openclaw()`` and ``hermes()`` presets (OpenClaw's and Hermes
  Agent's memory, vendored upstream text), on SQLite (FTS5 BM25). Every session is recorded as a past session on its
  own date, which is what their session search reads; neither preset runs a model at intake (bettermemory v0 has no
  background summaries), so their memory files stay empty and the loop is offered the read tools only.
- ``arena-mem0``: mem0 (open source), its own extraction prompt on every session (on the plan, ``--arena-ingest-model``,
  default the run's Sleep model), its hybrid search (vectors, BM25, entity links) on a local Qdrant folder, with an
  open sentence-transformers embedder (``--arena-embedder``).
- ``arena-optmem``: OptMem (one Python file, ``memo``, and a prompt): the agent writes one-line notes and compresses
  them into a binary tree itself; intake is that agent as a model on the plan (``--arena-ingest-model``), and the loop
  starts from what ``memo wake`` prints, with ``memo recall`` (regex over every note) and ``memo zoom`` (open a tree
  node). See ``arena/optmem_backend.py``.

The systems live outside this repo, each in a folder or venv of its own (``arena/README.md``); their intake is kept per
unit under ``<unit>/arena/<system>/`` and never redone on ``--resume``. Nothing reaches the network but the plan calls.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import agent_loop

ARENA_PATHS = ("arena-openclaw", "arena-hermes", "arena-mem0", "arena-optmem")
HERE = Path(__file__).resolve().parent / "arena"

#: The tools each arm's loop is offered: the system's read tools (its write tools would let one question's loop change
#: what the next one reads).
READ_TOOLS = {
    "arena-openclaw": ("memory_search", "memory_get", "sessions_search"),
    "arena-hermes": ("session_search",),
    "arena-mem0": ("search_memories",),
    "arena-optmem": ("memo_recall", "memo_zoom"),
}
TOOL_HINT = {
    "arena-openclaw": "Your tools are OpenClaw's memory: search and read the memory files, and search past sessions.",
    "arena-hermes": "Your tool is Hermes Agent's session search over past conversations.",
    "arena-mem0": "Your tool searches the memories mem0 extracted from past conversations.",
    "arena-optmem": "Your tools are OptMem's: regex search over every memory, and opening a node of the memory tree.",
}


class Backend:
    """A memory system's process, one request at a time over JSON lines."""

    def __init__(self, argv: list[str], env: dict, cwd: Path, log: Path):
        self.log = log.open("a", encoding="utf-8")
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True,
                                     env=env, cwd=str(cwd), bufsize=1)
        self.lock = threading.Lock()

    def request(self, obj: dict) -> dict:
        with self.lock:
            if self.proc.poll() is not None:
                raise RuntimeError(f"arena backend exited {self.proc.returncode} (see {self.log.name})")
            self.proc.stdin.write(json.dumps(obj) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError(f"arena backend closed (see {self.log.name})")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(f"arena backend: {reply['error']}")
        return reply

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
        self.log.close()


def sessions_for(unit: dict, *, prefix_names: bool) -> tuple[list[dict], list[str]]:
    """The unit's sessions as the systems take them: user/assistant roles, the speaker named, the session's date."""
    owner = (unit.get("owner") or {}).get("name")
    other = (unit.get("other") or {}).get("name")
    people = [p for p in (owner, other) if p] if owner and other else []
    out = []
    for s in unit["sessions"]:
        turns = []
        for t in s["turns"]:
            is_other = t["speaker"] in ("other", "assistant")
            name = (other if is_other else owner) if people else None
            text = f"{name}: {t['text']}" if prefix_names and name else t["text"]
            turns.append({"role": "assistant" if is_other else "user", "speaker": name, "text": text})
        out.append({"id": s["source_id"], "date": s["date"], "turns": turns})
    return out, people


def start(path: str, unit: dict, job: dict, out: Path, claude_env: dict) -> tuple[Backend, dict]:
    """The arm's backend on this unit's store, its intake done once (kept across --resume)."""
    store = out / "arena" / path.split("-", 1)[1]
    store.mkdir(parents=True, exist_ok=True)
    marker = store / "ingest.json"
    earlier = Path(job["arena_from"]) / "units" / out.name / "arena" / store.name if job.get("arena_from") else None
    if earlier and (earlier / "ingest.json").is_file() and not marker.is_file():
        # The intake an earlier run made of this unit (``--arena-from``): a new slice of questions needs none again.
        shutil.copytree(earlier, store, dirs_exist_ok=True, ignore=shutil.ignore_patterns("backend.log"))
    base = {k: v for k, v in claude_env.items()}
    base.update({"CICADA_CAPTURE": "off", "CICADA_RECALL": "off", "CICADA_TELEMETRY": "off"})
    if path in ("arena-openclaw", "arena-hermes"):
        pkg = job.get("arena_bettermemory") or ""
        if not Path(pkg, "dist", "index.mjs").is_file():
            raise RuntimeError("--arena-bettermemory must name a built bettermemory package (arena/README.md)")
        argv = ["node", str(HERE / "bettermemory_backend.mjs"), pkg, path.split("-", 1)[1], str(store / "store.sqlite")]
        sessions, people = sessions_for(unit, prefix_names=True)
    elif path == "arena-optmem":
        memo = job.get("arena_optmem") or ""
        if not Path(memo).is_file():
            raise RuntimeError("--arena-optmem must name OptMem's pinned memo file (arena/README.md)")
        model = job.get("arena_ingest_model") or job["sleep_model"]
        argv = [sys.executable, "-I", str(HERE / "optmem_backend.py"), str(store), memo, model,
                str(job.get("arena_optmem_parallel") or 1)]
        sessions, people = sessions_for(unit, prefix_names=True)
    else:
        py = job.get("arena_mem0_python") or ""
        if not Path(py).is_file():
            raise RuntimeError("--arena-mem0-python must name the mem0 venv's python (arena/README.md)")
        hf = job.get("arena_hf_home") or ""
        base.update({"HF_HOME": hf, "FASTEMBED_CACHE_PATH": str(Path(hf).parent / "fastembed"), "HF_HUB_OFFLINE": "1",
                     "TRANSFORMERS_OFFLINE": "1", "MEM0_TELEMETRY": "False", "TOKENIZERS_PARALLELISM": "false"})
        model = job.get("arena_ingest_model") or job["sleep_model"]
        argv = [py, "-I", str(HERE / "mem0_backend.py"), str(store), model, job.get("arena_embedder") or "BAAI/bge-base-en-v1.5"]
        sessions, people = sessions_for(unit, prefix_names=False)
    backend = Backend(argv, base, store, store / "backend.log")
    if marker.is_file():
        return backend, json.loads(marker.read_text(encoding="utf-8"))
    started = time.perf_counter()
    reply = backend.request({"op": "ingest", "sessions": sessions, "people": people})
    stats = {"sessions": len(sessions), "seconds": round(time.perf_counter() - started, 1), **reply}
    calls = store / "llm_calls.jsonl"
    if calls.is_file():
        rows = [json.loads(line) for line in calls.read_text().splitlines() if line.strip()]
        stats["llm_calls"] = len(rows)
        for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"):
            stats[k] = sum(r.get(k, 0) for r in rows)
    if reply.get("errors"):
        backend.close()
        raise RuntimeError(f"arena intake: {reply['errors']} session(s) failed; --resume retries them")
    marker.write_text(json.dumps(stats, indent=1), encoding="utf-8")
    return backend, stats


class ArenaServer:
    """The shape ``agent_loop.Door`` serves: ``TOOLS`` and ``call_tool``, forwarded to the backend on one session."""

    def __init__(self, backend: Backend, path: str, now: str):
        self.backend, self.now = backend, now
        opened = backend.request({"op": "open", "session": "bench-question", "now": now})
        allowed = READ_TOOLS[path]
        self.TOOLS = [{"name": t["name"], "description": t.get("description", ""),
                       "inputSchema": t.get("inputSchema") or {"type": "object"}}
                      for t in opened["tools"] if t["name"] in allowed]
        missing = set(allowed) - {t["name"] for t in self.TOOLS}
        if missing:
            raise RuntimeError(f"{path}: the backend offers no {', '.join(sorted(missing))}")
        self.context = opened.get("context") or ""

    def call_tool(self, name: str, arguments) -> dict:
        reply = self.backend.request({"op": "call", "session": "bench-question", "now": self.now, "name": name,
                                      "arguments": arguments if isinstance(arguments, dict) else {}})
        return {"content": [{"type": "text", "text": reply.get("text") or ""}], "isError": bool(reply.get("isError"))}


def system_prompt(path: str, cap: int, context: str) -> str:
    text = f"{agent_loop.LOOP_SYSTEM.format(cap=cap)} {TOOL_HINT[path]}"
    return f"{text}\n\n{context}" if context.strip() else text


class Arena:
    """Every arena arm of one unit: a backend and a door each, opened on first use, closed with the unit."""

    def __init__(self, unit: dict, job: dict, out: Path):
        self.unit, self.job, self.out = unit, job, out
        self.now = unit["questions"][0]["question_date"] or unit["clock"]
        self.arms: dict[str, tuple[Backend, agent_loop.Door, ArenaServer, dict]] = {}
        self.lock = threading.Lock()

    def arm(self, path: str):
        with self.lock:
            if path not in self.arms:
                from api.services.connections import base

                backend, stats = start(path, self.unit, self.job, self.out, base.scrubbed_env("claude"))
                server = ArenaServer(backend, path, self.now)
                door = agent_loop.Door(Path(__file__).resolve().parents[2], server=server,
                                       toolsets={path: READ_TOOLS[path]})
                self.arms[path] = (backend, door, server, stats)
            return self.arms[path]

    def close(self) -> None:
        for backend, door, _server, _stats in self.arms.values():
            door.close()
            backend.close()


def make_arena_looper(arena: Arena, path: str, job: dict, out: Path, loops) -> callable:
    """An ``arena-*`` path's answerer: ``make_looper``'s loop with the system's door, tools and instruction."""
    from api.services.claims import current_day
    from api.services.connections import base

    scratch = out / "loop-cwd"
    scratch.mkdir(exist_ok=True)
    model = job.get("loop_model") or job["answer_model"]
    cap = int(job.get("loop_cap") or agent_loop.DEFAULT_CAP)
    effort = job.get("loop_effort") or None

    def answer(question: str, qid: str) -> dict:
        _backend, door, server, stats = arena.arm(path)
        env = base.scrubbed_env("claude")
        env.update({"CICADA_CAPTURE": "off", "CICADA_RECALL": "off", "CICADA_TELEMETRY": "off"})
        res = agent_loop.run_loop(door, question=question, today=current_day().isoformat(), path=path, model=model,
                                  cap=cap, effort=effort, token=f"{qid}|{path}", env=env, cwd=scratch,
                                  tools=READ_TOOLS[path], system=system_prompt(path, cap, server.context))
        loops.add({"key": f"{qid}|{path}", **{k: v for k, v in res.items() if k != "door_text"}, "ingest": stats})
        if res["error"]:
            raise RuntimeError(res["error"])
        return {"answer": res["answer"], "_bench": {
            "door": res["door_text"], "loop_model": model, "tool_calls": res["tool_calls"],
            "tool_calls_refused": res["tool_calls_refused"], "num_turns": res["num_turns"],
            "cost_usd": res["cost_usd"], "usage": res["usage"], "loop_seconds": res["seconds"],
            "tools": [c["tool"] for c in res["calls"] if not c.get("refused_cap")]}}
    return answer
