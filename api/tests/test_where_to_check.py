"""G61 "Where to check" (G208, ruling 36 D5; ruling 90, 2026-12-01): links already on the record, adopted by Cicada
itself when the record backs them and held quietly otherwise — never a question. The picture ladder and ruling 26's
re-check follow an adopted link; the person's Remove is remembered and raises the bar; one account per kind; the
agent's inferred add; and the card's chip-row wire. Synthetic bank (every name a placeholder); git is real; nothing
reaches a network."""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from _stdio_server import stdio_server
from _synthetic_bank import _bank, _entity
from api.services import (
    fact_sources, inbox_tend, markdown_parser, page_blocks, person_photo, sleep_cycle, source_proposals, source_refresh,
)

GH = "https://github.com/bob-example"
X = "https://x.com/bob_example"
IG = "https://www.instagram.com/bob.example"
EP = "ep_2026-09-05_001"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def _commit_all(memory):
    _git(memory, "add", "-A")
    _git(memory, "commit", "-qm", "seed", "--allow-empty")


def _fm(memory, eid="bob-example") -> dict:
    return markdown_parser.parse(memory / "entities" / f"{eid}.md").frontmatter


def _person(memory, body: str, **fm):
    _entity(memory, "bob-example", type="person", name="Bob Example", body=body, **fm)


def _episode(memory, eid: str, body: str):
    markdown_parser.write(memory / "episodes" / f"{eid}.md",
                          {"id": eid, "timestamp": f"{eid[3:13]}T09:00:00+00:00", "processed": True,
                           "title": "chat"}, body)


def _questions(memory) -> list[Path]:
    out = []
    for p in sorted((memory / "inbox").glob("inbox-*.md")):
        if markdown_parser.parse(p).frontmatter.get("asks") == source_proposals.ASKS:
            out.append(p)
    return out


def _entry(memory, ref, eid="bob-example") -> dict:
    return next(s for s in fact_sources.list_sources(memory, eid) if s["ref"] == ref)


def _block(memory, eid="bob-example"):
    fm = _fm(memory, eid)
    return page_blocks.sources(fm, str(fm.get("type") or ""), page_blocks.date(2026, 9, 10))


@pytest.fixture
def memory(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    return _bank(tmp_path)


# ---------- what a link is ----------


@pytest.mark.parametrize("ref,kind,canonical", [
    ("https://github.com/bob-example/", "github", GH),
    ("https://twitter.com/bob_example", "x", X),
    ("https://instagram.com/bob.example/", "instagram", IG),
    ("https://linkedin.com/in/bob-example", "linkedin", "https://www.linkedin.com/in/bob-example"),
    ("https://scholar.google.com/citations?user=AbCdEf123&hl=en", "scholar",
     "https://scholar.google.com/citations?user=AbCdEf123"),
    ("https://orcid.org/0000-0002-1825-0097", "orcid", "https://orcid.org/0000-0002-1825-0097"),
])
def test_a_profile_link_has_one_canonical_form(ref, kind, canonical):
    assert source_proposals.profile_of(ref)[:2] == (kind, canonical)


@pytest.mark.parametrize("ref", [
    "https://github.com/bob-example/alpha", "https://x.com/bob_example/status/1", "https://www.instagram.com/p/abc",
    "https://www.linkedin.com/company/alpha", "https://example.com/bob-example", "https://github.com/settings",
    "https://www.instagram.com/explore",
])
def test_a_post_a_repo_or_a_site_page_is_no_profile(ref):
    assert source_proposals.profile_of(ref) is None


def test_the_chip_says_what_every_kind_of_source_is():
    kind = source_proposals.link_kind
    assert kind({"ref": GH, "kind": "url"}) == ("github", "@bob-example")
    assert kind({"ref": "https://github.com/bob-example/alpha", "kind": "url"}) == ("repo", "bob-example/alpha")
    assert kind({"ref": "addressbook://ABC-123", "kind": "app"}) == ("contacts", "Contacts")
    assert kind({"ref": "https://example.com/team", "kind": "url"}) == ("website", "example.com")
    assert kind({"ref": "ask me — I announce job changes", "kind": "note"})[0] == "note"
    assert kind({"ref": "~/src/alpha", "kind": "path"}) == ("path", "alpha")


def test_an_x_link_the_strict_parser_refuses_is_still_x_on_the_chip_but_never_asked_for_a_face():
    for ref, label in (("https://x.com/bob-example", "@bob-example"),
                       ("https://twitter.com/bob-example/status/1", "@bob-example"), ("https://x.com/", "X")):
        assert source_proposals.link_kind({"ref": ref, "kind": "url"}) == ("x", label), ref
    assert person_photo.x_handle("https://x.com/bob-example") is None
    fm = {"type": "person", "sources": [{"ref": "https://x.com/bob-example", "kind": "url", "predicate": "x",
                                         "added_by": "user"}]}
    assert person_photo.candidates(fm, owner={}, proxy=True) == [], "the proxy only ever gets a valid handle"


# ---------- Sleep adopts what the record backs ----------

OTHER_GH = "https://github.com/someone-else"


def test_an_account_named_as_the_page_is_adopted_trusted_drawn_and_rechecked_with_no_question(memory):
    _person(memory, f"## Summary\nBob Example builds tools.\n\n## Links\n- [GitHub]({GH}/)\n")
    report = source_proposals.propose(memory, today="2026-09-10")
    assert (report.proposed, report.adopted) == (1, 1)
    entry = _entry(memory, GH)
    assert entry["predicate"] == "github" and entry["added_by"] == "cicada"
    assert entry["adopted"] == "named_account" and "proposed" not in entry and entry["evidence"] == {"page": True}
    assert fact_sources.trusted(entry) and person_photo.is_own_account(entry) and source_refresh.tracked(entry)
    assert [c.provider for c in person_photo.candidates(_fm(memory), owner={}, proxy=True)] == ["github"]
    assert _questions(memory) == [], "nobody is asked"
    again = source_proposals.propose(memory, today="2026-09-10")
    assert (again.paths, again.proposed, again.adopted) == ([], 0, 0), "idempotent"


def test_an_account_that_is_not_the_pages_name_is_held_quietly_never_drawn_never_asked(memory):
    _person(memory, f"## Links\n- {OTHER_GH}\n")
    report = source_proposals.propose(memory, today="2026-09-10")
    assert (report.proposed, report.adopted) == (1, 0)
    entry = _entry(memory, OTHER_GH)
    assert entry["proposed"] is True and not fact_sources.trusted(entry) and not source_refresh.tracked(entry)
    assert person_photo.candidates(_fm(memory), owner={}, proxy=True) == [], "never a face from a held link"
    assert _questions(memory) == [] and _block(memory) is None, "nothing drawn, nothing asked"


def test_a_removed_or_already_listed_link_is_never_proposed(memory):
    _person(memory, f"## Links\n- {GH}\n- {X}\n",
            sources=[{"ref": X, "kind": "url", "predicate": "x", "added_by": "user"}],
            sources_removed=[{"ref": GH, "predicate": "profile", "by": "user", "at": "2026-09-01"}])
    assert source_proposals.propose(memory).proposed == 0
    assert _questions(memory) == []


def test_nothing_is_proposed_from_a_name(memory):
    _person(memory, "## Summary\nBob Example, known as bob_example online.\n")
    assert source_proposals.propose(memory).proposed == 0


def test_a_projects_own_repo_is_adopted_and_another_repo_is_not_proposed(memory):
    _entity(memory, "alpha-project", type="project", name="Alpha Project",
            body="## Links\n- https://github.com/bob-example/alpha-project\n- https://github.com/bob-example/other\n")
    source_proposals.propose(memory)
    [entry] = fact_sources.list_sources(memory, "alpha-project")
    assert entry["ref"] == "https://github.com/bob-example/alpha-project" and entry["predicate"] == "repo"
    assert entry["adopted"] == "repo_name"


@pytest.mark.parametrize("line,ref,adopted", [
    # The review of #422's repro: the person's own line names Bob and carries Carol's account — held.
    ("Bob Example told me to follow https://github.com/carol-example for the new release",
     "https://github.com/carol-example", None),
    # The account IS the page's name: whatever else the line names, it is Bob's.
    (f"Bob Example and Carl Example share {GH} for the demo", GH, "named_account"),
    # A LinkedIn slug with its id suffix is still the page's name.
    ("Bob Example is https://www.linkedin.com/in/bob-example-4a1b2c on LinkedIn",
     "https://www.linkedin.com/in/bob-example-4a1b2c", "named_account"),
    # An id-only profile rests on the person's own line naming this one page.
    ("Bob Example's papers: https://orcid.org/0000-0002-1825-0097", "https://orcid.org/0000-0002-1825-0097",
     "your_words"),
    # ... never on a line that names another page too.
    ("Bob Example and Carl Example wrote https://orcid.org/0000-0002-1825-0097",
     "https://orcid.org/0000-0002-1825-0097", None),
], ids=["someone-elses-account", "named-account", "slug-suffix", "id-only-own-line", "id-only-two-pages"])
def test_co_occurrence_is_never_proof(memory, line, ref, adopted):
    _person(memory, "## Summary\nA builder.\n", source_episodes=[EP])
    _entity(memory, "carl-example", type="person", name="Carl Example")
    _episode(memory, EP, f"user: {line}\n\nassistant: Noted.")
    source_proposals.propose(memory)
    entry = _entry(memory, ref)
    assert entry.get("adopted") == adopted
    assert person_photo.is_own_account(entry) == (adopted is not None and source_proposals.handle_of(ref) is not None
                                                  or adopted == "your_words")
    assert _questions(memory) == []


LI = "https://www.linkedin.com/in/"


@pytest.mark.parametrize("line,slug,held", [
    # The night of 2026-12-25: the address alone "named" the page, by a stranger's surname.
    ("{}", "vivian-lenny-9509a4166", False),
    ("Lenny sent me {} today", "carol-diaz", False),
    # A full name beside the link, the page's own surname, a form of its given name, or an address of one word: as before.
    ("Lennart Example goes by {} there", "carol-diaz", True),
    ("Lenny is {}", "carol-example-1a2b3c", True),
    ("Lenny is {}", "leonard-diaz", True),
    ("Lenny is {}", "tideworks", True),
], ids=["address-only", "short-name", "full-name", "own-surname", "form-of-the-name", "one-word"])
def test_a_short_name_alone_never_ties_a_profile_that_names_somebody_else(memory, line, slug, held):
    _entity(memory, "lennart-example", type="person", name="Lennart Example", body="## Summary\nA builder.\n",
            source_episodes=[EP], aliases=["Lenny"])
    _episode(memory, EP, f"user: {line.format(LI + slug)}\n\nassistant: Noted.")
    source_proposals.propose(memory)
    refs = [s["ref"] for s in fact_sources.list_sources(memory, "lennart-example")]
    assert refs == ([LI + slug] if held else [])


def test_a_guess_it_would_no_longer_make_is_taken_back_and_one_somebody_took_is_not(memory):
    body = f"user: {LI}vivian-lenny-9509a4166\n{LI}carol-lenny-77\n\nassistant: Noted."
    _episode(memory, EP, body)
    def row(slug, **more):
        at = body.index(LI + slug)
        return {"ref": LI + slug, "kind": "url", "predicate": "linkedin", "added_by": "cicada", "added_at": "2026-12-25",
                "evidence": {"episode": EP, "start": at, "end": at + len(LI + slug)}, **more}
    _entity(memory, "lennart-example", type="person", name="Lennart Example", body="## Summary\nA builder.\n",
            source_episodes=[EP], aliases=["Lenny"],
            sources=[row("vivian-lenny-9509a4166", proposed=True), row("carol-lenny-77", accepted_by="user")])
    report = source_proposals.propose(memory)
    assert report.withdrawn == 1 and report.paths == ["entities/lennart-example.md"]
    fm = _fm(memory, "lennart-example")
    assert [s["ref"] for s in fm["sources"]] == [LI + "carol-lenny-77"] and "sources_removed" not in fm
    assert source_proposals.propose(memory).paths == []


def test_an_alias_handle_is_the_pages_name(memory):
    _person(memory, "## Summary\nA builder.\n", source_episodes=[EP], aliases=["bob the builder", "bobexample-dev"])
    _episode(memory, EP, "user: Bob Example posts as https://x.com/bobexample_dev these days\n\nassistant: ok")
    source_proposals.propose(memory)
    assert _entry(memory, "https://x.com/bobexample_dev")["adopted"] == "named_account"


def test_a_short_first_name_alone_is_no_account_name(memory):
    _entity(memory, "sam", type="person", name="Sam", body="## Links\n- https://x.com/sam\n")
    source_proposals.propose(memory)
    assert _entry(memory, "https://x.com/sam", "sam")["proposed"] is True


def test_the_agents_words_are_never_the_persons_line(memory):
    _person(memory, "## Summary\nA builder.\n", source_episodes=[EP])
    _episode(memory, EP, "assistant: Bob Example's papers: https://orcid.org/0000-0002-1825-0097\n\nuser: thanks")
    source_proposals.propose(memory)
    assert fact_sources.list_sources(memory, "bob-example") == [], "an agent's line is never read as the person's"


def test_one_account_per_kind_the_named_one_wins_and_the_other_stays_held(memory):
    other = "https://www.linkedin.com/in/someone-else-13379b14a"
    _person(memory, f"## Links\n- {other}\n- https://www.linkedin.com/in/bob-example\n")
    source_proposals.propose(memory)
    assert _entry(memory, "https://www.linkedin.com/in/bob-example")["adopted"] == "named_account"
    assert _entry(memory, other)["proposed"] is True
    assert [r["ref"] for r in _block(memory)["items"]] == ["https://www.linkedin.com/in/bob-example"], \
        "the box draws one LinkedIn"


def test_never_a_second_account_beside_the_persons_own(memory):
    _person(memory, f"## Links\n- {GH}\n", sources=[{"ref": "https://github.com/bob-dev", "kind": "url",
                                                      "predicate": "github", "added_by": "user"}])
    source_proposals.propose(memory)
    assert _entry(memory, GH)["proposed"] is True


def test_the_owners_github_is_the_account_that_owns_their_repositories(memory):
    from api.services import github_repos
    from api.services.connectors import github

    markdown_parser.write(memory / "episodes" / "ep_2026-09-02_001.md",
                          {"id": "ep_2026-09-02_001", "timestamp": "2026-09-02T09:00:00+00:00", "processed": True,
                           "origin": github.ORIGIN_OWNED,
                           github_repos.GITHUB_KEY: {"id": 7, "full_name": "bx-dev/alpha"}}, "# alpha\n")
    _person(memory, "## Links\n- https://github.com/bx-dev\n", owner=True)
    source_proposals.propose(memory)
    assert _entry(memory, "https://github.com/bx-dev")["adopted"] == "your_github"


# ---------- the person's quiet Remove ----------


def test_a_remove_is_remembered_and_raises_the_bar_for_that_kind_on_that_page(memory):
    _person(memory, f"## Links\n- {GH}\n", aliases=["bobexample-dev"])
    _commit_all(memory)
    source_proposals.propose(memory)
    assert _entry(memory, GH)["adopted"] == "named_account"
    assert fact_sources.change_source(memory, "bob-example", GH, "github", actor="user", action="remove").action == "removed"
    fm = _fm(memory)
    assert fm["sources_removed"][0]["ref"] == GH and fm["sources_removed"][0]["by"] == "user"
    assert source_proposals.propose(memory).proposed == 0, "never re-added"
    # Another account named as the page now needs the person's own line too.
    path = memory / "entities" / "bob-example.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, parsed.body + "- https://github.com/bobexample-dev\n")
    source_proposals.propose(memory)
    assert _entry(memory, "https://github.com/bobexample-dev")["proposed"] is True


# ---------- the older questions retire ----------


def _old_item(memory, n: int, rows: list[dict], **extra) -> Path:
    path = memory / "inbox" / f"inbox-{n:03d}.md"
    fm = {"kind": "clarification", "asks": "sources", "required_input": "choice", "status": "pending",
          "title": "Confirm 1 link", "rows": rows, **extra}
    markdown_parser.write(path, fm, "old\n")
    return path


def test_the_old_review_and_one_row_questions_retire_and_an_undone_one_stays_the_persons(memory):
    _person(memory, f"## Links\n- {GH}\n- {X}\n")
    review = _old_item(memory, 1, [{"id": "r1", "page": "bob-example", "ref": OTHER_GH}], review=True)
    single = _old_item(memory, 2, [{"id": "r2", "page": "bob-example", "ref": IG}])
    undone = _old_item(memory, 3, [{"id": "r3", "page": "bob-example", "ref": X}], sleep_settle="undone")
    answered = _old_item(memory, 4, [{"id": "r4", "page": "bob-example", "ref": IG}], status="resolved")
    report = source_proposals.propose(memory)
    assert not review.exists() and not single.exists() and undone.exists() and answered.exists()
    assert "inbox/inbox-001.md" in report.paths and "inbox/inbox-002.md" in report.paths
    assert _entry(memory, GH)["adopted"] == "named_account"
    assert _entry(memory, X)["proposed"] is True, "a link the person took a settle back on stays theirs to decide"
    assert inbox_tend.policy(memory, undone, markdown_parser.parse(undone).frontmatter)[0] is None


def test_the_sleep_step_commits_alone_as_cicada_and_skips_a_dirty_page(memory):
    _person(memory, f"## Links\n- {GH}\n")
    _entity(memory, "carl-example", type="person", name="Carl Example", body=f"## Links\n- {X}\n")
    _commit_all(memory)
    carl = memory / "entities" / "carl-example.md"
    carl.write_text(carl.read_text() + "\nan uncommitted edit\n")
    asyncio.run(sleep_cycle._where_to_check_safely(memory))
    msg = _git(memory, "log", "-1", "--format=%B")
    assert msg.startswith("Where to check ") and "trigger: sleep/where-to-check" in msg
    assert "Cicada-Author: cicada" in msg and "Cicada-Engine" not in msg
    changed = _git(memory, "show", "--name-only", "--format=", "HEAD").split()
    assert changed == ["entities/bob-example.md"], "no question is written"
    assert "sources" not in _fm(memory, "carl-example")


# ---------- an agent's inferred add ----------


@pytest.fixture
def server(memory, monkeypatch):
    srv = stdio_server()
    monkeypatch.setattr(srv, "get_memory_path", lambda: memory)
    monkeypatch.setattr(srv, "SESSION", srv.SessionIdentity("ses_2026-09-23_c0ffee00", "claude-code", None))
    return srv


def test_an_inferred_account_named_as_the_page_is_adopted_at_once(server, memory):
    _episode(memory, EP, f"user: Bob Example posts at {X}\n\nassistant: ok")
    _commit_all(memory)
    out = server.handle_add_source("bob-example", "https://twitter.com/bob_example", inferred=True,
                                   evidence=[{"episode": EP, "quote": f"Bob Example posts at {X}"},
                                             {"episode": "ep_9999-01-01_001", "quote": "nothing"}])
    assert out.startswith("Added ") and "Cicada uses it now" in out
    [entry] = fact_sources.list_sources(memory, "bob-example")
    assert entry["ref"] == X and entry["predicate"] == "x" and entry["added_by"] == "claude-code"
    assert entry["adopted"] == "named_account" and entry["evidence"]["episode"] == EP
    assert "entities/bob-example.md" in _git(memory, "show", "--name-only", "--format=", "HEAD")


def test_an_inferred_site_with_located_words_naming_the_page_is_adopted(server, memory):
    _episode(memory, EP, "user: Alpha Project lives at https://alpha-studio.dev now\n\nassistant: ok")
    _commit_all(memory)
    out = server.handle_add_source("alpha-project", "https://alpha-studio.dev", "website", inferred=True,
                                   evidence=[{"episode": EP, "quote": "Alpha Project lives at https://alpha-studio.dev now"}])
    assert "Cicada uses it now" in out
    assert _entry(memory, "https://alpha-studio.dev", "alpha-project")["adopted"] == "agent_found"


def test_an_inferred_link_the_record_does_not_back_is_held_and_the_reply_says_so(server, memory):
    _commit_all(memory)
    out = server.handle_add_source("bob-example", OTHER_GH, inferred=True)
    assert out.startswith("Kept ") and "nobody is asked" in out
    assert _entry(memory, OTHER_GH)["proposed"] is True and _questions(memory) == []


def test_a_direct_add_is_unchanged(server, memory):
    out = server.handle_add_source("bob-example", GH, "github")
    assert out.startswith("Added ")
    [entry] = fact_sources.list_sources(memory, "bob-example")
    assert "proposed" not in entry and "adopted" not in entry and person_photo.is_own_account(entry)


def test_an_inferred_add_of_a_removed_link_is_refused(server, memory):
    _person(memory, "## Summary\nA builder.\n",
            sources_removed=[{"ref": GH, "predicate": "github", "by": "user", "at": "2026-09-01"}])
    _commit_all(memory)
    out = server.handle_add_source("bob-example", GH, inferred=True)
    assert out.startswith("Nothing added") and fact_sources.list_sources(memory, "bob-example") == []


# ---------- the card's chip row ----------


def test_the_sources_route_draws_the_chip_row(memory, monkeypatch):
    from fastapi.testclient import TestClient

    from api import config
    from api.main import app

    _person(memory, f"## Links\n- {GH}\n", sources=[
        {"ref": "addressbook://ABC-123", "kind": "app", "predicate": "phone", "added_by": "cicada"}])
    _entity(memory, "alpha-project", type="project", name="Alpha Project",
            sources=[{"ref": "https://alpha-studio.dev", "kind": "url", "predicate": "website", "added_by": "user"}])
    source_proposals.propose(memory)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    config.get_settings.cache_clear()
    try:
        c = TestClient(app)
        rows = c.get("/entities/bob-example/sources").json()["sources"]
        site = c.get("/entities/alpha-project/sources").json()["sources"][0]
    finally:
        config.get_settings.cache_clear()
    contacts, gh = rows
    assert (contacts["linkKind"], contacts["label"], contacts["proposed"]) == ("contacts", "Contacts", False)
    assert (gh["linkKind"], gh["label"], gh["proposed"], gh["trusted"]) == ("github", "@bob-example", False, True)
    assert gh["adopted"] == "named_account" and contacts["adopted"] is None and gh["evidence"] == {"page": True}
    assert contacts["iconSite"] is None and gh["iconSite"] is None, "a person's page draws no site mark (G159)"
    assert (site["linkKind"], site["iconSite"]) == ("website", "alpha-studio.dev")
    states = {r["ref"]: r["state"] for r in _block(memory)["items"]}
    assert states == {"addressbook://ABC-123": "unconfirmed", GH: "unchecked"}


# ---------- a saved link is where to check the page it is about (vision item 1, 2026-10-28) ----------

SAVE_EP = "ep_2026-09-06_001"
ARTICLE = "https://blog.bob-example.org/delta-tool-review"


def _save(memory, url=ARTICLE, *, reason: bool = False, ep=SAVE_EP, media="media-delta-review"):
    """A saved link: its media page and its episode, the way `media_ingestor` writes both."""
    fm = {"id": ep, "timestamp": f"{ep[3:13]}T09:00:00+00:00", "processed": True, "source": "bookmark",
          "url": url, "media_entity_id": media}
    body = f"# Delta review\n\n**Source:** url\n**URL:** {url}\n**Saved:** 2026-09-06"
    if reason:
        fm["saved_why"] = {"reasons": ["product"], "project": None, "text": "want to try its offline mode",
                           "at": "2026-09-06T10:00:00+00:00"}
        body += "\n\n## Why it was saved\nSaid 2026-09-06T10:00:00+00:00.\n- The product\n- want to try its offline mode"
    markdown_parser.write(memory / "episodes" / f"{ep}.md", fm, body)
    _entity(memory, media, type="media", name="Delta review", source_episodes=[ep],
            media={"url": url, "media_type": "url"})


def _tool_from(memory, ep=SAVE_EP, eid="delta-tool", **fm):
    from api.services.claims import Claim, write_claims

    claim = Claim(id="clm_delta_1", text="Delta Tool works offline.", subject=eid, predicate="supports",
                  object="offline mode", object_kind="literal", observer="agent", context="general",
                  epistemic="explicit", source_trust="agent_extracted", confidence=0.7, valid_from="2026-09-06",
                  recorded_at="2026-09-06", source_episodes=[ep], authored_by="haiku", origin="sleep")
    base = {"type": "tool", "name": "Delta Tool", "source_episodes": [ep]}
    base.update(fm)
    _entity(memory, eid, body=write_claims("## Summary\nDelta Tool is a note app.\n", [claim]), **base)


def test_a_saved_link_a_pages_claim_came_from_is_adopted_with_the_persons_reason_and_never_revisited(memory):
    _save(memory, reason=True)
    _tool_from(memory)
    report = source_proposals.propose(memory, today="2026-09-10")
    assert (report.proposed, report.adopted) == (1, 1)
    [entry] = fact_sources.list_sources(memory, "delta-tool")
    assert (entry["ref"], entry["added_by"], entry["entity"], entry["adopted"]) == (
        ARTICLE, "cicada", "media-delta-review", "saved_about")
    assert "predicate" not in entry and "proposed" not in entry, "where to check the page as a whole"
    assert fact_sources.trusted(entry) and not source_refresh.tracked(entry), "a reference, never re-visited"
    assert [r["state"] for r in _block(memory, "delta-tool")["items"]] == ["listed"]
    from api.services import evidence

    ev = entry["evidence"]
    text = evidence.source_text(memory, SAVE_EP)
    assert ev["episode"] == SAVE_EP and text[ev["start"]:ev["end"]].endswith("want to try its offline mode")
    assert _questions(memory) == []
    assert source_proposals.propose(memory, today="2026-09-10").proposed == 0, "idempotent"


def test_a_save_with_no_reason_cites_the_save(memory):
    _save(memory)
    _tool_from(memory)
    source_proposals.propose(memory, today="2026-09-10")
    [entry] = fact_sources.list_sources(memory, "delta-tool")
    assert entry["evidence"] == {"episode": SAVE_EP, "kind": "save"} and entry["adopted"] == "saved_about"


def test_after_a_saved_link_was_removed_a_plain_save_is_held_and_one_with_a_reason_is_adopted(memory):
    _save(memory)
    _save(memory, "https://blog.bob-example.org/delta-again", reason=True, ep="ep_2026-09-07_001",
          media="media-delta-again")
    _tool_from(memory, sources_removed=[{"ref": "https://blog.bob-example.org/old", "by": "user", "at": "2026-09-05"}])
    path = memory / "entities" / "delta-tool.md"
    parsed = markdown_parser.parse(path)
    parsed.frontmatter["source_episodes"] = [SAVE_EP, "ep_2026-09-07_001"]
    markdown_parser.write(path, parsed.frontmatter, parsed.body.replace(
        "source_episodes: [ep_2026-09-06_001]", "source_episodes: [ep_2026-09-06_001, ep_2026-09-07_001]"))
    from api.services.claims import Claim, parse_claims, write_claims

    claims = parse_claims(markdown_parser.parse(path).body, strict=False)
    claims[0].source_episodes = [SAVE_EP, "ep_2026-09-07_001"]
    markdown_parser.write(path, markdown_parser.parse(path).frontmatter, write_claims(
        markdown_parser.parse(path).body, claims))
    source_proposals.propose(memory, today="2026-09-10")
    assert _entry(memory, ARTICLE, "delta-tool")["proposed"] is True
    assert _entry(memory, "https://blog.bob-example.org/delta-again", "delta-tool")["adopted"] == "saved_about"


def test_a_saved_links_about_claim_names_the_page(memory):
    from api.services.claims import Claim, write_claims

    _save(memory)
    _entity(memory, "delta-tool", type="tool", name="Delta Tool")
    about = Claim(id="clm_about_1", text="This saved page is about Delta Tool.", subject="media-delta-review",
                  predicate="about", object="delta-tool", object_kind="node", observer="agent", context="general",
                  epistemic="explicit", source_trust="agent_extracted", confidence=0.6, valid_from="2026-09-06",
                  recorded_at="2026-09-06", source_episodes=[SAVE_EP], authored_by="haiku", origin="link_recon")
    path = memory / "entities" / "media-delta-review.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, parsed.frontmatter, write_claims(parsed.body, [about]))
    source_proposals.propose(memory, today="2026-09-10")
    assert [s["ref"] for s in fact_sources.list_sources(memory, "delta-tool")] == [ARTICLE]


def test_a_mention_with_no_live_claim_from_the_save_is_no_source(memory):
    _save(memory)
    _entity(memory, "delta-tool", type="tool", name="Delta Tool", source_episodes=[SAVE_EP])
    assert source_proposals.propose(memory).proposed == 0


@pytest.mark.parametrize("url", ["https://x.com/delta/status/1", "https://www.google.com/search?q=delta+tool",
                                 "https://www.youtube.com/watch?v=abcdefghijk", "https://app.slack.com/client/T1/C2"])
def test_a_walled_search_video_or_workspace_link_is_never_where_to_check(memory, url):
    _save(memory, url)
    _tool_from(memory)
    assert source_proposals.propose(memory).proposed == 0


def test_never_on_a_person_and_never_a_removed_link(memory):
    _save(memory)
    _tool_from(memory, eid="bob-example", type="person", name="Bob Example")
    _save(memory, ep="ep_2026-09-07_001", media="media-other")
    _tool_from(memory, ep="ep_2026-09-07_001",
               sources_removed=[{"ref": ARTICLE, "by": "user", "at": "2026-09-08"}])
    assert source_proposals.propose(memory).proposed == 0
