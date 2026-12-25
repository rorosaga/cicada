"""An export is a copy to keep: no earlier versions unless asked for, and what is likely a password, a card or an ID is
masked, by every way an export is made. Invented values only.

The gap this closes, seen first on this made-up memory: a password the person had taken out with Remove was still in the
zip's history, and one flagged but not removed stood in clear in its conversation."""
from __future__ import annotations

import io
import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from api import config
from api.services import bank_index, evidence, markdown_parser, sensitive_flags, sensitive_text
from test_bank_trash_export import _client

PASSWORD = "placeholder pass phrase é 1"
REMOVED = "Zebra-Quartz-771"
FLAGGED = "Maple-Orbit-Tin-52"
ACCENTED = "Ñandú-Río-8841"
CARD = "4539 1488 0343 6467"
SSN = "536-22-8145"
WORD = "marimba"                      # a password of letters only: reported, never sure, and a word elsewhere
SECRETS = (REMOVED, FLAGGED, ACCENTED, CARD, CARD.replace(" ", ""), SSN)
GONE, KEPT, CARDS, WORDS, PLAIN = (f"ep_2026-11-0{n}_001" for n in range(1, 6))


def _git(bank: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-C", str(bank), *args], check=True,
                   capture_output=True)


def _episode(bank: Path, eid: str, body: str, **fm) -> None:
    markdown_parser.write(bank / "episodes" / f"{eid}.md", {
        "id": eid, "timestamp": f"{eid[3:13]}T09:00:00Z", "source": "claude-export", "processed": True,
        "processed_by": "sleep", "title": "A made-up conversation", "content_hash": evidence.body_hash(body), **fm}, body)


def _claim(cid: str, obj: str, eid: str, body: str) -> str:
    return json.dumps({"id": cid, "text": f"The rover uses {obj}", "subject": "rover-arm", "predicate": "uses", "object": obj,
                       "object_kind": "literal", "observer": "agent", "context": "general", "epistemic": "explicit",
                       "source_trust": "agent_extracted", "confidence": 0.5, "valid_from": "2026-11-02", "valid_to": None,
                       "superseded_by": None, "supersedes": None, "recorded_at": "2026-11-04", "source_episodes": [eid],
                       "evidence": [{"episode": eid, "hash": evidence.body_hash(body), "start": 0, "end": 12,
                                     "kind": "user"}]}, ensure_ascii=False)


KEPT_BODY = (f"user: the rover's panel is slow. my password is {FLAGGED}\n\nassistant: Logged in with {FLAGGED}.\n\n"
             f"user: and the wifi password is {ACCENTED}")


@pytest.fixture
def made_up(tmp_path, monkeypatch):
    client, root = _client(tmp_path, monkeypatch)
    bank = root / "banks" / "scratch"
    _episode(bank, GONE, f"user: my password is {REMOVED}\n\nassistant: Thanks.")
    _episode(bank, KEPT, KEPT_BODY, title=f"Panel login, password {FLAGGED}")
    _episode(bank, CARDS, f"user: pay with my card {CARD}. My SSN is {SSN}.")
    _episode(bank, WORDS, f"user: my password is {WORD}")
    _episode(bank, PLAIN, f"user: she plays the {WORD} on Fridays, and the rover ships in May.")
    page = (f"## Summary\nThe rover's panel opens with {FLAGGED}. Its card is {CARD.replace(' ', '')}.\n\n"
            f"```claims\n{_claim('clm_1', FLAGGED, KEPT, KEPT_BODY)}\n{_claim('clm_2', 'two servos', KEPT, KEPT_BODY)}\n```")
    markdown_parser.write(bank / "entities" / "rover-arm.md",
                          {"name": "Rover Arm", "type": "project", "aliases": [FLAGGED, ACCENTED, "The Rover"]}, page)
    (bank / "graph_edges.yaml").write_text(f"edges:\n- source: rover-arm\n  target: panel\n  label: 'opens with {FLAGGED}'\n",
                                           encoding="utf-8")
    (bank / "sources" / "notes.jsonl").parent.mkdir(exist_ok=True)
    (bank / "sources" / "notes.jsonl").write_text(json.dumps({"note": f"login is {ACCENTED}"}) + "\n", encoding="utf-8")
    _git(bank, "add", "-A")
    _git(bank, "commit", "-qm", "made up")
    bank_index.invalidate()
    out = sensitive_flags.remove_rows(bank, [GONE])
    assert out, "the real Remove ran"
    assert REMOVED not in (bank / "episodes" / f"{GONE}.md").read_text(encoding="utf-8")
    yield client, bank
    config.get_settings.cache_clear()


def _opened(raw: bytes, out: Path) -> tuple[Path, dict[str, bytes], bytes]:
    """The archive's folder, its files, and every byte a person with the file could read, git's objects included."""
    zipfile.ZipFile(io.BytesIO(raw)).extractall(out)
    folder = next(out.iterdir())
    files = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    objects = b""
    if (folder / ".git").exists():
        objects = subprocess.run(["git", "-C", str(folder), "cat-file", "--batch-all-objects", "--batch"],
                                 capture_output=True, check=True).stdout
    return folder, files, b"\n".join([*(n.encode() for n in files), *files.values(), objects])


def _plain(client, query=""):
    resp = client.get(f"/banks/scratch/export{query}")
    assert resp.status_code == 200, resp.text
    return resp.content


def _sealed(client, **body):
    pyrage = pytest.importorskip("pyrage")
    resp = client.post("/banks/scratch/export", json={"password": PASSWORD, **body})
    assert resp.status_code == 200, resp.text
    return pyrage.passphrase.decrypt(resp.content, PASSWORD)


def _shows(held: bytes, value: str) -> bool:
    return any(form.encode() in held for form in (value, json.dumps(value)[1:-1]))


@pytest.mark.parametrize("make", [_plain, _sealed], ids=["plain", "protected"])
def test_neither_a_removed_password_nor_a_flagged_one_is_in_any_export(made_up, tmp_path, make):
    client, _bank = made_up
    _folder, files, held = _opened(make(client), tmp_path / "out")
    assert [s for s in SECRETS if _shows(held, s)] == []
    assert f"password is {WORD}".encode() not in held
    assert not any(n.startswith(".git/") for n in files)


def test_the_copy_still_reads_as_a_memory_and_the_memory_itself_is_untouched(made_up, tmp_path):
    client, bank = made_up
    before = {p: p.read_bytes() for p in bank.rglob("*") if p.is_file()}
    folder, files, _held = _opened(_plain(client), tmp_path / "out")
    assert {p: p.read_bytes() for p in bank.rglob("*") if p.is_file()} == before, "an export only reads"
    page = markdown_parser.parse(folder / "entities" / "rover-arm.md")
    assert page.frontmatter["name"] == "Rover Arm" and page.frontmatter["aliases"] == ["The Rover"]
    assert "opens with [held back: password]" in page.body and "Its card is [held back: card]" in page.body
    from api.services.claims import parse_claims

    assert {c.object for c in parse_claims(page.body)} == {"[held back: password]", "two servos"}
    talk = markdown_parser.parse(folder / "episodes" / f"{KEPT}.md")
    assert talk.frontmatter["title"] == "Panel login, password [held back: password]"
    assert talk.body.startswith("user: the rover's panel is slow. my password is [held back: password]")
    assert "Logged in with [held back: password]." in talk.body, "an echo goes with it"
    assert "opens with [held back: password]" in markdown_parser.load_yaml(files["graph_edges.yaml"].decode())["edges"][0]["label"]
    assert json.loads(files["sources/notes.jsonl"])["note"] == "login is [held back: password]"
    # A word that was called a password once is still a word elsewhere, and what holds nothing is byte for byte.
    assert WORD.encode() in files[f"episodes/{PLAIN}.md"]
    same = [n for n in files if (bank / n).is_file() and files[n] == (bank / n).read_bytes()]
    assert f"episodes/{PLAIN}.md" in same and "_predicates.yaml" in same


def test_no_hash_in_the_copy_lets_a_guess_at_the_password_be_checked(made_up, tmp_path):
    """Everything around a masked password is in the file, so a hash of the whole conversation finds a short one by trying."""
    client, _bank = made_up
    _folder, files, held = _opened(_plain(client), tmp_path / "out")
    assert evidence.body_hash(KEPT_BODY).encode() not in held
    plain = files[f"episodes/{PLAIN}.md"]
    assert b"content_hash: " in plain and b"xxxx" not in plain, "another conversation keeps its own"


def test_the_sheet_counts_what_the_export_masks(made_up, tmp_path):
    client, bank = made_up
    seen = client.get("/banks/scratch/export/contents")
    assert seen.status_code == 200, seen.text
    body = seen.json()
    assert body["masked"] == {"password": 3, "card": 1, "id": 1}
    assert body["conversations"] == 5 and body["pages"] == len(list((bank / "entities").glob("*.md")))
    assert not [s for s in (*SECRETS, WORD) if s in seen.text]
    assert client.get("/banks/ghost/export/contents").status_code == 404


def test_with_its_history_an_export_is_the_whole_folder_and_only_when_asked(made_up, tmp_path):
    client, bank = made_up
    for n, raw in enumerate((_plain(client, "?history=true"), _sealed(client, history=True))):
        folder, files, held = _opened(raw, tmp_path / f"out{n}")
        assert _shows(held, REMOVED) and _shows(held, FLAGGED), "the sheet says so"
        assert files[f"episodes/{KEPT}.md"] == (bank / "episodes" / f"{KEPT}.md").read_bytes()
        assert subprocess.run(["git", "-C", str(folder), "log", "--oneline"], capture_output=True).returncode == 0
    for asked in ("yes please", 1, None):                      # anything but a plain yes is no
        _folder, files, _held = _opened(_sealed(client, history=asked), tmp_path / f"no-{asked}")
        assert not any(n.startswith(".git/") for n in files)


def test_a_deleted_conversation_and_a_locked_note_are_not_in_the_copy(made_up, tmp_path):
    client, bank = made_up
    kept = bank / "sources" / "locked_notes" / "ep_2026-11-09_001.locked"
    kept.parent.mkdir(parents=True)
    kept.write_text("---\ntitle: A note\n---\nthe zorblex kettle", encoding="utf-8")
    from api.services import recently_deleted

    recently_deleted.delete(bank, [PLAIN], forget=False)
    _folder, files, held = _opened(_plain(client), tmp_path / "out")
    assert b"zorblex" not in held and b"on Fridays" not in held
    assert client.get("/banks/scratch/export/contents").json()["lockedNotes"] == 1


def test_what_the_person_kept_is_masked_too(made_up, tmp_path):
    """*Keep it* keeps it in the memory. A file that leaves the memory is another place."""
    client, bank = made_up
    sensitive_flags.keep_episode(bank, KEPT)
    bank_index.invalidate()
    _folder, _files, held = _opened(_plain(client), tmp_path / "out")
    assert not _shows(held, FLAGGED) and not _shows(held, ACCENTED)


def test_a_file_that_does_not_parse_a_key_and_a_file_name_are_masked_as_plain_text(made_up, tmp_path):
    client, bank = made_up
    (bank / "entities" / "broken.md").write_text(f"---\nname: [Broken\nnote: {FLAGGED}\n---\nand {ACCENTED}\n", encoding="utf-8")
    (bank / "sources" / "odd.json").write_text(f'{{"id": "{FLAGGED}", ', encoding="utf-8")
    (bank / "sources" / "keyed.json").write_text(json.dumps({"id": FLAGGED, "path": f"/x/{ACCENTED}"}), encoding="utf-8")
    (bank / "sources" / f"{FLAGGED}.txt").write_text(f"see {json.dumps(ACCENTED)}", encoding="utf-8")
    (bank / "assets").mkdir(exist_ok=True)
    (bank / "assets" / "a.png").write_bytes(b"\x89PNG\0\0" + bytes(range(256)))
    _folder, files, held = _opened(_plain(client), tmp_path / "out")
    assert [s for s in SECRETS if _shows(held, s)] == []
    assert json.loads(files["sources/keyed.json"])["id"] == "held-back" and "sources/held-back.txt" in files
    assert files["assets/a.png"] == (bank / "assets" / "a.png").read_bytes()


def test_a_password_said_only_on_a_page_is_masked(made_up, tmp_path):
    client, bank = made_up
    (bank / "entities" / "router.md").write_text("---\nname: Router\n---\nThe wifi password is Lagoon-Cedar-930.\n", encoding="utf-8")
    _folder, _files, held = _opened(_plain(client), tmp_path / "out")
    assert b"Lagoon-Cedar-930" not in held
    assert client.get("/banks/scratch/export/contents").json()["masked"]["password"] == 4


@pytest.mark.parametrize("where", ["_plan", "Copy._text"])
def test_a_memory_that_cannot_be_checked_is_not_exported(made_up, monkeypatch, tmp_path, where):
    from api.services import export_copy

    client, _bank = made_up

    def broken(*_a, **_k):
        raise ValueError("a value could be in here")

    owner, name = (export_copy.Copy, "_text") if "." in where else (export_copy, where)
    monkeypatch.setattr(owner, name, broken)
    pytest.importorskip("pyrage")
    for resp in (client.get("/banks/scratch/export"), client.post("/banks/scratch/export", json={"password": PASSWORD})):
        assert (resp.status_code, resp.json()["detail"]) == (500, export_copy.FAILED)
    assert not list((tmp_path / "_default_cicada_home" / "exports").glob("*")), "no half of a file stays"


def test_a_common_token_is_not_hunted_through_the_memory(made_up, tmp_path):
    """One conversation calling a model's name a password never blanks it everywhere (`sensitive_text.RARE_CONVERSATIONS`)."""
    client, bank = made_up
    _episode(bank, "ep_2026-11-20_001", "user: my password is Falcon-9x-Block5")
    for n in range(1, 7):
        _episode(bank, f"ep_2026-11-21_00{n}", "user: the Falcon-9x-Block5 flew again")
    bank_index.invalidate()
    _folder, files, _held = _opened(_plain(client), tmp_path / "out")
    assert b"Falcon-9x" not in files["episodes/ep_2026-11-20_001.md"]
    assert b"Falcon-9x-Block5 flew" in files["episodes/ep_2026-11-21_001.md"]


def test_a_password_only_in_a_title_and_a_database_are_not_in_the_copy(made_up, tmp_path):
    client, bank = made_up
    _episode(bank, "ep_2026-11-22_001", "user: how do I sign in?", title="My password is Copper-Lark-618")
    (bank / "sources" / "old.sqlite").write_bytes(b"SQLite format 3\0" + FLAGGED.encode())
    _folder, files, held = _opened(_plain(client), tmp_path / "out")
    assert b"Copper-Lark-618" not in held and not _shows(held, FLAGGED)
    assert b"how do I sign in?" in files["episodes/ep_2026-11-22_001.md"]


def test_a_file_gone_while_the_memory_is_looked_through_is_no_reason_to_fail(made_up, monkeypatch, tmp_path):
    """A page being written has a temporary file beside it for a moment. With the history nothing may be missing."""
    from api.services import bank_registry, export_copy

    client, bank = made_up
    real = export_copy.plan
    (bank / "entities" / ".page.tmp").write_text("half", encoding="utf-8")

    def later(files):
        seen = real(files)
        (bank / "entities" / ".page.tmp").unlink(missing_ok=True)
        return seen

    monkeypatch.setattr(export_copy, "plan", later)
    _folder, files, _held = _opened(_plain(client), tmp_path / "out")
    assert "entities/rover-arm.md" in files and "entities/.page.tmp" not in files
    assert bank_registry.export_files(bank.parents[1], "scratch")[0], "the memory is still listed"
