"""A page's ``## Related`` names each link by what is true now (benchmarks/newuser, 2026-10-23).

Measured on the synthetic new user (real values are placeholders): after a job change the person's page read
"<old-employer> — works at" and "<new-employer> — interviewing with", and the old employer's page "<person> — works
at". ``graph_edges.yaml`` keeps every relationship ever extracted and never closes one, and the first edge to a page
named the link for good, although the claims had closed the old job and opened the new one. The page body, a recall
of it and the app's entity card all show this block.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from api.services import conflict_resolver, markdown_parser
from api.services.claims import Claim, write_claims

PAGES = {"owner": ("Bob Example", "person"), "old-co": ("Old Example Co", "company"),
         "new-co": ("New Example Co", "company"), "gone-co": ("Gone Example Co", "company"),
         "carol-example": ("Carol Example", "person")}


def _claim(subject, predicate, obj, since, until=None):
    return Claim(id=f"clm_{since}_{predicate}_{obj}", text=f"{subject} {predicate} {obj}", subject=subject,
                 predicate=predicate, object=obj, valid_from=since, valid_to=until, source_episodes=[f"ep_{since}_001"])


def _bank(tmp_path: Path, edges: list[dict], claims: dict[str, list[Claim]]) -> Path:
    bank = tmp_path / "bank"
    (bank / "entities").mkdir(parents=True)
    for eid, (name, kind) in PAGES.items():
        body = write_claims("## Summary\nA synthetic page.\n", claims.get(eid, []))
        markdown_parser.write(bank / "entities" / f"{eid}.md", {"name": name, "type": kind, "related": []}, body)
    (bank / "graph_edges.yaml").write_text(yaml.dump({"edges": edges}, sort_keys=False), encoding="utf-8")
    return bank


def _related(bank: Path, eid: str) -> list[str]:
    fm = markdown_parser.parse(bank / "entities" / f"{eid}.md").frontmatter
    block = conflict_resolver._reconcile_related(eid, fm, bank, conflict_resolver._edges_by_entity(bank))
    return block.splitlines()


JOB_CHANGE = [
    {"source": "owner", "target": "old-co", "label": "works at"},
    {"source": "owner", "target": "new-co", "label": "interviewing with"},
    {"source": "owner", "target": "old-co", "label": "previously worked at"},
    {"source": "owner", "target": "new-co", "label": "works at"},
    {"source": "owner", "target": "gone-co", "label": "works at"},
    {"source": "owner", "target": "carol-example", "label": "knows"},
    {"source": "owner", "target": "old-co", "label": "left"},
]
CLAIMS = {"owner": [
    _claim("owner", "works-at", "old-co", "2026-08-25", until="2026-09-04"),
    _claim("owner", "works-at", "old-co", "2026-09-12", until="2026-09-12"),
    _claim("owner", "interviewing-with", "new-co", "2026-08-25"),
    _claim("owner", "works-at", "new-co", "2026-09-22"),
    _claim("owner", "left", "old-co", "2026-09-10"),
    _claim("owner", "works-at", "gone-co", "2025-01-10", until="2025-06-30"),
]}


def test_the_persons_page_names_the_current_job_and_not_the_old_one(tmp_path):
    bank = _bank(tmp_path, JOB_CHANGE, CLAIMS)
    assert _related(bank, "owner") == [
        "- [[Old Example Co]]: left",               # the closed "works at" no longer names it
        "- [[New Example Co]]: works at",           # the newest open claim, not the first edge
        "- [[Carol Example]]: knows",               # no claim speaks to it: as before
        "- [[Gone Example Co]]: works at (until 2025-06-30)",   # every label ended: kept, marked, last
    ]


def test_an_inbound_link_is_read_against_the_claims_of_the_page_it_starts_from(tmp_path):
    bank = _bank(tmp_path, JOB_CHANGE, CLAIMS)
    assert _related(bank, "old-co") == ["- [[Bob Example]]: left"]
    assert _related(bank, "new-co") == ["- [[Bob Example]]: works at"]


def test_a_page_with_no_claims_keeps_its_first_label(tmp_path):
    bank = _bank(tmp_path, JOB_CHANGE, {})
    assert _related(bank, "owner") == ["- [[Old Example Co]]: works at", "- [[New Example Co]]: interviewing with",
                                       "- [[Gone Example Co]]: works at", "- [[Carol Example]]: knows"]


def test_confidence_never_picks_the_label(tmp_path):
    claims = {"owner": [_claim("owner", "works-at", "new-co", "2026-09-22"),
                        _claim("owner", "interviewing-with", "new-co", "2026-08-25")]}
    claims["owner"][0].confidence, claims["owner"][1].confidence = 0.3, 0.95
    bank = _bank(tmp_path, JOB_CHANGE[1:4:2], claims)
    assert _related(bank, "owner") == ["- [[New Example Co]]: works at"]


def test_a_link_an_event_backs_stays_current(tmp_path):
    """R-PJ3: an event is born closed, and a withdrawal record is no belief — neither says a link ended."""
    from api.services.claims import HAPPENED, RETRACT_PREDICATE

    happened = _claim("owner", HAPPENED, "new-co", "2026-09-21", until="2026-09-21")
    withdrawn = _claim("owner", RETRACT_PREDICATE, "carol-example", "2026-09-30", until="2026-09-30")
    edges = [{"source": "owner", "target": "new-co", "label": HAPPENED},
             {"source": "owner", "target": "carol-example", "label": RETRACT_PREDICATE},
             {"source": "owner", "target": "gone-co", "label": "works at"}]
    claims = {"owner": [happened, withdrawn, _claim("owner", "works-at", "gone-co", "2025-01-10", until="2025-06-30")]}
    bank = _bank(tmp_path, edges, claims)
    assert _related(bank, "owner") == [f"- [[New Example Co]]: {HAPPENED}", f"- [[Carol Example]]: {RETRACT_PREDICATE}",
                                       "- [[Gone Example Co]]: works at (until 2025-06-30)"]


def _latest_shown(block: str) -> set[str]:
    """The names a family line shows as its latest."""
    shown = set()
    for line in block.splitlines():
        if ", latest " in line:
            names = line.split(", latest ", 1)[1].split(" and ", 1)[0]
            shown |= {part.strip().strip("[]") for part in names.split(",")}
    return shown


def test_a_hubs_rollup_keeps_current_links_before_ended_ones():
    """A hub keeps its latest weak facts and people (`entity_body._rolled_up`); ended links sort last in the edge list,
    so without telling the rollup they took the kept lines from current ones (review of #442)."""
    from api.services import entity_body

    n, ended = 100, 5
    edges = [{"source": "owner", "target": f"person-{i:03d}", "label": "knows"} for i in range(n - ended)]
    edges += [{"source": "owner", "target": f"person-{i:03d}", "label": "knows (until 2025-06-30)", "ended": True}
              for i in range(n - ended, n)]
    names = {f"person-{i:03d}": f"Person {i:03d}" for i in range(n)}
    block = entity_body.render_related([], edges, names, {k: "person" for k in names})
    kept = [line for line in block.splitlines() if line.startswith("- [[")]
    assert kept and not any("until" in line for line in kept), "an ended link never takes a kept line"
    assert f"- [[Person {n - ended - 1:03d}]]: knows" in kept, "the latest current link is kept"
    assert not {f"Person {i:03d}" for i in range(n - ended, n)} & _latest_shown(block), \
        "an ended link is never shown among a family line's latest"
    import re

    counted = sum(int(m.replace(",", "")) for m in re.findall(r": ([\d,]+) pages?, latest", block))
    assert len(kept) + counted == n, "no link is dropped: each is a line or counted on a family line"


def test_labels_match_a_scan_of_every_claim_on_a_large_page():
    """Perf 2026-10-24: each page's claims are indexed by object once instead of scanned per edge (the owner page:
    thousands of links × thousands of claims on every write). The result is the one a full scan of every claim gives,
    written out here as the reference."""
    import random

    from api.services.claims import is_current, is_event, is_record

    rng = random.Random(3)
    targets = [f"page-{i:03d}" for i in range(60)]
    verbs = ["works-at", "uses", "builds", "knows"]
    claims = {"owner": [], **{t: [] for t in targets}}
    for _ in range(900):
        target = rng.choice(targets)
        since = f"2026-0{rng.randint(1, 9)}-1{rng.randint(0, 9)}"
        until = rng.choice([None, None, f"2026-10-0{rng.randint(1, 9)}"])
        if rng.random() < 0.2:
            claims[target].append(_claim(target, rng.choice(verbs), "owner", since, until))
        else:
            claims["owner"].append(_claim("owner", rng.choice(verbs), target, since, until))
    edges = [{"target": t, "label": rng.choice(verbs), "mirrored": rng.random() < 0.3} for t in targets for _ in (0, 1)]

    def reference(entity_id):
        def state(edge):
            mirrored = bool(edge.get("mirrored"))
            source = edge["target"] if mirrored else entity_id
            other = entity_id if mirrored else edge["target"]
            names = {edge["label"].replace("-", " "), edge["label"]}
            found = [c for c in claims.get(source, ()) if (c.subject or source) == source and c.object == other
                     and c.predicate in names and not is_event(c) and not is_record(c)]
            live = [c for c in found if is_current(c)]
            if live:
                return "open", max(str(c.valid_from or "") for c in live)
            if found:
                return "ended", max(str(c.valid_to or "") for c in found)
            return "unknown", ""

        current, ended = [], []
        for target in dict.fromkeys(e["target"] for e in edges):
            rows = [(e, *state(e)) for e in edges if e["target"] == target]
            live = [r for r in rows if r[1] == "open"]
            unknown = [r for r in rows if r[1] == "unknown"]
            if live:
                current.append({"source": entity_id, "target": target, "label": max(live, key=lambda r: r[2])[0]["label"]})
            elif unknown:
                current.append({"source": entity_id, "target": target, "label": unknown[0][0]["label"]})
            else:
                edge, _state, day = rows[0]
                ended.append({"source": entity_id, "target": target, "ended": True,
                              "label": f"{edge['label']} (until {day[:10]})" if day else edge["label"]})
        return current + ended

    assert conflict_resolver.related_edges("owner", edges, claims, normalize=lambda text: text) == reference("owner")


def test_a_pass_memo_reads_each_linked_page_once_per_version(tmp_path):
    """The claim pipeline refreshes many pages a pass (`refresh_related(reads=)`): the labels are the ones a fresh read
    gives, and a page written since is read again."""
    bank = _bank(tmp_path, JOB_CHANGE, CLAIMS)
    edges = conflict_resolver._edges_by_entity(bank)
    reads: dict = {}

    def related(eid):
        fm = markdown_parser.parse(bank / "entities" / f"{eid}.md").frontmatter
        return conflict_resolver._reconcile_related(eid, fm, bank, edges, reads=reads).splitlines()

    assert related("old-co") == ["- [[Bob Example]]: left"] and related("new-co") == ["- [[Bob Example]]: works at"]
    owner_page = bank / "entities" / "owner.md"
    assert reads[str(owner_page)][3] is not None   # the owner's fence, read once for both
    parsed = markdown_parser.parse(owner_page)
    markdown_parser.write(owner_page, parsed.frontmatter, write_claims(parsed.body, [
        *CLAIMS["owner"][:3], _claim("owner", "works-at", "new-co", "2026-09-22", until="2026-11-01"),
        _claim("owner", "left", "new-co", "2026-11-01"), *CLAIMS["owner"][4:]]))
    assert related("new-co") == _related(bank, "new-co") == ["- [[Bob Example]]: interviewing with"]
