"""The ``loop-*`` paths (G257, bitter-lesson rec #1): an agent that searches Cicada for itself, in a loop.

A ``claude -p`` on the person's plan is given Cicada's MCP tools, one tool set per path, and answers a benchmark
question by calling them as often as it likes up to a fixed cap:

- ``loop-raw``: ``cicada_search_conversations`` and ``cicada_sources`` (a window of turns): the stored conversations
  and nothing Sleep wrote;
- ``loop-pages``: ``cicada_recall``, ``cicada_recall_detail`` and ``cicada_ask``: what Sleep made, and Ask;
- ``loop-both``: all five.

**One door per unit, not one server per question.** The tools run inside the unit's own process (:class:`Door`), on
the unit's bank, under the unit's frozen benchmark clock and its counted plan engine (so a ``cicada_ask`` inside a
loop is counted like Ask's own calls), with the search model loaded once. Each ``claude -p`` reaches it through
``mcp_shim.py``: a standard-library stdio server that only relays lines over a unix socket. The door answers
``tools/list`` with the path's tools alone, runs ``tools/call`` through the MCP server's own ``call_tool`` (the same
argument check, refusal codes and fencing a real agent meets), counts every call, and once the cap is spent answers
"no more calls" instead of running the tool. Nothing reaches the network but the plan call itself.

**What the call is given.** ``--safe-mode`` is not used: it switches off ``--mcp-config`` servers too. Instead every
other customisation is closed one by one: ``--setting-sources ""`` (no user, project or local settings, so no plugins
and no hooks), ``--strict-mcp-config`` with only the door, ``--tools ""`` (no built-in tool: no file, shell or web),
``--disable-slash-commands``, ``--no-session-persistence``, its own ``--system-prompt``, a scratch working directory,
and ``CICADA_CAPTURE=off`` / ``CICADA_RECALL=off``. The tools are pre-approved with ``--allowedTools`` (print mode
cannot ask).
"""
from __future__ import annotations

import importlib.util
import itertools
import json
import os
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

#: Each loop path's tools. Names are the MCP server's; the door offers nothing else.
TOOLSETS: dict[str, tuple[str, ...]] = {
    "loop-raw": ("cicada_search_conversations", "cicada_sources"),
    "loop-pages": ("cicada_recall", "cicada_recall_detail", "cicada_ask"),
    "loop-both": ("cicada_search_conversations", "cicada_sources", "cicada_recall", "cicada_recall_detail",
                  "cicada_ask"),
}
LOOP_PATHS = tuple(TOOLSETS)


def served(envelope: dict) -> dict:
    """What the plan's program says answered one call, and which copy of the program it was.

    A model's name can stay the same while what is served behind it changes, so this is a record, not proof that
    nothing changed: the habits of two runs (how many look-ups a question gets) are compared for that."""
    from api.services.connections import base

    usage, found = envelope.get("usage") or {}, base.resolve_binary("claude")
    return {"models": {name: {k: (m or {}).get(k) for k in ("canonicalModel", "contextWindow", "maxOutputTokens", "provider")}
                       for name, m in (envelope.get("modelUsage") or {}).items()},
            **{k: usage.get(k) for k in ("service_tier", "speed", "inference_geo")},
            "program": os.path.basename(os.path.realpath(found)) if found else None}
_DOORS = itertools.count(1)
SERVER_NAME = "cicada"

DEFAULT_CAP = 10           # tool calls per question; the post's raw-log runs took a median of 10 to 15
DEFAULT_TIMEOUT = 420      # seconds for one whole loop

#: The loop's whole instruction. Generic on purpose: no question types, no benchmark rubric (the post's prompts were
#: tuned to their benchmarks; this one is not). The tool hint is the only part that changes with the path.
LOOP_SYSTEM = (
    "You answer one question about a person from their memory, using only the tools you are given. Look the answer "
    "up before answering: when a search misses, search again with other words (a synonym, a name, a place, a date), "
    "and read around a promising result when its excerpt is not enough. Questions may need several facts from "
    "different conversations: find each one. Resolve relative dates (\"last Friday\", \"next month\") from the day "
    "the line was said. You can make at most {cap} tool calls. If the memory does not hold the answer, say so "
    "rather than guess. End with one line of JSON and nothing after it: {{\"answer\": \"<short answer>\"}}"
)
TOOL_HINT = {
    "loop-raw": "Your tools search the stored conversations turn by turn and read a window of turns.",
    "loop-pages": "Your tools are the memory's pages (recall, a page's detail) and its own question answerer (ask).",
    "loop-both": "Your tools are the memory's pages (recall, a page's detail), its own question answerer (ask), and "
                 "the stored conversations themselves (search them turn by turn, read a window of turns).",
}


def load_server(repo: Path):
    """``mcp/server.py`` as a module of its own name (a pip package called ``mcp`` shadows the folder)."""
    spec = importlib.util.spec_from_file_location("cicada_bench_mcp_server", repo / "mcp" / "server.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@dataclass
class Visit:
    """One loop's traffic at the door: every call, what it returned and how long it took."""

    path: str
    cap: int
    calls: list[dict] = field(default_factory=list)

    @property
    def spent(self) -> int:
        return sum(1 for c in self.calls if not c.get("refused_cap"))


class Door:
    """Cicada's tools for one unit, served on a unix socket to every loop that unit runs (see the module docstring)."""

    def __init__(self, repo: Path, *, server=None, toolsets: dict[str, tuple[str, ...]] | None = None):
        self.server = server if server is not None else load_server(repo)
        self.schemas = {t["name"]: t for t in self.server.TOOLS}
        # Another memory system's door (``arena``) brings its own tools and path names.
        self.toolsets = toolsets if toolsets is not None else TOOLSETS
        missing = sorted({n for names in self.toolsets.values() for n in names} - set(self.schemas))
        if missing:
            raise RuntimeError(f"this checkout's MCP server has no {', '.join(missing)} (G257 not in it)")
        # AF_UNIX paths are short (104 bytes on macOS): the socket lives in the temp folder, named per door.
        self.sock_path = Path(os.environ.get("TMPDIR", "/tmp")) / f"cb-door-{os.getpid()}-{next(_DOORS)}.sock"
        if self.sock_path.exists():
            self.sock_path.unlink()
        self.visits: dict[str, Visit] = {}
        self.lock = threading.Lock()
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(self.sock_path))
        self.listener.listen(16)
        threading.Thread(target=self._accept, daemon=True).start()

    def open_visit(self, token: str, path: str, cap: int) -> Visit:
        with self.lock:
            self.visits[token] = visit = Visit(path, cap)
        return visit

    def close(self) -> None:
        try:
            self.listener.close()
        finally:
            try:
                self.sock_path.unlink()
            except FileNotFoundError:
                pass

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        reader = conn.makefile("r", encoding="utf-8")
        writer = conn.makefile("w", encoding="utf-8")
        visit: Visit | None = None
        try:
            hello = json.loads(reader.readline() or "{}")
            visit = self.visits.get(str(hello.get("token") or ""))
            for line in reader:
                line = line.strip()
                if not line:
                    continue
                try:
                    request = json.loads(line)
                except ValueError:
                    continue
                reply = self.handle(visit, request) if isinstance(request, dict) else None
                if reply is not None:
                    writer.write(json.dumps(reply) + "\n")
                    writer.flush()
        except (OSError, ValueError):
            pass
        finally:
            for f in (reader, writer, conn):
                try:
                    f.close()
                except OSError:
                    pass

    def handle(self, visit: Visit | None, request: dict) -> dict | None:
        method, rid = request.get("method", ""), request.get("id")
        if rid is None:
            return None   # a notification
        if method == "initialize":
            version = (request.get("params") or {}).get("protocolVersion") or "2025-06-18"
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": version, "capabilities": {"tools": {}},
                "serverInfo": {"name": "cicada-bench", "version": "1"}}}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": rid, "result": {}}
        if method == "tools/list":
            names = self.toolsets.get(visit.path, ()) if visit else ()
            return {"jsonrpc": "2.0", "id": rid, "result": {"tools": [self.schemas[n] for n in names]}}
        if method == "tools/call":
            params = request.get("params") or {}
            return {"jsonrpc": "2.0", "id": rid, "result": self.call(visit, params.get("name"), params.get("arguments"))}
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {method}"}}

    def call(self, visit: Visit | None, name, arguments) -> dict:
        if visit is None or name not in self.toolsets.get(visit.path, ()):
            return {"content": [{"type": "text", "text": f"Error: Unknown tool: {str(name)[:80]}"}], "isError": True}
        record = {"n": len(visit.calls) + 1, "tool": name, "arguments": arguments if isinstance(arguments, dict) else {}}
        if visit.spent >= visit.cap:
            record["refused_cap"] = True
            visit.calls.append(record)
            return {"content": [{"type": "text", "text": f"No more tool calls: the limit of {visit.cap} is spent. "
                                                         "Answer now from what you have."}], "isError": True}
        started = time.perf_counter()
        try:
            result = self.server.call_tool(name, arguments)
        except Exception as exc:  # noqa: BLE001 — a failed tool is the agent's to read, never the run's end
            result = {"content": [{"type": "text", "text": f"Error: {type(exc).__name__}"}], "isError": True}
        text = "".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict))
        record.update(ms=round((time.perf_counter() - started) * 1000, 1), chars=len(text),
                      error=bool(result.get("isError")), text=text)
        visit.calls.append(record)
        return result


def argv(model: str, path: str, *, cap: int, effort: str | None, mcp_config: str,
         tools: tuple[str, ...] | None = None, system: str | None = None) -> list[str]:
    allowed = ",".join(f"mcp__{SERVER_NAME}__{n}" for n in (tools if tools is not None else TOOLSETS[path]))
    out = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--model", model,
           "--strict-mcp-config", "--mcp-config", mcp_config, "--tools", "", "--setting-sources", "",
           "--disable-slash-commands", "--no-session-persistence", "--allowedTools", allowed,
           f"--system-prompt={system if system is not None else LOOP_SYSTEM.format(cap=cap) + ' ' + TOOL_HINT[path]}"]
    if effort:
        out += ["--effort", effort]
    return out


def user_prompt(question: str, today: str) -> str:
    return f"Today is {today}.\n\nQuestion: {question}"


def parse_stream(stdout: str) -> dict:
    """The final ``result`` envelope and every tool call the assistant made, from ``stream-json`` lines."""
    envelope, tool_uses, assistant_text = None, [], []
    for line in stdout.splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("type") == "result":
            envelope = obj
        elif obj.get("type") == "assistant":
            for block in (obj.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool_uses.append(block.get("name"))
                elif isinstance(block, dict) and block.get("type") == "text":
                    assistant_text.append(block.get("text") or "")
    return {"envelope": envelope, "tool_uses": tool_uses, "text": "\n".join(assistant_text)}


def final_answer(text: str) -> str:
    """The answer the loop ended on: its last JSON line's ``answer``, else the whole reply."""
    from api.services import json_parse

    def parse(raw: str):
        try:
            return json_parse.parse_json_object(raw)
        except ValueError:   # no JSON object in it
            return None

    for line in reversed([ln.strip() for ln in (text or "").splitlines() if ln.strip()]):
        if "{" in line and "answer" in line:
            parsed = parse(line[line.index("{"):])
            if isinstance(parsed, dict) and "answer" in parsed:
                return str(parsed.get("answer") or "")
    parsed = parse(text or "")
    if isinstance(parsed, dict) and "answer" in parsed:
        return str(parsed.get("answer") or "")
    return (text or "").strip()


def run_loop(door: Door, *, question: str, today: str, path: str, model: str, cap: int, effort: str | None,
             token: str, env: dict, cwd: Path, timeout: int = DEFAULT_TIMEOUT,
             tools: tuple[str, ...] | None = None, system: str | None = None) -> dict:
    """One question through one loop: the answer, the plan's own usage figures, and the door's record of the calls."""
    visit = door.open_visit(token, path, cap)
    shim = Path(__file__).with_name("mcp_shim.py")
    config = json.dumps({"mcpServers": {SERVER_NAME: {
        "type": "stdio", "command": sys.executable, "args": ["-I", "-S", str(shim), str(door.sock_path), token]}}})
    started = time.perf_counter()
    try:
        proc = subprocess.run(argv(model, path, cap=cap, effort=effort, mcp_config=config, tools=tools, system=system),
                              input=user_prompt(question, today), text=True, capture_output=True, env=env,
                              cwd=str(cwd), timeout=timeout, check=False)
        stdout, code, timed_out = proc.stdout, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        code, timed_out = None, True
    seconds = time.perf_counter() - started
    parsed = parse_stream(stdout)
    env_ = parsed["envelope"] or {}
    usage = env_.get("usage") or {}
    reply = str(env_.get("result") or parsed["text"] or "")
    error = None
    if timed_out:
        error = f"LoopTimeout: over {timeout} s"
    elif env_.get("is_error") or env_.get("subtype") not in (None, "success"):
        error = f"LoopError: {env_.get('subtype') or 'is_error'}: {reply[:200]}"
    elif code not in (0, None) and not env_:
        error = f"LoopExit: claude exited {code} with no result"
    calls = visit.calls
    return {
        "answer": final_answer(reply), "reply": reply[-2000:], "error": error,
        "seconds": round(seconds, 2), "num_turns": env_.get("num_turns"),
        "cost_usd": env_.get("total_cost_usd"),
        "usage": {k: int(usage.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                                       "cache_read_input_tokens", "output_tokens")},
        "model_usage": env_.get("modelUsage"),
        "engine": served(env_),
        "tool_calls": sum(1 for c in calls if not c.get("refused_cap")),
        "tool_calls_refused": sum(1 for c in calls if c.get("refused_cap")),
        "tool_uses_seen": parsed["tool_uses"],
        "calls": [{k: c.get(k) for k in ("n", "tool", "arguments", "ms", "chars", "error", "refused_cap")} for c in calls],
        "door_text": "\n\n".join(c.get("text") or "" for c in calls),
    }
