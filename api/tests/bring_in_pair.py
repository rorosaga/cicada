"""A synthetic pair of homes of one made-up owner, for the bring-in's tests (G132 slice "bring-in").

Every word is made up (`owner-example`, `alpha-project`, `bob-example`, numbered topics). ``Spec`` sets the sizes: the
unit tests use a small pair, the acceptance run (`benchmarks/bring_in/acceptance.py`) the design's owner scale (8,000
pages and 9,000 episodes each; B with 3,000 conversations also in A, 200 that continue one in A, 50 diverged, 30 A has
deleted, 400 unread by B).
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from api.services import evidence, markdown_parser
from api.services.claims import Claim, Evidence, write_claims

OWNER = "owner-example"


@dataclass(frozen=True)
class Spec:
    shared: int = 12          # same conversation, same words, in both
    continues: int = 4        # B heard more of a conversation A has
    diverged: int = 3         # same session, neither a prefix
    deleted_in_a: int = 2     # A's person deleted it; B still has it
    new_read: int = 6         # only in B, read by B's Sleep
    new_unread: int = 5       # only in B, never read
    a_only: int = 4           # only in A
    shared_pages: int = 6     # same id, type and name in both
    b_pages: int = 5          # only in B
    a_pages: int = 3          # only in A
    clash_pages: int = 2      # same id in both, different type (B's enters as <id>-2, offered as maybe)
    name_pages: int = 2       # same name, different id (maybe)


OWNER_SCALE = Spec(shared=3000, continues=200, diverged=50, deleted_in_a=30, new_read=5320, new_unread=400,
                   a_only=5770, shared_pages=4000, b_pages=3900, a_pages=3900, clash_pages=50, name_pages=50)


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def _turns(topic: str, n: int, extra: str = "") -> str:
    lines = []
    for i in range(n):
        lines.append(f"user: About {topic}, part {i}: the plan is to ship it on day {i + 3}.")
        lines.append(f"assistant: Noted for {topic}, part {i}.")
    body = "\n".join(lines) + "\n"
    return body + extra


def _episode(bank: Path, eid: str, session: str, body: str, *, processed: bool, deleted: bool = False) -> str:
    """Write it; return its evidence text as a reader parses it back (what a span's hash covers)."""
    fm = {"id": eid, "timestamp": f"{eid[3:13]}T10:00:00+00:00", "received_at": f"{eid[3:13]}T10:00:05+00:00",
          "source": "claude-code", "session_id": session, "processed": processed or deleted}
    if deleted:
        fm.update({"processed_by": "deleted", "deleted": {"at": "2026-11-30T09:00:00+00:00", "by": "person"}})
        body = ""
    markdown_parser.write(bank / "episodes" / f"{eid}.md", fm, body)
    return markdown_parser.parse(bank / "episodes" / f"{eid}.md").body


def _claim(cid: str, page: str, ep: str, body: str) -> Claim:
    quote = body.splitlines()[0]
    start = body.index(quote)
    return Claim(id=cid, text=f"{page} has a plan", subject=page, predicate="plans", object="ship",
                 object_kind="literal", source_episodes=[ep],
                 evidence=[Evidence(episode=ep, start=start, end=start + len(quote), kind="user",
                                    hash=evidence.body_hash(body))])


def _page(bank: Path, pid: str, fm: dict, claims: list[Claim]) -> None:
    prose = f"## Summary\n{fm.get('name')} is a made-up page.\n"
    markdown_parser.write(bank / "entities" / f"{pid}.md", fm, write_claims(prose, claims) if claims else prose)


def _scaffold(bank: Path) -> None:
    (bank / "entities").mkdir(parents=True)
    (bank / "episodes").mkdir()
    markdown_parser.write(bank / "_state.md", {"type": "state", "owner_id": OWNER}, "# State\n")


def _day(i: int) -> str:
    return f"2026-{1 + (i // 28) % 12:02d}-{1 + i % 28:02d}"


def make_pair(root: Path, spec: Spec = Spec()) -> tuple[Path, Path, dict]:
    """``(a, b, facts)``: two committed banks, and the numbers the tests expect."""
    a, b = root / "a", root / "b"
    _scaffold(a)
    _scaffold(b)
    seq: dict[tuple[Path, str], int] = {}

    def next_id(bank: Path, i: int) -> str:
        day = _day(i)
        seq[(bank, day)] = seq.get((bank, day), 0) + 1
        return f"ep_{day}_{seq[(bank, day)]:03d}"

    b_bodies: dict[str, str] = {}
    b_ep_ids: list[str] = []
    deleted_ids: list[str] = []
    i = 0

    def both(kind: str, count: int):
        nonlocal i
        for k in range(count):
            i += 1
            topic = f"{kind} topic {k}"
            session = f"sess-{kind}-{k}"
            a_body = _turns(topic, 2)
            b_body = a_body
            if kind == "continues":
                b_body = a_body + f"user: One more thing about {topic}: the review is on day 9.\n"
            elif kind == "diverged":
                b_body = _turns(f"{topic} elsewhere", 2)
            aid, bid = next_id(a, i), next_id(b, i)
            _episode(a, aid, session, a_body, processed=True, deleted=(kind == "deleted"))
            b_bodies[bid] = _episode(b, bid, session, b_body, processed=True)
            if kind == "deleted":
                deleted_ids.append(bid)
            b_ep_ids.append(bid)

    both("shared", spec.shared)
    both("continues", spec.continues)
    both("diverged", spec.diverged)
    both("deleted", spec.deleted_in_a)
    for k in range(spec.new_read + spec.new_unread):
        i += 1
        bid = next_id(b, i)
        body = _turns(f"b-only topic {k}", 2)
        b_bodies[bid] = _episode(b, bid, f"sess-b-{k}", body, processed=k < spec.new_read)
        b_ep_ids.append(bid)
    for k in range(spec.a_only):
        i += 1
        _episode(a, next_id(a, i), f"sess-a-{k}", _turns(f"a-only topic {k}", 2), processed=True)

    owner_fm = {"name": "Owner Example", "type": "person", "aliases": ["Owner"]}
    _page(a, OWNER, owner_fm, [])
    ep0 = b_ep_ids[0]
    _page(b, OWNER, owner_fm, [_claim("clm_2026-01-02_1", OWNER, ep0, b_bodies[ep0])])
    n_claims = 1
    shared_claim_ids = 0
    for k in range(spec.shared_pages):
        pid = f"shared-page-{k}"
        fm = {"name": f"Shared Page {k}", "type": "concept"}
        ep = b_ep_ids[k % len(b_ep_ids)] if k else deleted_ids[0] if deleted_ids else b_ep_ids[0]
        cid = f"clm_2026-01-03_{k}"
        _page(a, pid, fm, [_claim(cid, pid, "ep_2026-01-01_001", "user: x\n")])
        _page(b, pid, fm, [_claim(cid, pid, ep, b_bodies[ep])])
        n_claims += 1
        shared_claim_ids += 1
    for k in range(spec.b_pages):
        pid = f"b-page-{k}"
        ep = b_ep_ids[(k * 7) % len(b_ep_ids)]
        _page(b, pid, {"name": f"B Page {k}", "type": "concept"}, [_claim(f"clm_2026-02-01_{k}", pid, ep,
                                                                          b_bodies[ep])])
        n_claims += 1
    for k in range(spec.a_pages):
        _page(a, f"a-page-{k}", {"name": f"A Page {k}", "type": "concept"}, [])
    for k in range(spec.clash_pages):
        _page(a, f"clash-{k}", {"name": f"Clash {k}", "type": "concept"}, [])
        _page(b, f"clash-{k}", {"name": f"Clash {k}", "type": "person"}, [])
    for k in range(spec.name_pages):
        _page(a, f"name-a-{k}", {"name": f"Named Thing {k}", "type": "tool"}, [])
        _page(b, f"name-b-{k}", {"name": f"Named Thing {k}", "type": "tool"}, [])
    if spec.name_pages:
        (b / "_merge_rejected.yaml").write_text("rejected:\n- [name-a-0, name-b-0]\n", encoding="utf-8")
    for bank in (a, b):
        _git(bank, "init", "-q")
        _git(bank, "config", "user.email", "test@example.com")
        _git(bank, "config", "user.name", "Test")
        _git(bank, "add", "-A")
        _git(bank, "commit", "-qm", "seed")
    facts = {"new": spec.new_read + spec.new_unread, "already": spec.shared, "continues": spec.continues,
             "diverged": spec.diverged, "deleted_here": spec.deleted_in_a, "unread": spec.new_unread,
             "claims": n_claims, "reminted": shared_claim_ids,
             "same_pages": 1 + spec.shared_pages, "maybe_pages": spec.clash_pages + max(spec.name_pages - 1, 0),
             "spans_on_deleted": 1 if spec.deleted_in_a and spec.shared_pages else 0,
             "b_pages": 1 + spec.shared_pages + spec.b_pages + spec.clash_pages + spec.name_pages}
    return a, b, facts


def add_choices(a: Path, b: Path, *, items: int = 6, questions: int = 8, edges: int = 40, looks: int = 2) -> None:
    """Things beside the pages, on both homes (slice 6): backlog items whose ids clash, open questions, relationships,
    a name heard once, looks and a saved link. Committed."""
    import struct
    import zlib

    from api.services import backlog, design_refs, media_ingestor

    def png(shade: int) -> bytes:
        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        rows = b"".join(b"\x00" + bytes((shade % 256, 40, 90)) * 48 for _ in range(48))
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 48, 48, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))

    for n, bank in enumerate((a, b)):
        _page(bank, "alpha-project", {"name": "Alpha Project", "type": "project"}, [])
        for k in range(items):
            backlog.add_item(bank, project="alpha-project", title=f"Task {k} of computer {n}", author="user")
        for k in range(looks):
            design_refs.add_ref(bank, image=png(100 * n + k), title=f"Look {k}", note=f"Calm, says computer {n}")
        (bank / "inbox").mkdir(exist_ok=True)
        pages = sorted(x.stem for x in (bank / "entities").glob("*.md"))
        for k in range(questions):
            markdown_parser.write(bank / "inbox" / f"inbox-{k + 1:03d}.md",
                                  {"kind": "clarification", "status": "pending", "priority": 0.5,
                                   "entity_id": pages[k % len(pages)], "title": f"Question {k} of computer {n}?"}, "A question.\n")
        markdown_parser.write_yaml(bank / "graph_edges.yaml", {"edges": [
            {"source": pages[k % len(pages)], "target": pages[(k * 7 + 1) % len(pages)], "label": f"link {k} of {n}"}
            for k in range(edges)]})
        media_ingestor.save_url_index(bank, {f"hash-{n}": {"media_entity_id": pages[0], "url": f"https://c{n}.example"}})
        _git(bank, "add", "-A")
        _git(bank, "commit", "-qm", "choices")
