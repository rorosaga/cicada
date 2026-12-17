"""G117 — the demo bank is deterministic and exercises every read path a
fresh viewer's first click touches. No LLM, no network: pure file + git I/O.
"""
from __future__ import annotations

import pytest
import re

from _demo_scenario import T, build, d, day_one, demo
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, claim_contexts, demo_showcase, markdown_parser
from api.services.claims import parse_claims

_URL = re.compile(r"https?://[^\s)\"'>\]]+")


def _client(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("CICADA_MEMORY_ROOT", str(root))
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CICADA_API_AUTH", "off")
    config.get_settings.cache_clear()
    bank_index.invalidate()
    return TestClient(main.app), root


@pytest.mark.slow
def test_populate_writes_the_expected_counts(tmp_path):
    bank_dir = demo(tmp_path, index=False, showcase=True, today=None)   # `populate` with every step, on the real day
    assert len(list((bank_dir / "entities").glob("*.md"))) >= 60
    assert len(list((bank_dir / "episodes").glob("*.md"))) >= 40
    # PJ-6: the quiet camera thread's follow-up (spec §12), deliberately; then round 4's showcase adds the three kinds
    # DS-2 found missing (R-DI21): a divergence and a normalization (G191 v4: the bookmark removal question is retired —
    # a bookmark that left the browser is a status on the seen-set, never a question).
    assert len(list((bank_dir / "inbox").glob("inbox-*.md"))) == 9
    assert (bank_dir / "entities" / "bob-example.md").exists()  # placeholder owner (R7)


def test_populate_is_only_placeholder_names(tmp_path):
    bank_dir = demo(tmp_path, index=False, showcase=True, today=None)   # `populate` with every step, on the real day
    text = "\n".join(p.read_text() for p in bank_dir.rglob("*.md"))
    urls = _URL.findall(text)
    # EVERY url (spec §12) — or one of the showcase's four public items, each with its licence (round 4 T-Demo).
    assert urls and all("://example.com" in u or ".example.com" in u or u in demo_showcase.PUBLIC_URLS
                        for u in urls), urls
    assert "rodrigo" not in text.lower()
    for p in (bank_dir / "entities").glob("*.md"):
        fm = markdown_parser.parse(p).frontmatter
        if fm.get("type") == "person":
            assert p.stem.endswith("-example"), p.stem   # people are placeholders by construction


def test_the_scenario_is_written_with_its_dates_and_no_facets(tmp_path):
    bank = day_one(tmp_path, index=False)
    ents = bank / "entities"
    for stem in ("rover-arm-project", "pick-and-place-demo", "lab-cluster-example", "hana-example",
                 "media-example-cluster-guide", "garden-sensor-project"):
        assert (ents / f"{stem}.md").exists(), stem
    assert markdown_parser.parse(ents / "rover-arm-project.md").frontmatter["created"] == d(-70)
    guide = markdown_parser.parse(ents / "media-example-cluster-guide.md").frontmatter
    assert guide["media"]["url"] == "https://example.com/guides/lab-cluster-onboarding.pdf"
    assert guide["decay_class"] == "evergreen"
    for p in ents.glob("*.md"):
        for c in parse_claims(markdown_parser.parse(p).body):
            assert not claim_contexts.is_facet(c.context), (p.stem, c.id)   # no satellite (R-PJ4)
    assert len(list((bank / "inbox").glob("inbox-*.md"))) == 6            # PJ-6's follow-up is off here


def test_expiry_closed_the_two_past_dues_in_its_own_commit(tmp_path):
    import subprocess
    bank = day_one(tmp_path, index=False)
    dues = [c for c in parse_claims(markdown_parser.parse(bank / "entities" / "rover-arm-project.md").body)
            if c.predicate == "due"]
    assert {c.object: c.valid_to for c in dues if c.valid_to} == {d(-42): d(-42), d(-14): d(-14)}
    log = subprocess.run(["git", "-C", str(bank), "log", "--format=%s%n%b---"], check=True,
                         capture_output=True, text=True).stdout
    assert f"Expiry {T.isoformat()}" in log and "Cicada-Author: cicada" in log


@pytest.mark.slow
def test_a_pinned_today_is_deterministic(tmp_path):
    a, b = build(tmp_path / "a", index=False), build(tmp_path / "b", index=False)   # two generations, never a copy
    for sub in ("entities", "episodes"):
        for p in sorted((a / sub).glob("*.md")):
            if p.stem == "bob-example":
                continue   # ensure_owner_entity stamps its own created day (not the scenario's)
            assert p.read_bytes() == (b / sub / p.name).read_bytes(), p.name


def test_populate_writes_real_git_history_with_trailers(tmp_path):
    """R7's `_commit_history` groups writes the way a real Sleep cycle would
    (Sleep-cycle commits with Cicada-Author/Cicada-Engine trailers, one
    Cicada-Author: user commit for the owner page) — so a fresh demo bank's
    `GET /contributors` and entity-history views have something real to show
    rather than one big untrailered commit."""
    import subprocess

    bank_dir = demo(tmp_path, index=False, showcase=True, today=None)   # `populate` with every step, on the real day
    log = subprocess.run(
        ["git", "-C", str(bank_dir), "log", "--format=%B---END---"],
        check=True, capture_output=True, text=True,
    ).stdout
    assert "Cicada-Author:" in log
    assert "Cicada-Author: user" in log
    assert log.count("---END---") >= 2  # more than one commit


@pytest.mark.slow
def test_endpoint_creates_and_activates(tmp_path, monkeypatch):
    client, root = _client(tmp_path, monkeypatch)
    resp = client.post("/banks/demo")
    assert resp.status_code == 200
    body = resp.json()
    assert body["active"] == "demo"
    assert any(b["name"] == "demo" for b in body["banks"])

    # Every read path the sheet's "try it" flow touches must answer.
    assert client.get("/graph").status_code == 200
    assert client.get("/inbox").status_code == 200
    assert client.get("/sleep/episodes").status_code == 200
    assert client.get("/sources/overview").status_code == 200


@pytest.mark.slow
def test_endpoint_reopens_the_demo_it_made(tmp_path, monkeypatch):
    """Round 4 (T-Demo): a second *Try the demo* (or Settings → General's *Explore the demo*) opens the demo that is
    there — never a 409, never a re-populate over its edits. `test_demo_mode_routes.py` holds the name rule."""
    client, _ = _client(tmp_path, monkeypatch)
    first = client.post("/banks/demo").json()
    client.post("/banks/default/activate")
    again = client.post("/banks/demo")
    assert again.status_code == 200 and again.json()["active"] == "demo"
    count = {b["name"]: b["entityCount"] for b in first["banks"]}["demo"]
    assert {b["name"]: b["entityCount"] for b in again.json()["banks"]}["demo"] == count


def test_the_event_commits_are_authored_by_who_wrote_them_and_store_nothing_relative(tmp_path):
    """G141 PJ-3a (T5): the S1/S3/S5 happenings land in a Sleep-shaped commit
    and S7's two in an `Agent write` under `claude-code`; the R-PJ6 gate holds
    over every event claim in the bank — no relative word in what is stored."""
    import subprocess

    from api.services import when
    from api.services.claims import is_event

    bank = demo(tmp_path, index=False, person=False, followups=False)
    log = subprocess.run(["git", "-C", str(bank), "log", "--format=%s%n%b---END---"], check=True,
                         capture_output=True, text=True).stdout
    agent = next(c for c in log.split("---END---") if c.strip().startswith(f"Agent write {T.isoformat()}"))
    assert "Cicada-Author: claude-code" in agent and "Cicada-Session: ses_demo_rover_02" in agent
    assert "trigger: mcp/claude-code" in agent and "entities/pick-and-place-demo.md" in agent
    assert any("trigger: sleep/extraction" in c and "Cicada-Author: gpt-5.4-mini" in c
               and "entities/rover-arm-project.md" in c for c in log.split("---END---")[:2])
    events = [c for p in (bank / "entities").glob("*.md")
              for c in parse_claims(markdown_parser.parse(p).body) if is_event(c)]
    assert len(events) == 5
    for c in events:
        for value in (c.text, c.valid_from, c.target, c.status):
            assert not when.RELATIVE_GREP.search(str(value or "")), (c.id, value)


def test_populate_gives_the_works_at_conflict_a_person_added_source(tmp_path):
    """G61 phase 2 S0 (R-AC26): a freshly generated demo shows the derived hint,
    and the person-added source is committed as the person's — never inside a
    model-authored Sleep commit."""
    import subprocess

    from api.services import inbox_service

    bank_dir = demo(tmp_path, index=False, showcase=True, today=None)   # `populate` with every step, on the real day
    items = {i.id: i for i in inbox_service.load_inbox(bank_dir)}
    assert items["inbox-003"].hint == "You said https://example.com/dana-example/team is where to check this"
    log = subprocess.run(["git", "-C", str(bank_dir), "log", "-1", "--format=%B", "--",
                          "entities/dana-example.md"], check=True, capture_output=True, text=True).stdout
    assert log.startswith("Add fact source ") and "Cicada-Author: user" in log
    assert "entities/dana-example.md: updated (trigger: user/companion_app)" in log


def test_every_roster_page_reads_as_its_own_fictional_thing(tmp_path):
    """ROR-118: no line repeats across the roster and none says what the page is for ("synthetic", "trying Cicada")."""
    from api.services import demo_bank

    assert set(demo_bank._SUMMARIES) == set(demo_bank._ALL_ENTITIES)
    bank_dir = demo(tmp_path, index=False, showcase=False)
    lines = []
    for eid in demo_bank._ALL_ENTITIES:
        body = markdown_parser.parse(bank_dir / "entities" / f"{eid}.md").body
        assert demo_bank._SUMMARIES[eid] in body, eid
        lines.append(demo_bank._SUMMARIES[eid])
    assert len(set(lines)) == len(lines)
    for line in lines:
        assert "synthetic" not in line.lower() and "cicada" not in line.lower(), line


@pytest.mark.slow
def test_the_demos_runs_show_source_conversation_and_pages(tmp_path):
    """G125: an opened run on the Sleep page lists each conversation with the pages it fed, so the demo's pages record
    the conversations that fed them (`source_episodes`, the way a real page does) — consistent with the run that made
    or changed them — and its history holds all four kinds of change: made, updated, archived, removed."""
    import asyncio
    import subprocess

    from api.services import sleep_consolidated

    bank = demo(tmp_path, index=False, showcase=True, retired=True, today=None)
    log = subprocess.run(["git", "-C", str(bank), "log", "--reverse", "--format=%H\x1f%s"], check=True,
                         capture_output=True, text=True).stdout.splitlines()
    runs = [line.split("\x1f") for line in log
            if line.split("\x1f")[1].startswith("Sleep cycle") and not line.endswith("(decay)")]
    kinds: dict[str, int] = {"created": 0, "updated": 0, "archived": 0, "removed": 0}
    attributed = 0
    for sha, _subject in runs:
        items = asyncio.run(sleep_consolidated.build(bank, [sha]))
        run_ids = {c.id for c in items.conversations}
        for page in [*items.created, *items.updated, *items.archived, *items.removed]:
            kinds[page.change] += 1
            assert set(page.episodes) <= run_ids, (page.id, "a page names only conversations this run read")
        for c in items.conversations:
            for pid in c.pages:   # every conversation's page resolves to a listed page that names it back
                row = next(p for p in [*items.created, *items.updated, *items.archived, *items.removed] if p.id == pid)
                assert c.id in row.episodes
        attributed += sum(1 for c in items.conversations if c.pages)
    assert all(kinds.values()), kinds
    assert attributed >= 20, "most of the demo's conversations feed a page"
    # The scenario's own run (a rover-arm night): its pages name the conversations the claims were read from.
    scenario = next(sha for sha, _s in runs if "entities/rover-arm-project.md" in subprocess.run(
        ["git", "-C", str(bank), "show", "--name-only", "--format=", sha], check=True, capture_output=True,
        text=True).stdout and "entities/hana-example.md" in subprocess.run(
        ["git", "-C", str(bank), "show", "--name-only", "--format=", sha], check=True, capture_output=True,
        text=True).stdout)
    items = asyncio.run(sleep_consolidated.build(bank, [scenario]))
    by_id = {p.id: p for p in [*items.created, *items.updated]}
    assert by_id["hana-example"].episodes, "a made page names the conversation that fed it"
    assert by_id["bob-example"].change == "updated" and by_id["bob-example"].episodes


def test_the_demos_last_run_shows_a_fed_page_a_faded_page_and_a_bookkeeping_only_page(tmp_path):
    """Owner 2026-11-24 ("what influenced this change?"): the scratch app can look at all three kinds of page in one
    run — a page the run's conversation fed (its change names that conversation beside its new fact), a page whose only
    change is silence (a quiet entry, never "updated") and a page whose only change is a date stamp (in no list) — and the
    two pages the run archived and removed say which step did it."""
    import asyncio
    import subprocess

    from api.services import sleep_consolidated, sleep_page_change

    bank = demo(tmp_path, index=False, showcase=True, retired=True, today=None)
    log = subprocess.run(["git", "-C", str(bank), "log", "--format=%H\x1f%s"], check=True, capture_output=True,
                         text=True).stdout.splitlines()
    sha = next(line.split("\x1f")[0] for line in log if line.split("\x1f")[1].startswith("Sleep cycle")
               and not line.endswith("(decay)"))
    out = asyncio.run(sleep_consolidated.build(bank, [sha]))
    updated = {p.id: p for p in out.updated}
    assert list(updated) == ["open-source"], "the run's one conversation fed one page"
    fed = updated["open-source"]
    assert len(fed.episodes) == 1 and fed.steps == ["reading"]
    assert [p.id for p in out.faded] == ["minimalism"] and out.faded[0].steps == ["decay"]
    assert "note-taking" not in {p.id for rows in (out.created, out.updated, out.archived, out.removed, out.faded)
                                 for p in rows}, "a date stamp is no change"
    assert out.counts["bookkeeping"] == 1
    assert [(p.id, p.steps) for p in out.archived] == [("morning-routine", ["decay"])]
    assert [(p.id, p.steps) for p in out.removed] == [("knowledge-management", ["join"])]
    change = asyncio.run(sleep_page_change.build(bank, [sha], [], [], "open-source"))
    assert change.change == "updated" and [c.id for c in change.conversations] == fed.episodes
    [fact] = change.facts.added
    assert fact.conversation == fed.episodes[0] and fact.in_run is True
    assert [b.op for b in change.prose.blocks if b.op != "context"] == ["edited"]
    quiet = asyncio.run(sleep_page_change.build(bank, [sha], [], [], "note-taking"))
    assert quiet.change == "bookkeeping" and quiet.empty is True


def test_demo_saves_get_their_own_synthetic_tiles_outside_the_bank(tmp_path, monkeypatch):
    """G260 (graph_peek 2026-12-05): a demo save with no picture of its own gets a tile drawn in code, kept in the
    previews cache the way a list's tile is, so the grids show pictures and a save's Look-alikes have something to
    find. Each tile is its own (three alike would read as a site's placeholder); nothing in the bank moves."""
    import hashlib
    import subprocess

    from api.services import demo_bank, media_preview

    bank_dir = demo(tmp_path, index=False, showcase=True, today=None)
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    head = subprocess.run(["git", "-C", str(bank_dir), "status", "--porcelain"], capture_output=True, text=True).stdout
    demo_bank._write_save_tiles(bank_dir)
    saves = sorted(p.stem for p in (bank_dir / "entities").glob("media-*.md"))
    tiled = {e: media_preview.posted_file(bank_dir.name, e) for e in saves}
    tiled = {e: f for e, f in tiled.items() if f is not None}
    assert len(tiled) >= 3
    digests = {hashlib.sha256(f.read_bytes()).hexdigest() for f in tiled.values()}
    assert len(digests) == len(tiled), "every tile is its own picture"
    for eid in tiled:
        fm = markdown_parser.parse(bank_dir / "entities" / f"{eid}.md").frontmatter
        assert media_preview.served_path(bank_dir, eid, fm), eid
    assert subprocess.run(["git", "-C", str(bank_dir), "status", "--porcelain"], capture_output=True,
                          text=True).stdout == head, "nothing written in the bank"
