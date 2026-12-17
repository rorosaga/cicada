"""G281 stage 2: a start, a session-start note and a recall on one memory, timed, with a digest of what each read or
answered, so a change behind ``private_store`` shows the same answers in the same time (each slice's before and after).

    cp -cR <made-up bank> <dir>/run && [ ! -L <dir>/run ]
    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.scale.door_times --bank <dir>/run [--json out.json]

A Sleep is timed by ``profile_sleep`` on its own copy. Run each step in a fresh process (cold caches), on made-up
memories only. The bank is not changed but for the session registry the note writes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from pathlib import Path

from . import isolate


_CLOCK = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")


def _digest(value) -> str:
    """What was answered, the clock left out (a note says "as of" the moment it was made)."""
    if isinstance(value, str):
        value = _CLOCK.sub("<time>", value)
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True, type=Path)
    ap.add_argument("--queries", type=int, default=5)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--texts", type=Path, help="also write the note and the answers here, to compare two runs")
    a = ap.parse_args()
    bank = a.bank.resolve()
    isolate.pin_bank(bank)
    from api.services import bank_index, hook_recall, mcp_tools

    out: dict = {}
    t = time.perf_counter()
    headers = {sub: bank_index.files(bank, sub) for sub in ("entities", "episodes")}   # main._warm_page_headers
    out["start_ms"] = round((time.perf_counter() - t) * 1000)
    out["start_files"] = {sub: len(v) for sub, v in headers.items()}
    out["start_digest"] = _digest({sub: sorted((f.path.name, f.frontmatter, f.has_turns) for f in v)
                                   for sub, v in headers.items()})

    t = time.perf_counter()
    note, _bank = hook_recall.respond(bank, event="session_start", harness="claude-code", session_id="ses_doorprobe",
                                      prompt="", deadline=time.monotonic() + 60, cwd=str(isolate.SCRATCH),
                                      source="startup")
    out["session_start_ms"] = round((time.perf_counter() - t) * 1000)
    out["session_start_reason"] = note.reason
    out["session_start_digest"] = _digest(note.text)

    names = sorted(p.stem for p in (bank / "entities").glob("*.md"))
    step = max(1, len(names) // max(1, a.queries))
    queries = [n.replace("-", " ") for n in names[::step][:a.queries]]
    ctx = mcp_tools.ToolContext(memory_path=lambda: bank, session_id="ses_doorprobe", harness="claude-code")
    times, answers = [], []
    for q in queries:
        t = time.perf_counter()
        answers.append(mcp_tools.recall(ctx, q))
        times.append(round((time.perf_counter() - t) * 1000))
    out["recall_ms"] = times
    out["recall_digest"] = _digest([_digest(x) for x in answers])
    if a.texts:
        a.texts.write_text(json.dumps({"note": note.text, "recall": answers}, indent=1))
    text = json.dumps(out, indent=1)
    print(text)
    if a.json:
        a.json.write_text(text)


if __name__ == "__main__":
    main()
