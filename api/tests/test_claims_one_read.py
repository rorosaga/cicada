"""A page's claims are read one way: its fence and its ledger together (G171 follow-up to #1327).

`conflict_resolver._linked_page` read a neighbour's claims fence without its claims ledger. The split between the two
moves whenever a write spills a page's oldest lines into the ledger, so a page's ``## Related`` label changed night to
night with no fact changed, and with it the In short picks and the judge prompts that read those pages (#1327's
replay, 13 Dec). The card, its citation popover and a place's geocode query read the fence alone the same way: on a
hub page the fence held 38 of 6,000 claims.

Every claim reader now takes the page's whole set from ``claim_reads.page_claims`` (or ``markdown_parser.parse`` with
the ledger folded); the guard below finds a claim parse fed by a read that leaves the ledger out.
"""
from __future__ import annotations

import ast
from pathlib import Path

import yaml

from api.services import claim_reads, claims_ledger, conflict_resolver, markdown_parser
from api.services.claims import Claim, parse_claims, write_claims

API = Path(__file__).resolve().parents[1]

PAGES = {"owner": ("Bob Example", "person"), "old-co": ("Old Example Co", "company"),
         "new-co": ("New Example Co", "company")}
EDGES = [
    {"source": "owner", "target": "old-co", "label": "works at"},
    {"source": "owner", "target": "new-co", "label": "interviewing with"},
    {"source": "owner", "target": "old-co", "label": "left"},
    {"source": "owner", "target": "new-co", "label": "works at"},
]


def _claim(predicate, obj, since, until=None):
    return Claim(id=f"clm_{since}_{predicate}_{obj}", text=f"owner {predicate} {obj}", subject="owner",
                 predicate=predicate, object=obj, valid_from=since, valid_to=until, source_episodes=[f"ep_{since}_001"])


CLAIMS = [_claim("works-at", "old-co", "2026-08-25", until="2026-09-04"), _claim("left", "old-co", "2026-09-10"),
          _claim("interviewing-with", "new-co", "2026-08-25"), _claim("works-at", "new-co", "2026-09-22")]


def _bank(tmp_path: Path) -> Path:
    bank = tmp_path / "bank"
    (bank / "entities").mkdir(parents=True)
    for eid, (name, kind) in PAGES.items():
        body = write_claims("## Summary\nA synthetic page.\n", CLAIMS if eid == "owner" else [])
        markdown_parser.write(bank / "entities" / f"{eid}.md", {"name": name, "type": kind, "related": []}, body)
    (bank / "graph_edges.yaml").write_text(yaml.dump({"edges": EDGES}, sort_keys=False), encoding="utf-8")
    return bank


def _spill_everything(bank: Path, monkeypatch) -> None:
    """Rewrite the owner page with a fence budget of nothing: every claim moves into its ledger."""
    monkeypatch.setattr(claims_ledger, "FENCE_MAX_CHARS", 0)
    monkeypatch.setattr(claims_ledger, "SPILL_TO", 0)
    page = bank / "entities" / "owner.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, parsed.frontmatter, parsed.body)
    assert claims_ledger.path_for(page).is_file()
    assert parse_claims(markdown_parser.parse(page, ledger=False).body) == []   # the fence holds none of them
    assert len(claim_reads.page_claims(page)) == len(CLAIMS)


def _related(bank: Path, eid: str, reads: dict | None = None) -> list[str]:
    fm = markdown_parser.parse(bank / "entities" / f"{eid}.md").frontmatter
    return conflict_resolver._reconcile_related(eid, fm, bank, conflict_resolver._edges_by_entity(bank),
                                                reads=reads).splitlines()


def test_a_neighbours_label_does_not_move_when_its_claims_move_into_the_ledger(tmp_path, monkeypatch):
    bank = _bank(tmp_path)
    before = {eid: _related(bank, eid) for eid in ("old-co", "new-co")}
    assert before == {"old-co": ["- [[Bob Example]]: left"], "new-co": ["- [[Bob Example]]: works at"]}
    _spill_everything(bank, monkeypatch)
    assert {eid: _related(bank, eid) for eid in ("old-co", "new-co")} == before
    reads: dict = {}   # a pass's memo gives the same, the first time and from what it kept
    assert _related(bank, "old-co", reads) == before["old-co"] == _related(bank, "old-co", reads)


def test_the_citation_popover_and_a_places_query_read_the_ledgers_claims(tmp_path, monkeypatch):
    from api.services import page_blocks, place_coordinates

    bank = _bank(tmp_path)
    _spill_everything(bank, monkeypatch)
    seen = []
    real = page_blocks.build

    def build(*args, **kwargs):
        seen.append(len(kwargs["claims"]))
        return real(*args, **kwargs)

    monkeypatch.setattr(page_blocks, "build", build)
    page_blocks.for_page(bank, "owner", ("ongoing",))
    assert seen == [len(CLAIMS)]

    asked = []
    monkeypatch.setattr(place_coordinates, "query_for", lambda mp, eid, fm, claims, **kw: asked.append(len(claims)))
    page = bank / "entities" / "owner.md"
    parsed = markdown_parser.parse(page)
    markdown_parser.write(page, {**parsed.frontmatter, "type": "location"}, parsed.body)
    place_coordinates.state(bank, "owner")
    assert asked == [len(CLAIMS)]


# --------------------------------------------------------------------------- the guard

#: Readers of a page's claims fence on its own, each for a reason the ledger cannot change. Keep it short.
FENCE_ALONE = {
    # A git version's fence; the ledger at HEAD is read beside it (`_head_state`).
    "services/claim_recovery.py::_version",
    # Writes into the fence only claims absent from both the page and its ledger at HEAD (`_head_state`).
    "services/claim_recovery.py::_apply_locked",
    # The fence's own format (YAML or JSON Lines); a ledger is JSON Lines by construction.
    "services/claims_jsonl_migration.py::survey",
    # Folds the ledger text it is handed (`claims_ledger.merged`) before reading claims.
    "services/page_change.py::read_version",
}
_CLAIM_READERS = {"parse_claims", "raw_claim_entries", "loose_claim_entries", "_page_claims"}
_RAW_READS = {"read_text", "read_bytes", "split_frontmatter"}


def _called(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _without_ledger(node, helpers: set[str]) -> bool:
    """A call that gives a page's text without its ledger: ``parse(ledger=<anything but True>)``, a raw file read, or a
    helper of the same module that returns one."""
    if not isinstance(node, ast.Call):
        return False
    name = _called(node)
    if name == "parse":
        return any(k.arg == "ledger" and not (isinstance(k.value, ast.Constant) and k.value.value is True)
                   for k in node.keywords)
    return name in _RAW_READS or name in helpers


def _tainted(expr, names: set[str], helpers: set[str]) -> bool:
    return any(_without_ledger(n, helpers) or (isinstance(n, ast.Name) and n.id in names) for n in ast.walk(expr))


def _bound(target):
    if isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, (ast.Tuple, ast.List)):
        for item in target.elts:
            yield from _bound(item)


def _fence_alone_readers() -> set[str]:
    found = set()
    for path in sorted(API.rglob("*.py")):
        rel = path.relative_to(API)
        if rel.parts[0] in ("tests", ".venv"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        funcs = [f for f in ast.walk(tree) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
        helpers = {f.name for f in funcs if any(isinstance(r, ast.Return) and r.value is not None
                                                and _tainted(r.value, set(), set()) for r in ast.walk(f))}
        for fn in funcs:
            names: set[str] = set()
            for _ in range(3):   # `text = path.read_text()` then `body = text[...]`: follow a few assignments
                for node in ast.walk(fn):
                    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and node.value is not None \
                            and _tainted(node.value, names, helpers):
                        for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                            names.update(_bound(target))
            if any(isinstance(n, ast.Call) and _called(n) in _CLAIM_READERS
                   and any(_tainted(a, names, helpers) for a in n.args) for n in ast.walk(fn)):
                found.add(f"{rel.as_posix()}::{fn.name}")
    return found


def test_no_claim_reader_parses_a_fence_read_without_its_ledger():
    """Read a page's claims with ``claim_reads.page_claims`` (or ``markdown_parser.parse`` with the ledger folded);
    a frontmatter or prose read may skip the ledger, a claim read may not."""
    found = _fence_alone_readers()
    assert found - FENCE_ALONE == set()
    assert FENCE_ALONE - found == set()   # an entry whose reader changed leaves the list
