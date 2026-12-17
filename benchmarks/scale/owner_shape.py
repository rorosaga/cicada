"""Give an ``owner_scale`` bank the shape a lived-in one has (counts taken from the owner's bank, 2026-12-11): what a page
write reads grows with these, not with the number of files, and without them Stage 5 wrote a batch in 2 s where the
owner's took 130 to 170.

    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.scale.owner_shape --bank <dir>/bank

Adds, all synthetic: the two hubs' prose (12,500 and 8,250 Key Facts), ~73,000 edges (25,000 out of the owner's page to 4,150 others with free-form labels, 2,860 into it,
16,600 ``mentions``, the rest between pages), a second name on most conversation pages, a section provenance record on
each of them, 2,880 Related entries on the owner's page, and the claims ledger its fence spills into.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import yaml

from . import isolate, synth


VERBS = ("asked about", "wanted to learn", "decided to", "works on", "compared", "uses", "planned to", "researched")

HUB, HUB_NAME = "hub-project", "Hub Project"


def provenance(rng: random.Random, body: str, episodes: list[str], rows: int) -> dict:
    from api.services import section_provenance
    from api.services.claims import Evidence

    cited = [(e, f"{rng.getrandbits(48):012x}") for e in episodes]
    records: dict = {}
    turn = 0
    for section, items in section_provenance.scan(body).items():
        if section not in ("summary", "article", "key_facts"):
            continue
        for item in items:
            evs = []
            for _ in range(rows):
                episode, hash_ = cited[turn % len(cited)]
                turn += 1
                start = rng.randrange(40_000)
                evs.append(Evidence(episode=episode, hash=hash_, start=start, end=start + rng.randint(20, 240),
                                    kind="user"))
            records.setdefault(section, {})[item.key] = (item.text_hash, evs)
    return section_provenance.encode(records)


def lived_in(rng: random.Random, body: str, facts: int, history: int, questions: int) -> str:
    """``body`` with that many more Key Facts, History lines and Open Questions, each in its own words."""
    def lines(n: int, lead) -> str:
        return "".join(f"- {lead(i)}{synth.sentence(rng, rng.randint(8, 18)).rstrip('.')} {i}.\n" for i in range(n))

    def day(i: int) -> str:
        return f"**2026-{1 + i % 11:02d}-{1 + i % 28:02d}**: "

    body = body.replace("## Key Facts\n\n", "## Key Facts\n\n" + lines(facts, lambda _i: ""), 1)
    body = body.replace("## History\n\n", "## History\n\n" + lines(history, day), 1)
    tail = "## Open Questions\n\n" + lines(questions, lambda _i: "") + "\n"
    return body.replace("```claims", tail + "```claims", 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True, type=Path)
    ap.add_argument("--owner", default="owner-example")
    a = ap.parse_args()
    bank = a.bank.resolve()
    isolate.pin_bank(bank)
    from api.services import markdown_parser

    started = time.perf_counter()
    rng = random.Random(23)
    entities = bank / "entities"
    episodes = sorted(p.stem for p in (bank / "episodes").glob("*.md"))
    pages = []
    for path in sorted(entities.glob("*.md")):
        parsed = markdown_parser.parse(path)
        fm = dict(parsed.frontmatter)
        if fm.get("type") == "media" or path.stem == a.owner:
            continue
        pages.append(path.stem)
        if rng.random() < 0.8:
            fm["aliases"] = [f"{fm.get('name')} {rng.choice(synth.WORDS)} {n}" for n in range(rng.choice((1, 1, 1, 2, 3)))]
        fm["section_provenance"] = provenance(rng, parsed.body, rng.sample(episodes, 4), 3)
        markdown_parser.write(path, fm, parsed.body)

    path = entities / f"{a.owner}.md"
    parsed = markdown_parser.parse(path)
    fm = dict(parsed.frontmatter)
    fm["source_episodes"] = rng.sample(episodes, 2121)
    fm["tags"] = [f"{rng.choice(synth.WORDS)}-{n}" for n in range(1593)]
    fm["related"] = pages[:2880]
    body = lived_in(rng, parsed.body, 12_500, 2_000, 1_340)
    fm["section_provenance"] = provenance(rng, body, fm["source_episodes"][:1850], 1)
    markdown_parser.write(path, fm, body)

    # The second hub: the project nearly every conversation is about (`loop_stall.extraction` names it in each).
    hub = entities / f"{HUB}.md"
    parsed = markdown_parser.parse(entities / f"{next(p for p in pages if p.startswith('alpha'))}.md")
    body = lived_in(rng, parsed.body.replace(str(parsed.frontmatter["name"]), HUB_NAME), 8_250, 3_200, 1_260)
    fm = {**parsed.frontmatter, "id": HUB, "name": HUB_NAME, "type": "project", "aliases": [],
          "source_episodes": rng.sample(episodes, 497), "related": pages[:454]}
    fm["section_provenance"] = provenance(rng, body, fm["source_episodes"], 1)
    markdown_parser.write(hub, fm, body)

    def label() -> str:
        return f"{rng.choice(VERBS)} {rng.choice(synth.WORDS)} {rng.choice(synth.WORDS)} {rng.choice(synth.WORDS)}"

    def claimed(edge: dict, n: int) -> dict:
        return {**edge, "claim_id": f"clm_synth_{n:06d}", "context": "general", "observer": "agent",
                "valid_from": f"2026-{1 + n % 11:02d}-{1 + n % 28:02d}"}

    edges_path = bank / "graph_edges.yaml"
    edges = yaml.load(edges_path.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader)["edges"]
    for n in range(23_150):
        edge = {"source": a.owner, "target": pages[n % len(pages)], "label": label()}
        edges.append(claimed(edge, n) if n % 2 else edge)
    for n in range(2_860):
        edges.append({"source": pages[n % 1793], "target": a.owner, "label": label()})
    for n in range(16_600):
        edges.append({"source": pages[n % len(pages)], "target": rng.choice(pages), "label": "mentions"})
    for n in range(28_400):
        edge = {"source": rng.choice(pages), "target": rng.choice(pages), "label": label()}
        edges.append(claimed(edge, 50_000 + n) if n % 2 else edge)
    edges_path.write_text(yaml.dump({"edges": edges}, Dumper=yaml.CSafeDumper, sort_keys=False), encoding="utf-8")

    synth.git(bank, "add", "-A")
    synth.git(bank, "commit", "-q", "-m", "Synthetic shape\n\nCicada-Author: cicada")
    print(json.dumps({"edges": len(edges), "pages_shaped": len(pages), "owner_kb": path.stat().st_size // 1024,
                      "ledgers_kb": sum(p.stat().st_size for p in entities.glob("*.claims.jsonl")) // 1024,
                      "seconds": round(time.perf_counter() - started, 1)}))


if __name__ == "__main__":
    main()
