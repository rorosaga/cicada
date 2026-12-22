"""Questions about facts written late on long pages, and the questions long pages must not win (G288).

    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.scale.late_facts build --bank <dir>/late
    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.scale.late_facts measure --bank <dir>/late --out <dir>/late.json

``build`` writes a synthetic bank: short pages (3 to 12 facts), long ones (200 to 1,500) and one hub of 6,000, new facts
last, as Sleep writes them. Every page keeps one *planted* fact, "<name> keeps its <thing> in <place> with <vendor>",
on a long page in its last fifth; the things, places and vendors are shared by several pages, so no single word is an
answer. Questions, by kind:

- ``late-named``: a long page's name and two words of its planted fact. ``late-bare``: three of its words and no name.
- ``short-named`` / ``short-bare``: the same about a short page: what a long page may start winning.
- ``name``: a page's name alone.

``measure`` asks each through the palette's search (``prefix`` and ``hybrid``, words only) and says where the right page
ranks; and asks recall and Ask's prompt the late ones as questions and says whether the reply holds the vendor. Run it on
two checkouts over one bank to compare them. No model, no network; synthetic text only.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from . import isolate

THINGS = ("backups", "invoices", "prototypes", "contracts", "recordings", "blueprints", "receipts", "samples", "ledgers",
          "drafts", "manuals", "patches", "sketches", "badges", "crates", "lanterns", "filters", "sensors", "tickets", "maps")
PLACES = tuple(f"{a}{b}" for a in ("Rey", "Tor", "Val", "Mar", "Lin", "Osk", "Bel", "Dun") for b in ("vik", "holm", "dorf", "gate", "by"))
VENDORS = tuple(f"{a}{b}" for a in ("Nord", "Alt", "Quin", "Zep", "Fir", "Hal", "Jux", "Kel", "Lum", "Pra") for b in ("lys", "ora", "tex", "ane", "ium", "wick"))
FIRST = ("Alpha", "Bravo", "Cedar", "Delta", "Ember", "Falcon", "Garnet", "Harbor", "Indigo", "Juniper", "Krypton", "Lotus",
         "Meridian", "Nimbus", "Onyx", "Pepper", "Quartz", "Raven", "Saffron", "Tundra")
THIRD = ("north", "south", "east", "west", "upper", "lower", "inner", "outer")
SECOND = ("project", "studio", "archive", "lab", "journal", "atlas", "garden", "bridge", "engine", "market")


def _filler(rng: random.Random, name: str, i: int, words) -> str:
    # A tenth of the lines use the planted vocabulary, so a long page holds every word somewhere.
    if rng.random() < 0.1:
        return f"- {name} compared {rng.choice(THINGS)} from {rng.choice(PLACES)} in week {i}."
    return f"- {name} noted {' '.join(rng.choice(words) for _ in range(rng.randint(5, 12)))} {i}."


def build(a) -> None:
    from api.services import markdown_parser

    from .synth import WORDS

    rng = random.Random(a.seed)
    bank = a.bank.resolve()
    for sub in ("entities", "episodes", "inbox", "hubs"):
        (bank / sub).mkdir(parents=True, exist_ok=True)
    names = [f"{f} {s} {t}" for t in THIRD for f in FIRST for s in SECOND]
    rng.shuffle(names)
    names = names[:a.pages]
    planted = []
    for n, name in enumerate(names):
        facts = 6000 if n == 0 else rng.randint(200, 1500) if n <= a.long else rng.randint(3, 12)
        lines = [_filler(rng, name, i, WORDS) for i in range(facts)]
        thing, place, vendor = rng.choice(THINGS), rng.choice(PLACES), rng.choice(VENDORS)
        at = rng.randrange(int(facts * 0.8), facts)
        lines[at] = f"- {name} keeps its {thing} in {place} with a vendor called {vendor}."
        ref = name.lower().replace(" ", "-")
        markdown_parser.write(bank / "entities" / f"{ref}.md",
                              {"name": name, "type": "project", "status": "active", "confidence": 0.9, "aliases": [],
                               "tags": [], "related": []},
                              f"## Summary\n{name} is about {' '.join(rng.choice(WORDS) for _ in range(6))}.\n\n"
                              "## Key Facts\n" + "\n".join(lines) + "\n")
        planted.append({"ref": ref, "name": name, "thing": thing, "place": place, "vendor": vendor, "long": n <= a.long})
    (bank.parent / f"{bank.name}.planted.json").write_text(json.dumps(planted), encoding="utf-8")
    print(json.dumps({"pages": len(planted), "long": sum(p["long"] for p in planted)}))


def _score(ranks: list[int | None]) -> dict:
    n = len(ranks) or 1
    return {"n": len(ranks), "mrr": round(sum(1 / r for r in ranks if r) / n, 3),
            **{f"r@{k}": round(sum(1 for r in ranks if r and r <= k) / n, 3) for k in (1, 3, 8)}}


def measure(a) -> None:
    from api.services import ask_service, mcp_tools, search_index, search_service, vector_index

    class NoVectors:
        def __init__(self, *args, **kw):
            raise RuntimeError("words only")

    vector_index.SqliteVecIndexer = NoVectors
    bank = a.bank.resolve()
    started = time.perf_counter()
    search_index.ensure_fresh(bank, wait=True)
    out: dict = {"index_s": round(time.perf_counter() - started, 1),
                 "index_mb": round(search_index.db_path(bank).stat().st_size / 1e6, 1)}
    planted = json.loads((bank.parent / f"{bank.name}.planted.json").read_text(encoding="utf-8"))
    rng = random.Random(3)
    long = [p for p in planted if p["long"]]
    short = rng.sample([p for p in planted if not p["long"]], min(200, len(planted) - len(long)))

    def bare(p):   # every page holding the same three words is a right answer
        same = {q["ref"] for q in planted if (q["thing"], q["place"], q["vendor"]) == (p["thing"], p["place"], p["vendor"])}
        return f"{p['thing']} {p['place']} {p['vendor']}", same

    kinds = {
        "late-named": [(f"{p['name']} {p['thing']} vendor", {p["ref"]}) for p in long],
        "late-bare": [bare(p) for p in long],
        "short-named": [(f"{p['name']} {p['thing']} vendor", {p["ref"]}) for p in short],
        "short-bare": [bare(p) for p in short],
        "name": [(p["name"], {p["ref"]}) for p in long + short],
        "late-sentence": [(f"who is the vendor in {p['place']} for the {p['thing']}, was it {p['vendor']}", bare(p)[1]) for p in long],
        "short-sentence": [(f"who is the vendor in {p['place']} for the {p['thing']}, was it {p['vendor']}", bare(p)[1]) for p in short],
    }
    long_refs = {p["ref"] for p in long}
    for mode in ("prefix", "hybrid"):
        for kind, rows in kinds.items():
            ranks, times, crowd = [], [], []
            for q, right in rows:
                t = time.perf_counter()
                hits = [h.id for h in search_service.search(bank, q, kinds=("entity",), mode=mode, per_kind=8).results]
                times.append((time.perf_counter() - t) * 1000)
                ranks.append(next((i + 1 for i, h in enumerate(hits) if h in right), None))
                crowd.append(sum(h in long_refs for h in hits[:3]) / 3)
            times.sort()
            out[f"{mode}/{kind}"] = {**_score(ranks), "long in top 3": round(statistics.fmean(crowd), 2),
                                     "p50_ms": round(times[len(times) // 2], 1), "p95_ms": round(times[int(len(times) * .95)], 1)}
    ctx = mcp_tools.ToolContext(memory_path=lambda: bank, session_id="late", harness="claude-code")
    recall, ask, times = 0, [0, 0], []
    for p in long:
        q = f"{p['name']} {p['thing']}"
        t = time.perf_counter()
        recall += p["vendor"] in str(mcp_tools.recall(ctx, q))
        times.append((time.perf_counter() - t) * 1000)
        # Ask, given the page (its own retrieval needs the search model): the fact asked about, then a question every
        # line answers equally, which must show the page's last line.
        last = (bank / "entities" / f"{p['ref']}.md").read_text(encoding="utf-8").rstrip().rsplit("\n- ", 1)[1]
        for question, answer in ((f"Who keeps the {p['thing']} of {p['name']}?", p["vendor"]),
                                 (f"What has {p['name']} noted or compared or kept?", last)):
            seen: list[str] = []

            def llm(prompt: str, seen=seen) -> str:
                seen.append(prompt)
                return json.dumps({"answer": "", "citations": []})

            ask_service.answer_query(bank, question, llm_fn=llm, no_engine=False, retrieve_fn=lambda q, k, p=p: [
                {"score": 1.0, "text": "", "metadata": {"entity_id": p["ref"]}}])
            ask[answer is last] += any(answer in s for s in seen)
    times.sort()
    out["recall holds the answer"] = f"{recall}/{len(long)}"
    out["recall p50/p95 ms"] = [round(times[len(times) // 2]), round(times[int(len(times) * .95)])]
    out["ask's prompt holds the answer"] = f"{ask[0]}/{len(long)}"
    out["ask's prompt holds the newest of equal lines"] = f"{ask[1]}/{len(long)}"
    if a.out:
        a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    for k, v in out.items():
        print(k, v if not isinstance(v, dict) else " ".join(f"{x}={y}" for x, y in v.items()))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("build", "measure"))
    ap.add_argument("--bank", required=True, type=Path)
    ap.add_argument("--pages", type=int, default=1500)
    ap.add_argument("--long", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    isolate.pin_bank(a.bank.resolve())
    {"build": build, "measure": measure}[a.step](a)


if __name__ == "__main__":
    main()
