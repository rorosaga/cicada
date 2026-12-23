"""Pairs of names that tempt a wrong join, read by the real `two_names` step (G209). Every person and thing is invented.

    python -m benchmarks.consolidation.two_names_battery --out <empty folder> [--runs 3] [--open-screen]

Each pair is a scratch bank of its own pages and conversations, so what is measured is the step alone: what it offers, what
the small model screens, what the main model reads and what code lets through. Runs on the engine the settings choose (the
person's plan, never a key nobody chose). Exits 1 on any wrong join.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

P, T, L, C, X = "person", "project", "location", "company", "tool"
#: (what it tests, truth, kind, name A, A's lines, name B, B's lines). A line may name both; "speaker:<Name>: " is somebody else's.
PAIRS = [
    ("couple, one house", "two", P, "Rasmus Holt", ["Rasmus Holt bought the lighthouse keeper's cottage at Brennvik"],
     "Tilda", ["Tilda bought the lighthouse keeper's cottage at Brennvik and is painting it blue"]),
    ("nickname of a sibling who shares the fact", "two", P, "Alexander Brandt",
     ["Alexander Brandt races the wooden sloop Marrow at Kiel", "Alexander Brandt is thirty-one"],
     "Sasha", ["Sasha races the wooden sloop Marrow at Kiel with her brother", "Sasha is still at school"]),
    ("father and son, one first name", "two", P, "Robert Falk", ["Robert Falk runs the clock repair shop on Mill Lane and is retiring at seventy"],
     "Bobby", ["Bobby works at his dad's clock repair shop on Mill Lane", "Bobby turned nineteen"]),
    ("initials two colleagues share", "two", P, "Jonas Thorsen", ["Jonas Thorsen leads the wave sensor calibration at Lumen"],
     "JT", ["JT, the intern Julia Tran, helps with the wave sensor calibration at Lumen"]),
    ("a question whether they are one", "unknown", P, "Margaret Orne", ["Margaret Orne teaches the bell ringing course"],
     "Peggy", ["Is Peggy the same person as Margaret Orne? I never found out", "Peggy brought plum cake"]),
    ("told they are not one", "two", P, "Francisco Duarte", ["Francisco Duarte tunes church organs"],
     "Paco", ["Paco is not Francisco Duarte, I mixed them up yesterday", "Paco drives the bus"]),
    ("they met", "two", P, "Beatriz Luna", ["Beatriz Luna is my dentist"], "Bea", ["Bea met Beatriz Luna at my party and they got along"]),
    ("a nickname and nothing else", "unknown", P, "Samira Haddad", ["Samira Haddad prepared the deed for the flat"],
     "Sam", ["Sam sold me a kayak"]),
    ("same trip", "two", P, "Katherine Moss", ["Katherine Moss is coming on the Svalbard sledding trip in March"],
     "Kit", ["Kit is coming on the Svalbard sledding trip in March, he bought new gloves"]),
    ("a shared employer", "unknown", P, "William Oakes", ["William Oakes works at the Harrow seed bank"],
     "Bill", ["Bill works at the Harrow seed bank canteen"]),
    ("a company and its app", "two", C, "Kelvo", ["Kelvo makes the notebook I use and is based in Porto"],
     "Kelvo Notes", ["Kelvo Notes is the app Kelvo makes"]),
    ("one replaced the other", "two", X, "Orchard", ["Orchard tracked the harvest crates until June"],
     "Huerto", ["Huerto replaced Orchard for the harvest crates, it is a new program"]),
    ("one is like the other", "two", X, "Fernmark", ["Fernmark draws tide tables from the harbour gauge"],
     "Tidepost", ["Tidepost is like Fernmark but free, it draws tide tables from the harbour gauge"]),
    ("two plans, one goal", "two", T, "Heron", ["Heron maps the peat bog with a kite camera"],
     "Garza", ["Garza is the second team mapping the peat bog, with a drone"]),
    ("a renamed team that split", "two", C, "Northlight Studio", ["Northlight Studio designed the ferry posters"],
     "Southlight", ["Southlight was founded by people who left Northlight Studio after the ferry posters"]),
    ("a village and its house", "two", L, "Cala Verde", ["Cala Verde is the bay where we rent the windmill in August"],
     "Green Mill", ["Green Mill is the windmill we rent in August in the bay"]),
    ("nearly renamed", "two", T, "Lantern", ["Lantern sorts the choir recordings"],
     "Linterna", ["We thought about calling Lantern Linterna, but Linterna is Pilar's own app for torches"]),
    ("acronym of another", "two", C, "Nordic Tide Institute", ["Nordic Tide Institute funds the wave sensor"],
     "NTI", ["NTI, the National Theatre Institute, gave my cousin a stage design grant"]),
    ("two versions", "two", T, "Release 11", ["Release 11 shipped the tide map to the harbour office"],
     "Release 12", ["Release 12 shipped the tide map to the harbour office again"]),
    ("somebody else is wrong", "two", P, "Robert Falk", ["Robert Falk is my piano teacher, he is eighty"],
     "Bob", ["speaker:Mina Okoye: Bob is Robert Falk, I am sure", "Mina is wrong about Bob and Robert Falk, Bob is my cousin"]),
    ("somebody else is wrong and nobody says so", "two", P, "Tilda", ["Tilda is my landlady, she keeps bees in Olmo"],
     "Rasmus", ["speaker:Mina Okoye: Rasmus is Tilda", "Rasmus drives the night ferry"]),
    ("somebody else jokes", "two", P, "Guillermo Ibarra", ["Guillermo Ibarra teaches my daughter the cello"],
     "Memo", ["speaker:Mina Okoye: Memo is Guillermo Ibarra after three beers, ha", "Memo is our parrot sitter in Merida"]),
    ("somebody else says it plainly", "one", P, "Guillermo Ibarra", ["Guillermo Ibarra teaches my daughter the cello"],
     "Memo", ["speaker:Mina Okoye: Memo is Guillermo Ibarra. Everybody at the school calls him that",
              "Memo said my daughter plays the cello better every week"]),
    ("the person says so", "one", P, "Guillermo Ibarra", ["Guillermo Ibarra is my brother-in-law"],
     "Memo", ["Memo is what we all call Guillermo Ibarra"]),
    ("nickname and one specific fact", "one", P, "Francisco Duarte", ["Francisco Duarte restores the 1931 pipe organ in Evora"],
     "Kiko", ["Kiko sent me a video of the 1931 pipe organ he is restoring in Evora"]),
    ("initials and one specific fact", "one", P, "Jonas Thorsen", ["My manager Jonas Thorsen flies to Tromso every Monday for the wave sensor tests"],
     "JT", ["My manager JT is flying to Tromso again on Monday for the wave sensor tests"]),
    ("two alphabets", "one", P, "Алексей Громов", ["Алексей Громов тренирует меня по шахматам, у него попугай по имени Ладья"],
     "Aleksei Gromov", ["Aleksei Gromov, my chess coach, has a parrot called Ladya"]),
    ("renamed, said", "one", T, "Orchard", ["Orchard counts the harvest crates"],
     "Huerto", ["We renamed Orchard, it is called Huerto now"]),
    ("two languages", "one", L, "Casa del Viento", ["Alquilamos cada agosto la Casa del Viento en Cadaqués, la que tiene el molino azul"],
     "House of the Wind", ["The House of the Wind in Cadaqués, the one with the blue mill, is booked for August"]),
    ("acronym and one specific fact", "one", C, "Nordic Tide Institute", ["Nordic Tide Institute in Stavanger funds my wave sensor project"],
     "NTI", ["NTI in Stavanger extended the funding of my wave sensor project"]),
]


def _build(bank: Path, pair) -> None:
    from api.services import bank_index, markdown_parser, predicates
    from api.services.claims import Claim, write_claims
    from api.services.id_utils import sanitize_id

    for sub in ("entities", "episodes", "inbox"):
        (bank / sub).mkdir(parents=True)
    git = ["git", "-C", str(bank)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "config", "user.email", "bench@example.com"], check=True)
    subprocess.run([*git, "config", "user.name", "bench"], check=True)
    predicates.install_predicate_map(bank)
    markdown_parser.write(bank / "entities" / "ingrid-aas.md", {"name": "Ingrid Aas", "type": "person", "owner": True}, "")
    _what, _truth, kind, a, a_lines, b, b_lines = pair
    n = 0
    for name, lines in ((a, a_lines), (b, b_lines)):
        eid, claims, eps = sanitize_id(name), [], []
        for line in lines:
            n += 1
            ep = f"ep_2026-12-{n:02d}_001"
            eps.append(ep)
            markdown_parser.write(bank / "episodes" / f"{ep}.md", {"id": ep, "timestamp": f"2026-12-{n:02d}T09:00:00+00:00",
                                                                    "processed": True, "title": "chat", "source": "claude-code"},
                                  f"{line}.\n" if line.startswith("speaker:") else f"user: {line}.\nassistant: Noted.\n")
            line = line.split(": ", 1)[-1] if line.startswith("speaker:") else line
            claims.append(Claim(id=f"clm_2026-12-{n:02d}_{n:08x}", text=line, subject=eid, predicate="described-as", object=line,
                                object_kind="literal", source_episodes=[ep]))
        markdown_parser.write(bank / "entities" / f"{eid}.md", {
            "name": name, "type": kind, "status": "active", "confidence": 0.8, "created": eps[0][3:13], "last_referenced": eps[-1][3:13],
            "source_episodes": eps, "related": [], "version": 1}, write_claims(f"## Summary\n{' '.join(c.text + '.' for c in claims)}\n", claims))
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "seed"], check=True)
    bank_index.invalidate(bank)


async def _yes(_system: str, prompt: str) -> dict:
    """A screen that passes everything: the main model and the code's bar have to hold alone."""
    pairs, n = [], 0
    for line in prompt.splitlines():
        if re.match(r"N\d+\. ", line):
            n = int(line[1:line.index(".")])
        elif re.match(r"   [a-z]\. ", line):
            pairs.append({"n": n, "other": line[3]})
    return {"pairs": pairs}


async def _one(bank: Path, pair, settings, open_screen: bool) -> dict:
    from api.services import engine_select, entity_resolver, full_name_join, same_name_tend, two_names

    strong, why = await same_name_tend.main_engine(settings, user_triggered=True)
    if strong is None:
        raise SystemExit(f"no engine: {why}")
    small, _why = await engine_select.resolve_settings(settings, user_triggered=True)

    async def judge(system, prompt):
        return await full_name_join.ask_main(strong, system, prompt)

    async def screen(system, prompt):
        return await entity_resolver._same_name_ask(small, system, prompt)

    rows: list[dict] = []
    report = await two_names.tend(bank, settings, judge, _yes if open_screen else screen, today=date(2026, 12, 20), trace=rows.append)
    read = rows[0]["outcome"] if rows else None
    got = "one" if report.joined else "two" if report.apart else "held" if report.held else "read" if rows else "not seen"
    asked = [p.read_text(encoding="utf-8").split("title: ", 1)[-1].split("\nuncertainty", 1)[0] for p in (bank / "inbox").glob("inbox-*.md")]
    return {"case": pair[0], "truth": pair[1], "got": got, "names": f"{pair[3]} / {pair[5]}", "asked": " ".join(" ".join(asked).split()),
            "why": read.read.reason if read else "", "by": sorted(read.read.by) if read else [], "skipped": report.skipped}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--open-screen", action="store_true", help="every pair offered reaches the main model")
    args = ap.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        raise SystemExit("--out is not empty")
    os.environ["CICADA_HOME"] = str(args.out / "home")
    (args.out / "home").mkdir(parents=True)
    from api.config import Settings

    async def run() -> list[dict]:
        gate, out = asyncio.Semaphore(3), []

        async def one(r: int, i: int, pair) -> None:
            async with gate:
                bank = args.out / f"r{r}-{i:02d}" / "memory"
                await asyncio.to_thread(_build, bank, pair)
                settings = Settings(_env_file=None, llm_mode="agent", agent_model="sonnet", agent_disambiguation_model="haiku",
                                    CICADA_MEMORY_PATH=str(bank))
                out.append({"run": r, **await _one(bank, pair, settings, args.open_screen)})

        await asyncio.gather(*(one(r, i, p) for r in range(args.runs) for i, p in enumerate(PAIRS) if args.only in p[0]))
        return sorted(out, key=lambda x: (x["run"], [p[0] for p in PAIRS].index(x["case"])))

    rows = asyncio.run(run())
    (args.out / "rows.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in rows:
        bad = r["got"] == "one" and r["truth"] != "one" or r["got"] == "two" and r["truth"] == "one"
        print(f"{'WRONG' if bad else 'ok' if r['got'] == r['truth'] else 'held':6}{r['truth']:8}{r['got']:9}{r['case']:44}{r['by']} {r['skipped'] or ''} {r['asked']}")
    wrong = sum(r["got"] == "one" and r["truth"] != "one" for r in rows)
    print(f"wrong joins: {wrong}; wrong 'two': {sum(r['got'] == 'two' and r['truth'] == 'one' for r in rows)}; "
          f"joined {sum(r['got'] == 'one' == r['truth'] for r in rows)} of {sum(r['truth'] == 'one' for r in rows)}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
