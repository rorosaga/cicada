"""One unit's OptMem store, driven over JSON lines on stdin/stdout (see ``benchmarks/public/arena.py``).

    python3 -I optmem_backend.py <store dir> <memo file> <intake model> <parallel sessions>

OptMem (github.com/VictorTaelin/OptMem) is one stdlib Python file, ``memo``, and a prompt. The agent itself writes the
memory: after something worth keeping it runs ``memo note "<one line>"``, and when a note asks for one it compresses a
block of memories into one line (``memo nap``). The tool keeps an append-only log and a binary tree of those
compressions; ``memo wake`` prints 96 lines, recent memories word for word and older ones compressed, ``memo recall``
searches the log by regex and ``memo zoom`` opens a tree node. This backend runs the pinned ``memo`` as its authors
ship it, with ``MEMORY_DIR`` in the unit's store; three things are the harness's:

- the agent at intake is a model on the plan (``claude -p``, no tools), given OptMem's own prompt, what ``memo wake``
  printed, and one past session; it replies with the lines it would note, which go in with ``memo import`` under the
  session's date (``memo note`` stamps the machine's date);
- the compressions ``memo`` asks for are answered by the same model, its prompts verbatim. Blocks that are independent
  (all of one round: every block of up to 16 memories, then each larger size in turn) go to the model several per
  call, and every answer goes in through ``memo nap`` in the tool's own order;
- compressions are answered when ``wake`` needs one, and all of them once intake ends (the agent would answer each
  as a note asks; the tree and every wake are the same);
- ``<parallel sessions>`` sessions are noted at once from one wake, as parallel sessions on one machine do (OptMem's
  prompt allows it). 1 is the strict order: wake, one session, its notes, its compressions, wake again.

Requests: ``{"op":"ingest","sessions":[{"id","date","turns":[{"role","text","speaker"}]}],"people":[...]}``,
``{"op":"open",...}`` -> the read tools and the session-start context (OptMem's read guidance and what ``wake``
prints), ``{"op":"call","name":"memo_recall"|"memo_zoom","arguments":{...}}``.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.machinery import SourceFileLoader
from pathlib import Path

STORE = MEMDIR = Path()
MEMO = INGEST_MODEL = ""
PARALLEL = 1
ENV: dict = {}
_mod = None
ENTRY = 280   # OptMem's ENTRY_CHARS; read from the pinned file at start


def _init(argv: list[str]) -> None:
    global STORE, MEMDIR, MEMO, INGEST_MODEL, PARALLEL, ENV, _mod, ENTRY
    STORE = Path(argv[1])
    MEMO = str(Path(argv[2]).resolve())
    INGEST_MODEL = argv[3]
    PARALLEL = max(1, int(argv[4])) if len(argv) > 4 else 1
    MEMDIR = STORE / "memory"
    # ``memo`` runs on a scratch HOME inside the store: it reads and writes MEMORY_DIR only. Its model calls keep the
    # plan's HOME (the sign-in), as mem0's do.
    ENV = {**os.environ, "MEMORY_DIR": str(MEMDIR), "HOME": str(STORE / "home")}
    os.environ["MEMORY_DIR"] = str(MEMDIR)
    (STORE / "home").mkdir(parents=True, exist_ok=True)
    _mod = SourceFileLoader("optmem_memo", MEMO).load_module()   # read-only use: pending blocks and their prompts
    ENTRY = _mod.ENTRY_CHARS


#: compressions per model call, and the most prompt text one call carries
NAP_BATCH, NAP_CHARS = 24, 60000
_LOG_LOCK = threading.Lock()


def memo(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run([sys.executable, "-I", MEMO, *args], env=ENV, text=True, capture_output=True, check=False)
    if check and proc.returncode:
        raise RuntimeError(f"memo {args[0]}: {(proc.stderr or proc.stdout).strip()[:400]}")
    return proc


def _gate() -> None:
    """``ARENA_GATE``, if set, is a shell command the harness runs before each model call until it exits 0 (a memory
    or clock gate of the machine's owner, like ``run --gate``)."""
    gate = os.environ.get("ARENA_GATE")
    while gate and subprocess.run(gate, shell=True, check=False).returncode != 0:  # noqa: S602 — the owner's own
        time.sleep(60)


def claude(system: str, user: str, phase: str) -> str:
    _gate()
    argv = ["claude", "-p", "--output-format", "json", "--model", INGEST_MODEL, "--tools", "", "--setting-sources", "",
            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--disable-slash-commands",
            "--no-session-persistence", f"--system-prompt={system}"]
    last = None
    for _attempt in range(3):
        proc = subprocess.run(argv, input=user, text=True, capture_output=True, timeout=600, check=False,
                              cwd=str(STORE))
        try:
            env = json.loads(proc.stdout)
        except ValueError:
            last = f"claude exited {proc.returncode}: {proc.stderr[-300:]}"
            continue
        usage = env.get("usage") or {}
        with _LOG_LOCK, (STORE / "llm_calls.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ok": not env.get("is_error"), "phase": phase, "ms": env.get("duration_ms"),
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


# ------------------------------------------------------------------------------------------------------------ intake

def setup_block() -> str:
    """OptMem's prompt, as ``memo init`` prints it for this store: what the authors paste into an agent's CLAUDE.md."""
    out = memo("init").stdout
    return out[out.index("## Memory"):].strip()


def wake_text() -> str:
    """Everything ``memo wake`` prints, every part, as an agent reads it at the start of a session."""
    parts, args = [], []
    while True:
        proc = memo("wake", *args, check=False)
        if proc.returncode:
            raise RuntimeError(f"memo wake: {(proc.stderr or proc.stdout).strip()[:400]}")
        text = proc.stdout
        m = re.search(r"Not awake yet\. Run: \S+ wake (\d+) (\d+)", text)
        if not m:
            parts.append(text.split("You are awake.")[0].rstrip())
            return "\n".join(p for p in parts if p).strip()
        parts.append(text[:m.start()].rstrip())
        args = [m.group(1), m.group(2)]


def _fit(line: str) -> str:
    line = " ".join(line.split())
    b = line.encode()
    if len(b) <= ENTRY:
        return line
    cut = b[:ENTRY].decode("utf-8", "ignore")
    return cut.rsplit(" ", 1)[0] if " " in cut else cut


NAP_SYSTEM = ("You are an AI agent whose memory is OptMem. Your memory tool asked you for the compressions below. "
              "Each task is one block of your memories; follow its instruction exactly (one line, at most {n} bytes, "
              "keep what has lasting effect, invent nothing). Reply with one JSON object only, no prose and no code "
              "fence, mapping each task's block id to its line: {{\"<lo>-<hi>\": \"<your line>\", ...}}.")


def nap_all() -> int:
    """Answer every compression ``memo`` has pending, in its order: a round of independent blocks at a time."""
    calls = 0
    d = str(MEMDIR)
    while True:
        _mod.config(d)
        todo = _mod.pending(d, _mod.log_len(d))
        if not todo:
            return calls
        small = [b for b in todo if b[1] - b[0] <= _mod.RAW_MAX]
        size = todo[0][1] - todo[0][0]
        rnd = small if small else [b for b in todo if b[1] - b[0] == size]
        prompts = {f"{lo}-{hi - 1}": _mod.nap_prompt(d, lo, hi, 0) for lo, hi in rnd}
        chunks, cur, n = [], [], 0
        for bid, p in prompts.items():
            if cur and (len(cur) >= NAP_BATCH or n + len(p) > NAP_CHARS):
                chunks.append(cur)
                cur, n = [], 0
            cur.append(bid)
            n += len(p)
        if cur:
            chunks.append(cur)

        def run(chunk: list[str]) -> dict:
            kept: dict[str, str] = {}
            for attempt in range(4):
                # Keep every usable line; ask again only for the blocks still missing, the last time one at a time.
                left = [b for b in chunk if b not in kept]
                if not left:
                    break
                for part in ([left] if attempt < 3 else [[b] for b in left]):
                    user = "\n\n".join(f"### Task {bid}\n{prompts[bid]}" for bid in part)
                    raw = claude(NAP_SYSTEM.format(n=ENTRY), user, "nap")
                    m = re.search(r"\{.*\}", raw, re.S)
                    try:
                        got = json.loads(m.group(0)) if m else {}
                    except ValueError:
                        got = {}
                    kept.update({b: got[b] for b in part if isinstance(got.get(b), str) and got[b].strip()})
            missing = [b for b in chunk if b not in kept]
            if missing:
                raise RuntimeError(f"nap: no usable answer for {', '.join(missing[:4])}")
            return kept

        answers: dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            for got in pool.map(run, chunks):
                answers.update(got)
        calls += len(chunks)
        for lo, hi in rnd:   # memo's own order: by size, then position
            bid = f"{lo}-{hi - 1}"
            memo("nap", bid, _fit(answers[bid]))


NOTE_SYSTEM = (
    "{setup}\n\n"
    "## This session (benchmark harness)\n"
    "You ran `memo wake` at the start of this session and read what it printed (below). Then the conversation below "
    "took place. It is now over. Do now what your memory instructions above require: register the memories this "
    "session gives you. You cannot run commands here, so reply with exactly the text you would pass to each "
    "`memo note` call, one memory per line, each one line of at most {n} bytes, and nothing else: no numbering, no "
    "quotes, no commentary. Reply with nothing at all if the session gives nothing worth keeping.")


def transcript(session: dict, people: list[str]) -> str:
    rows = []
    for t in session["turns"]:
        if people:   # LoCoMo: two people talking, each line already carries its speaker's name
            rows.append(t["text"])
        else:        # a chat between the person (user) and their assistant (you)
            rows.append(("User: " if t["role"] == "user" else "You (assistant): ") + t["text"])
    who = (f"A conversation between {people[0]} and {people[1]}, the people you work for and with."
           if len(people) == 2 else "A chat between the user and you, their assistant.")
    return f"Today is {session['date'][:10]}. {who}\n\n" + "\n".join(rows)


def notes_for(session: dict, people: list[str], setup: str, woke: str) -> list[str]:
    system = NOTE_SYSTEM.format(setup=setup, n=ENTRY)
    user = (f"## What `memo wake` printed\n{woke or 'No memories yet.'}\n\n## The session\n"
            f"{transcript(session, people)}")
    return parse_notes(claude(system, user, "note"))


def parse_notes(raw: str) -> list[str]:
    """The note lines in a model's reply: one per line, list marks and a pasted `memo note` dropped, each cut to fit."""
    out = []
    for line in raw.splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line).strip().strip('"').strip()
        line = re.sub(r"^(?:\S*memo\s+note\s+)", "", line).strip().strip('"').strip()
        if line and not line.startswith("```"):
            out.append(_fit(line))
    return out


def ingest(sessions: list[dict], people: list[str]) -> dict:
    (STORE / "people.json").write_text(json.dumps(people))
    setup = setup_block()
    done_path = STORE / "ingested.txt"
    seen = set(done_path.read_text().split()) if done_path.is_file() else set()
    todo = [s for s in sessions if s["id"] not in seen]
    notes = naps = 0
    last = "0000-00-00"
    if _mod.log_len(str(MEMDIR)):
        last = _mod.log_get(str(MEMDIR), _mod.log_len(str(MEMDIR)) - 1)[1]
    for i in range(0, len(todo), PARALLEL):
        group = todo[i:i + PARALLEL]
        try:
            woke = wake_text()
        except RuntimeError as exc:
            # wake refuses only when its 96 lines need a block not compressed yet. Compressing then, not after every
            # note, gives the same tree and the same wake text in fewer rounds of model calls.
            if "Cannot wake" not in str(exc):
                raise
            naps += nap_all()
            woke = wake_text()
        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            found = list(pool.map(lambda s: notes_for(s, people, setup, woke), group))
        for s, lines in zip(group, found):
            day = max(s["date"][:10], last)   # memo import keeps the log in date order
            if lines:
                src = STORE / "import.txt"
                src.write_text("".join(f"{day} {ln}\n" for ln in lines), encoding="utf-8")
                memo("import", str(src))
                src.unlink()
                last = day
                notes += len(lines)
            with done_path.open("a") as fh:
                fh.write(s["id"] + "\n")
    naps += nap_all()
    return {"ingested": len(sessions), "errors": 0, "notes": notes, "nap_calls": naps,
            "memories": _mod.log_len(str(MEMDIR))}


# ------------------------------------------------------------------------------------------------------------ reads

TOOLS = [
    {"name": "memo_recall",
     "description": "OptMem's `memo recall <regex>`: search every memory ever recorded, word for word (case-"
                    "insensitive Python regex). Prints the newest matches that fit, each as `#<id> <date> <text>`.",
     "inputSchema": {"type": "object", "properties": {"regex": {"type": "string", "description": "A Python regex"}},
                     "required": ["regex"]}},
    {"name": "memo_zoom",
     "description": "OptMem's `memo zoom <lo>-<hi>`: open one node of the memory tree (an `#a-b` line wake printed) "
                    "into its two halves, down to the raw memories.",
     "inputSchema": {"type": "object", "properties": {"block": {"type": "string", "description": "e.g. 64-127"}},
                     "required": ["block"]}},
]

READ_GUIDE = """## Memory

Your memory is OptMem. It outlives every session, compaction, model and vendor change.

### At startup
`memo wake` has already run; what it printed is below, oldest first.

### When you need an old memory: search, or navigate

`memo_recall(regex)` searches every memory, word for word.

Your memories also form a binary tree: #0-1, #2-3 ... exist as one-line
summaries, pairs of those as #0-3, and so on -- every `#a-b` line wake
prints is one node of it. `memo_zoom(block)` opens a node into its
two halves, down to the raw memories.

### What `memo wake` printed
"""


def call(name: str, arguments: dict) -> dict:
    if name == "memo_recall":
        rx = str(arguments.get("regex") or arguments.get("query") or "").strip()
        if not rx:
            return {"text": "Error: regex is required", "isError": True}
        proc = memo("recall", rx, check=False)
    elif name == "memo_zoom":
        proc = memo("zoom", str(arguments.get("block") or "").strip().lstrip("#"), check=False)
    else:
        return {"text": f"Error: unknown tool {name}", "isError": True}
    return {"text": (proc.stdout + proc.stderr).strip(), "isError": bool(proc.returncode)}


def main() -> None:
    _init(sys.argv)
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            if req["op"] == "ingest":
                reply = ingest(req["sessions"], req.get("people") or [])
            elif req["op"] == "open":
                reply = {"tools": TOOLS, "context": READ_GUIDE + (wake_text() or "No memories yet.")}
            elif req["op"] == "call":
                reply = call(req.get("name") or "", req.get("arguments") or {})
            else:
                reply = {"error": f"unknown op {req.get('op')}"}
        except Exception as exc:  # noqa: BLE001
            reply = {"error": f"{type(exc).__name__}: {exc}"[:500]}
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
