"""G279 stage 3: pages for someone else. Everything is made up. What must never happen: a word somebody else said or a
password leaves without the person reading it, a page they didn't pick goes as more than its name, a conversation goes
at all, a line repeats one, or the file holds a line they were not shown."""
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
MINE = "The arm can lift about two kilos."
THEIRS = "Bob has doubts about the motor."
MIXED = "Two kilos is what it lifts, which Bob finds weak."
TOLD = "honestly the arm lifts two kilos and that is plenty"
BOB = "that motor is way too weak for what you want"
TYPED = "A line with no conversation behind it."
SECRET = "Tr0ub4dor&3xyz"
OPENS = f"The bench login password is {SECRET}."
PHONE = "Bob's phone number is +1 (202) 555-0143."
OWN = "- Buy bolts\n- Ask about the [lab](https://lab.example/door)"
SAVED = "Most rubber grippers are worn out within twelve months."
LOCKED = "The safe is behind the bookcase."

EPISODES = {
    "ep_2026-05-01_001": ({"source": "claude-code"}, f"user: {TOLD}\nassistant: Noted.\n"),
    "ep_2026-05-02_001": ({"source": "whatsapp", "correspondent": {"name": "Bob Example", "kind": "person"}},
                          f"user: {TOLD} Again.\nspeaker:Bob: {BOB}\n"),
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
    mine, theirs = _ev("ep_2026-05-01_001", TOLD), _ev("ep_2026-05-02_001", BOB, "speaker")
    _page(bank, PROJECT, "Alpha Project", "project", "\n\n".join([
        MINE, THEIRS, MIXED, TYPED, OPENS, "It uses [[attic-lamp]] and [[gripper-part|the gripper]].",
        "## My own heading", OWN]),
        {MINE: [mine], THEIRS: [theirs], MIXED: [mine, theirs], OPENS: [_ev("ep_2026-05-03_001", SECRET)],
         "It uses [[attic-lamp]] and [[gripper-part|the gripper]].": [mine]},
        [_claim("c1", "The arm has six joints", [mine]),
         _claim("c2", "The motor is a bad pick", [theirs]),
         _claim("c3", "The bench login is known", [_ev("ep_2026-05-03_001", SECRET)], object=SECRET),
         _claim("c4", "Grippers wear out in a year", [_ev("ep_2026-05-04_001", SAVED, "page")]),
         _claim("c5", "The lab looks at the arm in May", [_ev("ep_2026-05-05_001", "Arm review with the lab.")]),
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
    assert not any(ln["text"] or ln["id"] for ln in kept)      # counted, never put on the screen
    states = _states(page)
    assert {t: states[t] for t in (MINE, THEIRS, MIXED, TYPED)} == {
        MINE: "go", THEIRS: "others", MIXED: "others", TYPED: "unsourced"}
    assert states["- Buy bolts\n- Ask about the lab"] == "unsourced"      # under a heading of the person's own
    said = {ln["text"].rstrip("."): ln for ln in page["lines"] if ln["kind"] == "fact"}
    state = {t: ln["state"] for t, ln in said.items()}
    assert state["The arm has six joints"] == "go"
    assert state["The motor is a bad pick"] == state["Grippers wear out in a year"] == "others"
    assert state["The lab looks at the arm in May"] == "others"          # an invite, whoever its label says
    assert state["The motor draws forty watts"] == "others"      # the person pasted it
    assert not any("four joints" in t for t in state)            # it stopped being true
    assert not any("quote" in ln for ln in page["lines"])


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
    for word in (SECRET, THEIRS, "555", "only the owner knows", "works in the lab", "Noted.", TOLD, BOB, "ep_2026", LOOSE, PERSON, PROJECT, PART):
        assert word not in whole, word
    assert "It uses Attic Lamp and the gripper." in whole        # a page that isn't given is a name
    links = {p["id"]: [ln["link"] for ln in p["lines"] if "link" in ln] for p in inside["pages"]}
    assert links == {"p0": [{"predicate": "uses", "page": "p1"}], "p1": [{"predicate": "part-of", "page": "p0"}]}
    assert set().union(*(ln.keys() for p in inside["pages"] for ln in p["lines"])) <= {"kind", "text", "date", "link"}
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
        return contents["title"], [p["name"] for p in inside["pages"]], contents["share"]
    one, two = made([PROJECT], [PART, PROJECT]), made([PROJECT], [PROJECT, PART])
    assert one == two and one[:2] == ("Alpha Project", ["Alpha Project", "Gripper"])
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


# ---- no line repeats a conversation ---------------------------------------------------------------------------------

#: What was said, and lines a page could hold of it. Each line repeats it, by a road of its own.
ROADS = {
    "a fact that is their sentence": ("fact", "It has six joints now", "it has six joints now", "user"),
    "a fact with a run of it inside": ("fact", "In May the arm got a brand new shoulder made of steel", "we gave it a brand new shoulder made of steel today", "user"),
    "a paragraph that quotes": ("text", "Two weeks in, he called it \u201ca lost cause\u201d and moved on.", "honestly it is a lost cause", "user"),
    "a paragraph that repeats, unmarked": ("text", "The plan: we should drop the old motor before June, he said.", "I think we should drop the old motor before June", "user"),
    "one short sentence of a paragraph": ("text", "Alpha is small. Cables always win. It sits on a desk.", "Cables always win!", "user"),
    "bold, a link, capitals and an accent": ("text", "Sorting **CAF\u00c9 beans** by [weight](https://x.example/a) is the whole point.", "sorting cafe beans by weight is the whole point", "user"),
    "a line broken in two": ("text", "It must never\nrun without somebody in the room.", "it must never run without\nsomebody in the room", "user"),
    "what the app answered": ("text", "Harmonic drives give you near zero backlash at a price.", "Harmonic drives give you near zero backlash at a price.", "assistant"),
    "no spaces between words": ("text", "\u673a\u68b0\u81c2\u73b0\u5728\u6709\u516d\u4e2a\u5173\u8282\u4e86\u3002", "\u6211\u89c9\u5f97\u673a\u68b0\u81c2\u73b0\u5728\u6709\u516d\u4e2a\u5173\u8282\u4e86", "user"),
}


def _said(bank: Path, n: int, body: str, **fm) -> str:
    eid = f"ep_2026-06-{n:02d}_001"
    markdown_parser.write(bank / "episodes" / f"{eid}.md", {
        "id": eid, "timestamp": f"{eid[3:13]}T10:00:00+00:00", "source": "claude-code", "processed": True, **fm}, body + "\n")
    return eid


def _words(text: str) -> list[str]:
    """The test's own way to read words, so the file is not checked by what made it."""
    import unicodedata
    flat = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    return "".join(c if c.isalnum() else " " for c in flat).split()


def _repeats(raw: bytes, bank: Path, password: str | None = None) -> set[str]:
    """Every run of six words of the bytes of the file, all of it, that some conversation has."""
    contents, inside = _inside(raw, password)
    runs = lambda ws: {" ".join(ws[i:i + 6]) for i in range(len(ws) - 5)}      # noqa: E731
    given = set().union(*(runs(_words(v)) for v in _strings([contents, inside])))
    return given & set().union(*(runs(_words(p.read_text().split("\n---\n", 1)[1])) for p in (bank / "episodes").glob("*.md")))


def _strings(value) -> list[str]:
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    return [s for v in value for s in _strings(v)] if isinstance(value, list) else [str(value)]


@pytest.mark.parametrize("cited", [True, False])
@pytest.mark.parametrize("password", [None, PASSWORD])
def test_no_line_of_the_file_repeats_a_conversation_by_any_road(mac, password, cited):
    """On the bytes of the file, with every line ticked that can be. ``cited``: the page says which conversation it comes
    from, or doesn't, and then a line is compared with all of them."""
    bank, http = mac
    texts, rows, claims = ["Alpha sorts parts for the lab."], {}, []
    for n, (kind, line, said, who) in enumerate(ROADS.values(), 1):
        eid = _said(bank, n, f"{who}: {said}")
        body = markdown_parser.parse(bank / "episodes" / f"{eid}.md").body
        at = body.index(said)
        ev = [Evidence(episode=eid, start=at, end=at + len(said), kind=who, hash=evidence.body_hash(body))] if cited else []
        if kind == "fact":
            claims.append(_claim(f"r{n}", line, ev))
        else:
            texts.append(line)
            rows[line] = ev
    claims.append(_claim("ok", "Alpha is on its second motor", []))
    _page(bank, PROJECT, "Alpha Project", "project", "\n\n".join(texts), rows, claims)
    bank_index.invalidate()
    looked = _look(http, pages=[PROJECT])
    page = looked["pages"][0]
    # The person sees each, with why it stays.
    held = {" ".join(_words(ln["text"])) for ln in page["lines"] if (ln["state"], ln["why"]) == ("never", "said") and ln["id"]}
    for road, (_kind, line, _said_, _who) in ROADS.items():
        assert " ".join(_words(line.replace("(https://x.example/a)", ""))) in held, road
    assert len(held) == len(ROADS)
    assert not page["nameStays"]
    got = _export(http, looked, picks=_picks(looked, ("go", "others", "unsourced")), password=password)
    assert got.status_code == 200
    assert not _repeats(got.content, bank, password)
    inside = _inside(got.content, password)[1]
    assert {ln["text"] for ln in inside["pages"][0]["lines"]} == {texts[0], "Alpha is on its second motor"}
    # Asked for by its id all the same, one of them stops the file.
    line = for_someone.Line(PROJECT, for_someone.FACT, "It has six joints now", for_someone.GO)
    assert _export(http, looked, picks={PROJECT: [line.id]}).json()["code"] == "changed"


def test_a_line_with_no_record_is_compared_with_every_conversation(mac):
    bank, http = mac
    looked = _look(http, pages=[PROJECT])
    assert _states(looked["pages"][0])[TYPED] == "unsourced"
    picks = _picks(looked, ("go", "unsourced"))
    _said(bank, 1, f"user: {TYPED}")
    bank_index.invalidate()
    assert _export(http, looked, picks=picks).json()["code"] == "changed"
    assert _states(_look(http, pages=[PROJECT])["pages"][0])[TYPED] == "never"


def test_the_same_words_by_chance_in_another_conversation_hold_nothing_back(mac):
    """Six ordinary words are somewhere in any large memory. A line that says where it comes from is compared with that."""
    bank, http = mac
    before = _states(_look(http, pages=[PROJECT])["pages"][0])
    _said(bank, 1, f"user: {MINE} {MIXED} The arm has six joints. {THEIRS}")
    bank_index.invalidate()
    assert before[MINE] == "go" and _states(_look(http, pages=[PROJECT])["pages"][0]) == before


def test_a_fact_is_compared_with_every_conversation_its_page_comes_from(mac):
    """Its words may be from the one beside the one it cites, and that fact may have stopped being true."""
    bank, http = mac
    words = "the shoulder came loose twice in one week"
    eid = _said(bank, 1, f"user: {words}")
    old = Evidence(episode=eid, start=0, end=0, kind="reasoning")
    _page(bank, PROJECT, "Alpha Project", "project", "Alpha sorts parts.", {}, [
        _claim("a", f"In June {words}", [_ev("ep_2026-05-01_001", TOLD)]),
        _claim("b", "The shoulder is loose", [old], valid_to="2026-06-02")])
    bank_index.invalidate()
    assert _states(_look(http, pages=[PROJECT])["pages"][0])[f"In June {words}"] == "never"


@pytest.mark.parametrize("who", [{"origin": "mcp"}, {"session_id": "s-1"}, {"origin": "manual_edit", "source_trust": "user_stated", "observer": OWNER}],
                         ids=["agent", "agent-session", "person"])
def test_what_was_written_by_hand_is_compared_with_every_conversation(mac, who):
    """The road another conversation's words take: an agent looks one up word for word and writes it down as a fact of its
    own, citing the conversation it is in, or the person pastes it."""
    bank, http = mac
    words = "the shoulder came loose twice in one week"
    _said(bank, 1, f"user: {words}")
    _page(bank, PROJECT, "Alpha Project", "project", "Alpha sorts parts.", {}, [
        _claim("a", f"In June {words}", [_ev("ep_2026-05-01_001", TOLD)], **who)])
    bank_index.invalidate()
    assert _states(_look(http, pages=[PROJECT])["pages"][0])[f"In June {words}"] == "never"


def test_a_password_in_a_line_that_stays_for_another_reason_is_still_never_shown(mac):
    bank, http = mac
    private_store.path(bank, "ep_2026-05-01_001").unlink()
    _page(bank, PROJECT, "Alpha Project", "project", "Alpha sorts parts.", {}, [
        _claim("a", f"The bench opens with {SECRET}", [
            _ev("ep_2026-05-03_001", SECRET), Evidence(episode="ep_2026-05-01_001", start=0, end=4, kind="user")])])
    bank_index.invalidate()
    looked = _look(http, pages=[PROJECT])
    assert SECRET not in json.dumps(looked) and "password" in {ln["why"] for ln in looked["pages"][0]["lines"]}


def test_a_line_that_rests_on_a_conversation_that_is_gone_stays(mac):
    bank, http = mac
    private_store.path(bank, "ep_2026-05-01_001").unlink()
    bank_index.invalidate()
    page = _look(http, pages=[PROJECT])["pages"][0]
    assert _states(page)[MINE] == "never" and "gone" in {ln["why"] for ln in page["lines"]}


def test_a_page_named_in_a_conversations_words_gives_nothing_and_says_so(mac):
    bank, http = mac
    name = "The day Bob finally gave up on the motor"
    _said(bank, 1, f"user: {name.lower()} was a sad one")
    _page(bank, LOOSE, name, "concept", "A lamp only the owner knows.", {}, [])
    bank_index.invalidate()
    page_redirects.invalidate()
    page = _look(http, pages=[LOOSE])["pages"][0]
    assert page["nameStays"] and {ln["state"] for ln in page["lines"]} == {"never"}


def test_ordinary_words_in_common_are_not_a_quote():
    from api.services.said_words import Repeats

    lines = ["Alpha Project uses the gripper from the lab", "It weighs 5:10 on 2026-05-02.", "Bob's arm"]
    asked = Repeats(lines, ["Alpha Project"])
    asked.read("ep_a", "user: the gripper from the lab broke, so alpha project uses tape. Bobs arms. On 2026-05-02 at 5:10 it fell")
    asked.read("ep_b", "user: alpha project uses the gripper from the lab")
    assert asked.line(lines[0]) and asked.line(lines[0], {"ep_b"}) and not asked.line(lines[0], {"ep_a"})
    assert not any(asked.line(line, {"ep_a"}) for line in lines) and not asked.name("Alpha Project")


def test_a_file_for_someone_waits_for_the_cicada_that_can_open_it(mac):
    http = mac[1]
    for password in (None, PASSWORD):
        raw = _export(http, _look(http, pages=[PART]), password=password).content
        got = http.post("/memory-files", content=raw)
        assert got.status_code == 409 and got.json()["code"] == "newer"
