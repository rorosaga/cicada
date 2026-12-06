"""Track I T2 — one pipeline for every chat export (design §9.1, spec decision 13).

Synthetic exports only (``_intake_fixtures``); no network, no real bank.
"""
from __future__ import annotations

import hashlib
import json

import pytest
from fastapi import HTTPException

from _intake_fixtures import (claude_frames, CHATGPT_EXTRA_FILES, chatgpt_split_export, BOOKMARKS_HTML, CHAT_HTML, _zip, chatgpt_zip, claude_conversations,
                              claude_project_files, claude_split_export, claude_zip, gemini_activity_html, gemini_takeout_zip)
from api import config
from api.routers import conversations as conv
from api.routers import intake
from api.services import bank_registry, markdown_parser


def _client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from api import main
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    bank_registry.scaffold_bank(tmp_path, git_init=False)
    return TestClient(main.app)


def _post(client, route, name, data, **params):
    body = data if isinstance(data, bytes) else data.encode()
    return client.post(route, params=params, files={"file": (name, body, "application/octet-stream")})


def _episodes(tmp_path):
    return {p.stem: markdown_parser.parse(p) for p in (tmp_path / "episodes").glob("*.md")}


def _tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


# --- parse_export: zips, skips, refusals (R-IA7, R-IA8) ---------------------


def test_a_claude_zip_parses_every_member_and_names_the_account_file():
    parsed = intake.parse_export(claude_zip(), "data-2026.zip")
    assert sorted(parsed.members) == ["conversations.json", "memories.json", "projects.json"]
    assert parsed.ignored == [{"name": "users.json", "reason": intake.SKIPPED_MEMBERS["users.json"]}]
    assert parsed.counts == {"conversations": 2, "memories": 2, "projects": 1}
    assert parsed.vendor == "claude" and parsed.format == "claude"
    assert {e["origin"] for e in parsed.episodes} == {"claude-export"}, "D2: every path stamps"


def test_a_zip_with_one_file_per_project_imports_every_project():
    parsed = intake.parse_export(_zip({"conversations.json": json.dumps(claude_conversations(1)),
                                       **claude_project_files()}), "projects-000.zip")
    assert parsed.counts == {"conversations": 1, "projects": 2}, "the starter project is skipped"
    assert parsed.warnings == [], "a project file is never counted as an attachment"
    titles = sorted(e["title"] for e in parsed.episodes if e["source"] == "claude_project")
    assert titles == ["Claude Project: alpha-project", "Claude Project: bob-example rules"]
    rules = next(e for e in parsed.episodes if e["title"].endswith("bob-example rules"))
    assert "Prompt template: Answer briefly." in rules["messages"][0]["text"]


def test_a_single_project_file_parses_on_its_own():
    name, body = next(iter(claude_project_files().items()))
    parsed = intake.parse_export(body.encode(), name)
    assert parsed.counts == {"projects": 1} and parsed.vendor == "claude"


def test_the_split_export_imports_memories_and_names_what_it_skips():
    zips = claude_split_export()
    memories = intake.parse_export(zips["memories-000.zip"], "memories-000.zip")
    titles = sorted(e["title"] for e in memories.episodes)
    assert titles == ["Claude Memory: /memories/alpha-project.md", "Claude Memory: Conversation Context",
                      "Claude Memory: Project p-012345"], "an empty memory file is skipped"
    tool_file = next(e for e in memories.episodes if e["title"].endswith("alpha-project.md"))
    assert tool_file["source_id"] == "claude-memory:acct-1:/memories/alpha-project.md", "G20: edits land in place"
    assert tool_file["original_date"] == "2026-03-02"

    frames = intake.parse_export(zips["frames-000.zip"], "frames-000.zip")
    assert frames.counts == {"artifacts": 2} and frames.ignored == []
    assert frames.warnings == ["1 Claude artifact had no words to read (a page of code only)."]

    account = intake.parse_export(zips["light_metadata-000.zip"], "light_metadata-000.zip")
    assert sorted(i["name"] for i in account.ignored) == ["login_history.json", "users.json"]


def test_a_zip_of_artifacts_with_no_words_is_named_skipped_never_saved_links(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    empty = _zip({"artifacts/a-3/artifact.json": json.dumps({"id": "a-3", "versions": []}),
                  "artifacts/a-3/versions/x.html": "<html><a href='https://example.com'>x</a></html>"})
    sniff = intake.sniff_bytes(empty, "frames-000.zip", config.get_settings(), None)
    assert not sniff.recognized and sniff.kind != "saved"
    assert [i.name for i in sniff.ignored] == ["artifacts"]


# --- G190: Claude's artifacts are documents; ChatGPT's pictures are named --------


def test_an_artifact_is_one_document_of_its_active_version_in_claudes_words():
    parsed = intake.parse_export(_zip(claude_frames()), "frames-000.zip")
    assert parsed.vendor == "claude" and parsed.origin == "claude-export" and parsed.members == ["artifacts"]
    by_id = {e["source_id"]: e for e in parsed.episodes}
    assert sorted(by_id) == ["claude-artifact:a-1", "claude-artifact:a-2"], "one source per artifact, a-3 has none"
    page = by_id["claude-artifact:a-1"]
    assert "Ship the sync on Friday." in page["body"] and "Monday" not in page["body"], "the ACTIVE version, not the last"
    assert "token" not in page["body"] and "body{}" not in page["body"], "a page's visible text, never its code"
    assert page["title"] == "alpha-project plan" and page["original_date"] == "2026-03-01"
    assert page["extra"]["evidence_kind"] == "assistant", "Claude's words, never the person's"
    assert page["extra"]["claude_artifact"] == {"id": "a-1", "version": "1781000000-aa11", "versions": 2}
    notes = by_id["claude-artifact:a-2"]["body"]
    assert "Use sqlite-vec for vectors." in notes and notes.count("sqlite-vec") == 1, "its own text file, once"
    assert "How to write this type" not in notes and "runtime" not in notes, "the type's files are never its words"


def test_a_long_artifact_splits_on_its_headings_under_one_source():
    long = "\n\n".join(f"## Part {i}\n\n" + "word " * 8000 for i in range(3))
    frames = claude_frames()
    frames["artifacts/a-2/versions/1781000200-cc33/notes.md"] = long
    parsed = intake.parse_export(_zip(frames), "frames-000.zip")
    ids = sorted(e["source_id"] for e in parsed.episodes if e["source_id"].startswith("claude-artifact:a-2"))
    assert len(ids) == 3 and all(i.startswith("claude-artifact:a-2#") for i in ids)


def test_an_artifact_imports_once_and_a_new_active_version_is_a_revision(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    first = _post(client, "/intake/import", "frames-000.zip", _zip(claude_frames())).json()
    assert (first["episodesStaged"], first["episodesUpdated"]) == (2, 0) and first["ignored"] == []
    eps = _episodes(tmp_path)
    page = next(p for p in eps.values() if p.frontmatter.get("source_id") == "claude-artifact:a-1")
    assert page.frontmatter["origin"] == "claude-export" and page.frontmatter["evidence_kind"] == "assistant"
    again = _post(client, "/intake/import", "frames-000.zip", _zip(claude_frames())).json()
    assert (again["episodesStaged"], again["duplicatesSkipped"]) == (0, 2)
    moved = _post(client, "/intake/import", "frames-000.zip",
                  _zip(claude_frames(active_page="1781000100-bb22"))).json()
    assert (moved["episodesStaged"], moved["episodesUpdated"]) == (0, 1), "the same episode, revised"
    assert len(_episodes(tmp_path)) == 2
    body = next(p for p in _episodes(tmp_path).values() if p.frontmatter.get("source_id") == "claude-artifact:a-1")
    assert "Monday" in body.body
    config.get_settings.cache_clear()


def test_an_artifacts_words_are_scrubbed_like_every_import(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    frames = claude_frames()
    secret = "sk-ant-api03-" + "Q" * 48
    frames["artifacts/a-2/versions/1781000200-cc33/notes.md"] = f"## Setup\n\nThe key is {secret} for now.\n"
    _post(client, "/intake/import", "frames-000.zip", _zip(frames))
    assert not any(secret in p.read_text() for p in (tmp_path / "episodes").rglob("*.md"))
    config.get_settings.cache_clear()


def test_the_sniff_counts_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    bank_registry.scaffold_bank(tmp_path, git_init=False)
    sniff = intake.sniff_bytes(_zip(claude_frames()), "frames-000.zip", config.get_settings(), None)
    assert sniff.recognized and sniff.vendor == "claude" and sniff.counts.artifacts == 2
    assert sniff.delta.new == 2
    config.get_settings.cache_clear()


def test_chatgpt_pictures_are_named_once_never_read():
    parsed = intake.parse_export(chatgpt_zip(), "export.zip")
    pictures = [i for i in parsed.ignored if i["name"] == "pictures"]
    assert len(pictures) == 1 and pictures[0]["reason"].startswith("1 picture from your chats")


def test_a_chatgpt_zip_skips_its_known_extras_by_name_and_counts_the_rest():
    parsed = intake.parse_export(chatgpt_zip(), "export.zip")
    assert parsed.members == ["conversations.json"]
    assert sorted(i["name"] for i in parsed.ignored) == [
        "chat.html", "message_feedback.json", "model_comparisons.json",
        "pictures", "shared_conversations.json", "user.json"]
    assert parsed.warnings == ["1 other file in the zip isn't a conversation (images, attachments, settings)."]
    assert {e["origin"] for e in parsed.episodes} == {"chatgpt-export"}


def test_a_gemini_takeout_zip_reads_only_gemini_activity():
    parsed = intake.parse_export(gemini_takeout_zip(), "takeout-2026.zip")
    assert parsed.vendor == "gemini" and parsed.counts == {"prompts": 2}
    assert {"name": "Search/MyActivity.html", "reason": intake.OTHER_ACTIVITY} in parsed.ignored
    assert {e["origin"] for e in parsed.episodes} == {"gemini-export"}


def test_chat_html_alone_is_refused_with_the_fix():
    with pytest.raises(HTTPException) as exc:
        intake.parse_export(CHAT_HTML.encode(), "chat.html")
    assert exc.value.status_code == 400 and exc.value.detail == intake.CHAT_HTML_REASON


def test_activity_for_another_product_alone_is_refused():
    page = gemini_activity_html((("example.com hours", None, "Jan 5, 2026, 9:00:00 AM PST"),),
                                product="Search", verb="Searched for")
    with pytest.raises(HTTPException) as exc:
        intake.parse_export(page.encode(), "MyActivity.html")
    assert exc.value.detail == intake.NOT_GEMINI_REASON


def test_a_search_page_that_mentions_gemini_is_still_search():
    """Final review, findings 4/5: the old check matched "gemini" anywhere in
    the page, so one query about it imported the whole search history as
    Gemini prompts. The header cell's product title decides."""
    page = gemini_activity_html((("gemini launch date", None, "Jan 5, 2026, 9:00:00 AM PST"),
                                 ("bard pricing", None, "Jan 6, 2026, 9:00:00 AM PST")),
                                product="Search", verb="Searched for")
    with pytest.raises(HTTPException) as exc:
        intake.parse_export(page.encode(), "MyActivity.html")
    assert exc.value.detail == intake.NOT_GEMINI_REASON
    # Inside a Gemini-named folder of a zip the page is still refused: the
    # folder only ever refuses early, it never vouches for the page.
    zipped = intake.parse_export(_zip({"Takeout/My Activity/Gemini Apps/MyActivity.html": page,
                                       "conversations.json": json.dumps(claude_conversations(1))}), "t.zip")
    assert zipped.vendors == {"claude"} and zipped.counts == {"conversations": 1}
    assert {"name": "Gemini Apps/MyActivity.html", "reason": intake.OTHER_ACTIVITY} in zipped.ignored


def test_a_localized_gemini_title_is_still_gemini():
    page = gemini_activity_html(product="Aplicaciones de Gemini", verb="Prompted")
    assert intake.parse_export(page.encode(), "MyActivity.html").vendor == "gemini"


def test_a_stray_member_a_parser_chokes_on_is_one_more_other_file():
    """Final review, finding 8: `[1, 2]` raised TypeError in `detect_source`
    and 500'd the whole export."""
    parsed = intake.parse_export(_zip({"conversations.json": json.dumps(claude_conversations(2)),
                                       "numbers.json": "[1, 2]"}), "export.zip")
    assert parsed.counts == {"conversations": 2}
    assert parsed.warnings == ["1 other file in the zip isn't a conversation (images, attachments, settings)."]


def test_a_bookmarks_page_is_not_a_chat_export():
    """D7: the `[soup]` fallback imported any page as role-less chat."""
    with pytest.raises(HTTPException) as exc:
        intake.parse_export(BOOKMARKS_HTML.encode(), "bookmarks.html")
    assert exc.value.detail == intake.NOT_A_CHAT_PAGE


def test_a_lone_account_file_is_a_quiet_skip():
    parsed = intake.parse_export(b'{"id": "user-1"}', "user.json")
    assert parsed.episodes == [] and parsed.ignored[0]["name"] == "user.json"


# --- Gemini (R-IA9) ----------------------------------------------------------


def test_the_gemini_parser_splits_prompt_from_reply_and_titles_by_the_prompt():
    [first, second] = sorted(conv.parse_gemini_myactivity(gemini_activity_html()),
                             key=lambda e: e["timestamp"], reverse=True)
    assert [(m["role"], m["text"]) for m in first["messages"]] == [
        ("user", "Summarize my alpha-project notes"), ("assistant", "Here is a summary of alpha-project.")]
    assert first["title"] == "Summarize my alpha-project notes"
    assert first["timestamp"] == "2026-02-24T12:39:02+00:00"
    assert [m["role"] for m in second["messages"]] == ["user"], "no reply, no assistant line"
    assert all(e["origin"] == "gemini-export" and e["legacy_hashes"] for e in (first, second))


def test_a_takeout_reimported_after_the_parser_change_duplicates_nothing(tmp_path, monkeypatch):
    """R-IA9: stage the body the pre-T2 parser wrote, then import the same Takeout."""
    ep_dir = tmp_path / "episodes"
    ep_dir.mkdir(parents=True)
    for i, ep in enumerate(conv.parse_gemini_myactivity(gemini_activity_html())):
        # Takeout writes `Prompted&nbsp;` \u2014 a plain space here would hash differently.
        text = "Prompted\u00a0" + ep["messages"][0]["text"]
        if len(ep["messages"]) > 1:
            text += "\n\n" + ep["messages"][1]["text"]
        body = f"user: {text}"
        assert hashlib.sha256(body.encode()).hexdigest()[:12] == ep["legacy_hashes"][0]
        markdown_parser.write(ep_dir / f"ep_2026-01-01_00{i + 1}.md",
                              {"id": f"ep_2026-01-01_00{i + 1}", "origin": "gemini-export", "source": "gemini_export",
                               "processed": True, "content_hash": ep["legacy_hashes"][0]}, body)
    client = _client(tmp_path, monkeypatch)
    r = _post(client, "/intake/import", "MyActivity.html", gemini_activity_html())
    assert r.status_code == 200, r.text
    assert (r.json()["episodesStaged"], r.json()["duplicatesSkipped"]) == (0, 2)
    assert len(list(ep_dir.glob("*.md"))) == 2
    config.get_settings.cache_clear()


# --- plan() agrees with the stager (R-IA5) -----------------------------------


def test_plan_agrees_with_stage_for_new_grown_and_unchanged(tmp_path):
    ep_dir = tmp_path / "episodes"
    conv._stage_episodes(conv.parse_anthropic_conversations(claude_conversations(3)), ep_dir)
    second = conv.parse_anthropic_conversations(claude_conversations(4, grown=True))
    predicted = intake.plan(second, tmp_path)
    assert (len(predicted.create), len(predicted.update), len(predicted.skip)) == (1, 1, 2)
    assert conv._stage_episodes(second, ep_dir) == (1, 1, 2), "plan and stage must never disagree"
    again = intake.plan(conv.parse_anthropic_conversations(claude_conversations(4, grown=True)), tmp_path)
    assert (len(again.create), len(again.update), len(again.skip)) == (0, 0, 4)


def test_plan_agrees_with_stage_when_a_scrub_rule_fires(tmp_path):
    """Final review, finding 1: the stager hashes the SCRUBBED body and counts
    the raw one as unchanged too; the old mirror hashed only the raw body, so
    a thread holding a secret previewed as "grew" and then staged as a skip."""
    ep_dir = tmp_path / "episodes"
    convs = claude_conversations(3)
    convs[0]["chat_messages"][0]["text"] = "my key is sk-" + "C" * 24
    conv._stage_episodes(conv.parse_anthropic_conversations(json.loads(json.dumps(convs))), ep_dir)
    stored = _episodes(tmp_path)
    assert not any("sk-" + "C" * 24 in e.body for e in stored.values()), "scrubbed on the way in"
    again = conv.parse_anthropic_conversations(json.loads(json.dumps(convs)))
    predicted = intake.plan(again, tmp_path)
    assert (len(predicted.create), len(predicted.update), len(predicted.skip)) == (0, 0, 3)
    assert conv._stage_episodes(again, ep_dir) == (0, 0, 3)


def test_plan_counts_a_legacy_raw_hash_as_unchanged(tmp_path):
    """An episode staged before G133 carries the hash of its UNSCRUBBED body
    (R-LS4): unchanged to the stager, so unchanged to the preview."""
    ep_dir = tmp_path / "episodes"
    ep_dir.mkdir(parents=True)
    [ep] = conv.parse_anthropic_conversations(claude_conversations(1))
    ep["messages"][0]["text"] = "token sk-" + "D" * 24
    raw = "\n".join(f"{m['role']}: {m['text']}" for m in ep["messages"])
    markdown_parser.write(ep_dir / "ep_2026-02-01_001.md",
                          {"id": "ep_2026-02-01_001", "source": "claude", "processed": True,
                           "content_hash": hashlib.sha256(raw.encode()).hexdigest()[:12],
                           "source_id": ep["source_id"]}, raw)
    predicted = intake.plan([ep], tmp_path)
    assert (len(predicted.create), len(predicted.update), len(predicted.skip)) == (0, 0, 1)
    assert conv._stage_episodes([ep], ep_dir) == (0, 0, 1)


def test_the_plan_writes_nothing_even_into_a_missing_directory(tmp_path):
    before = _tree(tmp_path)
    predicted = intake.plan(conv.parse_anthropic_conversations(claude_conversations(2)), tmp_path)
    assert len(predicted.create) == 2 and _tree(tmp_path) == before
    assert not (tmp_path / "episodes").exists()


# --- the sniff stages nothing (G71 §4.3, R-IA11) ------------------------------


def test_the_sniff_writes_nothing_and_says_what_is_inside(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    before = _tree(tmp_path)
    r = _post(client, "/intake/sniff", "export.zip", claude_zip())
    assert r.status_code == 200, r.text
    assert _tree(tmp_path) == before, "a sniff must not write a byte"
    body = r.json()
    assert body["recognized"] and body["kind"] == "chat" and body["vendor"] == "claude"
    assert body["origin"] == "claude-export"
    assert body["counts"]["conversations"] == 2 and body["counts"]["memories"] == 2
    assert body["dateRange"] == {"from": "2026-01-10", "to": "2026-03-01"}
    assert body["delta"] == {"new": 5, "grown": 0, "unchanged": 0}
    assert body["ignored"][0]["name"] == "users.json"
    assert body["titles"][0]["date"] >= body["titles"][-1]["date"], "newest first"
    config.get_settings.cache_clear()


def test_the_sniff_caps_titles(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "MAX_SNIFF_TITLES", 1)
    client = _client(tmp_path, monkeypatch)
    body = _post(client, "/intake/sniff", "conversations.json", json.dumps(claude_conversations(3))).json()
    assert len(body["titles"]) == 1 and body["titlesTruncated"] is True
    config.get_settings.cache_clear()


def test_a_bookmarks_page_sniffs_as_saved_content(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    body = _post(client, "/intake/sniff", "bookmarks.html", BOOKMARKS_HTML).json()
    assert body["recognized"] and body["kind"] == "saved" and body["counts"]["items"] == 2
    config.get_settings.cache_clear()


def test_a_lone_account_file_sniffs_as_a_quiet_skip(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    body = _post(client, "/intake/sniff", "user.json", '{"id": "user-1"}').json()
    assert body["recognized"] is False and body["reason"] is None
    assert body["ignored"] == [{"name": "user.json", "reason": intake.SKIPPED_MEMBERS["user.json"]}]
    config.get_settings.cache_clear()


def test_an_unreadable_file_sniffs_with_its_reason(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    body = _post(client, "/intake/sniff", "chat.html", CHAT_HTML).json()
    assert body["recognized"] is False and body["reason"] == intake.CHAT_HTML_REASON
    config.get_settings.cache_clear()


def test_another_products_activity_never_sniffs_as_saved_links(tmp_path, monkeypatch):
    """R-IA8 / FINAL_REFUSALS: a Search activity page carries <a href> links,
    which the saved-content parser would preview as bookmarks. The link below
    is what makes this test fail without the guard."""
    client = _client(tmp_path, monkeypatch)
    linked = '<a href="https://example.com/search?q=hours">example.com hours</a>'
    page = gemini_activity_html(((linked, None, "Jan 5, 2026, 9:00:00 AM PST"),),
                                product="Search", verb="Searched for")
    body = _post(client, "/intake/sniff", "MyActivity.html", page).json()
    assert body["recognized"] is False and body["kind"] == "unknown"
    assert body["reason"] == intake.NOT_GEMINI_REASON
    config.get_settings.cache_clear()


def test_a_search_page_mentioning_gemini_never_sniffs_as_anything(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    page = gemini_activity_html((("gemini pricing", None, "Jan 5, 2026, 9:00:00 AM PST"),),
                                product="Search", verb="Searched for")
    body = _post(client, "/intake/sniff", "MyActivity.html", page).json()
    assert body["recognized"] is False and body["reason"] == intake.NOT_GEMINI_REASON
    r = _post(client, "/intake/import", "MyActivity.html", page)
    assert r.status_code == 400 and not list((tmp_path / "episodes").glob("*.md"))
    config.get_settings.cache_clear()


def test_a_zip_with_a_stray_member_sniffs_and_imports(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    z = _zip({"conversations.json": json.dumps(claude_conversations(2)), "numbers.json": "[1, 2]"})
    assert _post(client, "/intake/sniff", "export.zip", z).json()["delta"]["new"] == 2
    assert _post(client, "/intake/import", "export.zip", z).json()["episodesStaged"] == 2
    config.get_settings.cache_clear()


# --- import: origin, dates, no duplicates (G12, G20) --------------------------


def test_import_stamps_origin_keeps_dates_and_a_reimport_duplicates_nothing(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    first = _post(client, "/intake/import", "export.zip", claude_zip()).json()
    assert (first["episodesStaged"], first["episodesUpdated"], first["duplicatesSkipped"]) == (5, 0, 0)
    assert first["vendor"] == "claude" and first["origin"] == "claude-export" and first["active"] is True
    eps = _episodes(tmp_path)
    assert {p.frontmatter["origin"] for p in eps.values()} == {"claude-export"}
    assert "ep_2026-02-01_001" in eps, "backdated to the conversation's own date"
    again = _post(client, "/intake/import", "export.zip", claude_zip()).json()
    assert (again["episodesStaged"], again["duplicatesSkipped"]) == (0, 5)
    assert len(_episodes(tmp_path)) == 5
    config.get_settings.cache_clear()


def test_a_grown_thread_is_updated_in_place(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _post(client, "/intake/import", "conversations.json", json.dumps(claude_conversations(2)))
    r = _post(client, "/intake/import", "conversations.json", json.dumps(claude_conversations(2, grown=True))).json()
    assert (r["episodesStaged"], r["episodesUpdated"], r["duplicatesSkipped"]) == (0, 1, 1)
    config.get_settings.cache_clear()


def test_import_into_an_unknown_bank_is_404(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    assert _post(client, "/intake/import", "export.zip", claude_zip(), bank="nope").status_code == 404
    config.get_settings.cache_clear()


# --- the shims (R-IA10) ------------------------------------------------------


def test_the_conversations_upload_shim_now_stamps_origin_and_is_deprecated(tmp_path, monkeypatch):
    """R7 §1.2 defect 1: a Claude export through `+` read "Unattributed"."""
    client = _client(tmp_path, monkeypatch)
    r = _post(client, "/conversations/upload", "conversations.json", json.dumps(claude_conversations(2)))
    assert r.status_code == 200 and r.headers["Deprecation"] == "true"
    assert r.json()["episodesCreated"] == 2 and r.json()["source"] == "Claude: Conversations"
    assert {p.frontmatter["origin"] for p in _episodes(tmp_path).values()} == {"claude-export"}
    zipped = _post(client, "/conversations/upload", "export.zip", chatgpt_zip())
    assert zipped.status_code == 200 and zipped.json()["episodesCreated"] == 2, "defect 3: zips accepted"
    gem = _post(client, "/conversations/upload", "MyActivity.html", gemini_activity_html())
    assert gem.json()["source"] == "Gemini: Activity", "defect 2: the Gemini parser, not ChatGPT's scraper"
    config.get_settings.cache_clear()


def test_the_banks_import_shim_keeps_its_shape_and_adds_vendor_and_origin(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    client.post("/banks", json={"name": "Imports"})
    body = _post(client, "/banks/imports/import", "export.zip", claude_zip()).json()
    assert body["format"] == "claude" and body["episodesStaged"] == 5 and body["active"] is False
    assert body["vendor"] == "claude" and body["origin"] == "claude-export"
    config.get_settings.cache_clear()


@pytest.mark.parametrize("name", CHATGPT_EXTRA_FILES)
def test_a_lone_chatgpt_extra_file_is_a_named_skip(name):
    for path in (name, f"sites/{name}"):
        parsed = intake.parse_export(b"{}", path)
        assert parsed.episodes == []
        assert parsed.ignored == [{"name": name, "reason": intake.SKIPPED_MEMBERS[name]}]
        assert "not conversations" in parsed.ignored[0]["reason"]


def test_a_chatgpt_split_export_names_extras_and_keeps_the_shards():
    files = chatgpt_split_export()
    parsed = intake.parse_export(files["conversations-000.json"].encode(), "conversations-000.json")
    assert len(parsed.episodes) == 2
    zipped = intake.parse_export(_zip(files), "export.zip")
    assert len(zipped.episodes) == 2
    assert sorted(i["name"] for i in zipped.ignored) == sorted(
        ["export_manifest.json", *[n for n in CHATGPT_EXTRA_FILES]])


def test_a_lone_chatgpt_extra_file_sniffs_as_a_quiet_skip(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    body = _post(client, "/intake/sniff", "ads.json", "{}").json()
    assert body["recognized"] is False and body["reason"] is None
    assert body["ignored"] == [{"name": "ads.json", "reason": intake.SKIPPED_MEMBERS["ads.json"]}]
    config.get_settings.cache_clear()


def test_a_takeout_zip_with_another_products_activity_still_sniffs_as_saved_content(tmp_path, monkeypatch):
    """The chat reader names Takeout's YouTube activity page as skipped and finds no chat — the zip's saved
    playlists must still be offered, not dropped as "nothing readable"."""
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    config.get_settings.cache_clear()
    z = _zip({"Takeout/My Activity/YouTube/MyActivity.html": "<html><body>activity</body></html>",
              "Takeout/YouTube and YouTube Music/playlists/Watch later-videos.csv":
                  "Video ID,Playlist Video Creation Timestamp\nvid0000001,2024-06-24T23:49:51+00:00\n"})
    sniff = intake.sniff_bytes(z, "takeout.zip", config.get_settings(), None)
    assert sniff.recognized and sniff.kind == "saved" and sniff.platform == "youtube"
    assert sniff.counts.items == 1
    config.get_settings.cache_clear()


def test_a_walked_folders_files_sniff_by_their_path_inside_it(tmp_path, monkeypatch):
    """The app names each file of a walked folder by its path inside it. A chat export is still a chat; a
    LinkedIn Connections.csv (other people) is never offered as saved links; a save list is."""
    client = _client(tmp_path, monkeypatch)
    chat = _post(client, "/intake/sniff", "export/conversations.json", json.dumps(claude_conversations(1))).json()
    assert chat["recognized"] and chat["kind"] == "chat"
    people = _post(client, "/intake/sniff", "Basic_LinkedInDataExport/Connections.csv",
                   "First Name,Last Name,URL\nBob,Example,https://www.linkedin.com/in/bob-example\n").json()
    assert people["recognized"] is False and people["kind"] != "saved"
    saves = _post(client, "/intake/sniff", "twitter-archive/data/like.js",
                  'window.YTD.like.part0 = [{"like": {"tweetId": "1000000000000000001"}}]').json()
    assert saves["recognized"] and saves["kind"] == "saved" and saves["platform"] == "x"
    config.get_settings.cache_clear()


def test_a_file_that_is_not_whole_gets_words_and_the_file_to_drop_never_the_parsers(tmp_path, monkeypatch):
    """2026-11-06 — `Expecting value: line 1 column 1 (char 0)` and `File is not a zip file` used to reach the panel."""
    client = _client(tmp_path, monkeypatch)
    cases = [("conversations.json", b"", intake.CUT_SHORT_JSON_REASON),
             ("conversations.json", b'[{"mapping": {"a": ', intake.CUT_SHORT_JSON_REASON),
             ("data-2026.zip", b"PK not really a zip", intake.BAD_ZIP_REASON),
             ("notes.json", b'{"hello": "world"}', intake.UNKNOWN_JSON_REASON)]
    for name, body_bytes, reason in cases:
        sniffed = _post(client, "/intake/sniff", name, body_bytes).json()
        assert sniffed["recognized"] is False and sniffed["reason"] == reason
        imported = _post(client, "/intake/import", name, body_bytes)
        assert imported.status_code == 400 and imported.json()["detail"] == reason
    for reason in (intake.CUT_SHORT_JSON_REASON, intake.BAD_ZIP_REASON, intake.UNKNOWN_JSON_REASON):
        assert "conversations.json" in reason or ".zip" in reason, "names what to drop"
        assert not any(raw in reason for raw in ("Expecting", "char 0", "Failed to parse", "Invalid zip"))
    assert not list((tmp_path / "episodes").glob("*.md"))
    config.get_settings.cache_clear()
