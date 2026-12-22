"""One relationship replaces another, through the real Sleep on a scratch bank (2026-12-21).

"It keeps its data in SQLite now" after "stores its data in Postgres" left both current: the new line is worded with
another predicate, or its predicate holds many things at once, so Stage 3 never compares the two. The fixture
(``replaced_e2e.json``) plays two nights: what was true, then what changed, in everyday words and four languages, beside
counter-cases where nothing was replaced (a second job, a trip, a lead of another part, a stand-in for one night, a move
only wondered about, a change only the assistant spoke of).

    api/.venv/bin/python -m benchmarks.consolidation.replaced_e2e --out OUT --model sonnet --repeats 3
    api/.venv/bin/python -m benchmarks.consolidation.replaced_e2e --out OUT --rescore       # no model

Runs on the signed-in Claude plan unless ``--engine key``. A line of the first night that names the old thing on the page
it was said about is the old fact. ``replaced`` wants every such line closed and a line naming the new thing open;
``both`` wants none of them closed. A case whose old fact was never written as a claim is ``not written``: counted apart,
never as a pass.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

FIXTURE = Path(__file__).with_name("replaced_e2e.json")


def score(snap: dict, bank: Path, fixture: dict) -> list[dict]:
    from api.services import markdown_parser
    from benchmarks.consolidation import run as bench

    clock, first = date.fromisoformat(snap["clock"]), set()
    titles = {c["title"] for c in fixture["conversations"] if c["phase"] == 1}
    for path in (bank / "episodes").glob("*.md"):
        if (markdown_parser.parse(path).frontmatter or {}).get("title") in titles:
            first.add(path.stem)
    assert first, clock
    rows = []
    # A person named once has no page yet: what is said of them waits under the name, and is as current as on a page.
    claims = snap["claims"] + bench.held_claims(bank)

    def names(c, alts):
        return bench.matches(" ".join(str(c.get(k) or "") for k in ("subject", "object", "text")).replace("-", " "), [alts])

    for kind in ("replaced", "both"):
        for case in fixture["expect"][kind]:
            about = [c for c in claims if names(c, case["about"])]
            old = [c for c in about if names(c, case["old"]) and set(c["source_episodes"]) and c["source_episodes"][0] in first]
            new = [c for c in about if names(c, case["new"]) and c not in old]
            still = [c for c in old if bench.is_current(c)]
            if not old:
                verdict = "not written"
            elif kind == "replaced":
                verdict = "closed" if not still else "partly" if len(still) < len(old) else "both current"
            else:
                verdict = "kept" if len(still) == len(old) else "WRONGLY CLOSED"
            line = lambda c: f"{c['subject']} {c['predicate']} {c['object']}" + ("" if bench.is_current(c) else f" [closed {c['valid_to']}]")  # noqa: E731
            rows.append({"kind": kind, "set": case.get("set", kind), "name": case["name"], "verdict": verdict,
                         "new_open": any(bench.is_current(c) for c in new),
                         "old": [line(c) for c in old], "new": [line(c) for c in new]})
    return rows


def table(legs: list[Path]) -> str:
    counts: dict[tuple, Counter] = {}
    for leg in legs:
        for r in json.loads((leg / "replaced.json").read_text(encoding="utf-8")):
            counts.setdefault((r["set"], r["name"]), Counter())[r["verdict"]] += 1
    lines = [f"{s:8} {n:32} " + ", ".join(f"{v} {k}" for k, v in c.most_common()) for (s, n), c in counts.items()]
    by_set: dict[str, Counter] = {}
    for (s, _n), c in counts.items():
        by_set.setdefault(s, Counter()).update(c)
    return "\n".join(lines + [""] + [f"{s}: {dict(c)}" for s, c in by_set.items()])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--judge", default="haiku")
    parser.add_argument("--engine", choices=("key", "plan"), default="plan")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--clock", type=date.fromisoformat, default=date(2026, 12, 21))
    parser.add_argument("--rescore", action="store_true", help="score the finished legs again, no model")
    a = parser.parse_args()
    from benchmarks.consolidation import engines, run as bench

    fixture = json.loads(a.fixture.read_text(encoding="utf-8"))
    bench.PEOPLE["replaced"] = a.fixture
    if not a.rescore:
        if a.engine == "key":
            from benchmarks.consolidation.same_name_battery import key_from

            os.environ["ANTHROPIC_API_KEY"] = key_from(Path("~/.cicada/secrets.env"))
        else:
            engines.arm("plan")
        for k in range(1, a.repeats + 1):
            leg = a.out / f"{a.model.replace('/', '-')}-{k}"
            if (leg / "snapshot.json").exists():
                continue
            leg.mkdir(parents=True, exist_ok=True)
            with engines.tally() as counted:
                bench.run_leg(a.model, leg, clock=a.clock, engine=a.engine, judge=a.judge, person="replaced")
            engines.dump(counted, leg / "tally.json")
    scored = []
    legs = sorted(p.parent for p in a.out.glob("*/snapshot.json"))
    for leg in legs:
        snap = json.loads((leg / "snapshot.json").read_text(encoding="utf-8"))
        if any(p["error"] or p["stop"] for p in snap["phases"]) or snap["episodes_unprocessed"]:
            print(leg.name, "NOT COUNTED: its Sleep did not finish. Delete the folder and run it again.")
            continue
        (leg / "replaced.json").write_text(json.dumps(score(snap, leg / "bank", fixture), ensure_ascii=False, indent=1), encoding="utf-8")
        scored.append(leg)
        print(leg.name, "models", snap["usage"]["models"], "calls", snap["usage"]["calls"])
    print(table(scored))
    return 0


if __name__ == "__main__":
    sys.exit(main())
