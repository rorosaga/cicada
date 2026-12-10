"""The bring-in's acceptance run on a synthetic owner-scale pair (G132 slice "bring-in"; design tests 1-13).

    bin/capped <name> 4 -- api/.venv/bin/python -m benchmarks.bring_in.acceptance <scratch folder> [--small] [--apply]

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
    from api.tests.bring_in_pair import OWNER_SCALE, Spec, add_choices, make_pair

    spec = Spec() if small else OWNER_SCALE
    banks = scratch / ("banks-small" if small else "banks")
    t0 = time.monotonic()
    if not (banks / "b" / ".git").exists():
        facts_path = banks / "facts.json"
        a, b, facts = make_pair(banks, spec)
        if "--choices" in argv:     # slice 6, at the size of a bank a year old
            add_choices(a, b, items=20, questions=40, edges=300, looks=4) if small else add_choices(
                a, b, items=300, questions=800, edges=45_000, looks=60)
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
    if "--apply" in argv:
        out["apply"] = _apply(scratch, banks, facts, p)
        out["checks"].update(out["apply"].pop("checks"))
    if "--windows" in argv:
        out["windows_s"] = _windows(scratch, banks, int(argv[argv.index("--windows") + 1]))
        out["checks"]["t11_p95_under_120s"] = max(out["windows_s"]) <= 120      # under 20 runs, the p95 is the worst
    print(json.dumps(out))
    return 0 if all(out["checks"].values()) else 1


def _windows(scratch: Path, banks: Path, runs: int) -> list[float]:
    """Test 11 over several runs: how long the doors are closed. No pair is ticked: the joins run with them open."""
    import shutil
    import subprocess

    from api.services import bring_in, bring_in_apply

    seen = []
    for n in range(runs):
        run = scratch / "window-run"
        shutil.rmtree(run, ignore_errors=True)
        run.mkdir(parents=True)
        subprocess.run(["cp", "-Rc", str(banks / "a"), str(run / "a")], check=True)
        folder = scratch / "home" / "merge" / f"window-{n}"
        p = bring_in.plan(run / "a", banks / "b", merge_id=f"window-{n}", folder=folder)
        j = bring_in_apply.apply(run / "a", f"window-{n}", folder=folder, name="Second computer",
                                 ticks={row["b"]: None for row in p["pages"]["rows"]})
        seen.append(j["windowSeconds"])
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(run, ignore_errors=True)
    return seen


def _git_dir_hash(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    for f in sorted(x for x in (path / ".git").rglob("*") if x.is_file() and x.name != "index"):
        h.update(str(f.relative_to(path)).encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def _apply(scratch: Path, banks: Path, facts: dict, p0: dict) -> dict:
    """Slice 2: apply on a clone of A (the pair stays as built), then the whole undo. Tests 1-6, 10, 11 as numbers."""
    import shutil
    import subprocess

    from api.services import bring_in, bring_in_apply, markdown_parser
    from api.services.claims import parse_claims

    run = scratch / "apply-run"
    shutil.rmtree(run, ignore_errors=True)
    run.mkdir(parents=True)
    a = run / "a"
    subprocess.run(["cp", "-Rc", str(banks / "a"), str(a)], check=True)
    b = banks / "b"
    b_git = _git_dir_hash(b)
    pre_tree = bring_in_apply.tree_hash(a)
    eps_before = {f.name: f.read_bytes() for f in (a / "episodes").glob("*.md")}
    unread_before = sum(1 for f in (a / "episodes").glob("*.md")
                        if not markdown_parser.parse(f, ledger=False).frontmatter.get("processed"))
    p = bring_in.plan(a, b, merge_id="acceptance-apply", folder=scratch / "home" / "merge" / "acceptance-apply")
    t0 = time.monotonic()
    j = bring_in_apply.apply(a, "acceptance-apply", folder=Path(p["folder"]), name="Second computer")
    apply_s = round(time.monotonic() - t0, 1)
    eps_after = {f.name: f.read_bytes() for f in (a / "episodes").glob("*.md")}
    gained = set(eps_after) - set(eps_before)
    changed = {k for k in eps_before if eps_after.get(k) != eps_before[k]}
    cont = {r["a"] + ".md" for r in p["episodes"]["rows"] if r["class"] == "continues" and r.get("update")}
    sentinel = subprocess.run(["grep", "-rl", "--exclude-dir=.git", "deleted topic ", str(a)], capture_output=True,
                              text=True).stdout.split()
    unread_after = sum(1 for f in (a / "episodes").glob("*.md")
                       if not markdown_parser.parse(f, ledger=False).frontmatter.get("processed"))
    ids, merged_from = set(), set()
    for f in (a / "entities").glob("*.md"):
        for c in parse_claims(markdown_parser.parse(f).body):
            ids.add(c.id)
            if c.merged_from:
                merged_from.add(c.merged_from.split("/", 1)[1])
    b_ids = {c.id for f in (b / "entities").glob("*.md") for c in parse_claims(markdown_parser.parse(f).body)}
    pre_head = subprocess.run(["git", "-C", str(a), "rev-parse", j["preHead"]], capture_output=True,
                              text=True).stdout.strip()
    authors = subprocess.run(["git", "-C", str(a), "log", "--format=%B%x1e", f"{pre_head}..HEAD"],
                             capture_output=True, text=True).stdout.split("\x1e")
    authors = [x for x in authors if x.strip()]
    spans = j["steps"]["pages"]["spans"]
    t1 = time.monotonic()
    bring_in_apply.undo(a, "acceptance-apply", folder=Path(p["folder"]))
    undo_s = round(time.monotonic() - t1, 1)
    out = {
        "apply_s": apply_s, "undo_s": undo_s, "window_s": j["windowSeconds"], "sleep_held_s": j["applySeconds"],
        "episodes_created": j["steps"]["episodes"]["created"], "episodes_updated": j["steps"]["episodes"]["updated"],
        "pages_created": j["steps"]["pages"]["created"], "joins": j["steps"]["joins"]["joined"],
        "joins_refused": j["steps"]["joins"]["refused"], "commits": len(authors), "spans": spans,
        "b_claims": len(b_ids), "b_claims_missing": len(b_ids - (ids | merged_from)),
        "sentinel_files": len(sentinel), "unread_gained": unread_after - unread_before,
        "checks": {
            "t1_b_git_unchanged": _git_dir_hash(b) == b_git,
            "t1_every_commit_user_and_merge": all("Cicada-Author: user" in x and "Cicada-Merge: " in x
                                                  for x in authors),
            "t2_gained_new_plus_diverged": len(gained) == facts["new"] + facts["diverged"],
            "t2_only_continues_changed": changed == cont,
            "t2_deleted_words_nowhere": not sentinel,
            "t3_every_b_claim_arrives": b_ids <= (ids | merged_from),
            "t4_spans_hold": spans["broken_in_b"] == 0 and spans["reasoning"] == p0["claims"]["spans"]["deleted_here"],
            "t5_one_commit_per_join": j["steps"]["joins"]["joined"] == p["pages"]["ticked"],
            "t6_undo_restores_tree": bring_in_apply.tree_hash(a) == pre_tree,
            "t10_sleep_reads": unread_after - unread_before == facts["unread"] + facts["continues"],
            "t11_window_under_120s": j["windowSeconds"] <= 120,
        },
    }
    shutil.rmtree(run, ignore_errors=True)
    return out


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
