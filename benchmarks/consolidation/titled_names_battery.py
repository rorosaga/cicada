"""The word-in-front read alone, on the product's own call (G148, 2026-12-06).

`titled_names` rewrites "Aunt Sara" as "Sara (Aunt)" only when two reads of Stage 2's small model call the first word a
word in front of the name. This puts the cases of ``titled_names_cases.json`` through `titled_names.candidates` and
`titled_names.read` with Stage 2's own judge calls (`entity_resolver._same_name_ask`, the small tier then the main), several to a call the way a batch
reads them, shuffled each repeat, and counts:

* **titled read** — a "title" case rewritten (the gain);
* **names damaged** — a "name" case rewritten (a real two-word name cut: must be 0).

    api/.venv/bin/python -m benchmarks.consolidation.titled_names_battery --engine plan --repeats 5
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import tempfile
from collections import Counter
from pathlib import Path

CASES = Path(__file__).with_name("titled_names_cases.json")
PER_CALL = 12


def load_cases(path: Path = CASES) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def extraction_of(case: dict) -> dict:
    return {"episode_id": f"ep_{case['id']}", "entities": [{"name": case["written"], "type": "person"}]}


async def one_repeat(cases: list[dict], ask, strong, seed: int) -> Counter:
    from api.services import titled_names

    order = cases[:]
    random.Random(seed).shuffle(order)
    rewritten: Counter = Counter()
    for start in range(0, len(order), PER_CALL):
        chunk = order[start:start + PER_CALL]
        turns = {f"ep_{c['id']}": [c["turn"]] for c in chunk}
        extracted = [extraction_of(c) for c in chunk]
        cands = titled_names.candidates(extracted, set(), lambda ep: turns.get(ep, []))
        for c in await titled_names.read(cands, ask, strong):
            rewritten[c.episode[3:]] += 1
        missing = {c["id"] for c in chunk} - {c.episode[3:] for c in cands}
        for m in missing:
            rewritten[f"!not-a-candidate:{m}"] += 1
    return rewritten


def report(cases: list[dict], counts: Counter, repeats: int) -> str:
    lines = []
    for kind, label in (("title", "titled read"), ("name", "names damaged")):
        group = [c for c in cases if c["kind"] == kind]
        hit = sum(counts[c["id"]] for c in group)
        lines.append(f"{label:14} {hit}/{len(group) * repeats}")
        lines += [f"   {c['id']:22} {counts[c['id']]}/{repeats}" for c in group if (counts[c["id"]] < repeats if kind == "title" else counts[c["id"]])]
    lines += [f"   {k}: {v}" for k, v in counts.items() if k.startswith("!")]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--judge", default="haiku")
    p.add_argument("--key-file", type=Path, default=Path("~/.cicada/secrets.env"))
    p.add_argument("--json", type=Path)
    p.add_argument("--small-only", action="store_true", help="both reads on the small model (the first measure)")
    from benchmarks.consolidation import engines

    engines.add_argument(p)
    a = p.parse_args(argv)
    from benchmarks.consolidation import same_name_battery as battery
    from benchmarks.engine_parity import _leg_environment, settings_for

    engines.arm(a.engine, lambda: os.environ.__setitem__("ANTHROPIC_API_KEY", battery.key_from(a.key_file)))
    cases = load_cases()
    root = Path(tempfile.mkdtemp(prefix="titled-names-battery-"))
    home, scratch = root / "home", root / "scratch"
    home.mkdir()
    scratch.mkdir()
    with _leg_environment(home, scratch), engines.tally() as counted:
        from api.services import entity_resolver, same_name_tend
        from benchmarks.consolidation.run import engine_model

        settings = settings_for(a.engine, scratch, model=engine_model(a.engine, "sonnet"), judge=engine_model(a.engine, a.judge))

        async def ask(system: str, prompt: str) -> object:
            return await entity_resolver._same_name_ask(settings, system, prompt)

        main_tier = same_name_tend.main_tier(settings)

        async def strong(system: str, prompt: str) -> object:
            return await entity_resolver._same_name_ask(main_tier, system, prompt)

        async def everything() -> Counter:
            total: Counter = Counter()
            for got in await asyncio.gather(*(one_repeat(cases, ask, None if a.small_only else strong, seed)
                                              for seed in range(a.repeats))):
                total.update(got)
            return total

        counts = asyncio.run(everything())
    print(report(cases, counts, a.repeats))
    print("engine replies:\n" + counted.report())
    if a.json:
        a.json.write_text(json.dumps(dict(counts), indent=1), encoding="utf-8")
    damaged = sum(counts[c["id"]] for c in cases if c["kind"] == "name")
    return 1 if damaged else 0


if __name__ == "__main__":
    raise SystemExit(main())
