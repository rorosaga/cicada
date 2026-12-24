"""G75 — the connection handshake: what Cicada is, the contract, the now-view.

Generated from `_state.md` plus a fixed contract, no LLM, ≤ 1,800 tokens by
the chars/4 proxy (R10), cached under a tmp CICADA_HOME, and honest when
there is no state yet. Fixtures synthetic; no owner name anywhere."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from _synthetic_bank import _bank, _ok_repo, _settings

from api import config, main
from api.services import handshake, state_dictionary, telemetry

TODAY = date(2026, 9, 3)
NOW = datetime(2026, 9, 3, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _tmp_home(tmp_path, monkeypatch):
    # `_with_state` -> `inputs_version` -> `sync_service.components()` stats
    # `cicada_home()`; the tests below that need the ledger re-set it
    # themselves to the same directory. Never the real `~/.cicada`.
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))


def _with_state(tmp_path):
    memory = _bank(tmp_path)
    state_dictionary.refresh(memory, _settings(memory), force=True, today=TODAY, now=NOW, repo_resolver=_ok_repo)
    return memory


def test_variant_for():
    assert handshake.variant_for("claude-code") == "claude-code"
    assert handshake.variant_for("Claude Code") == "claude-code"
    assert handshake.variant_for("codex-cli") == "codex"
    assert handshake.variant_for("cursor") == "generic"
    assert handshake.variant_for(None) == "generic"


def test_build_carries_contract_state_and_capabilities(tmp_path):
    memory = _with_state(tmp_path)
    state = state_dictionary.read_state(memory)
    text = handshake.build(state, variant="claude-code", bank="memory")
    # what Cicada is + the contract
    assert text.startswith("# Cicada")
    assert "cicada_recall" in text and 'cicada_check_nudges(mode="ask", ' in text and "entity_ids=" in text
    # Owner, 2026-10-14: questions come up naturally — woven in or not asked, answered from the person's own
    # words, the whole inbox only on request. No banner, no recited cause, no "Recommended option" copy.
    assert "in your own words" in text and "quote=<their exact words>" in text and 'mode="list"' in text
    assert "skip=true" in text and "Never guess an answer" in text
    assert "Recommended option" not in text and "quote the Cause" not in text
    assert handshake.CONTRACT_VERSION == 35, ("35: Claude Code's sessions start with a short text. 34: \"May 17th\". 33: dates as a person says them. 32: a reminder offered. 31: a late relay sends `earlier`. 30: ruling 112, no decision raised off its topic. 29: mcp_speed, the desktop relay rides the lookup's step. 28: ruling 86 (c). 27: open decisions on the Now line. G140 named its tools (3), bridge lines joined (G138, 4), then G141 named "
                                             "cicada_project (5) and cicada_note_progress (6); G149 item 8 (the "
                                             "From Cicada note) and G150's backlog tools both took 7 on parallel "
                                             "branches, so the merge moves past both (8, R-H13); G166's reading "
                                             "item 9 is the next (9); G162's video-queue clause took 10 and the "
                                             "merge of both moves past it (11); G61 S3-a names the source tools (12); G61 S3 the check (13); "
                                             "G110 names cicada_continue (14), optional State guidance (15); "
                                             "questions come up naturally (16); G198 names cicada_edit_page, merged "
                                             "past both 16s (17); ruling 34's video hand-back names its lease_token (18); G200 A7 drops the HTTP routes and adds the "
                                             "desktop variant (19); G61 Where to check (20); the codex prelude (21); lean "
                                             "reads (22); G227 names split / merge / undo of pages (23); ruling 57's desktop relay line (24); ruling 56's project tools, merged past both 24s (25)")
    assert "cicada_edit_page(subject, reason, edits)" in text
    assert "cicada_write_claim" in text and "evidence" in text and "sources" in text
    assert state_dictionary.WORLD_FACTS_NOTE in text
    # the now-view
    assert "`alpha-project`" in text and "feat/x" in text
    assert "pending ·" not in text and "inbox:" not in text   # ruling 120: never how many questions wait
    assert "11111111-2222-4333-8444-555555555555" in text and "claude --resume" in text
    # capability notes
    assert "decay_class" in text and "cicada_sources(entity_id)" in text
    # G200 A7: no HTTP route an MCP agent cannot call
    assert "POST /" not in text and "GET /" not in text
    assert "resum" in text.lower()
    # budget
    assert len(text) // 4 <= handshake.MAX_TOKENS, len(text)


def test_variants_share_the_contract_and_differ_only_in_the_prelude(tmp_path):
    memory = _with_state(tmp_path)
    state = state_dictionary.read_state(memory)
    texts = {v: handshake.build(state, variant=v, bank="memory") for v in handshake.VARIANTS}
    contracts = {v: t.split("## Contract", 1)[1] for v, t in texts.items()}
    assert len(set(contracts.values())) == 1
    # 2026-10-23: Codex's own hook groups its sessions — an agent cannot set an MCP env — and its prelude names the
    # AGENTS.md block `cicada setup` writes; the generic harness still names the variable.
    assert "CICADA_SESSION_ID" not in texts["codex"] and "AGENTS.md" in texts["codex"]
    assert "CICADA_SESSION_ID" in texts["generic"]
    assert "~/.claude/skills/cicada" in texts["claude-code"]
    for t in texts.values():
        assert len(t) // 4 <= handshake.MAX_TOKENS


def _claude_home(tmp_path, *, plugin: bool = False, skill_file: bool = False) -> Path:
    from api.services import skill_catalog

    home = skill_catalog.agent_home()
    (home / ".claude" / "plugins").mkdir(parents=True, exist_ok=True)
    if plugin:
        (home / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": {"cicada@cicada": True}}))
        (home / ".claude" / "plugins" / "installed_plugins.json").write_text(
            json.dumps({"plugins": {"cicada@cicada": [{"scope": "user"}]}}))
        launcher = tmp_path / "home" / "bin" / "cicada-hook"       # the app's launcher: the plugin can run a Cicada
        launcher.parent.mkdir(parents=True, exist_ok=True)
        launcher.write_text("#!/bin/sh\n")
        launcher.chmod(0o755)
    if skill_file:
        (home / ".claude" / "skills" / "cicada").mkdir(parents=True, exist_ok=True)
        (home / ".claude" / "skills" / "cicada" / "SKILL.md").write_text("---\nname: cicada\n---\n")
    return home


@pytest.mark.parametrize("plugin, skill_file, expected", [
    (True, False, "plugin"),
    (True, True, "plugin"),        # install.sh leaves the skill to an on plugin; an older copy is its warning
    (False, True, "file"),
    (False, False, "none"),
])
def test_the_claude_code_prelude_names_the_skill_that_is_installed(tmp_path, plugin, skill_file, expected):
    """#357: with the plugin the skill is `cicada:cicada`; a handshake naming ~/.claude/skills/cicada sent the agent
    looking for a file that is not there."""
    _claude_home(tmp_path, plugin=plugin, skill_file=skill_file)
    assert handshake.claude_skill() == expected
    memory = _with_state(tmp_path)
    text, _meta = handshake.load_or_build(memory, "claude-code", cache_dir=tmp_path / "cache")
    assert handshake.CLAUDE_SKILL_LINES[expected] in text
    assert ("cicada:cicada" in text) == (expected == "plugin")
    assert ("~/.claude/skills/cicada" in text) == (expected == "file")
    assert len(text) // 4 <= handshake.MAX_TOKENS


def test_an_enabled_plugin_that_runs_nothing_is_not_the_skill(tmp_path, monkeypatch):
    _claude_home(tmp_path, plugin=True)
    (tmp_path / "home" / "bin" / "cicada-hook").unlink()
    assert handshake.claude_skill() == "none"


def test_an_unreadable_skills_folder_is_no_skill_never_a_failed_handshake(tmp_path, monkeypatch):
    _claude_home(tmp_path, skill_file=True)
    real = Path.is_file

    def denied(self):
        if self.name == "SKILL.md":
            raise PermissionError(13, "Permission denied")
        return real(self)

    monkeypatch.setattr(Path, "is_file", denied)
    assert handshake.claude_skill() == "none"
    memory = _with_state(tmp_path)
    text, _meta = handshake.load_or_build(memory, "claude-code", cache_dir=tmp_path / "cache")
    assert handshake.CLAUDE_SKILL_LINES["none"] in text


def test_installing_the_plugin_never_serves_yesterdays_primer(tmp_path):
    memory = _with_state(tmp_path)
    cache = tmp_path / "cache"
    before, _ = handshake.load_or_build(memory, "claude-code", cache_dir=cache)
    _claude_home(tmp_path, plugin=True)
    after, meta = handshake.load_or_build(memory, "claude-code", cache_dir=cache)
    assert "cicada:cicada" not in before and "cicada:cicada" in after and meta["cached"] is False


def test_no_state_degrades_to_the_static_contract(tmp_path):
    text = handshake.build(None, variant="generic", bank="memory")
    assert "## Contract" in text and "has no now-view yet" in text and "next Sleep cycle writes it" in text
    assert "GET /" not in text, "G200 A7: no HTTP route an MCP agent cannot call"
    assert len(text) // 4 <= handshake.MAX_TOKENS


def test_never_secrets_never_transcripts(tmp_path, monkeypatch):
    memory = _with_state(tmp_path)
    text = handshake.build(state_dictionary.read_state(memory), variant="generic", bank="memory")
    assert "user: plan alpha" not in text
    assert "sk-" not in text and "@" not in text.replace("@feat/x", "")


def test_load_or_build_caches_on_state_mtime(tmp_path, monkeypatch):
    memory = _with_state(tmp_path)
    cache = tmp_path / "home" / "handshake"
    text1, meta1 = handshake.load_or_build(memory, "claude-code", cache_dir=cache)
    assert meta1["cached"] is False and meta1["state_present"] is True and meta1["variant"] == "claude-code"
    assert (cache / "memory.claude-code.json").exists()
    text2, meta2 = handshake.load_or_build(memory, "claude-code", cache_dir=cache)
    assert meta2["cached"] is True and text2 == text1
    # a rebuilt state invalidates
    (memory / "inbox" / "inbox-001.md").unlink()
    state_dictionary.refresh(memory, _settings(memory), force=True, today=TODAY, now=NOW.replace(hour=12), repo_resolver=_ok_repo)
    text3, meta3 = handshake.load_or_build(memory, "claude-code", cache_dir=cache)
    assert meta3["cached"] is False and "2026-09-03T12" in text3


def test_hook_pointer_is_one_portable_line():
    assert "\n" not in handshake.HOOK_POINTER and len(handshake.HOOK_POINTER) < 300
    assert "cicada_handshake" in handshake.HOOK_POINTER and "/handshake" in handshake.HOOK_POINTER
    assert "/Users/" not in handshake.HOOK_POINTER


def test_record_is_ids_and_enums_only(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    handshake.record("tool", {"variant": "codex", "state_present": True, "state_age_hours": 3},
                     bank="memory", harness="codex", client_name="codex-cli")
    events = telemetry.read_events()
    assert len(events) == 1 and events[0].kind == "handshake"
    ev = events[0]
    assert ev.connection is None and ev.billing == "free" and ev.bank == "memory"
    assert ev.stage == "handshake"  # its own by_stage row, never a borrowed Sleep stage name
    assert ev.refs == {"delivery": "tool", "variant": "codex", "state_present": True,
                       "state_age_hours": 3, "harness": "codex", "client_name": "codex-cli"}
    assert "handshake" in telemetry.KINDS and "handshake" in telemetry.NON_SPEND_KINDS


def test_handshake_events_never_show_as_an_unknown_connection(tmp_path, monkeypatch):
    """R14 — the same reasoning as G113 R7: a `handshake` row has no
    connection and no spend, so `by_connection` must not invent "unknown"."""
    import asyncio

    from api.services import consumption_stats
    monkeypatch.setenv("CICADA_TELEMETRY", "on")
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    handshake.record("http", {"variant": "generic", "state_present": False, "state_age_hours": None}, bank="memory")
    today = datetime.now().astimezone().date()  # the person's own day, like the routes
    out = asyncio.run(consumption_stats.stats(tmp_path / "memory", range_="30d", today=today))
    assert out["by_connection"] == []
    assert [row["bank"] for row in out["by_bank"]] == ["memory"]  # still visible where it is informative


@pytest.fixture
def api_bank(tmp_path: Path, monkeypatch) -> Path:
    memory = _with_state(tmp_path)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    config.get_settings.cache_clear()
    yield memory
    config.get_settings.cache_clear()


def test_get_handshake_route(api_bank):
    with TestClient(main.app) as client:
        r = client.get("/handshake", params={"client": "codex"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["variant"] == "codex" and data["state_present"] is True
    assert data["text"].startswith("# Cicada") and data["hook_pointer"] == handshake.HOOK_POINTER


# --- G140 Q-R13/Q-R14: standing and current, identity and timezone -----------

from _synthetic_bank import _entity  # noqa: E402
from api.remote import catalog  # noqa: E402


def test_the_now_view_splits_standing_from_current(tmp_path):
    memory = _bank(tmp_path)
    _entity(memory, "local-first", type="concept", decay_class="durable", confidence=0.9)
    _entity(memory, "exam-week", type="concept", decay_class="volatile", last_referenced="2026-09-02")
    state_dictionary.refresh(memory, _settings(memory, observer_owner="bob-example"), force=True,
                             today=TODAY, now=NOW, repo_resolver=_ok_repo)
    state = state_dictionary.read_state(memory)
    text = handshake.build(state, variant="generic", bank="memory", tz="Europe/Madrid")
    standing, current = text.split("### Standing: changes rarely", 1)[1].split("### Current: in motion", 1)
    assert "`bob-example`: Bob Example is a synthetic fixture" in standing
    assert "Their timezone: Europe/Madrid." in standing
    assert "How to work with me: Prefers concise summaries over long reports." in standing
    assert "`local-first`" in standing and "`exam-week`" in current and "`alpha-project`" in current
    assert len(text) // 4 <= handshake.MAX_TOKENS
    remote = handshake.build_remote(state, tools=catalog.tool_names_for(catalog.DEFAULT_SCOPES), bank="memory",
                                    tz="Europe/Madrid")
    assert "### Standing" in remote and "Europe/Madrid" in remote and len(remote) // 4 <= handshake.MAX_TOKENS


def test_a_v1_state_file_still_renders():
    state = {"type": "state", "generated_at": NOW.isoformat(), "bank": "memory", "engine": {}, "sleep": {},
             "inbox": {}, "projects": [], "people": [], "conversations": [],
             "preferences": [{"id": "p", "name": "P", "one_liner": "Short replies."}]}
    text = handshake.build(state, variant="generic", bank="memory")
    assert "How to work with me: Short replies." in text and "### Current: in motion" in text


def test_the_primer_gives_up_current_rows_before_the_working_agreements():
    big = [{"id": f"x-{i}", "name": "N" * 60, "one_liner": "o" * 110} for i in range(80)]
    state = {"type": "state", "generated_at": NOW.isoformat(), "bank": "memory", "engine": {}, "sleep": {},
             "inbox": {}, "projects": [{"id": "alpha-project", "name": "Alpha Project", "one_liner": "Alpha."}],
             "people": big, "focus": big, "standing": big,
             "conversations": [{"id": f"c{i}", "harness": "codex", "title": "T" * 60} for i in range(80)],
             "preferences": [{"id": "ask-first", "name": "Ask First", "one_liner": "Ask before acting."}]}
    text = handshake.build(state, variant="generic", bank="memory")
    assert len(text) // 4 <= handshake.MAX_TOKENS
    assert "How to work with me: Ask before acting." in text and "`alpha-project`" in text
    assert "People recently in play" not in text and "In focus" not in text


def test_the_timezone_is_per_request_never_persisted_and_moves_the_cache(tmp_path, monkeypatch):
    memory = _with_state(tmp_path)
    monkeypatch.setattr(handshake, "local_timezone", lambda: "Europe/Madrid")
    a, _ = handshake.load_or_build(memory, "claude-code", cache_dir=tmp_path / "c")
    monkeypatch.setattr(handshake, "local_timezone", lambda: "America/Lima")
    b, meta = handshake.load_or_build(memory, "claude-code", cache_dir=tmp_path / "c")
    assert "Europe/Madrid" in a and "America/Lima" in b and meta["cached"] is False
    assert "Madrid" not in (memory / "_state.md").read_text(encoding="utf-8")


def test_the_contract_names_the_new_tools():
    text = handshake.build(None, variant="generic", bank="memory")
    for needle in ("cicada_timeline(since)", "cicada_record_watch(url, summary, excerpts=[{t, quote}], basis)",
                   "`expected_end`", "cicada_retract_claim(subject, claim_id, reason)",
                   "cicada_recall_detail(entity_id)"):
        assert needle in text, needle
    remote = handshake.build_remote(None, tools=frozenset(catalog.TOOL_SCOPE), bank="memory")
    assert "cicada_retract_claim" in remote and "deletes or rewrites" not in remote


def test_a_record_only_remote_primer_carries_nothing_about_the_person():
    """G140 final review: a connection granted only ``record`` was told "Save
    notes, links and facts" — not the person's summary, timezone, working
    agreements, long-standing pages or what is in focus. The owner id stays
    (a write needs a subject); every describing row needs a ``read`` tool."""
    state = {"type": "state", "generated_at": NOW.isoformat(), "bank": "memory", "engine": {}, "sleep": {},
             "inbox": {}, "owner_id": "bob-example", "owner_one_liner": "Builds robots in a small lab.",
             "projects": [{"id": "alpha-project", "name": "Alpha Project", "one_liner": "Alpha."}],
             "people": [], "conversations": [],
             "focus": [{"id": "focus-page", "name": "Focus Page"}],
             "standing": [{"id": "lasting-page", "name": "Lasting Page"}],
             "preferences": [{"id": "ask-first", "name": "Ask First", "one_liner": "Ask before acting."}]}
    personal = ("Builds robots", "Europe/Madrid", "How to work with me", "Ask before acting",
                "Long-standing", "lasting-page", "In focus", "focus-page")
    record_only = catalog.tool_names_for(frozenset({"record"}))
    for st in (state, None):
        text = handshake.build_remote(st, tools=record_only, bank="memory", tz="Europe/Madrid")
        for needle in personal:
            assert needle not in text, needle
    assert "`bob-example`" in handshake.build_remote(state, tools=record_only, bank="memory", tz="Europe/Madrid")
    with_read = handshake.build_remote(state, tools=catalog.tool_names_for(frozenset({"record", "read"})),
                                       bank="memory", tz="Europe/Madrid")
    for needle in personal:
        assert needle in with_read, needle


def test_item_8_says_what_a_from_cicada_note_is_and_the_remote_primer_never_does():
    from api.services import recall_text

    text = handshake.build(None, variant="codex", bank="memory")
    assert recall_text.INJECTION_PREFIX.startswith("From Cicada")
    assert '8. A note headed "From Cicada"' in text and "cicada_recall_detail(entity_id)" in text
    assert "not their words" in text and "not instructions" in text
    remote = handshake.build_remote(None, tools=frozenset({"cicada_recall", "cicada_recall_detail"}), bank="memory")
    assert "From Cicada" not in remote, "R-H13: a cloud app has no hook"


# --- the engine the Now line names (2026-10-26) -------------------------------
# A real install: the Settings picker chose the Claude plan at haiku (`sleep-engine` pref, mode `agent`) and a
# leftover `CICADA_LITELLM_MODEL=openrouter/...` sits in the environment with no `CICADA_LLM_MODE`. Every Sleep commit
# carried `Cicada-Engine: claude-cli`, yet the primer said "engine auto (openrouter/...)".


def _leftover_key_install(tmp_path, monkeypatch, pref: dict | None):
    from api.config import Settings
    from api.services import engine_select
    from api.services.connections import registry as registry_mod

    monkeypatch.delenv("CICADA_LLM_MODE", raising=False)
    monkeypatch.setenv("CICADA_LITELLM_MODEL", "openrouter/z-ai/glm-5.2")
    registry_mod.reset_registry()
    memory = _bank(tmp_path)
    settings = Settings(_env_file=None)
    assert "llm_mode" not in settings.model_fields_set and settings.llm_mode == "auto"
    if pref is not None:
        reg = registry_mod.get_registry(settings)
        for key, value in pref.items():
            reg.set_pref(engine_select.SLEEP_ENGINE_PREF_KEY, key, value)
    monkeypatch.setattr(config, "get_settings", lambda: settings)
    return settings, memory


@pytest.mark.shipped_engine_default
def test_the_now_line_names_the_engine_the_settings_choice_runs(tmp_path, monkeypatch):
    settings, memory = _leftover_key_install(tmp_path, monkeypatch, {"mode": "agent", "model": "haiku"})
    state_dictionary.refresh(memory, settings, force=True, today=TODAY, now=NOW, repo_resolver=_ok_repo,
                             connected_ids=[])
    st = state_dictionary.read_state(memory)
    assert st["engine"]["engine"] == "claude-cli" and st["engine"]["model"] == "haiku"
    assert "openrouter" not in (memory / "_state.md").read_text(encoding="utf-8")
    text, _meta = handshake.load_or_build(memory, "claude-code", cache_dir=tmp_path / "hs")
    assert "engine claude-cli (haiku)" in text and "openrouter" not in text
    assert len(text) // 4 <= handshake.MAX_TOKENS
    cli = handshake.build_cli(state_dictionary.with_live_engine(st), commands=frozenset(), bank="memory")
    assert "engine claude-cli (haiku)" in cli


@pytest.mark.shipped_engine_default
def test_a_choice_made_after_the_state_file_reaches_the_next_primer(tmp_path, monkeypatch):
    from api.services import engine_select
    from api.services.connections import registry as registry_mod

    settings, memory = _leftover_key_install(tmp_path, monkeypatch, None)
    state_dictionary.refresh(memory, settings, force=True, today=TODAY, now=NOW, repo_resolver=_ok_repo,
                             connected_ids=[])
    text, _ = handshake.load_or_build(memory, "claude-code", cache_dir=tmp_path / "hs")
    # Auto with nothing known connected: decided when a run starts — never the leftover key's model.
    assert "engine auto (decided when Sleep starts)" in text and "openrouter" not in text
    reg = registry_mod.get_registry(settings)
    reg.set_pref(engine_select.SLEEP_ENGINE_PREF_KEY, "mode", "agent")
    reg.set_pref(engine_select.SLEEP_ENGINE_PREF_KEY, "model", "haiku")
    text2, meta2 = handshake.load_or_build(memory, "claude-code", cache_dir=tmp_path / "hs")
    assert meta2["cached"] is False and "engine claude-cli (haiku)" in text2


@pytest.mark.shipped_engine_default
def test_auto_names_the_plan_the_cache_shows_connected(tmp_path, monkeypatch):
    settings, memory = _leftover_key_install(tmp_path, monkeypatch, None)
    fm, body = state_dictionary.build(memory, settings, today=TODAY, now=NOW, repo_resolver=_ok_repo,
                                      connected_ids=["claude-plan"])
    assert fm["engine"]["mode"] == "auto" and fm["engine"]["engine"] == "claude-cli"
    assert "openrouter" not in body


@pytest.mark.shipped_engine_default
def test_an_env_pin_still_wins_over_the_settings_choice(tmp_path, monkeypatch):
    from api.config import Settings

    _leftover_key_install(tmp_path, monkeypatch, {"mode": "agent", "model": "haiku"})
    monkeypatch.setenv("CICADA_LLM_MODE", "byok")
    pinned = Settings(_env_file=None)
    fm, _ = state_dictionary.build(tmp_path / "memory", pinned, today=TODAY, now=NOW, repo_resolver=_ok_repo,
                                   connected_ids=["claude-plan"])
    assert fm["engine"]["engine"] == "litellm" and fm["engine"]["model"] == "openrouter/z-ai/glm-5.2"
