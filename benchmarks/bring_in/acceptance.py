"""The bring-in's acceptance run on a synthetic owner-scale pair (G132 slice "bring-in"; design tests 1-13).

    bin/capped <name> 4 -- api/.venv/bin/python -m benchmarks.bring_in.acceptance <scratch folder> [--small]

Builds the pair once in ``<scratch>/banks`` (8,000 pages and 9,000 episodes each, `bring_in_pair.OWNER_SCALE`) and
runs what is built so far, printing one JSON line of numbers. Synthetic only: never the person's bank, never the live
install (``CICADA_HOME`` is set to ``<scratch>/home``).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    scratch = Path(argv[0]).resolve()
    small = "--small" in argv
    os.environ["CICADA_HOME"] = str(scratch / "home")
    from api.services import bring_in
    from api.tests.bring_in_pair import OWNER_SCALE, Spec, make_pair

    spec = Spec() if small else OWNER_SCALE
    banks = scratch / ("banks-small" if small else "banks")
    t0 = time.monotonic()
    if not (banks / "b" / ".git").exists():
        facts_path = banks / "facts.json"
        a, b, facts = make_pair(banks, spec)
        facts_path.write_text(json.dumps(facts))
    a, b = banks / "a", banks / "b"
    facts = json.loads((banks / "facts.json").read_text())
    built = time.monotonic() - t0
    p = bring_in.plan(a, b, folder=scratch / "home" / "merge" / "acceptance")
    e = p["episodes"]["counts"]
    out = {
        "scale": "small" if small else "owner", "build_s": round(built, 1), "plan_s": p["seconds"],
        "episodes": e, "pages": p["pages"]["counts"], "spans": p["claims"]["spans"],
        "checks": {
            "classes": all(e[k] == facts[k] for k in ("new", "already", "continues", "diverged", "deleted_here")),
            "ledger": p["ledgerHolds"],
            "spans_hold": p["claims"]["spans"]["reasoning"] == 0 and p["claims"]["spans"]["broken_in_b"] == 0,
            "reminted": len(p["claims"]["reminted"]) == facts["reminted"],
            "no_model": p["modelCalls"] == 0,
            "sleep_reads": p["episodes"]["sleepReads"] == facts["unread"] + facts["continues"],
        },
    }
    print(json.dumps(out))
    return 0 if all(out["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
