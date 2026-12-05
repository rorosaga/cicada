"""Why a look works (G196, owner 2026-12-05): Sleep reads a saved look once for what it does to the person looking, the
moves that do it, why they work and what it says; a move two looks share gets a file of its own; a look links to the
projects it was saved for; search and recall answer by how a look works.

What these hold: the answer's bounds and scrub; the record's frontmatter and its "Why it works" section; the move files
(2+ looks, removed below that, never a list shipped); the project link (a project that exists, never one made, its
Looks section); Sleep's read (words alone by default, the picture only behind the owner's switch and on an engine that
takes one, once per version, never over an agent's reading, a plan limit a pause, one commit); the engine seam carrying
a picture (the plan's stream-json input, a key's image block); the agent doors; search by mechanism and by move.

Synthetic only: made-up pages drawn by ``demo_pictures.website``, example.com links, placeholder names."""
from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from _synthetic_bank import _bank, _entity
from api.services import (agent_engine, demo_pictures, design_index, design_reading, design_refs, engine_errors,
                          markdown_parser)

NOW = datetime(2026, 12, 5, 9, 0, 0, tzinfo=timezone.utc)
DARK = demo_pictures.website((20, 22, 28), (29, 32, 41), (226, 230, 240), (124, 156, 255))
LIGHT = demo_pictures.website((255, 255, 255), (242, 244, 255), (17, 24, 39), (59, 91, 253), dense=True)
WARM = demo_pictures.website((246, 241, 231), (237, 229, 214), (43, 38, 32), (200, 85, 61), rounded=2)
LOOK = ([{"hex": "#14161c", "share": 0.7, "role": "ground"}], ["dark", "muted"])
SETTINGS = SimpleNamespace(look_read_per_run=6)

CONTRAST = {"aim": "Makes the product stand out by pairing it with something it is not",
            "moves": [{"name": "Contrast of Meaning", "how": "A calm photo sits under a loud headline."},
                      {"name": "single accent colour", "how": "One blue marks the only button."}],
            "why": "The mismatch makes the eye stop and look for the link.",
            "says": "The tool is calmer than its rivals."}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv(design_reading.PICTURES_ENV, raising=False)


@pytest.fixture
def bank(tmp_path):
    memory = _bank(tmp_path, git=False)
    _entity(memory, "beta-project", type="project", name="Beta Project", aliases=["beta app"])
    return memory


def _add(bank, image=DARK, **kw):
    kw.setdefault("url", "https://dashboard.example.com/overview")
    kw.setdefault("note", "Calm dark panels.")
    kw.setdefault("now", NOW)
    kw.setdefault("look", LOOK)
    return design_refs.add_ref(bank, image=image, **kw)["ref"]


def reply(answer=CONTRAST, model="claude-sonnet-test"):
    return {"model": model, "choices": [{"message": {"content": json.dumps(answer)}}]}


def recording(answer=CONTRAST):
    calls = []

    def fn(*, messages, **_kw):
        calls.append(messages)
        return reply(answer)

    fn.calls = calls
    return fn


OFF = {design_reading.PICTURES_ENV: "off"}


def run(bank, fn, *, mode="byok", environ=None, **kw):
    engine = (SimpleNamespace(llm_mode=mode, litellm_model="fake-text-model"), "engine-a", "ok")
    return asyncio.run(design_reading.run_tail(bank, SETTINGS, user_triggered=True, llm_fn=fn, engine=engine,
                                               environ=OFF if environ is None else environ, **kw))


def _has_picture(messages) -> bool:
    return any(isinstance(m.get("content"), list) and any(p.get("type") == "image_url" for p in m["content"])
               for m in messages)


# --------------------------------------------------------------------------- the answer


def test_clean_bounds_scrubs_and_lowercases_move_names():
    raw = {"aim": "  Pulls the eye   to one thing " + "and then more " * 30,
           "moves": [{"name": "Contrast of Meaning", "how": "h"}, {"name": "contrast of meaning!", "how": "dup"},
                     {"name": "one", "how": "too short"}, {"name": "a b c d e f g h", "how": "too long"},
                     {"name": "scale disparity here", "how": "kept"}, {"name": "quiet ground plane", "how": "kept"},
                     {"name": "fourth move dropped", "how": "cap"}],
           "why": "Because.", "says": "Calm."}
    out, problems = design_reading.clean(raw)
    assert out["aim"].startswith("Pulls the eye to one thing and then more") and out["aim"].endswith("and…")
    assert len(out["aim"]) <= design_reading.AIM_CHARS   # cut at a word, never mid-word
    assert [m["name"] for m in out["moves"]] == ["contrast of meaning", "scale disparity here", "quiet ground plane"]
    assert out["why"] == "Because." and out["says"] == "Calm."
    assert problems   # the two bad names were said, not kept
    assert design_reading.clean({"aim": ""}) == ({}, ["no aim"])
    assert design_reading.clean("nope")[0] == {}


def test_no_category_list_ships_with_the_reading():
    """The approach is taken, never a taxonomy: the prompt names no fixed set of operations or domains."""
    for word in ("differentiate", "sequence", "infer", "domain", "semantic", "gestalt"):
        assert word not in design_reading.SYSTEM.lower()


# --------------------------------------------------------------------------- the record


def test_a_reading_is_stored_on_the_record_and_rendered_under_why_it_works(bank):
    ref = _add(bank)
    reading, _ = design_reading.clean(CONTRAST)
    out = design_refs.set_reading(bank, ref.id, {**reading, "basis": "words", "by": "sleep", "at": "2026-12-05T09:00"})
    assert out["action"] == "read" and out["paths"] == [ref.path]   # one look: no move file yet
    parsed = markdown_parser.parse(bank / ref.path)
    assert parsed.frontmatter["reading"]["moves"][0]["name"] == "contrast of meaning"
    assert "## Why it works" in parsed.body
    assert "- **contrast of meaning**: A calm photo sits under a loud headline." in parsed.body
    assert "_Read by Sleep from its words alone, 2026-12-05._" in parsed.body
    again = design_refs.get_ref(bank, ref.id)
    assert again.reading["aim"].startswith("Makes the product stand out")
    assert "contrast of meaning" in design_refs.words(again)
    assert "stand out" in design_refs.describe_for_embedding(again)
    # the person's later words never lose it
    design_refs.update_ref(bank, ref.id, note="Mine now.")
    assert design_refs.get_ref(bank, ref.id).reading == again.reading


def test_words_search_finds_a_look_by_how_it_works(bank):
    plain = _add(bank, image=LIGHT, url="https://plain.example.com", note="Nice grid.")
    read = _add(bank, image=WARM, url="https://warm.example.com", note="Nice photo.")
    design_refs.set_reading(bank, read.id, design_reading.clean(CONTRAST)[0])
    out = design_index.search(bank, query="stand out through contrast of meaning", emb=None)
    assert [r["id"] for r in out["results"]][:1] == [read.id]
    assert plain.id not in [r["id"] for r in out["results"]]


# --------------------------------------------------------------------------- moves the looks share


def test_a_move_gets_its_file_only_once_two_looks_use_it(bank):
    a = _add(bank, image=DARK)
    b = _add(bank, image=LIGHT, url="https://other.example.com")
    design_refs.set_reading(bank, a.id, design_reading.clean(CONTRAST)[0])
    folder = bank / "design" / "techniques"
    assert not folder.exists() or not list(folder.glob("*.md"))
    second = {"aim": "Leads to one button", "moves": [{"name": "the single accent colour", "how": "Orange only on Buy."}]}
    out = design_refs.set_reading(bank, b.id, design_reading.clean(second)[0])
    assert "design/techniques/single-accent-colour.md" in out["paths"]
    tech = markdown_parser.parse(folder / "single-accent-colour.md")
    assert tech.frontmatter == {"name": "single accent colour", "looks": [a.id, b.id]}
    assert f"(../{a.id}.md)" in tech.body and f"(../{b.id}.md)" in tech.body
    assert "Seen in 2 looks you saved." in tech.body
    # below two looks, the file goes
    removed = design_refs.remove_ref(bank, b.id)
    assert "design/techniques/single-accent-colour.md" in removed["paths"]
    assert not (folder / "single-accent-colour.md").exists()
    # the technique files are never read as looks
    assert [r.id for r in design_refs.list_refs(bank)] == [a.id]


def test_a_new_reading_reuses_a_name_already_used(bank):
    names = ["single accent colour"]
    out = design_reading._reuse_names({"aim": "x", "moves": [{"name": "single accent colour", "how": ""}]}, names)
    assert out["moves"][0]["name"] == "single accent colour"
    assert design_refs.technique_key("The Single-Accent Colour") == design_refs.technique_key("single accent colour")


# --------------------------------------------------------------------------- projects it was saved for


def test_a_look_links_to_projects_that_exist_and_shows_in_their_looks_section(bank):
    ref = _add(bank)
    refused = design_refs.set_projects(bank, ref.id, ["dash-nope"])
    assert refused["action"] == "error" and not (bank / "entities" / "dash-nope.md").exists()
    out = design_refs.set_projects(bank, ref.id, ["beta-project"])
    assert out["action"] == "linked" and "entities/beta-project.md" in out["paths"]
    body = markdown_parser.parse(bank / "entities" / "beta-project.md", ledger=False).body
    assert f"(../design/{ref.id}.md)" in body
    assert design_refs.get_ref(bank, ref.id).projects == ["beta-project"]
    # not a project: refused, nothing written
    _entity(bank, "some-tool", type="tool")
    assert design_refs.set_projects(bank, ref.id, ["some-tool"])["action"] == "error"
    # unlinked: the section goes
    design_refs.set_projects(bank, ref.id, [])
    assert "## Looks" not in markdown_parser.parse(bank / "entities" / "beta-project.md", ledger=False).body


def test_an_agent_links_only_its_own_look(bank):
    ref = _add(bank)
    assert design_refs.set_projects(bank, ref.id, ["beta-project"], author="claude-code")["action"] == "error"


def test_the_persons_own_note_naming_a_project_links_it_at_read(bank):
    mine = _add(bank, note="For the beta app's landing page.")
    agents = _add(bank, image=LIGHT, url="https://x.example.com", note="For the beta app.", author="claude-code",
                  via="agent")
    assert design_reading.projects_named(bank, design_refs.get_ref(bank, mine.id)) == ["beta-project"]
    assert design_reading.projects_named(bank, design_refs.get_ref(bank, agents.id)) == []


# --------------------------------------------------------------------------- Sleep's read


def test_sleep_reads_from_words_alone_when_pictures_are_off_and_once(bank):
    ref = _add(bank, note="For the beta app's landing page.")
    fn = recording()
    report = run(bank, fn, mode="agent")   # an engine that takes pictures, but the switch is off
    assert report.written == 1 and len(fn.calls) == 1
    assert not _has_picture(fn.calls[0])
    assert design_reading.WORDS_ONLY in fn.calls[0][0]["content"]
    stored = design_refs.get_ref(bank, ref.id)
    assert stored.reading["basis"] == "words" and stored.reading["by"] == "sleep"
    assert stored.reading["model"] == "claude-sonnet-test"
    assert stored.projects == ["beta-project"]
    assert ref.path in report.paths and "entities/beta-project.md" in report.paths
    # once per version: nothing to read the next night
    again = run(bank, fn, mode="agent")
    assert again.reason == "nothing" and len(fn.calls) == 1
    # a changed note is read again
    design_refs.update_ref(bank, ref.id, note="Changed my mind: the type.")
    run(bank, fn, mode="agent")
    assert len(fn.calls) == 2


def test_pictures_go_by_default_only_to_an_engine_that_takes_them(bank):
    ref = _add(bank)
    fn = recording()
    run(bank, fn, mode="agent")
    assert design_refs.get_ref(bank, ref.id).reading["basis"] == "words"
    on = {}   # the default (owner 2026-12-05)
    # an engine that takes no picture: the words reading stands, nothing is sent again
    run(bank, fn, mode="codex", environ=on)
    assert len(fn.calls) == 1
    # the switch on and an engine that takes one: read once more, from the picture
    run(bank, fn, mode="agent", environ=on)
    assert len(fn.calls) == 2 and _has_picture(fn.calls[1])
    assert design_refs.get_ref(bank, ref.id).reading["basis"] == "picture"
    url = next(p for p in fn.calls[1][1]["content"] if p["type"] == "image_url")["image_url"]["url"]
    assert url.startswith("data:image/")
    # the switch off again: the picture's reading stands
    run(bank, fn, mode="agent")
    assert len(fn.calls) == 2


def test_nothing_to_say_writes_nothing_and_is_not_asked_again(bank):
    ref = _add(bank)
    fn = recording({"aim": ""})
    report = run(bank, fn)
    assert report.written == 0 and report.skipped == {"nothing_to_say": 1} and not report.paths
    assert not design_refs.get_ref(bank, ref.id).reading
    run(bank, fn)
    assert len(fn.calls) == 1


def test_sleep_never_reads_over_an_agents_reading(bank):
    reading, _ = design_reading.clean(CONTRAST)
    ref = _add(bank, author="claude-code", via="agent", reading=reading)
    stored = design_refs.get_ref(bank, ref.id).reading
    assert stored["by"] == "claude-code" and stored["basis"] == "picture"
    fn = recording()
    assert run(bank, fn).reason == "nothing" and not fn.calls
    assert "Read by Claude Code from the picture" in (bank / ref.path).read_text()


def test_a_plan_limit_is_a_pause(bank):
    _add(bank)
    _add(bank, image=LIGHT, url="https://two.example.com")

    def limited(**_kw):
        raise engine_errors.EngineThrottled("limit")

    report = run(bank, limited)
    assert report.skipped == {"plan_limit": 1} and report.written == 0
    fn = recording()
    assert run(bank, fn).written == 2


def test_no_engine_means_no_read(bank):
    _add(bank)
    report = asyncio.run(design_reading.run_tail(bank, SETTINGS, user_triggered=False, llm_fn=recording(),
                                                 engine=(None, None, "scheduled_plan"), environ={}))
    assert report.reason == "scheduled_plan" and report.written == 0


def test_off_and_demo_read_nothing(bank):
    _add(bank)
    off = asyncio.run(design_reading.run_tail(bank, SimpleNamespace(look_read_per_run=0), user_triggered=True,
                                              llm_fn=recording(), engine=None, environ={}))
    assert off.reason == "off"


def test_the_sleep_step_commits_once_and_a_failed_commit_puts_every_file_back(tmp_path, monkeypatch):
    from api.services import sleep_cycle, web_settle

    memory = _bank(tmp_path, git=True)
    _entity(memory, "beta-project", type="project", name="Beta Project")
    a = _add(memory)
    b = _add(memory, image=LIGHT, url="https://two.example.com")
    subprocess.run(["git", "-C", str(memory), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(memory), "commit", "-qm", "looks"], check=True)
    orig = design_reading.run_tail

    async def with_engine(memory_path, settings_, **kw):
        two = {**CONTRAST, "moves": CONTRAST["moves"][:1]}
        return await orig(memory_path, settings_, llm_fn=recording(two), environ={},
                          engine=(SimpleNamespace(llm_mode="agent"), "engine-a", "ok"), **kw)

    monkeypatch.setattr(design_reading, "run_tail", with_engine)

    def broken(*_a, **_k):
        raise RuntimeError("index locked")

    monkeypatch.setattr(web_settle, "commit_sync", broken)
    asyncio.run(sleep_cycle._look_read_safely(memory, SETTINGS, user_triggered=True))
    assert not design_refs.get_ref(memory, a.id).reading
    assert not (memory / "design" / "techniques").exists() or not list((memory / "design" / "techniques").glob("*"))
    assert subprocess.run(["git", "-C", str(memory), "status", "--porcelain"], capture_output=True, text=True).stdout == ""
    monkeypatch.undo()
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home2"))
    monkeypatch.setattr(design_reading, "run_tail", with_engine)
    asyncio.run(sleep_cycle._look_read_safely(memory, SETTINGS, user_triggered=True))
    log = subprocess.run(["git", "-C", str(memory), "log", "-1", "--format=%s%n%b"], capture_output=True,
                         text=True).stdout
    assert log.startswith("Look readings")
    assert "design/techniques/contrast-of-meaning.md" in log
    assert design_refs.get_ref(memory, b.id).reading["by"] == "sleep"


# --------------------------------------------------------------------------- the engine seam carries a picture


def test_the_plan_takes_a_picture_as_a_stream_json_message():
    msgs = design_reading.build_messages(design_refs.Reference(id="2026-12-05-x", title="T"), [],
                                         [("image/png", b"\x89PNG fake")])
    blocks = agent_engine.picture_blocks(msgs)
    assert blocks and blocks[0]["source"]["media_type"] == "image/png"
    seen = {}

    def runner(argv, *, stdin, timeout, cwd, env_overrides):
        seen.update(argv=argv, stdin=stdin)
        envelope = {"type": "result", "subtype": "success", "is_error": False, "result": "{\"aim\": \"\"}",
                    "modelUsage": {}, "usage": {}}
        return SimpleNamespace(rc=0, stdout=json.dumps(envelope) + "\n", stderr="")

    agent_engine.complete(messages=msgs, model="haiku", runner=runner)
    assert seen["argv"][1:3] == ["--input-format", "stream-json"]
    line = json.loads(seen["stdin"])
    content = line["message"]["content"]
    assert content[0]["type"] == "image" and content[-1]["type"] == "text" and "Title: T" in content[-1]["text"]
    # a text call is unchanged: no input format, the words on stdin
    seen.clear()
    agent_engine.complete(messages=[{"role": "user", "content": "hello"}], model="haiku", runner=runner)
    assert "--input-format" not in seen["argv"] and seen["stdin"] == "hello"


def test_a_claude_key_takes_the_picture_as_an_image_block():
    from api.services import anthropic_engine

    msgs = design_reading.build_messages(design_refs.Reference(id="2026-12-05-x", title="T"), [],
                                         [("image/jpeg", b"\xff\xd8\xff fake")])
    params = anthropic_engine.request_params(messages=msgs, served="claude-test", want_json=True, effort=None,
                                             max_tokens=1000, web_search=False)
    content = params["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/jpeg"
    assert content[1]["type"] == "text"


def test_which_engines_see_pictures():
    assert design_reading.engine_sees_pictures(SimpleNamespace(llm_mode="agent"))
    assert not design_reading.engine_sees_pictures(SimpleNamespace(llm_mode="codex"))
    assert not design_reading.engine_sees_pictures(SimpleNamespace(llm_mode="cursor"))
    assert design_reading.pictures_allowed({})   # on by default (ruling 68 (e) amended, owner 2026-12-05)
    assert not design_reading.pictures_allowed({design_reading.PICTURES_ENV: "off"})


# --------------------------------------------------------------------------- the agent door and search by move


def _ctx(bank, author="claude-code"):
    from api.services.mcp_tools import ToolContext

    ctx = ToolContext(memory_path=lambda: bank, author=author, session_id="s-1", harness=author)
    return ctx


def test_search_by_move_and_the_moves_list(bank, monkeypatch):
    from api.services import mcp_tools

    a = _add(bank)
    b = _add(bank, image=LIGHT, url="https://two.example.com")
    design_refs.set_reading(bank, a.id, design_reading.clean(CONTRAST)[0])
    design_refs.set_reading(bank, b.id, design_reading.clean(
        {"aim": "Orders the page", "moves": [{"name": "size steps down the page", "how": "h"}]})[0])
    ctx = SimpleNamespace(memory_path=lambda: bank, is_remote=False, sleep_running=lambda: False)
    listing = mcp_tools.design_search(ctx)
    assert "Moves their looks use, most used first: contrast of meaning (1)" in listing
    only = mcp_tools.design_search(ctx, technique="Contrast of meaning")
    assert a.id in only and b.id not in only
    assert "why it works (read by Sleep from its words alone)" in only
    assert "moves: contrast of meaning (A calm photo sits under a loud headline.)" in only
    assert "No saved look uses that move yet" in mcp_tools.design_search(ctx, technique="scale disparity")


def test_a_move_the_person_named_keeps_its_name_and_folds_its_aliases(bank):
    """Room for the save-reason ladder (pending the owner): a technique file marked `named_by: person` is theirs."""
    a = _add(bank)
    b = _add(bank, image=LIGHT, url="https://two.example.com")
    folder = bank / "design" / "techniques"
    folder.mkdir(parents=True)
    markdown_parser.write(folder / "odd-one-out.md", {"name": "odd one out", "named_by": "person",
                                                      "aliases": ["contrast of meaning"], "looks": []}, "# Odd one out\n")
    design_refs.set_reading(bank, a.id, design_reading.clean(CONTRAST)[0])
    # the person's own door (not built yet) writes through the one writer; an engine's or agent's answer never
    # carries `by: person` (`design_reading.clean` drops it)
    assert "by" not in design_reading.clean({"aim": "x", "moves": [{"name": "odd one out", "by": "person"}]})[0]["moves"][0]
    design_refs.set_reading(bank, b.id, {"aim": "x", "moves": [{"name": "odd one out", "how": "h", "by": "person"}],
                                         "felt": "calm"})
    fm = markdown_parser.parse(folder / "odd-one-out.md").frontmatter
    assert fm["name"] == "odd one out" and fm["named_by"] == "person" and fm["looks"] == [a.id, b.id]
    assert not (folder / "contrast-of-meaning.md").exists()
    assert "odd one out" in design_refs.technique_names(bank)
    kept = design_refs.get_ref(bank, b.id).reading
    assert kept["moves"][0]["by"] == "person" and kept["felt"] == "calm"


def test_recall_names_looks_by_how_they_work_and_only_on_a_local_door(bank):
    from api.services import mcp_tools

    a = _add(bank)
    b = _add(bank, image=LIGHT, url="https://two.example.com")
    design_refs.set_reading(bank, a.id, design_reading.clean(CONTRAST)[0])
    design_refs.set_reading(bank, b.id, design_reading.clean(
        {"aim": "Pulls the eye to one button", "moves": [{"name": "contrast of meaning", "how": "h"}]})[0])
    lines = mcp_tools._recall_look_lines(bank, "looks that stand out through contrast of meaning")
    assert lines[0].startswith("- ") and a.id in lines[0] and "Moves: contrast of meaning; single accent colour" in lines[0]
    assert any('The move "contrast of meaning" is in 2 of their looks' in ln for ln in lines)
    assert mcp_tools._recall_look_lines(bank, "dentist appointment tuesday") == []


def test_a_save_with_several_pictures_sends_them_all_up_to_the_cap(bank):
    ref = _add(bank, more_images=[LIGHT, WARM, DARK, LIGHT])   # one over the cap of extra pictures
    stored = design_refs.get_ref(bank, ref.id)
    assert len(stored.more_images) == design_refs.MAX_MORE_IMAGES
    assert all((bank / m["file"]).is_file() for m in stored.more_images)
    assert f"![Picture 2](../{stored.more_images[0]['file']})" in (bank / ref.path).read_text()
    fn = recording()
    run(bank, fn, mode="agent", environ={})
    parts = [p for p in fn.calls[0][1]["content"] if p["type"] == "image_url"]
    assert len(parts) == design_reading.MAX_PICTURES
    assert "4 pictures of one save" in fn.calls[0][1]["content"][-1]["text"]
    removed = design_refs.remove_ref(bank, ref.id)
    assert all(m["file"] in removed["paths"] for m in stored.more_images)
    assert not any((bank / m["file"]).exists() for m in stored.more_images)


def test_words_only_engines_never_get_a_picture_even_by_default(bank):
    _add(bank)
    fn = recording()
    run(bank, fn, mode="codex", environ={})
    assert not _has_picture(fn.calls[0])
