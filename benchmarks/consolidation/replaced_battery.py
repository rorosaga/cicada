"""The answers of `replaced_relations.plan` replayed many times (2026-12-21): which older line a change ended.

`replaced_e2e.py` runs the whole Sleep and sees each case once a run; this replays the product's own candidates, prompts
and located words alone, a few small calls a case. A ``both`` case hands the step a WRONG flag from Stage 1, the worst it
can get: nothing may close. Every line is invented (``replaced_cases.json``).

    api/.venv/bin/python -m benchmarks.consolidation.replaced_battery --engine plan --repeats 3 --judge haiku

Exit 1 when a line that is still true closes, in any repeat."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CASES = Path(__file__).with_name("replaced_cases.json")
OLD_DAY, NEW_DAY = "2026-09-10", "2026-11-10"


def build(case: dict):
    from api.services import evidence, markdown_parser
    from api.services.claims import Claim, Evidence
    from api.services.id_utils import sanitize_id

    bank = Path(tempfile.mkdtemp(prefix="replaced-bank-"))
    (bank / "episodes").mkdir()

    def claims(day, rows):
        ep = f"ep_{day}_001"
        markdown_parser.write(bank / "episodes" / f"{ep}.md", {"id": ep, "timestamp": f"{day}T10:00:00+00:00", "source": "chatgpt"},
                              "".join(f"user: {r[3]}\nassistant: Noted.\n" for r in rows))
        text = evidence.source_text(bank, ep)
        out = []
        for i, (subject, label, obj, said) in enumerate(rows):
            at = text.index(said)
            out.append(Claim(id=f"{day}-{i}", text=f"{subject} {label} {obj}", subject=sanitize_id(subject),
                             predicate=sanitize_id(label), object=sanitize_id(obj), valid_from=day, source_episodes=[ep],
                             origin="chatgpt", evidence=[Evidence(episode=ep, start=at, end=at + len(said),
                                                                  hash=evidence.body_hash(text), kind="user")]))
        return out

    old, (new,) = claims(OLD_DAY, case["old"]), claims(NEW_DAY, [case["new"]])
    new.replaces = case["note"]
    pages: dict[str, list] = {}
    for c in old:
        pages.setdefault(c.subject, []).append(c)
    return bank, new, pages, old


def run_case(case: dict, judge) -> tuple[set[str], set[str]]:
    """``(names of the lines closed, names that should close)``."""
    from api.services import replaced_relations

    bank, new, pages, old = build(case)
    # A case whose lines the judge is never shown passes without testing anything.
    assert replaced_relations.candidates(new, old), f"{case['name']}: no line shares an end with the change"
    closed = replaced_relations.plan([new], pages, judge, bank).get(new.id, set())
    want = set(case.get("ends") or [])
    rows = {c.id: row for c, row in zip(old, case["old"])}
    return {next((x for x in (rows[i][0], rows[i][2]) if x in want), rows[i][2]) for i in closed}, want


def marks(settings, repeats: int) -> None:
    """Stage 1 alone on ``replaced_e2e.json``'s second night: how often a change carries ``replaces`` (what starts the two
    answers), and how often a fact that replaced nothing does (which they must then refuse)."""
    import asyncio
    from collections import Counter
    from datetime import date

    from api.services import entity_extractor, replaced_relations
    from benchmarks.consolidation import run as bench

    fixture = json.loads(CASES.with_name("replaced_e2e.json").read_text(encoding="utf-8"))
    day = date(2026, 12, 7)
    episodes = [{"id": f"ep_{day}_{i:03d}", "timestamp": f"{day}T10:00:00+00:00", "origin": "chatgpt", "source": "import",
                 "title": c["title"], "processed": False,
                 "content": "\n".join(f"{'assistant' if n % 2 else 'user'}: {t}" for n, t in enumerate(c["turns"]))}
                for i, c in enumerate(fixture["conversations"]) if c["phase"] == 2]
    seen: dict[str, Counter] = {}
    for _ in range(repeats):
        facts = [f for r in asyncio.run(entity_extractor.extract(episodes, settings, today=day))
                 for f in [*(r.get("relationships") or []), *(r.get("values") or [])]]
        for kind in ("replaced", "both"):
            for case in fixture["expect"][kind]:
                hit = [f for f in facts if bench.matches(" ".join(str(f.get(k) or "") for k in ("source", "target", "value")), [case["new"]])]
                state = "no fact" if not hit else "marked" if any(replaced_relations.note_of(f) for f in hit) else "not marked"
                seen.setdefault(f"{kind:8} {case['name']}", Counter())[state] += 1
    for name, c in seen.items():
        print(f"{name:42} {dict(c)}")
    for kind in ("replaced", "both"):
        print(kind, dict(sum((c for n, c in seen.items() if n.startswith(kind)), Counter())))


def main() -> int:
    from benchmarks.consolidation import engines

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    engines.add_argument(parser, default="plan")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--judge", default="haiku")
    parser.add_argument("--marks", metavar="MODEL", help="only how often Stage 1 on this model marks a change")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--key-file", type=Path, default=Path("~/.cicada/secrets.env"))
    a = parser.parse_args()

    def key():
        import os

        from benchmarks.consolidation.same_name_battery import key_from

        os.environ["ANTHROPIC_API_KEY"] = key_from(a.key_file)

    engines.arm(a.engine, key)
    from benchmarks.engine_parity import _leg_environment

    # A scratch home and bank: the calls' ledger rows are the replay's own, never the person's.
    with tempfile.TemporaryDirectory(prefix="replaced-home-") as home, _leg_environment(Path(home), Path(home) / "bank"):
        return replay(a)


def replay(a) -> int:
    from api.services import value_alignment
    from benchmarks.consolidation import engines

    if a.marks:
        with tempfile.TemporaryDirectory() as tmp:
            marks(engines.settings(a.engine, Path(tmp), model=a.marks, judge=a.judge), a.repeats)
        return 0
    data = json.loads(CASES.read_text(encoding="utf-8"))
    bad = 0
    with tempfile.TemporaryDirectory() as tmp, engines.tally() as counted:
        judge = value_alignment.judge_for(engines.settings(a.engine, Path(tmp), model=a.judge, judge=a.judge))
        for kind in ("replaced", "both"):
            jobs = [(case, k) for case in data[kind] for k in range(a.repeats)]
            with ThreadPoolExecutor(a.workers) as pool:
                got = list(pool.map(lambda j: run_case(j[0], judge), jobs))
            right = sum(closed == want for closed, want in got)
            wrong = [(j[0]["name"], sorted(c - w)) for j, (c, w) in zip(jobs, got) if c - w]
            missed = [j[0]["name"] for j, (c, w) in zip(jobs, got) if w - c]
            bad += len(wrong)
            print(f"{kind}: {right} of {len(jobs)} right; closed wrongly {wrong or 0}; left open {missed or 0}")
        print(counted.report())
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
