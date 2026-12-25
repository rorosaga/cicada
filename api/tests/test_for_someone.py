"""G279 stage 3: pages for someone else. Everything is made up. What must never happen: a word somebody else said or a
password leaves without the person reading it, a page they didn't pick goes as more than its name, a conversation goes
at all, or the file holds a line they were not shown."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import (bank_index, bank_registry, evidence, for_someone, given_away, markdown_parser, page_redirects,
                          private_store, section_provenance, sleep_cycle)
from api.services.claims import Claim, Evidence, write_claims

pyrage = pytest.importorskip("pyrage")
OWNER, PROJECT, PART, PERSON, LOOSE = "owner-example", "alpha-project", "gripper-part", "bob-example", "attic-lamp"
PASSWORD = "maple-orbit-tin-river"
MINE = "The arm lifts two kilos."
THEIRS = "Bob thinks the motor is too weak."
MIXED = "The arm lifts two kilos and Bob finds that weak."
TYPED = "A line with no conversation behind it."
SECRET = "Tr0ub4dor&3xyz"
OPENS = f"The bench login password is {SECRET}."
PHONE = "Bob's phone number is +1 (202) 555-0143."
OWN = "- Buy bolts\n- Ask about the [lab](https://lab.example/door)"
SAVED = "An article says grippers wear out in a year."
LOCKED = "The safe is behind the bookcase."

EPISODES = {
    "ep_2026-05-01_001": ({"source": "claude-code"}, f"user: {MINE}\nassistant: Noted.\n"),
    "ep_2026-05-02_001": ({"source": "whatsapp", "correspondent": {"name": "Bob Example", "kind": "person"}},
                          f"user: {MINE} Again.\nspeaker:Bob: {THEIRS}\n"),
    "ep_2026-05-03_001": ({"source": "claude-code"}, f"user: {OPENS}\nassistant: Kept.\n"),
    "ep_2026-05-04_001": ({"source": "saved", "evidence_kind": "assistant"}, f"{SAVED}\n"),
    "ep_2026-05-05_001": ({"source": "calendar", "origin": "calendar"}, "Arm review with the lab.\n"),
    "ep_2026-05-06_001": ({"source": "claude-code"},
                          "user: <pasted_content>\nThe datasheet says forty watts.\n</pasted_content>\nassistant: Ok.\n"),
}


def _ev(eid: str, words: str, kind: str = "user") -> Evidence:
    body = EPISODES[eid][1].strip()      # as a reader parses it back
    at = body.index(words)
    return Evidence(episode=eid, start=at, end=at + len(words), kind=kind, hash=evidence.body_hash(body))


def _claim(cid: str, text: str, rows: list[Evidence], page: str = PROJECT, **more) -> Claim:
    more = {"predicate": "notes", "object": text, "object_kind": "literal", "valid_from": "2026-05-01", **more}
    return Claim(id=cid, text=text, subject=page, source_episodes=[r.episode for r in rows], evidence=rows, **more)


def _page(bank: Path, pid: str, name: str, kind: str, body: str, rows: dict, claims: list[Claim], **fm) -> None:
    first, _, rest = body.partition("\n\n")
    body = f"## Summary\n{first}\n" + (f"\n## Article\n{rest}\n" if rest else "")
    fm = {"id": pid, "name": name, "type": kind, "created": "2026-05-01", **fm}
    records = {}
    for section, items in section_provenance.scan(body).items():
        got = {i.key: (i.text_hash, rows[i.text]) for i in items if i.text in rows}
        if got:
            records[section] = got
    if records:
        fm[section_provenance.FIELD] = section_provenance.encode(records)
    markdown_parser.write(bank / "entities" / f"{pid}.md", fm, write_claims(body, claims) if claims else body)


@pytest.fixture
def mac(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path / "m"))
    config.get_settings.cache_clear()
    bank_registry.create_bank(tmp_path / "m", "work", seed_owner=False)
    bank_registry.activate_bank(tmp_path / "m", "work")
    bank_registry.ensure_bank_ids(tmp_path / "m")
    bank = tmp_path / "m" / "banks" / "work"
    for eid, (fm, body) in EPISODES.items():
        markdown_parser.write(bank / "episodes" / f"{eid}.md",
                              {"id": eid, "timestamp": f"{eid[3:13]}T10:00:00+00:00", "processed": True, **fm}, body)
    markdown_parser.write(bank / "_state.md", {"type": "state", "owner_id": OWNER}, "# State\n")
    _page(bank, OWNER, "Owner Example", "person", "The person.", {}, [], owner=True)
    _page(bank, PERSON, "Bob Example", "person", "Bob works in the lab.", {}, [])
    _page(bank, LOOSE, "Attic Lamp", "concept", "A lamp only the owner knows.", {}, [])
    mine, theirs = _ev("ep_2026-05-01_001", MINE), _ev("ep_2026-05-02_001", THEIRS, "speaker")
    _page(bank, PROJECT, "Alpha Project", "project", "\n\n".join([
        MINE, THEIRS, MIXED, TYPED, OPENS, "It uses [[attic-lamp]] and [[gripper-part|the gripper]].",
        "## My own heading", OWN]),
        {MINE: [mine], THEIRS: [theirs], MIXED: [mine, theirs], OPENS: [_ev("ep_2026-05-03_001", OPENS)],
         "It uses [[attic-lamp]] and [[gripper-part|the gripper]].": [mine]},
        [_claim("c1", "The arm has six joints", [mine]),
         _claim("c2", "The motor is a bad pick", [theirs]),
         _claim("c3", "The bench login is known", [_ev("ep_2026-05-03_001", OPENS)], object=SECRET),
         _claim("c4", "Grippers wear out in a year", [_ev("ep_2026-05-04_001", SAVED, "page")]),
         _claim("c5", "The lab reviews the arm", [_ev("ep_2026-05-05_001", "Arm review with the lab.")]),
         _claim("c6", "The motor draws forty watts", [_ev("ep_2026-05-06_001", "The datasheet says forty watts.")]),
         _claim("c7", "The arm had four joints", [mine], valid_to="2026-05-02"),
         _claim("c8", PHONE, [mine]),
         _claim("c9", "The arm uses the gripper", [mine], predicate="uses", object=PART, object_kind="node")])
    _page(bank, PART, "Gripper", "concept", "It holds things.", {"It holds things.": [mine]}, [
        _claim("g1", "The gripper is part of the arm", [mine], PART, predicate="part of", object=PROJECT,
               object_kind="node")])
    bank_index.invalidate()
    page_redirects.invalidate()
    yield bank, TestClient(main.app, client=("127.0.0.1", 50000))
    config.get_settings.cache_clear()
    bank_index.invalidate()


def _look(http, **ask) -> dict:
    got = http.post("/banks/work/export/for-someone/look", json=ask)
    assert got.status_code == 200, got.text
    return got.json()


def _states(page: dict) -> dict[str, str]:
    return {line["text"]: line["state"] for line in page["lines"]}


def _picks(looked: dict, states=("go",)) -> dict:
    return {p["id"]: [ln["id"] for ln in p["lines"] if ln["state"] in states] for p in looked["pages"] if p["ticked"]}


def _export(http, looked, *, picks=None, to="Sam", password=None):
    return http.post("/banks/work/export/for-someone",
                     json={"to": to, "lines": _picks(looked) if picks is None else picks, "password": password})


def _inside(raw: bytes, password: str | None = None) -> tuple[dict, dict]:
    outer = zipfile.ZipFile(io.BytesIO(raw))
    if password is None:
        inner = outer.read(for_someone.OPEN_PART)
    else:
        key = pyrage.passphrase.decrypt(outer.read("key.age"), password).decode()
        inner = pyrage.decrypt(outer.read("memory.age"), [pyrage.x25519.Identity.from_str(key.strip())])
    zf = zipfile.ZipFile(io.BytesIO(inner))
    assert sorted(zf.namelist()) == ["contents.json", "pages.json"]
    return json.loads(zf.read("contents.json")), json.loads(zf.read("pages.json"))


def test_each_line_says_whose_it_is(mac):
    page = _look(mac[1], pages=[PROJECT])["pages"][0]
    kept = [ln for ln in page["lines"] if ln["state"] == "never"]
    assert sorted(ln["why"] for ln in kept) == ["number", "password", "password"]
    assert not any(ln["text"] or ln["quote"] or ln["id"] for ln in kept)      # counted, never put on the screen
    states = _states(page)
    assert {t: states[t] for t in (MINE, THEIRS, MIXED, TYPED)} == {
        MINE: "go", THEIRS: "others", MIXED: "others", TYPED: "unsourced"}
    assert states["- Buy bolts\n- Ask about the lab"] == "unsourced"      # under a heading of the person's own
    said = {ln["text"].rstrip("."): ln for ln in page["lines"] if ln["kind"] == "fact"}
    state = {t: ln["state"] for t, ln in said.items()}
    assert state["The arm has six joints"] == "go" and said["The arm has six joints"]["quote"] == MINE
    assert state["The motor is a bad pick"] == state["Grippers wear out in a year"] == "others"
    assert state["The lab reviews the arm"] == "others"          # an invite, whoever its label says
    assert state["The motor draws forty watts"] == "others"      # the person pasted it
    assert not any("four joints" in t for t in state)            # it stopped being true
    assert not any(ln["quote"] for ln in page["lines"] if ln["state"] != "go")


def test_a_project_ticks_its_pages_and_never_a_person(mac):
    looked = _look(mac[1], pages=[PROJECT])
    ticked = {p["id"]: p["ticked"] for p in looked["pages"]}
    assert looked["title"] == "Alpha Project" and ticked[PROJECT] and ticked[PART]
    assert not any(ticked[p["id"]] for p in looked["pages"] if p["type"] == "person")
    assert len(looked["password"].split("-")) == 5


@pytest.mark.parametrize("password", [None, PASSWORD])
def test_the_file_holds_the_lines_that_were_read_and_nothing_else(mac, password):
    bank, http = mac
    before = {p: p.read_bytes() for p in bank.rglob("*") if p.is_file() and ".db" not in p.name}
    looked = _look(http, pages=[PROJECT])
    got = _export(http, looked, password=password)
    assert got.status_code == 200 and ".cicada" in got.headers["content-disposition"]
    contents, inside = _inside(got.content, password)
    read = {ln["text"] for p in looked["pages"] if p["ticked"] for ln in p["lines"] if ln["state"] == "go"}
    assert {ln["text"] for p in inside["pages"] for ln in p["lines"]} == read
    assert contents["for"] == "someone" and contents["from"] == {"name": "Owner Example"}
    whole = json.dumps([contents, inside])
    for word in (SECRET, THEIRS, "555", "only the owner knows", "works in the lab", "Noted.", "ep_2026", LOOSE, PERSON):
        assert word not in whole, word
    assert "It uses Attic Lamp and the gripper." in whole        # a page that isn't given is a name
    links = {p["id"]: [ln["link"] for ln in p["lines"] if "link" in ln] for p in inside["pages"]}
    assert links == {PROJECT: [{"predicate": "uses", "page": PART}], PART: [{"predicate": "part of", "page": PROJECT}]}
    assert set().union(*(ln.keys() for p in inside["pages"] for ln in p["lines"])) <= {"kind", "text", "date", "quote", "link"}
    assert before == {p: p.read_bytes() for p in bank.rglob("*") if p.is_file() and ".db" not in p.name}
    assert not list((Path(config.get_settings().memory_root).parent / "home" / "exports").glob("*.cicada"))


def test_the_file_is_named_after_what_was_asked_for_in_whatever_order_the_picks_come(mac):
    """The app sends its picks in no order: a project's file was titled after one of its pages, and a second file of the
    same project didn't carry the same mark."""
    http = mac[1]
    looked = _look(http, pages=[PROJECT])
    picks = _picks(looked)
    assert set(picks) == {PROJECT, PART}
    def made(of, names):
        got = http.post("/banks/work/export/for-someone", json={"to": "Sam", "lines": {n: picks[n] for n in names}, "password": None,
                                                                 **({"of": of} if of else {})})
        contents, inside = _inside(got.content)
        return contents["title"], [p["id"] for p in inside["pages"]], contents["share"]
    one, two = made([PROJECT], [PART, PROJECT]), made([PROJECT], [PROJECT, PART])
    assert one == two and one[:2] == ("Alpha Project", [PROJECT, PART])
    assert made(None, [PART, PROJECT])[:2] == one[:2]                         # nothing said: the project comes first
    part = made([PROJECT], [PART])
    assert part[0] == "Gripper" and part[2] == one[2]                         # the project's lines unticked: still its file
    assert made([PART], [PART])[2] != one[2]
    assert http.post("/banks/work/export/for-someone", json={"to": "S", "lines": picks, "password": None, "of": "x"}).status_code == 400


def test_a_tick_lets_another_persons_line_go_but_never_a_password(mac):
    http = mac[1]
    looked = _look(http, pages=[PROJECT])
    _, inside = _inside(_export(http, looked, picks=_picks(looked, ("go", "others", "unsourced"))).content)
    assert {THEIRS, TYPED} <= {ln["text"] for ln in inside["pages"][0]["lines"]}
    line = for_someone.Line(PROJECT, for_someone.TEXT, OPENS, for_someone.NEVER)
    refused = _export(http, looked, picks={PROJECT: [line.id]})      # asked for by name, it still never goes
    assert refused.status_code == 409 and refused.json()["code"] == "changed"


def test_a_line_that_changed_since_it_was_read_stops_the_export(mac):
    bank, http = mac
    looked = _look(http, pages=[PART])
    path = bank / "entities" / f"{PART}.md"
    path.write_text(path.read_text().replace("It holds things.", "It drops things."))
    bank_index.invalidate()
    assert _export(http, looked).json()["code"] == "changed"
    assert given_away.of_conversations(bank, EPISODES) == []     # nothing was given


def test_a_locked_note_never_goes(mac):
    bank, http = mac
    from api.services import notes_sync

    eid = "ep_2026-05-01_001"
    kept = bank / notes_sync.set_apart(bank, eid)
    kept.parent.mkdir(parents=True)
    kept.write_text("put aside")
    lines = _look(http, pages=[PROJECT])["pages"][0]["lines"]
    assert "locked" in {ln["why"] for ln in lines}
    assert not {MINE, MIXED} & {ln["text"] for ln in lines}


def test_asked_wrong_it_makes_nothing(mac, monkeypatch):
    http = mac[1]
    looked = _look(http, pages=[PART])
    assert _export(http, looked, to="  ").status_code == 400
    assert _export(http, looked, picks={PART: []}).status_code == 400
    assert _export(http, looked, password="").status_code == 400
    assert http.post("/banks/work/export/for-someone", json={"to": "Sam", "lines": _picks(looked)}).status_code == 400
    for bad in ("../../etc/passwd", "no-such-page"):
        assert http.post("/banks/work/export/for-someone/look", json={"pages": [bad]}).status_code == 409
    assert http.post("/banks/work/export/for-someone/look", json={"pages": []}).status_code == 400
    far = TestClient(main.app, client=("203.0.113.9", 50000))
    assert far.post("/banks/work/export/for-someone/look", json={"pages": [PART]}).status_code in (401, 403)
    monkeypatch.setattr(sleep_cycle, "is_running", lambda: True, raising=False)
    from api.routers import memory_file as router
    monkeypatch.setattr(router, "_sleeping", lambda: True)
    assert _export(http, looked).status_code == 409


def test_a_later_delete_says_who_has_a_copy(mac):
    bank, http = mac
    looked = _look(http, pages=[PROJECT])
    assert _export(http, looked, to="Sam  Example").status_code == 200
    ask = lambda eid: http.post("/recently-deleted/preview", json={"episodes": [eid]}).json()["given"]   # noqa: E731
    given = ask("ep_2026-05-01_001")
    assert [g["to"] for g in given] == ["Sam Example"] and len(given[0]["on"]) == 10
    assert ask("ep_2026-05-02_001") == []                        # nothing it stood behind was given
    note = private_store.read_text(private_store.paths(private_store.home("given"), "*.json")[0])
    assert MINE not in note and "Alpha" not in note              # ids, never words


def test_a_file_for_someone_waits_for_the_cicada_that_can_open_it(mac):
    http = mac[1]
    for password in (None, PASSWORD):
        raw = _export(http, _look(http, pages=[PART]), password=password).content
        got = http.post("/memory-files", content=raw)
        assert got.status_code == 409 and got.json()["code"] == "newer"
