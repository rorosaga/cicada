"""G183 — every guarded writer asks "is Sleep holding the pages?" inside the bank's write admission.

Two halves: the agent surfaces (a stdio tool and the remote runtime) are shown holding admission from their probe
through their commit, and a lint keeps every other module off the bare predicate — `sleep_cycle.is_writing()` is
read only through `write_admission`, and the stale-answer `write_admission.probe()` only where no page is written
under it (each site says why).
"""
from __future__ import annotations

import ast
import subprocess
import time
from pathlib import Path

import pytest

from _stdio_server import stdio_server
from _synthetic_bank import _bank
from api import config
from api.remote import catalog
from api.remote.runtime import BUSY_TEXT, RemoteRuntime
from api.services import agent_commits, mcp_tools, write_admission

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def server(tmp_path, monkeypatch):
    srv = stdio_server()
    memory = _bank(tmp_path)
    monkeypatch.setattr(srv, "get_memory_path", lambda: memory)
    monkeypatch.setattr(srv, "SESSION", srv.SessionIdentity("ses_2026-10-06_c0ffee00", "claude-code", None))
    return srv, memory


def test_a_stdio_claim_holds_admission_from_its_probe_through_its_commit(server, monkeypatch):
    srv, memory = server
    seen: dict[str, int] = {}
    monkeypatch.setattr(mcp_tools, "_backend_sleep_running",
                        lambda url, headers: seen.setdefault("probe", write_admission.holders(memory)) and False)
    real = agent_commits.commit_write

    def commit(memory_path, **kw):
        seen["commit"] = write_admission.holders(memory)
        return real(memory_path, **kw)

    monkeypatch.setattr(agent_commits, "commit_write", commit)
    out = srv.handle_write_claim("alpha-project", "uses", "sqlite-vec", None, None, None, None)
    assert out.startswith("Recorded")
    assert seen == {"probe": 1, "commit": 1}
    assert write_admission.holders(memory) == 0


def test_a_stdio_backlog_item_asks_sleep_inside_admission(server, monkeypatch):
    srv, memory = server
    seen = []
    monkeypatch.setattr(mcp_tools, "_backend_sleep_running",
                        lambda url, headers: seen.append(write_admission.holders(memory)) or True)
    ctx = mcp_tools.ToolContext(memory_path=lambda: memory, session_id="ses_2026-10-06_c0ffee00",
                                harness="claude-code")
    out = mcp_tools.add_backlog_item(ctx, "alpha-project", "An idea", "the reasoning")
    assert out == mcp_tools.BACKLOG_SLEEPING
    assert seen == [1]


def test_a_remote_write_answers_busy_inside_admission(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    seen = []
    try:
        runtime = RemoteRuntime(post=lambda p, d: {},
                                sleep_running=lambda: seen.append(write_admission.holders(memory)) or True)
        connector = catalog.Connector(id="ab12cd34", label="Phone", app="claude", scopes=catalog.DEFAULT_SCOPES,
                                      created_at="2026-09-01T00:00:00+00:00", last_client="claude-ai")
        assert runtime.call(connector, "cicada_save_episode", {"content": "x"}) == (BUSY_TEXT, "busy")
        assert seen == [1]
        assert write_admission.holders(memory) == 0
    finally:
        config.get_settings.cache_clear()


# --- The lint ------------------------------------------------------------------------------------------------------

#: The only modules that may read `sleep_cycle.is_writing` itself: its home, the admission that wraps it, and the
#: status route that serves it as `writing` (the stdio probe's answer — read inside the caller's own admission).
IS_WRITING_HOMES = {
    "api/services/sleep_cycle.py",
    "api/services/write_admission.py",
    "api/routers/sleep.py",
}

#: Where a stale answer is enough — nothing below writes a page on it.
PROBE_SITES = {
    "api/routers/recently_deleted.py": "Delete Now's and Delete All's early 409 before the background emptying starts "
                                       "(hard_delete.empty takes the admission itself, for its whole run)",
    "api/services/hard_delete.py": "the daily pass skips a turn while Sleep writes; the emptying it starts admits itself",
    "api/routers/maintenance.py": "the dedup sweep's and the long networked jobs' early 409s (each merge admits "
                                  "itself; enrich-links and verify-sites are disclosed), and the derived search index",
    "api/routers/embeddings.py": "the search model choice — a derived index, never a page",
    "api/routers/videos.py": "the video queue's lease judgement — the queue lives outside every bank",
    "api/services/video_queue.py": "the same lease judgement and the sync stamp",
    "api/routers/explore.py": "the explore queue's lease judgement (G166) — the queue lives outside every bank",
    "api/services/explore_queue.py": "the same lease judgement and the sync stamp",
    "api/services/inbox_service.py": "the early 409 before an answer's model call; the admitted write asks again",
    "api/services/paper_metadata.py": "a long networked run's stop check; its writes are left to the tail (disclosed)",
    "api/routers/inbox.py": "the one-time tidy's, its vetted apply's and the web-check sweep's early 409s (ruling 29; "
                            "2026-10-19/20); each "
                            "settle admits itself (`_settle_one`, `web_lookup._settle_admitted`)",
    "api/services/inbox_tend.py": "the tidy's stop check before each judge call; each settle admits itself and asks "
                                  "again (`_settle_one`)",
    "api/services/awake_read.py": "the early check before an embed or a quick read's model call (G207); the "
                                  "provisional record's write admits itself and asks again",
    "api/services/connectors/tier2.py": "a scheduled sync's early skip before its network fetch (ruling 47); the "
                                        "staging and its commit admit themselves and refuse while Sleep writes",
    "api/services/source_polls.py": "the feed, calendar and connector job's early skip before any fetch (G245); the "
                                    "ingest and its commit run inside run_admitted and refuse while Sleep writes",
    "api/services/harness_questions.py": "Cicada's own agent's early skip before it starts a session (ruling 84); the "
                                         "settle and the note each run inside run_admitted and refuse while Sleep writes",
    "api/services/capture_commit.py": "the capture commit's early skip (G132 51e1) before it takes any lock; its "
                                      "commit runs inside admitted() and asks again",
}


def _sources(word: str):
    """Every backend source that holds ``word``, parsed: a file without it cannot name it, and parsing all of them for
    each of these tests cost seconds before every push (`scripts/dev/pre-push`)."""
    for base in ("api", "mcp"):
        for path in sorted((ROOT / base).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if "/tests/" in rel or "/.venv/" in rel or rel.startswith("api/.venv"):
                continue
            text = path.read_text(encoding="utf-8")
            if word in text:
                yield rel, ast.parse(text, filename=rel)


def _attribute_uses(tree, name: str):
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == name:
            yield node
        elif isinstance(node, ast.ImportFrom) and any(a.name == name for a in node.names):
            yield node


def test_only_the_admission_reads_the_sleep_predicate():
    offenders = sorted({rel for rel, tree in _sources("is_writing")
                        if any(_attribute_uses(tree, "is_writing")) and rel not in IS_WRITING_HOMES})
    assert offenders == [], ("a writer must ask through write_admission.admitted()/shared() + holding(), "
                             f"held through its commit (G183): {offenders}")


def test_the_stale_probe_is_used_only_where_no_page_rides_on_it():
    sites = sorted({rel for rel, tree in _sources("probe")
                    if any(isinstance(n, ast.Attribute) and n.attr == "probe"
                           and isinstance(n.value, ast.Name) and n.value.id == "write_admission"
                           for n in ast.walk(tree))})
    assert sorted(set(sites) - set(PROBE_SITES)) == [], "a new probe site: use admitted() or add it here with why"
    assert sorted(set(PROBE_SITES) - set(sites)) == [], "a stale allowlist entry"


def test_the_lint_catches_a_bare_check():
    tree = ast.parse("from api.services import sleep_cycle\nif sleep_cycle.is_writing():\n    pass\n")
    assert any(_attribute_uses(tree, "is_writing"))


# --- Fix round 1, finding 4: a remote write admits, gates and writes ONE bank -----------------------------------------


def _two_banks(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    return _bank(a), _bank(b)


def _connector():
    return catalog.Connector(id="ab12cd34", label="Phone", app="claude", scopes=catalog.DEFAULT_SCOPES,
                             created_at="2026-09-01T00:00:00+00:00", last_client="claude-ai")


def test_a_remote_write_lands_in_the_bank_it_was_admitted_on(tmp_path, monkeypatch):
    import threading

    bank_a, bank_b = _two_banks(tmp_path)
    active = {"bank": bank_a}
    runtime = RemoteRuntime(memory_path=lambda: active["bank"], post=lambda p, d: {},
                            sleep_running=write_admission.holding)
    monkeypatch.setattr(mcp_tools, "_backend_sleep_running", lambda url, headers: False)
    result: dict = {}
    # Another remote write holds the runtime's write lock: this call is admitted and gated on A, then waits.
    runtime._write_lock.acquire()
    t = threading.Thread(target=lambda: result.update(out=runtime.call(
        _connector(), "cicada_add_backlog_item",
        {"project": "alpha-project", "title": "An idea", "description": "the reasoning"})))
    t.start()
    try:
        deadline = time.monotonic() + 10
        while write_admission.holders(bank_a) == 0:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        active["bank"] = bank_b                                   # the person switches banks meanwhile
        assert write_admission.wait_for_writers(bank_b, give_up_after=1) is True, "B has no holder: Sleep may open"
    finally:
        runtime._write_lock.release()
    t.join(10)
    assert result["out"][1] == "ok", result
    assert list((bank_a / "backlog").rglob("*.md")), "written where it was admitted"
    assert not (bank_b / "backlog").exists(), "never in the bank Sleep may have opened"


# --- Fix round 1, findings 3 and 8: a link save fetches outside admission and writes its page inside -----------------

from api.services import media_ingestor, sleep_cycle


@pytest.fixture
def save_spy(monkeypatch):
    seen: dict[str, list] = {"fetch": [], "write": []}
    bank_of: dict = {}

    async def enrich(url, client, from_bookmark_file=False):
        seen["fetch"].append(write_admission.holders(bank_of["bank"]))
        if bank_of.get("on_fetch"):
            bank_of["on_fetch"]()
        return media_ingestor.MediaMeta(title="Example page", description="", site="example.com", media_type="url")

    real = media_ingestor.write_media_entity

    def write_media_entity(*a, **k):
        seen["write"].append(write_admission.holders(bank_of["bank"]))
        return real(*a, **k)

    monkeypatch.setattr(media_ingestor, "enrich", enrich)
    monkeypatch.setattr(media_ingestor, "write_media_entity", write_media_entity)
    return seen, bank_of


def test_the_save_route_fetches_outside_admission_and_writes_inside(tmp_path, monkeypatch, save_spy):
    from fastapi.testclient import TestClient

    from api import main

    seen, bank_of = save_spy
    memory = bank_of["bank"] = _bank(tmp_path)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    try:
        resp = TestClient(main.app).post("/sources/save", json={"url": "https://example.com/a"})
    finally:
        config.get_settings.cache_clear()
    assert resp.status_code == 200, resp.text
    assert seen == {"fetch": [0], "write": [1]}


def test_a_remote_save_fetches_outside_admission_and_writes_inside(tmp_path, monkeypatch, save_spy):
    seen, bank_of = save_spy
    memory = bank_of["bank"] = _bank(tmp_path)
    runtime = RemoteRuntime(memory_path=lambda: memory, post=lambda p, d: {}, sleep_running=write_admission.holding)
    text, status = runtime.call(_connector(), "cicada_save_url", {"url": "https://example.com/a"})
    assert status == "ok", text
    assert seen == {"fetch": [0], "write": [1]}


def test_a_window_opening_during_a_remote_save_fetch_refuses_the_write(tmp_path, monkeypatch, save_spy):
    seen, bank_of = save_spy
    memory = bank_of["bank"] = _bank(tmp_path)
    state = {"writing": False}
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: state["writing"])

    def open_window():
        state["writing"] = True
        assert write_admission.wait_for_writers(memory, give_up_after=1) is True, "the fetch holds nothing"

    bank_of["on_fetch"] = open_window
    pages = sorted(p.name for p in (memory / "entities").iterdir())
    runtime = RemoteRuntime(memory_path=lambda: memory, post=lambda p, d: {}, sleep_running=write_admission.holding)
    assert runtime.call(_connector(), "cicada_save_url", {"url": "https://example.com/a"}) == (BUSY_TEXT, "busy")
    assert seen["write"] == [] and sorted(p.name for p in (memory / "entities").iterdir()) == pages


def test_a_stdio_save_with_the_backend_down_fetches_outside_admission_and_writes_inside(tmp_path, save_spy):
    seen, bank_of = save_spy
    memory = bank_of["bank"] = _bank(tmp_path)
    ctx = mcp_tools.ToolContext(memory_path=lambda: memory, session_id="ses_2026-10-06_c0ffee00",
                                harness="claude-code", backend_url="http://127.0.0.1:9")
    out = mcp_tools.save_url(ctx, "https://example.com/a", None)
    assert not out.startswith("Error"), out
    assert seen == {"fetch": [0], "write": [1]}


# --- Fix round 1, finding 8: the owner page and the reading ask's save are admitted page writers --------------------


def _client_on(memory, monkeypatch):
    from fastapi.testclient import TestClient

    from api import main

    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    return TestClient(main.app)


def test_the_owner_page_write_is_refused_inside_the_window(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: True)
    before = sorted(p.name for p in (memory / "entities").iterdir())
    try:
        resp = _client_on(memory, monkeypatch).put("/settings/owner", json={"name": "Alex Example"})
    finally:
        config.get_settings.cache_clear()
    assert resp.status_code == 409, resp.text
    assert sorted(p.name for p in (memory / "entities").iterdir()) == before


def test_the_owner_page_write_holds_admission_through_its_commit(tmp_path, monkeypatch):
    from api.services import git_service

    memory = _bank(tmp_path)
    seen = []
    real = git_service.commit_paths

    async def commit_paths(memory_path, message, paths):
        seen.append(write_admission.holders(memory))
        return await real(memory_path, message, paths)

    monkeypatch.setattr(git_service, "commit_paths", commit_paths)
    try:
        resp = _client_on(memory, monkeypatch).put("/settings/owner", json={"name": "Alex Example"})
    finally:
        config.get_settings.cache_clear()
    assert resp.status_code == 200, resp.text
    assert seen == [1]


def test_a_reading_ask_saves_its_link_inside_admission(tmp_path, monkeypatch):
    from api.services import reading_service

    memory = _bank(tmp_path)
    seen = []
    real = media_ingestor.write_media_entity
    monkeypatch.setattr(media_ingestor, "write_media_entity",
                        lambda *a, **k: seen.append(write_admission.holders(memory)) or real(*a, **k))
    monkeypatch.setattr(reading_service.reading_settings, "agent_enabled", lambda: True)
    from types import SimpleNamespace

    monkeypatch.setattr(reading_service.reading_hosts, "agent_may_read", lambda url, enabled: SimpleNamespace(
        ok=True, cls="open", reason="", host="example.com", host_class="open"))
    import asyncio

    out = asyncio.run(reading_service.ask(memory, "https://example.com/an-article"))
    assert out["saved"] is True
    assert seen == [1]


# --- Fix round 1, finding 8: the inventory — every route and tool that can write is classified -----------------------
#
# Absence of an `is_writing` reference proves nothing, so every non-GET backend route and every MCP tool is listed
# here with its class and why. An unlisted one fails; a stale entry fails; ADMITTED/HELD/PER_WRITE are checked in the
# code (a `write_admission.route` marker, or `run_admitted(` / `write_admission.shared(` in the named function).

ADMITTED = "admitted: holds the bank's admission through its commit, 409/refusal while Sleep holds the pages"
HELD = "held: holds admission through its commit, never refused (capture-shaped; its answer changes shape inside)"
PER_WRITE = "per-write: each write takes its own admission (no hold across a model call or fetch)"
PROBE = "probe: a stale early answer only — a long networked job; DISCLOSED in storage.md"
INTAKE = ("intake: creates NEW media pages and episodes in a batch with fetches interleaved, not admitted — a page "
          "written inside Sleep's window can ride a batch commit; DISCLOSED in storage.md (follow-up)")
CAPTURE = "capture: episodes and capture sidecars only (Awake, ungated by rail) — never an entity page"
REGISTRY = "registry: one bank file Sleep never reads or rewrites, committed alone"
OUTSIDE = "outside: writes nothing in the bank (settings, credentials, ledger, caches, the video queue)"
MARKED = ("marked: writes only outside every bank, at once even while Sleep runs — what Sleep reads of it in its "
          "window it re-checks against a marker the write stamps, so no hold is needed")
SLEEP = "sleep: Sleep's own controls"
BANKS = "banks: bank lifecycle — refused while a run is pinned to its bank"
NONE = "none: reads or computes; writes nothing"
DOOR = ("door: runs one MCP tool's own body for another of the person's machines (G181 phase 2) — each tool is "
        "classified in TOOLS below and takes its own admission there, as a stdio call would")

#: G213: the agent API — one remote tool per operation, through `RemoteRuntime.call`, which holds the bank's admission
#: for a write itself (shown by `test_a_remote_write_answers_busy_inside_admission`).
REMOTE = "remote: runs one remote tool through RemoteRuntime.call, which takes admission for a write itself"

ROUTES: dict[str, tuple[str, str | None]] = {
    "POST /ask": (OUTSIDE, None),   # the pages it read are counted in $CICADA_HOME/page-reads (ruling 70)
    "POST /capture/ask": (OUTSIDE, None),   # ruling 117: the same Ask, and the times this phone asked in $CICADA_HOME
    "POST /capture/find": (NONE, None),
    "POST /capture/pages/check": (NONE, None),
    "POST /inbox/{item_id}/resolve": (ADMITTED, "api.services.inbox_service.resolve"),
    "POST /sensitive/remove": (ADMITTED, None),   # G235: the person's Remove, run_admitted in the route itself
    "POST /agent-label-pages/archive": (ADMITTED, None),   # G264: the one-time sweep, run_admitted in the route
    # Ruling 48 (8): the catch-up chat's turn reads and calls the engine, writing nothing (its answer is applied
    # through /resolve above); its record is one source-keyed episode per session (capture-shaped, never a page).
    "POST /inbox/catchup/turn": (NONE, None),
    "POST /inbox/catchup/record": (CAPTURE, None),
    "POST /inbox/settled/{item_id}/undo": (ADMITTED, None),   # the web check's undo (owner ruling 2026-10-16)
    "POST /entities/{entity_id}/web-context": (ADMITTED, "api.services.web_context.deeper"),   # ruling 44
    # Ruling 29: the one-time tidy settles each question under its own admission, refused while Sleep holds the pages.
    "POST /inbox/tidy": (ADMITTED, "api.services.inbox_tend._settle_one"),
    "POST /inbox/silence": (OUTSIDE, None),   # ruling 105 amended: a switch in Cicada's home; the next Sleep settles
    "POST /inbox/{item_id}/opened": (OUTSIDE, None),   # an id and a day in Cicada's home (`question_seen`)
    # G272: the person's taps on a reminder from the phone, run_admitted by the route's decorator.
    "POST /reminders/{item_id}/done": (ADMITTED, None),
    "POST /reminders/{item_id}/drop": (ADMITTED, None),
    "POST /reminders/{item_id}/later": (ADMITTED, None),
    "POST /reminders/later/{save_id}/{action}": (ADMITTED, None),   # slice c: a tap on a weekly pick's save
    "POST /inbox/web-check": (ADMITTED, "api.services.web_lookup._settle_admitted"),   # the 2026-10-19 sweep
    # Owner rule 2026-10-20: the vetted apply of a coordinator's trace, each row settled under its own admission.
    "POST /inbox/tidy/apply": (ADMITTED, "api.services.inbox_tend._settle_one"),
    "POST /nudges/{nudge_id}/resolve": (ADMITTED, "api.services.inbox_service.resolve"),
    "POST /clarifications/{clarification_id}": (ADMITTED, "api.services.inbox_service.resolve"),
    "POST /entities/{entity_id}/read": (OUTSIDE, None),
    "POST /entities/{entity_id}/claims/{claim_id}/keep": (ADMITTED, None),   # ROR-129: "Keep this fact", `_admits(PAGE_BUSY)`; fact_keep commits alone
    "POST /entities/{entity_id}/picture": (ADMITTED, None),
    "POST /entities/{entity_id}/picture/initials": (ADMITTED, None),
    "POST /entities/{entity_id}/picture/pdf": (ADMITTED, None),
    "DELETE /entities/{entity_id}/picture": (ADMITTED, None),
    "PUT /entities/{entity_id}/decay": (ADMITTED, None),
    "POST /entities/{entity_id}/restore-correction": (ADMITTED, None),   # G104 slice 3: a corrected page put back
    "PUT /entities/{entity_id}/coordinates": (ADMITTED, None),
    "DELETE /entities/{entity_id}/coordinates": (ADMITTED, None),
    "POST /entities/{entity_id}/repos/observed": (OUTSIDE, None),
    "PATCH /entities/{entity_id}/repos": (ADMITTED, None),
    "POST /entities/{entity_id}/sources": (ADMITTED, None),
    "POST /entities/{entity_id}/sources/change": (ADMITTED, None),
    "DELETE /entities/{entity_id}/sources/{index}": (ADMITTED, None),
    "POST /entities/{entity_id}/edits": (ADMITTED, None),
    # G227 follow-up: merge, split and undo a join — each one admitted transaction (`page_joins`).
    "POST /entities/{entity_id}/merge": (ADMITTED, None),
    "POST /entities/{entity_id}/split": (ADMITTED, None),
    "POST /entities/{entity_id}/history/{commit_hash}/undo": (ADMITTED, None),
    # G245, the arrival join: "Not them" takes back the name Sleep joined, one admitted transaction (`page_joins`).
    "POST /entities/{entity_id}/arrival-join/undo": (ADMITTED, None),
    "POST /projects/{project_id}/milestones": (ADMITTED, None),
    "PATCH /projects/{project_id}/milestones/{slug}": (ADMITTED, None),
    "POST /projects/{project_id}/happenings": (ADMITTED, None),
    "POST /projects/{project_id}/threads/{claim_id}": (ADMITTED, None),
    "POST /projects/{project_id}/withdraw": (ADMITTED, None),
    # Ruling 45: the person's own projects, header, ties and influences.
    "POST /projects": (ADMITTED, None),
    "POST /projects/{project_id}/accept": (ADMITTED, None),
    "POST /projects/{project_id}/dismiss": (ADMITTED, None),
    "PATCH /projects/{project_id}": (ADMITTED, None),
    "POST /projects/{project_id}/conversations": (ADMITTED, None),
    "POST /projects/{project_id}/pages": (ADMITTED, None),
    "PUT /projects/{project_id}/calendars": (ADMITTED, None),   # ruling 119
    "POST /projects/{project_id}/influences": (ADMITTED, None),
    "POST /projects/{project_id}/influences/withdraw": (ADMITTED, None),
    "POST /projects/{project_id}/backlog": (ADMITTED, None),
    "POST /backlog/{project_id}/{item_id}/notes": (ADMITTED, None),
    "PATCH /backlog/{project_id}/{item_id}": (ADMITTED, None),
    "POST /projects/{project_id}/backlog/import": (ADMITTED, None),
    "POST /sleep/trigger": (SLEEP, None),
    "POST /sleep/run/end": (SLEEP, None),
    "POST /sleep/parked/retry": (SLEEP, None),
    "POST /sleep/cancel": (SLEEP, None),
    "POST /sleep/update/ask": (SLEEP, None),       # G294: an updater asks a reading run to stop between two steps
    "POST /sleep/update/done": (SLEEP, None),
    "PUT /sleep/run-options": (OUTSIDE, None),
    "DELETE /caffeinate/manual": (OUTSIDE, None),   # G243: $CICADA_HOME/keep_awake_manual.json, never a bank
    "POST /caffeinate/manual": (OUTSIDE, None),
    "PUT /caffeinate/manual": (OUTSIDE, None),
    "PUT /sleep/schedule": (OUTSIDE, None),
    "PUT /sleep/engine": (OUTSIDE, None),
    # Engine picker v2: re-reads one card's model list; writes only the model cache in $CICADA_HOME.
    "POST /sleep/engine/models/refresh": (OUTSIDE, None),
    # Ruling 45: a Claude export's projects make or match pages, inside their own admission.
    "POST /conversations/upload": (PER_WRITE, "api.services.provider_projects.after_import"),
    "POST /conversations/{conversation_id}/resume": (NONE, None),
    "POST /intake/sniff": (NONE, None),
    # Ruling 45: a Claude export's projects make or match pages, inside their own admission.
    "POST /intake/import": (PER_WRITE, "api.services.provider_projects.after_import"),
    # G254: another AI app's memory staged as one episode (capture-shaped, held, never refused); the preview reads.
    "POST /memory-import": (HELD, None),
    "DELETE /memory-import/{episode_id}": (HELD, None),
    "POST /memory-import/preview": (NONE, None),
    "PUT /agent-methods": (HELD, "api.services.skill_pages.ensure"),
    "POST /agent-methods/skills/{skill}/page": (HELD, "api.services.skill_pages.ensure"),
    "POST /skills/pages": (HELD, "api.services.skill_pages.sync"),   # a page for each skill the person has, one commit
    "POST /sources/save": (ADMITTED, "api.routers.sources._save_source"),   # G212: wrapped by its Idempotency-Key
    # G230: the person's link of a repository to a project (or a new project from it), and its commit, admitted.
    "POST /sources/github/repos/project": (ADMITTED, None),
    # G230: connecting by a code writes only the token outside every bank (`secrets.env`) and the account's install
    # state (`$CICADA_HOME/connectors`); never a page.
    "POST /sources/github/connect": (OUTSIDE, None),
    "POST /sources/github/connect/poll": (OUTSIDE, None),
    "POST /sources/github/connect/installation": (OUTSIDE, None),
    "DELETE /sources/github/connect": (NONE, None),
    "POST /sources/saved-why": (ADMITTED, None),       # G191: the answer on the link's episode, committed alone
    "POST /sources/site-save": (ADMITTED, None),       # G221: a save noticed inside a site, committed alone
    "POST /sources/site-unsave": (ADMITTED, None),     # G221: the off-the-list mark, committed alone
    # G221: one of the two routes above, by what the record holds; the admission is theirs.
    "POST /sources/site-change": (ADMITTED, "api.routers.sources.save_site_item"),
    # G221 (77e): the same two routes when Cicada holds the post; else held outside every bank (`site_later`).
    "POST /sources/site-words": (ADMITTED, "api.routers.sources.save_site_item"),
    "PUT /sources/saved-why": (ADMITTED, None),        # G191 v3: the person's edit of one answer, committed alone
    "POST /sources/save-folder-reason": (ADMITTED, None),   # G221: a folder's reason and its saves' readiness, committed alone
    "PUT /sources/save-folder-reason": (ADMITTED, None),
    "DELETE /sources/save-folder-reason": (ADMITTED, None),
    "POST /sources/bookmarks/remove": (ADMITTED, None),   # G191 v3: the page archived, the episode tombstoned
    "POST /sources/saves/remove": (ADMITTED, None),       # G245: the same for many, one admission
    "POST /sources/saves/restore": (ADMITTED, None),      # G245: its Undo
    "POST /sources/upload": (INTAKE, None),
    "POST /sources/rss": (INTAKE, None),
    "POST /sources/sync-bookmarks": (INTAKE, None),
    "POST /sources/sync-bookmarks/fresh": (NONE, None),   # G191 live: the early look parses and reads the index
    "POST /sources/saved-why/suggest": (NONE, None),
    "POST /saved/find": (NONE, None),                      # G260 S8: a read (a POST so the find never lands in a URL)
    "POST /sources/saved/tiles": (OUTSIDE, None),          # G260 S1: tiles kept in $CICADA_HOME/previews, no bank      # G191 v7: scores the reason bank, writes nothing
    "POST /sources/watch-history/sync": (CAPTURE, None),
    "POST /sources/spotify/listening/sync": (CAPTURE, None),  # G32: Spotify's Mac app's plays as listening days  # G71: Chrome's YouTube history as day episodes
    "POST /sources/sync-safari-tabs": (INTAKE, None),
    "POST /sources/feeds": (REGISTRY, None),
    "DELETE /sources/feeds": (REGISTRY, None),
    "POST /sources/poll-feeds": (INTAKE, None),
    "POST /sources/calendars": (REGISTRY, None),
    "DELETE /sources/calendars": (REGISTRY, None),
    "POST /sources/poll-calendars": (CAPTURE, None),
    "POST /sources/sync-notes": (CAPTURE, None),
    "POST /banks": (BANKS, None),
    "POST /banks/order": (BANKS, None),
    "POST /banks/{name}/activate": (BANKS, None),
    "POST /banks/{name}/duplicate": (BANKS, None),
    "POST /banks/{name}/rename": (BANKS, None),
    "DELETE /banks/{name}": (BANKS, None),
    "POST /banks/demo": (BANKS, None),
    "POST /banks/leave-demo": (BANKS, None),
    # Ruling 45: a Claude export's projects make or match pages, inside their own admission.
    "POST /banks/{name}/import": (PER_WRITE, "api.services.provider_projects.after_import"),
    "POST /banks/{name}/export": (OUTSIDE, None),     # ruling 111d: a file in $CICADA_HOME/exports, the bank only read
    # G279: the same for the person's other Mac; a file being opened waits in $CICADA_HOME/incoming, and only `use`
    # makes a memory of it (a new folder, then the switch) or hands it to the bring-in's plan.
    "POST /banks/{name}/export/for-my-mac": (OUTSIDE, None),
    "POST /banks/{name}/export/for-someone/look": (NONE, None),
    "POST /banks/{name}/export/for-someone": (OUTSIDE, None),   # and to whom, in $CICADA_HOME/given
    "POST /memory-files": (OUTSIDE, None),
    "POST /memory-files/{file_id}/open": (OUTSIDE, None),
    "POST /memory-files/{file_id}/use": (BANKS, None),
    "DELETE /memory-files/{file_id}": (OUTSIDE, None),
    "PUT /settings/owner": (ADMITTED, None),
    "PUT /settings/editors": (OUTSIDE, None),         # G198: $CICADA_HOME/editors.json, never the bank
    "PUT /settings/outbound": (OUTSIDE, None),        # G139: $CICADA_HOME/outbound.json, never the bank
    # Ruling 84 (2026-11-26): $CICADA_HOME/agent_folders.json, never the bank
    "PUT /settings/agent-folders": (OUTSIDE, None),
    "POST /settings/agent-folders": (OUTSIDE, None),
    "POST /settings/agent-folders/remove": (OUTSIDE, None),
    # G283: a switch file and the sealed store in $CICADA_HOME, never the bank
    "PUT /settings/training-record": (OUTSIDE, None),
    "DELETE /settings/training-record": (OUTSIDE, None),
    # G258: Settings → Storage. A snapshot and the app's totals in $CICADA_HOME; Clear empties caches outside the bank
    # and the word index, a derived file never tracked, removed under its own index lock.
    "POST /storage/refresh": (OUTSIDE, None),
    "POST /storage/clear": (OUTSIDE, None),
    "PUT /storage/app": (OUTSIDE, None),
    "POST /sources/folders": (ADMITTED, None),
    "POST /sources/keep-as-page": (ADMITTED, None),   # G246: the one stamp on a post's save, committed alone as the person
    "PUT /sources/folders/{folder_id}": (HELD, None),
    "DELETE /sources/folders/{folder_id}": (REGISTRY, None),
    "POST /sources/folders/{folder_id}/sync": (HELD, None),
    "POST /capture/agent-memory": (HELD, None),   # ruling 43: notes stage while Sleep runs, as a session does
    "POST /capture/source-edit": (HELD, None),   # G244: a few labels held, or frontmatter on episodes it names; never refused
    "PUT /capture/agent-memory/settings": (HELD, None),   # ruling 43: the source switch, its own commit
    "PUT /capture/local-source/wispr-flow/settings": (REGISTRY, None),
    "POST /capture/local-source/wispr-flow": (HELD, None),
    "POST /sources/calendar-local/sync": (CAPTURE, None),
    "POST /sources/reminders-local/sync": (CAPTURE, None),   # G219: the ticked lists' reminders, episodes only
    "POST /sources/apple-mail/sync": (CAPTURE, None),   # G155: the kept messages of the ticked Mail accounts, episodes only
    "POST /sources/apple-mail/screen": (NONE, None),   # G155: computes which messages are worth reading; writes nothing
    "POST /sources/tab-groups/sync": (CAPTURE, None),
    "POST /sources/contacts-local/sync": (ADMITTED, None),
    "POST /sources/linkedin-connections/preview": (NONE, None),   # reads pages, writes nothing, keeps nothing
    "POST /sources/linkedin-connections/import": (ADMITTED, None),
    # Review of #391/#393: the Contacts forget writes only `$CICADA_HOME/people/*`, at once, even while Sleep runs —
    # the app sends it once and a 409 would keep a disconnected address book's cards. It stamps a forget marker that
    # every Sleep read of the waiting set honours (Stage 2's index, Stage 5's seed, the rematch and its save back).
    "DELETE /sources/contacts-local/waiting": (MARKED, None),
    "POST /people/numbers/reveal": (NONE, None),   # ruling 55: reads the vault, a POST so a token stays out of a URL
    "PUT /people/numbers/switch": (OUTSIDE, None),
    "PUT /sources/chat-window": (OUTSIDE, None),    # ruling 96: $CICADA_HOME/chat_window_switch.json, never the bank
    "POST /people/numbers/new-vault": (OUTSIDE, None),
    # G154: the Contacts page's faces, outside every bank and read by no match; its forget is the same forget.
    "PUT /sources/contacts-local/book": (OUTSIDE, None),
    "DELETE /sources/contacts-local/book": (MARKED, None),
    # The LinkedIn forget is the person's click in a panel that shows a refusal in words: admitted, 409 while Sleep's
    # tail may be reading the kept export.
    "DELETE /sources/linkedin-connections": (ADMITTED, None),
    # Ruling 79 (b): the followed-accounts forget is the same shape — Sleep's tail may be reading the kept list.
    "DELETE /sources/follows/{site}": (ADMITTED, None),
    "POST /sources/messages/sync": (CAPTURE, None),            # G179: one ticked conversation's sittings
    "PUT /sources/messages/settings": (CAPTURE, None),         # G179: the registry file + a re-attributed sitting
    "POST /sources/messages/conversations": (NONE, None),      # G179: detection over names and counts, stores nothing
    "PUT /sources/catch-up": (OUTSIDE, None),                  # G229: the readers' catch-up, held in memory only
    "PUT /sources/messages/photos": (OUTSIDE, None),           # 2026-10-16: a chat's shared photo, a cache outside every bank
    # G179 (2026-10-28): WhatsApp and Telegram chats — the sittings and the tick registry, held through their commit.
    "POST /sources/whatsapp/sync": (HELD, None),
    "PUT /sources/whatsapp/settings": (HELD, None),
    "POST /sources/whatsapp/conversations": (NONE, None),      # the person's tick per listed chat, stores nothing
    "PUT /sources/telegram/settings": (HELD, None),
    # G251: the chats Cicada follows on the person's yes — the follow state and the ticks, committed as the person's.
    # G252: the person removes clones Cicada keeps for agents, in its own folder outside every bank.
    "DELETE /sources/github/clones": (OUTSIDE, None),
    # Owner 2026-12-01: an open decision asked or closed from a local process, committed alone, 409 while Sleep reads.
    "POST /decisions": (ADMITTED, None),
    "POST /decisions/{item_id}/close": (ADMITTED, None),
    # G253: the person's marks on a chat, one bank file, committed alone, 409 while Sleep reads.
    "POST /chats/{chat_id}": (ADMITTED, None),
    "DELETE /chats/{chat_id}": (ADMITTED, None),
    # Ruling 98: a Delete from anywhere, Restore and an agent's request confirmed commit in the bank; the preview reads;
    # a dismissed request writes only Recently Deleted's file and the tombstone, outside every bank.
    "POST /recently-deleted": (ADMITTED, None),
    "POST /recently-deleted/preview": (NONE, None),
    "POST /recently-deleted/{entry_id}/restore": (ADMITTED, None),
    "POST /recently-deleted/{entry_id}/confirm": (ADMITTED, None),
    "POST /recently-deleted/{entry_id}/dismiss": (OUTSIDE, None),
    # Ruling 98 (2): the hard delete runs in the background and holds admission (and the git writer lock) for its run.
    "POST /recently-deleted/{entry_id}/delete-now": (PER_WRITE, "api.services.hard_delete.empty"),
    "POST /recently-deleted/empty": (PER_WRITE, "api.services.hard_delete.empty"),               # ruling 97: commits the older version, then the delete
    "DELETE /sleep/episodes/{episode_id}": (ADMITTED, None),
    "DELETE /capture/mine/{episode_id}": (ADMITTED, None),
    "POST /sources/chat-follow/{key}/chat": (HELD, None),
    "POST /sources/chat-follow/{key}/unmatched": (HELD, None),
    "POST /sources/chat-follow/{key}/stop": (HELD, None),
    "POST /sources/chat-follow/{key}/earlier": (HELD, None),
    "POST /sources/chat-follow/{key}/extend": (HELD, None),
    "POST /sources/chat-follow/{key}/live": (HELD, None),
    "PUT /sources/chat-follow/allow-all": (HELD, None),            # a history ask reads in the background (per write)
    # Ruling 47a: the sign-in steps and the log-out write only the session file outside every bank.
    "POST /sources/telegram/qr": (OUTSIDE, None),         # owner 2026-10-29: the QR connect, the same session file
    "POST /sources/telegram/connect": (OUTSIDE, None),
    "POST /sources/telegram/code": (OUTSIDE, None),
    "POST /sources/telegram/password": (OUTSIDE, None),
    "POST /sources/telegram/disconnect": (OUTSIDE, None),
    "POST /capture/telegram": (INTAKE, None),
    "POST /capture/transcript": (CAPTURE, None),
    "POST /capture/turn": (CAPTURE, None),   # capture-everywhere: the same writer as the Stop hook
    # G233: a scanned ISBN — the episode only; its page is made by `book_jobs`' admitted apply, in the background.
    "POST /capture/isbn": (CAPTURE, None),
    # G39/G233: episodes staged (capture), then the pages inside admission; while Sleep holds them the answer says
    # `deferred` and the tail applies them — never refused.
    "POST /sources/apple-books/sync": (HELD, "api.services.book_jobs.apply_admitted"),
    "POST /sources/goodreads/import": (HELD, "api.services.book_jobs.apply_admitted"),
    "POST /sources/goodreads/waiting/choose": (HELD, "api.services.book_jobs.apply_admitted"),
    "PUT /sources/apple-books/settings": (REGISTRY, None),
    # 2026-11-08: the person's own Google Books key — `secrets.env` and a small state file in `$CICADA_HOME`, nothing in a bank.
    "PUT /sources/google-books": (OUTSIDE, None),
    "DELETE /sources/google-books": (OUTSIDE, None),
    # Ruling 61: covers kept outside every bank, each page's stamp by the same apply; a take-back inside admission.
    "POST /sources/apple-books/covers": (HELD, "api.services.book_jobs.apply_admitted"),
    "POST /entities/{entity_id}/book/not-this-book": (ADMITTED, None),   # ruling 71: takes back what a title match wrote
    "POST /entities/{entity_id}/book-status/undo": (HELD, "api.services.write_admission.run_admitted"),
    "POST /sources/goodreads/preview": (NONE, None),
    "POST /capture/note": (CAPTURE, None),   # G212: a note a device sent, staged like every source-keyed capture
    # G91 (ruling 38): a device's shared photo or file — its episode staged like a note, its bytes outside every bank.
    "POST /capture/file": (CAPTURE, None),
    "POST /capture/session": (CAPTURE, None),   # G181 phase 2: a session read on its own machine, the same writer
    # G218 activity traces: `trace_store` is the one writer of `$CICADA_HOME/traces/`, outside every bank.
    "PUT /sources/traces/settings": (OUTSIDE, None),
    "POST /sources/traces/on": (OUTSIDE, None),
    "POST /sources/traces/off": (OUTSIDE, None),
    "POST /sources/traces/pause": (OUTSIDE, None),
    "POST /sources/traces/frames": (OUTSIDE, None),
    "POST /sources/traces/forget": (OUTSIDE, None),
    "POST /sources/traces/wipe": (OUTSIDE, None),     # what was already promoted stays the bank's, untouched
    "POST /sources/traces/search": (NONE, None),      # a POST only so the words never reach an access log
    "POST /sources/traces/delete": (OUTSIDE, None),   # the person's pick from one day; what joined memory stays
    # Meaning index 2: an added recording's words and frames, in $CICADA_HOME/files only — Sleep never reads them
    # (G195), and their vectors are written later by the background refresher, never by the route.
    "POST /files/media": (OUTSIDE, None),
    "POST /files/voice-memos": (OUTSIDE, None),       # G43: the same store, keyed by the recording's own id
    "POST /files/{file_id}/frames": (OUTSIDE, None),
    "DELETE /files/{file_id}": (OUTSIDE, None),
    # ROR-117 / ruling 68: `Read it now` writes one page's two sections; refused before any engine call while Sleep holds
    # the pages, and the write itself inside run_admitted (the model call outside it).
    "POST /files/{file_id}/read": (ADMITTED, "api.services.media_read.read_now"),
    "POST /design/{ref_id}/read": (ADMITTED, "api.services.design_reading.read_now"),
    # 2026-10-28 "Remove from memory": closes the claims whose only evidence is a traces-day digest (and Undo reopens
    # them) — entity pages, so the bank's admission through the one commit, 409 while Sleep holds the pages.
    "POST /sources/traces/remove-from-memory": (ADMITTED, "api.services.trace_memory.remove"),
    "POST /sources/traces/remove-from-memory/undo": (ADMITTED, "api.services.trace_memory.undo"),
    # The spans go outside every bank; `trace_memory.promote` then writes EPISODES ONLY into the bank — watched days
    # and their month rollups through `watch_history.record` (the writer `/sources/watch-history/sync` uses), the
    # reading days and the day digest through `episode_staging.stage`, each under STAGE_LOCK + episode_lock — committed alone by
    # `commit_paths_for`. Awake capture never takes admission (write_admission's rail); pinned in test_trace_routes.
    "POST /sources/traces/sync": (CAPTURE, None),
    "POST /tools/call": (DOOR, None),
    "POST /v1/{op}": (REMOTE, None),
    "POST /agent-api/tokens": (OUTSIDE, None),
    "DELETE /agent-api/tokens/{token_id}": (OUTSIDE, None),
    "POST /devices/pairing": (OUTSIDE, None),
    "DELETE /devices/pairing/{pairing_id}": (OUTSIDE, None),
    "POST /pair": (OUTSIDE, None),
    "POST /door/keys": (OUTSIDE, None),
    "POST /door/hello": (OUTSIDE, None),
    # G279: a carrier; the request inside runs through this app and its own route's admission
    "POST /door/frames/{session}": (OUTSIDE, None),
    "POST /devices/me/presence-key": (OUTSIDE, None),   # ruling 111b: a phone's Face ID key, in $CICADA_HOME
    "POST /devices/me/key": (OUTSIDE, None),   # 2026-10-29: a device binds its own key, in $CICADA_HOME
    "POST /devices/me/report": (OUTSIDE, None),
    "POST /devices/setup/check": (OUTSIDE, None),   # 2026-11-30: a press kept as a time, or this server's own probe
    "PUT /devices/{device_id}/keys/{provider}": (OUTSIDE, None),   # 2026-11-30: held in memory for the computer
    "DELETE /devices/{device_id}/keys/{provider}": (OUTSIDE, None),
    "PUT /sync/keys-managed": (OUTSIDE, None),   # $CICADA_HOME/sync, never a bank
    "PUT /sync/jobs-allowed": (OUTSIDE, None),   # G252: $CICADA_HOME/sync, never a bank
    "PUT /devices/{device_id}/read": (OUTSIDE, None),   # ruling 89: the main machine's stop, $CICADA_HOME/sync
    "POST /devices/{device_id}/update": (OUTSIDE, None),   # 2026-11-30: a press kept as a time, in $CICADA_HOME/sync   # 2026-11-30: a device's version and counts, in $CICADA_HOME/sync
    "POST /devices/reach/serve": (OUTSIDE, None),
    "POST /devices/tailnet/on": (OUTSIDE, None),   # ruling 51g: the node's switch and sign-in, in $CICADA_HOME/tailnet
    "POST /devices/tailnet/off": (OUTSIDE, None),
    "PUT /devices/tailnet/hostname": (OUTSIDE, None),   # 2026-12-05: the preferred name, in $CICADA_HOME/tailnet
    "POST /devices/tailnet/logout": (OUTSIDE, None),   # 2026-10-29: the person's click runs one tailnet serve, no bank
    "POST /remote/funnel": (OUTSIDE, None),         # ruling 59: the person's click runs one funnel of the connector, no bank
    "POST /devices": (OUTSIDE, None),
    "DELETE /devices/{device_id}": (OUTSIDE, None),
    "PATCH /devices/{device_id}": (OUTSIDE, None),   # 2026-12-04: a device's name and picture (devices.db, this_machine.json), no bank
    # G132 phase 1: the publishing switch ($CICADA_HOME/sync/settings.json) and "publish from here" (the log's sidecar).
    # G282: the backup. Its state is $CICADA_HOME/backup; a restore makes a NEW memory beside the open one (a new
    # folder and its registry line), never a bank a run holds; the backup computer's store is outside every bank.
    "PUT /backup/place": (OUTSIDE, None),
    "POST /backup/now": (OUTSIDE, None),
    "POST /backup/restore": (OUTSIDE, None),
    "DELETE /backup/restore/{rid}": (OUTSIDE, None),
    "POST /backup/device/report": (OUTSIDE, None),
    "PUT /backup/device/restore/{rid}/part/{n}": (OUTSIDE, None),
    "POST /backup/device/restore/{rid}/done": (OUTSIDE, None),
    "POST /backup/device/restore/{rid}/failed": (OUTSIDE, None),
    "PUT /sync/publish": (OUTSIDE, None),
    "POST /sync/publish/from-here": (OUTSIDE, None),
    # G132 phase 1 B: this computer's copy — its `replica_of` and token ($CICADA_HOME), a restart of its own process,
    # and "copy again", which rewrites the copy itself (the follower's apply, under the bank's write lock).
    "PUT /sync/replica": (OUTSIDE, None),
    "DELETE /sync/replica": (OUTSIDE, None),
    "POST /sync/replica/restart": (OUTSIDE, None),
    "POST /sync/replica/recopy": (BANKS, None),
    # G132 phase 2: moving the home closes this computer to writes, parks Sleep, waits out the writers already admitted
    # (`write_admission.wait_for_writers`, Sleep's own wait) and commits the hand-off record alone; a take-over commits
    # it on a copy (the apply's exception). A device's announcement writes $CICADA_HOME's devices.db only.
    "POST /sync/home/move": (BANKS, None),
    "POST /sync/home/take-over": (BANKS, None),
    # G132 bring-in: a plan reads both banks and writes only $CICADA_HOME/merge; apply and undo run under the merge's
    # own window (`bring_in_apply`: Sleep parked, writers waited out, doors closed), then as admitted writers. The
    # source's routes seal, un-seal and mark its own bank (home_move's close; banks.yaml), never a page.
    "POST /sync/bring-in/plan": (OUTSIDE, None),
    "POST /sync/bring-in/{merge_id}/cancel": (OUTSIDE, None),
    "POST /sync/bring-in/{merge_id}/apply": (BANKS, None),
    "POST /sync/bring-in/{merge_id}/undo": (BANKS, None),
    "POST /sync/bring-in/kept/{name}/remove": (BANKS, None),
    "POST /sync/bring-in/source/seal": (BANKS, None),
    "POST /sync/bring-in/source/finish": (BANKS, None),
    "POST /sync/bring-in/source/restore": (BANKS, None),
    "POST /sync/devices/me": (OUTSIDE, None),
    "POST /sync/devices/me/keys": (OUTSIDE, None),
    "POST /sync/devices/me/jobs": (OUTSIDE, None),                    # G252: hands a computer its jobs, from memory
    "POST /sync/devices/me/jobs/{job_id}/result": (OUTSIDE, None),    # G252: a job's result, kept in memory   # 2026-11-30: hands a computer its key changes, from memory
    # G132 phase 3b: the relay setting, joining and pairing over it, enrolment and the app's LAN finds — every one in
    # $CICADA_HOME (the relay state, devices.db, the pairing codes, the discovered addresses), never the bank.
    "PUT /sync/relay": (OUTSIDE, None),
    "POST /sync/relay/join": (OUTSIDE, None),
    "POST /sync/relay/join/confirm": (OUTSIDE, None),
    "DELETE /sync/relay/join": (OUTSIDE, None),
    "POST /sync/enrol": (OUTSIDE, None),
    "POST /sync/discovered": (OUTSIDE, None),
    # Ruling 51f: the app's word that the network changed: route state in memory and routes.json, outside every bank.
    "POST /sync/network": (OUTSIDE, None),
    "POST /devices/pairing/relay": (OUTSIDE, None),
    "POST /devices/pairing/relay/{session_id}/confirm": (OUTSIDE, None),
    "DELETE /devices/pairing/relay/{session_id}": (OUTSIDE, None),
    "POST /capture/offered": (CAPTURE, None),   # an old home's set-aside episode, through the episode writer
    "POST /capture/hook-context": (OUTSIDE, None),   # G110: may refresh the continuity index in $CICADA_HOME; G272: a typed "remind me" is filed as capture is (no admission)
    "POST /capture/hook-embed": (NONE, None),        # G149: the recall process's vectors from the loaded model
    "PUT /sources/connectors/{connector_id}/credentials": (OUTSIDE, None),
    "DELETE /sources/connectors/{connector_id}/credentials": (OUTSIDE, None),
    "POST /sources/connectors/{connector_id}/authorize": (OUTSIDE, None),
    "POST /sources/connectors/{connector_id}/finish": (OUTSIDE, None),   # ruling 104: the token to secrets.env, as the callback
    "POST /sources/connectors/{connector_id}/client": (OUTSIDE, None),
    "PUT /sources/connectors/{connector_id}/scope": (OUTSIDE, None),
    "POST /sources/connectors/{connector_id}/sync": (INTAKE, None),
    # G245: the check's own writes are a list's check stamp (outside every bank) and, for a sign-in the person gave,
    # that connector's own sync — the route above, once per connector.
    "POST /sources/streams/check": (INTAKE, None),
    "POST /maintenance/dedup-sweep": (PER_WRITE, "api.services.dedup_sweep._merge_and_commit"),
    "POST /maintenance/enrich-links": (PROBE, None),
    "POST /maintenance/link-sources": (ADMITTED, None),
    # Speed 2026-10-29: the person's --apply of the watched-rows move (episodes and their rows files, one commit).
    "POST /maintenance/watched-rows": (ADMITTED, None),
    "POST /maintenance/verify-sites": (PROBE, None),
    # G61, ruling 26: the read runs before admission; the write and its commit (or the cadence / "asked") are admitted.
    "POST /entities/{entity_id}/sources/refresh": (ADMITTED, None),
    "POST /maintenance/search-index/rebuild": (OUTSIDE, None),
    "PUT /memory/decay-tuning": (ADMITTED, None),
    "POST /connections/{connection_id}/login": (OUTSIDE, None),
    "POST /connections/{connection_id}/logout": (OUTSIDE, None),
    "PUT /connections/{connection_id}/key": (OUTSIDE, None),
    "PUT /connections/sealed-keys": (OUTSIDE, None),   # G281: $CICADA_HOME/secrets.*, never the bank
    "POST /agent-requests": (OUTSIDE, None),   # G205: $CICADA_HOME/agent_requests, never the bank
    "DELETE /connections/{connection_id}/key": (OUTSIDE, None),
    "PUT /connections/{connection_id}/prefs": (OUTSIDE, None),
    "PUT /reading/settings": (OUTSIDE, None),
    "PUT /agents/browser": (OUTSIDE, None),
    "PUT /agents/harness": (OUTSIDE, None),    # G92: $CICADA_HOME/agent-harness.json and agents' skill folders, never the bank    # ROR-162: $CICADA_HOME/agent-browser.json, never the bank
    "POST /reading/asks": (ADMITTED, "api.services.reading_service.ask"),
    "DELETE /reading/asks/{url_hash}": (OUTSIDE, None),
    "PUT /remote/settings": (OUTSIDE, None),
    "POST /remote/connectors": (OUTSIDE, None),
    "POST /remote/connectors/{connector_id}/rotate": (OUTSIDE, None),
    "PATCH /remote/connectors/{connector_id}": (OUTSIDE, None),
    "DELETE /remote/connectors/{connector_id}": (OUTSIDE, None),
    "POST /remote/oauth/match": (OUTSIDE, None),
    "POST /remote/oauth/approve": (OUTSIDE, None),
    "POST /remote/oauth/requests/deny-all": (OUTSIDE, None),
    "POST /remote/oauth/requests/{ref}/deny": (OUTSIDE, None),
    "PUT /videos/queue/{key}": (OUTSIDE, None),
    "DELETE /videos/queue/{key}": (OUTSIDE, None),
    "POST /videos/queue/{key}/retry": (OUTSIDE, None),
    "POST /videos/run/handoff": (OUTSIDE, None),
    "POST /embeddings/choice": (OUTSIDE, None),
    "POST /embeddings/install": (OUTSIDE, None),
    "POST /design": (ADMITTED, None),                 # design taste: the reference and its screenshot, committed alone
    "DELETE /design/{ref_id}": (ADMITTED, None),
    "PUT /design/{ref_id}/entity": (ADMITTED, None),
    "PATCH /design/{ref_id}": (ADMITTED, None),          # the person's own words on a look   # a look onto a page: the record and both pages' sections
    "POST /design/search": (OUTSIDE, None),           # the derived index in $CICADA_HOME only
    # G260 S5: his groups of saves, `groups/` in the bank, one writer (`saved_groups`), committed alone as the person.
    "PUT /memory/rules/{rule_id}": (ADMITTED, None),      # G274: the person's line in `_preferences.md`
    "DELETE /memory/rules/{rule_id}": (ADMITTED, None),
    "POST /saved/groups": (ADMITTED, None),
    "PATCH /saved/groups/{group_id}": (ADMITTED, None),
    "POST /saved/groups/{group_id}/merge": (ADMITTED, None),
    "POST /saved/groups/{group_id}/split": (ADMITTED, None),
    "DELETE /saved/groups/{group_id}": (ADMITTED, None),
    "PUT /saved/groups/placements": (ADMITTED, None),
    "POST /saved/groups/undo": (ADMITTED, None),
    "POST /saved/groups/undo-sort": (ADMITTED, None),   # G260 S7: takes Sleep's newest sorting back
    "POST /saved/groups/suggestion/accept": (ADMITTED, None),
    "POST /saved/groups/suggestion/ask": (OUTSIDE, "G260 S6: sets the 'he asked' flag of Sleep's group suggestion, kept "
                                                   "outside the bank (`group_suggest`); no model runs here"),
    "POST /saved/groups/suggestion/dismiss": (OUTSIDE, "G260 S6: closes Sleep's pending group suggestion, kept outside "
                                                       "the bank (`group_suggest`)"),
    # G166 exploring: the queue file in $CICADA_HOME only; the bank is written by cicada_record_capture alone.
    "POST /explore/batches": (OUTSIDE, None),
    "POST /explore/stop": (OUTSIDE, None),
    "POST /export-requests/{vendor}": (OUTSIDE, None),
    "DELETE /export-requests/{vendor}": (OUTSIDE, None),
    "POST /explore/queue/{key}/retry": (OUTSIDE, None),
    "POST /explore/look": (OUTSIDE, None),            # looks v2: "Save its look" writes the queue file only
    # The Skills page (2026-10-15): the agents' own skill folders and $CICADA_HOME/skills only (skill_store).
    **{route: (OUTSIDE, None) for route in (
        "POST /skills/check", "POST /skills/preview", "POST /skills/install", "POST /skills/{name}/update",
        "POST /skills/update-all", "PUT /skills/{name}/agents/{agent}", "POST /skills/{name}/refresh",
        "DELETE /skills/{name}", "POST /skills/{name}/archive", "POST /skills/archived/restore",
        "POST /skills/drafts/{name}/publish", "DELETE /skills/drafts/{name}",
        "POST /skills/requests/{request_id}/dismiss", "POST /skills/onboarding", "PUT /skills/kinds")},
}

#: Every MCP tool (stdio and remote): the mcp_tools function it runs and its class.
TOOLS: dict[str, tuple[str, str | None]] = {
    "cicada_write_claim": (ADMITTED, "write_claim"),            # stdio: in-window write stays uncommitted (DECIDE)
    "cicada_retract_claim": (ADMITTED, "retract_claim"),
    "cicada_note_progress": (ADMITTED, "note_progress"),
    "cicada_add_source": (ADMITTED, "add_source"),
    "cicada_change_source": (ADMITTED, "change_source"),
    "cicada_record_check": (ADMITTED, "record_check"),
    "cicada_record_read": (ADMITTED, "record_read"),
    "cicada_record_watch": (ADMITTED, "record_watch"),
    "cicada_add_backlog_item": (ADMITTED, "add_backlog_item"),
    "cicada_create_project": (ADMITTED, "create_project"),          # ruling 45: the page, committed alone
    "cicada_link_conversation": (ADMITTED, "link_conversation"),
    "cicada_link_entity": (ADMITTED, "link_entity"),
    "cicada_add_influence": (ADMITTED, "add_influence"),
    "cicada_add_backlog_note": (ADMITTED, "add_backlog_note"),
    "cicada_save_design": (ADMITTED, "save_design"),
    "cicada_edit_page": (ADMITTED, "_edit_page_locked"),        # G198: the page or the proposal, committed alone
    "cicada_merge_pages": (ADMITTED, "_join_locked"),           # G227 follow-up: the join or the proposal, alone
    "cicada_split_page": (ADMITTED, "_join_locked"),
    "cicada_undo_join": (ADMITTED, "_join_locked"),
    "cicada_add_book": (ADMITTED, None),                        # the staged episode is Awake; the page applies inside book_jobs.apply_admitted
    "cicada_save_url": (ADMITTED, "save_url"),                  # backend up: POST /sources/save admits itself
    "cicada_resolve_inbox": (ADMITTED, None),                   # posts to /inbox/{id}/resolve, which admits
    "cicada_save_episode": (CAPTURE, None),
    "cicada_capture_turns": (CAPTURE, None),                    # ruling 57: the hook's writer, no commit, no Sleep gate
    "cicada_mark_processed": (CAPTURE, None),                   # an episode's cursor, revision-checked (A01)
    "cicada_video_claim": (OUTSIDE, None),
    # G166 exploring: the claim and the start touch only the queue file outside the bank; the record writes the
    # capture and its thumbnail, committed alone, inside its own shared() hold.
    "cicada_explore_claim": (OUTSIDE, None),
    "cicada_explore_start": (OUTSIDE, None),
    "cicada_record_capture": (ADMITTED, "record_capture"),
    # G61, ruling 26: the claim touches only the lease file outside the bank; the record writes the page, committed alone.
    "cicada_refresh_claim": (OUTSIDE, None),
    "cicada_record_refresh": (ADMITTED, "record_refresh"),
    # G71 (2026-10-16): Watch later saves media pages, history writes day episodes — committed alone, in one hold.
    "cicada_record_youtube_list": (ADMITTED, "record_youtube_list"),
    # G206 (2026-10-22): saved posts become media pages and their episodes — committed alone, in one hold.
    "cicada_record_saved_list": (ADMITTED, "record_saved_list"),
    # G89 (2026-11-04): Substack saves, reading days and followed feeds — committed alone, in one hold.
    "cicada_record_substack_list": (ADMITTED, "record_substack_list"),
    # 2026-10-16: one person's LinkedIn profile — an episode and their page, committed alone, in one hold.
    "cicada_record_profile": (ADMITTED, "record_profile"),
    # G110: reads the bank's transcript episodes only (projection + paging); its metadata index and session registry
    # live in $CICADA_HOME/continuity, outside every bank — a reader, never a bank write.
    "cicada_continue": (NONE, None),
    # Design taste: reads the board; may embed into its derived index in $CICADA_HOME — never a bank write.
    "cicada_design_search": (NONE, None),
    "cicada_find_saved": (NONE, None),
    # The Skills page: agent folders and $CICADA_HOME/skills only — never a bank write.
    "cicada_skills": (NONE, None),
    "cicada_propose_skill": (OUTSIDE, None),
    "cicada_create_skill": (OUTSIDE, None),
    "cicada_export_requests": (OUTSIDE, None),
    # G251: one chat-follow question in the inbox and the follow state, committed alone, in one hold.
    "cicada_follow_chat": (ADMITTED, "follow_chat"),
    # Ruling 98 (D): a delete request outside the bank and a mask of waiting conversations, committed alone, in one hold.
    "cicada_forget": (ADMITTED, "forget"),
    # Owner 2026-12-01: one decision question in the inbox (or its close), committed alone, in one hold.
    "cicada_ask_decision": (ADMITTED, "ask_decision"),
    # G272: one reminder file, committed alone, in one hold (the hook's own item is capture-shaped: hook-context).
    "cicada_remind": (ADMITTED, "remind"),
    # G252: reads the person's GitHub; writes only its access log outside every bank (and a renewed token, the backend's).
    "cicada_github": (OUTSIDE, None),
    **{t: (NONE, None) for t in (
        "cicada_handshake", "cicada_recall", "cicada_recall_detail", "cicada_open_hub", "cicada_get_perspective",
        "cicada_check_nudges", "cicada_timeline", "cicada_project", "cicada_sources", "cicada_ask",
        "cicada_backlog", "cicada_reading_queue", "cicada_video_queue", "cicada_pending", "cicada_repo_context",
        "cicada_explore_queue", "cicada_site_map", "cicada_linkedin_connections", "cicada_search_conversations",
        "cicada_reminders")},
}

#: `write_admission.holding()` is the in-hold question: each site and what holds the bank around it.
HOLDING_SITES = {
    "api/services/hard_delete.py": "empty(): the hard delete holds the admission shared, the page lock and the git "
                                   "writer lock for its whole run (history rewrite, prune, stores, publish), refused "
                                   "while Sleep holds the pages",
    "api/services/state_dictionary.py": "refresh_admitted(): the `_state.md` refresh after the undo routes, the inbox "
                                        "tidy and the web sweep — inside its own run_admitted() transaction, skipped "
                                        "while Sleep holds the pages (GET /state's pattern)",
    "api/services/media_read.py": "read_now(): the person's click is refused before any engine call while Sleep holds "
                                  "the pages; the write itself is inside run_admitted()",
    "api/services/design_reading.py": "read_now(): the person's click on a look is refused before any engine call while "
                                      "Sleep holds the pages; the write itself is inside run_admitted()",
    "api/routers/maintenance.py": "the sweep's may_write: asked inside each merge's own hold (and, stale, before a "
                                  "judge call, where nothing is written)",
    "api/routers/local_sources.py": "folder update/sync and Wispr Flow: inside their route()'s hold",
    "api/services/skill_pages.py": "inside ensure()'s run_admitted",
    "api/remote/runtime.py": "the remote gate: inside call()'s hold or a self-admitted tool's own",
    "api/services/tool_door.py": "a door call's Sleep probe: asked by the tool bodies inside their own shared() hold "
                                 "(_holding_pages), where a stdio call asks the backend",
    "api/routers/state.py": "GET /state's cursor refresh: inside its run_admitted",
    "api/services/claim_recovery.py": "apply(): asked inside its own shared() hold, before the page lock and its commit",
    "api/services/coexist_reopen.py": "apply(): asked inside its own shared() hold, before the page lock and its commit",
    "api/services/past_roles_repair.py": "apply(): asked inside its own shared() hold, before the page lock and its "
                                         "commit (coexist_reopen's order)",
    "api/services/provider_projects.py": "after_import(): a Claude export's projects, asked inside its own shared() "
                                         "hold before the page lock and the commit; deferred while Sleep writes",
}


def _routes():
    from fastapi.routing import APIRoute

    from api import main

    for r in main.app.routes:
        if isinstance(r, APIRoute):
            for m in sorted(r.methods - {"GET", "HEAD", "OPTIONS"}):
                yield f"{m} {r.path}", r.endpoint


def _src(fn) -> str:
    import inspect

    return inspect.getsource(inspect.unwrap(fn))


def _resolve(dotted: str):
    import importlib

    module, _, name = dotted.rpartition(".")
    return getattr(importlib.import_module(module), name)


def test_every_writing_route_is_classified():
    found = dict(_routes())
    assert sorted(set(found) - set(ROUTES)) == [], "an unclassified route: add it to ROUTES with its class"
    assert sorted(set(ROUTES) - set(found)) == [], "a stale ROUTES entry"


@pytest.mark.parametrize("route", sorted(k for k, (c, _) in ROUTES.items() if c in (ADMITTED, HELD, PER_WRITE)))
def test_an_admitted_route_takes_admission_in_its_code(route):
    endpoint = dict(_routes())[route]
    cls, via = ROUTES[route]
    marker = getattr(endpoint, "__write_admission__", None)
    if marker is not None:
        assert marker == ("admitted" if cls == ADMITTED else "held"), (route, marker)
        return
    src = _src(_resolve(via)) if via else _src(endpoint)
    needle = "write_admission.shared(" if cls == PER_WRITE else "run_admitted("
    assert needle in src, f"{route} is classified {cls.split(':')[0]} but its code takes no admission"
    if cls == ADMITTED and "run_admitted(" in src:
        assert "refuse=" in src, f"{route} is classified admitted but never refuses"


def test_a_probe_route_says_so_in_its_code():
    for route, (cls, _) in ROUTES.items():
        if cls == PROBE:
            assert "write_admission.probe()" in _src(dict(_routes())[route]), route


def test_every_mcp_tool_is_classified_and_admitted_tools_take_admission():
    server = (ROOT / "mcp" / "server.py").read_text()
    import re

    names = set(re.findall(r'"(cicada_[a-z_]+)"', server))
    assert sorted(names - set(TOOLS)) == [], "an unclassified MCP tool"
    assert sorted(set(TOOLS) - names) == [], "a stale TOOLS entry"
    for tool, (cls, fn_name) in TOOLS.items():
        if cls in (ADMITTED, HELD) and fn_name:
            src = _src(getattr(mcp_tools, fn_name))
            assert "@_holding_pages" in src or "write_admission.shared(" in src, f"{tool}: no admission in its code"


def test_holding_is_asked_only_where_a_hold_is_taken():
    sites = sorted({rel for rel, tree in _sources("holding")
                    if any(isinstance(n, ast.Attribute) and n.attr == "holding"
                           and isinstance(n.value, ast.Name) and n.value.id == "write_admission"
                           for n in ast.walk(tree))})
    assert sorted(set(sites) - set(HOLDING_SITES)) == [], "a new holding() site: say what holds the bank there"
    assert sorted(set(HOLDING_SITES) - set(sites)) == [], "a stale HOLDING_SITES entry"


# --- Fix round 2, finding 5: a single link save never writes a page inside an open window ---------------------------


def test_a_save_whose_window_opened_during_its_fetch_is_refused_with_nothing_written(tmp_path, monkeypatch, save_spy):
    seen, bank_of = save_spy
    memory = bank_of["bank"] = _bank(tmp_path)
    state = {"writing": False}
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: state["writing"])

    def open_window():
        state["writing"] = True
        assert write_admission.wait_for_writers(memory, give_up_after=1) is True

    bank_of["on_fetch"] = open_window
    pages = sorted(p.name for p in (memory / "entities").iterdir())
    try:
        resp = _client_on(memory, monkeypatch).post("/sources/save", json={"url": "https://example.com/a"})
    finally:
        config.get_settings.cache_clear()
    assert resp.status_code == 409, resp.text
    assert seen["write"] == [] and sorted(p.name for p in (memory / "entities").iterdir()) == pages
    assert not (memory / "sources" / "url_index.json").exists()


def test_a_reading_ask_inside_the_window_saves_nothing(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from api.services import reading_service

    memory = _bank(tmp_path)
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: True)
    monkeypatch.setattr(reading_service.reading_settings, "agent_enabled", lambda: True)
    monkeypatch.setattr(reading_service.reading_hosts, "agent_may_read", lambda url, enabled: SimpleNamespace(
        ok=True, cls="open", reason="", host="example.com", host_class="open"))
    pages = sorted(p.name for p in (memory / "entities").iterdir())
    import asyncio

    with pytest.raises(reading_service.AskRefused) as err:
        asyncio.run(reading_service.ask(memory, "https://example.com/an-article"))
    assert err.value.status == 409
    assert sorted(p.name for p in (memory / "entities").iterdir()) == pages


def test_a_stdio_save_the_backend_refused_is_not_written_directly(tmp_path, monkeypatch, save_spy):
    import io
    import urllib.error
    import urllib.request

    seen, bank_of = save_spy
    memory = bank_of["bank"] = _bank(tmp_path)

    def refuse(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 409, "Conflict", {},
                                     io.BytesIO(b'{"detail": "Sleep is updating your memory"}'))

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    ctx = mcp_tools.ToolContext(memory_path=lambda: memory, session_id="ses_2026-10-06_c0ffee00",
                                harness="claude-code", backend_url="http://127.0.0.1:9")
    out = mcp_tools.save_url(ctx, "https://example.com/a", None)
    assert "Sleep" in out and not out.startswith("Saved")
    assert seen == {"fetch": [], "write": []}, "no fallback write behind the backend's refusal"


# --- Fix round 2, finding 6: GET routes that write are inventoried too; GET /state refreshes only when admitted -----

#: A GET whose code names a write (the pattern below) is listed here with its class. A new one fails until classified.
GET_WRITE_PATTERN = r"commit|markdown_parser\.write|\.save\(|save_|write_|ensure_fresh|record\(|\.write\(|unlink|mkdir"
GET_ROUTES: dict[str, tuple[str, str]] = {
    "GET /settings/training-record": (NONE, "G283: counts and sizes of the sealed store in $CICADA_HOME; writes nothing"),
    "GET /agents/harness": (NONE, "G92: names `set_choice` and `_store` in its module only — reads the person's two "
                                  "choices, the catalog and uv's versions; writes nothing"),
    "GET /state": (HELD, "refreshes and commits _state.md (a cursor) inside admission; skipped while Sleep holds "
                         "the pages — the tail refreshes it then"),
    "GET /inbox": (NONE, "names a commit in a comment only"),
    "GET /sources/github/access": (NONE, "G252: names `github_clones` — lists the clones Cicada keeps for agents, "
                                         "outside every bank; writes nothing"),
    "GET /sources": (NONE, "G221: names `save_folders` — reads each save's folders and their reasons"),
    "GET /capture/save-options": (NONE, "G191: a paired phone's read of the save sheet's choices (the reasons and "
                                        "`save_taste`'s chips); the phone keeps them, this route writes nothing"),
    "GET /saved/groups/of/{save_id}": (NONE, "G260 S5: reads one save's group from `saved_groups.placements`; "
                                             "writes nothing"),
    "GET /sources/save-folders": (NONE, "G221: reads a site's folders and their reasons; writes nothing"),
    "GET /saved/items": (NONE, "G291: names `save_accounts` for the ETag; reads which account each save came from"),
    "GET /sources/channels/{channel_id}/items": (NONE, "G291: names `save_accounts` for the ETag; writes nothing"),
    "GET /sources/accounts/picture": (NONE, "G291: serves an account's picture kept outside every bank; writes nothing"),
    "GET /sleep/kept": (NONE, "ruling 80: names `history_index.save_state` — reads a save's state from the cached header"),
    "GET /entities/{entity_id}/history": (NONE, "reads commits"),
    "GET /entities/{entity_id}/history/{commit_hash}/diff": (NONE, "reads a commit"),
    "GET /entities/{entity_id}/blame": (NONE, "reads commits (G198: git blame and the commits' trailers)"),
    "GET /entities/{entity_id}/provenance": (NONE, "reads commits"),
    "GET /contributors/commits": (NONE, "reads commits"),
    "GET /contributors/calendar": (NONE, "reads commits"),
    "GET /contributors/top-entities": (NONE, "reads commits"),
    "GET /sleep/history/{commit}": (NONE, "reads a commit"),
    "GET /sleep/history/{commit}/items": (NONE, "reads a commit's file list and the bank's names"),
    "GET /sleep/runs/{drain_id}/items": (OUTSIDE, "reads its batch commits' file lists and the bank's names; remembers each commit's classification outside every bank (`commit_changes`, derived and disposable)"),
    "GET /sleep/runs/{drain_id}/pages/{entity_id}/change": (OUTSIDE, "reads two versions of a page from git; the same remembered classification outside every bank"),
    "GET /sleep/history/{commit}/pages/{entity_id}/change": (OUTSIDE, "reads two versions of a page from git; the same remembered classification outside every bank"),
    "GET /handshake": (OUTSIDE, "the telemetry ledger row (outside every bank) and the primer cache"),
    "GET /banks/{name}/export": (OUTSIDE, "a temporary archive outside the bank, removed after it is sent"),
    "GET /sources/folders": (NONE, "builds response records"),
    "GET /maintenance/search-index": (OUTSIDE, "the derived search index (never tracked, never a page)"),
    "GET /sync/pack": (OUTSIDE, "G132: a temporary bundle outside the bank, removed after it is sent (git reads only)"),
}


def test_every_get_route_that_names_a_write_is_classified():
    import re

    from fastapi.routing import APIRoute

    from api import main

    flagged = {f"GET {r.path}" for r in main.app.routes
               if isinstance(r, APIRoute) and "GET" in r.methods
               and re.search(GET_WRITE_PATTERN, _src(r.endpoint))}
    assert sorted(flagged - set(GET_ROUTES)) == [], "a GET that names a write: classify it in GET_ROUTES"
    assert sorted(set(GET_ROUTES) - flagged) == [], "a stale GET_ROUTES entry"
    for route, (cls, _why) in GET_ROUTES.items():
        if cls in (ADMITTED, HELD):
            endpoint = next(r.endpoint for r in main.app.routes
                            if isinstance(r, APIRoute) and f"GET {r.path}" == route)
            assert "run_admitted(" in _src(endpoint), route


def _state_client(tmp_path, monkeypatch):
    from api.services import state_dictionary

    memory = _bank(tmp_path)
    calls: list[int] = []
    real = state_dictionary.refresh_and_commit

    async def refresh_and_commit(memory_path, settings=None, **kw):
        calls.append(write_admission.holders(memory))
        return await real(memory_path, settings, **kw)

    monkeypatch.setattr(state_dictionary, "refresh_and_commit", refresh_and_commit)
    return memory, calls, _client_on(memory, monkeypatch)


def test_get_state_refreshes_inside_admission(tmp_path, monkeypatch):
    memory, calls, client = _state_client(tmp_path, monkeypatch)
    try:
        resp = client.get("/state")
    finally:
        config.get_settings.cache_clear()
    assert resp.status_code == 200, resp.text
    assert calls == [1], "the refresh and its commit hold the bank's admission"


def test_get_state_inside_the_window_serves_the_file_and_writes_nothing(tmp_path, monkeypatch):
    memory, calls, client = _state_client(tmp_path, monkeypatch)
    try:
        assert client.get("/state").status_code == 200       # writes and commits _state.md
        head = subprocess.run(["git", "-C", str(memory), "rev-parse", "HEAD"], capture_output=True,
                                            text=True).stdout
        monkeypatch.setattr(sleep_cycle, "is_writing", lambda: True)
        resp = client.get("/state?refresh=true")
    finally:
        config.get_settings.cache_clear()
    assert resp.status_code == 200, resp.text
    assert calls == [1], "no refresh while Sleep holds the pages"
    assert subprocess.run(["git", "-C", str(memory), "rev-parse", "HEAD"], capture_output=True,
                                        text=True).stdout == head


def test_refresh_admitted_holds_admission_and_skips_while_sleep_holds_the_pages(tmp_path, monkeypatch):
    """The undo routes, the inbox tidy and the web sweep refresh `_state.md` through this one door."""
    import asyncio

    from api.services import state_dictionary

    memory = _bank(tmp_path)
    seen: list[int] = []

    async def refresh_and_commit(memory_path, settings=None, **_kw):
        seen.append(write_admission.holders(memory))
        return {"written": False}

    monkeypatch.setattr(state_dictionary, "refresh_and_commit", refresh_and_commit)
    assert asyncio.run(state_dictionary.refresh_admitted(memory, None)) == {"written": False}
    assert seen == [1], "inside the bank's admission"
    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: True)
    assert asyncio.run(state_dictionary.refresh_admitted(memory, None)) is None
    assert seen == [1], "skipped while Sleep holds the pages — it would ride Sleep's batch commit"

    async def boom(*_a, **_kw):
        raise RuntimeError("projection failed")

    monkeypatch.setattr(sleep_cycle, "is_writing", lambda: False)
    monkeypatch.setattr(state_dictionary, "refresh_and_commit", boom)
    assert asyncio.run(state_dictionary.refresh_admitted(memory, None)) is None, "never fails the write before it"


#: Every module that calls `state_dictionary.refresh_and_commit` directly, and why that call cannot ride Sleep's batch
#: commit. Any other writer refreshes through `state_dictionary.refresh_admitted`.
REFRESH_AND_COMMIT_CALLERS = {
    "api/services/state_dictionary.py": "its own definition and `refresh_admitted`",
    "api/services/sleep_cycle.py": "Sleep's tail: Sleep itself, under its own git lock",
    "api/routers/state.py": "GET /state: inside run_admitted, skipped while write_admission.holding()",
    "api/services/inbox_service.py": "resolve(): inside the resolution's run_admitted, never when Sleep is the actor",
}


def test_every_state_refresh_outside_sleep_is_admitted():
    """Review of #360: the undo routes and the tidy refreshed `_state.md` outside admission."""
    found = set()
    for path in sorted((ROOT / "api").rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if "/tests/" in rel or "/.venv/" in rel:
            continue
        if "refresh_and_commit(" in path.read_text(encoding="utf-8"):
            found.add(rel)
    assert sorted(found - set(REFRESH_AND_COMMIT_CALLERS)) == [], \
        "a direct refresh_and_commit caller: use state_dictionary.refresh_admitted, or classify it here"
    assert sorted(set(REFRESH_AND_COMMIT_CALLERS) - found) == [], "a stale REFRESH_AND_COMMIT_CALLERS entry"
    for route in ("undo_settled", "_undo_sleep_settle"):
        from api.routers import inbox

        assert "refresh_admitted(" in _src(getattr(inbox, route)), route


# --- G98/G115: the one-shot bank migrations (boot and every bank activation) -----------------------------------------

#: Not routes, but writers: what `bank_migrations.run_bank_migrations` runs at boot and on `POST /banks/{name}/activate`.
MIGRATION = ("migration: a one-shot, marker-guarded rewrite at boot or bank activation, not admitted — activation is "
             "refused only during a person-started drain, so a plain or scheduled cycle can overlap it (disclosed)")
MIGRATIONS: dict[str, tuple[str, str | None]] = {
    "dedup_normalization_items": (ADMITTED, "api.services.inbox_migration._dedup_normalization_locked"),
    "migrate_to_inbox": (MIGRATION, None),
    "dedup_open_items": (MIGRATION, None),
    "dedup_decay_items": (MIGRATION, None),
    "backfill_decay_classes": (MIGRATION, None),
    "backfill_decay_watermarks": (MIGRATION, None),
    "backfill_export_origins": (MIGRATION, None),
    "repair_paper_contexts": (MIGRATION, None),
    "rewrite_placeholder_summaries": (MIGRATION, None),
    "repair_paper_claim_text": (MIGRATION, None),
    # G203: writes only the bank's `.git/config` (a missing user.name / user.email), under the bank's git lock, never a page
    "git_service.ensure_commit_identity_sync": (MIGRATION, None),
    # the paused run's sidecar and its re-armed job live outside every bank
    "sleep_paused.recover_after_restart": (OUTSIDE, None),
    "sleep_autocontinue.rearm_after_restart": (OUTSIDE, None),
}


def _migration_calls() -> set[str]:
    import inspect

    from api.services import bank_migrations

    out = set()
    for node in ast.walk(ast.parse(inspect.getsource(bank_migrations.run_bank_migrations))):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id != "Path":
                out.add(f.id)
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id != "logger":
                out.add(f"{f.value.id}.{f.attr}")
    return out


def test_every_bank_migration_is_classified():
    found = _migration_calls()
    assert sorted(found - set(MIGRATIONS)) == [], "an unclassified bank migration: add it to MIGRATIONS with its class"
    assert sorted(set(MIGRATIONS) - found) == [], "a stale MIGRATIONS entry"


@pytest.mark.parametrize("name", sorted(k for k, (c, _) in MIGRATIONS.items() if c == ADMITTED))
def test_an_admitted_migration_takes_admission_in_its_code(name):
    _cls, via = MIGRATIONS[name]
    src = _src(_resolve(via))
    assert "write_admission.admitted(" in src, f"{name} is classified admitted but its code takes no admission"
    assert "SleepHolding" in src, f"{name} is classified admitted but never defers when Sleep holds the pages"
