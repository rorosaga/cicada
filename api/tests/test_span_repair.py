"""2026-12-08: the one-time repair of claim spans that no longer point at their words (`span_repair`)."""
from __future__ import annotations

import subprocess

from api.services import evidence, markdown_parser, span_repair
from api.services.claims import Claim, parse_claims, write_claims

EP = "ep_2026-12-01_001"
V1 = "user: notes\nwe target Linux only.\nassistant: noted it"
V2 = "user: notes\nuser: a turn the recapture put back\nwe target Linux only.\nassistant: fine"


def _git(memory, *args):
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args], cwd=memory, check=True,
                   capture_output=True)


def _commit(memory, msg):
    _git(memory, "add", "-A")
    _git(memory, "commit", "-qm", msg)


def _claim(cid, quote, text=V1, ep=EP):
    ev = evidence.verify(None, ep, quote, text=text)
    assert ev.is_span()
    return Claim(id=cid, text=quote, subject="alpha", predicate="says", object=quote, evidence=[ev],
                 source_episodes=[ep], valid_from="2026-12-01")


def _bank(tmp_path):
    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    (memory / "entities").mkdir()
    markdown_parser.write(memory / "episodes" / f"{EP}.md", {"id": EP, "source": "claude-code"}, V1)
    linux, gone = _claim("c1", "we target Linux only"), _claim("c2", "noted it")
    orphan = _claim("c3", "never kept", text="user: never kept")
    body = write_claims("# Alpha\n\nA page.\n", [linux, gone, orphan])
    markdown_parser.write(memory / "entities" / "alpha.md", {"name": "Alpha", "type": "project"}, body)
    _git(memory, "init", "-q")
    _commit(memory, "Sleep")
    markdown_parser.write(memory / "episodes" / f"{EP}.md", {"id": EP, "source": "claude-code"}, V2)
    _commit(memory, "Recapture sessions")
    return memory


def test_the_plan_moves_what_is_there_and_names_what_is_not(tmp_path):
    memory = _bank(tmp_path)
    rows = {r["claim"]: r for r in span_repair.plan(memory)}
    assert rows["c1"]["outcome"] == span_repair.MOVED
    assert V2[rows["c1"]["new_start"]:rows["c1"]["new_end"]] == "we target Linux only"
    assert rows["c1"]["new_hash"] == evidence.body_hash(V2) and rows["c1"]["new_kind"] == "user"
    assert rows["c2"]["outcome"] == span_repair.NO_MATCH          # its words are gone: never guessed
    assert rows["c3"]["outcome"] == span_repair.NO_VERSION        # git holds no version its hash names
    assert "quote" not in rows["c1"] and "text" not in rows["c1"]  # ids and offsets only


def test_apply_moves_only_the_planned_span_in_one_commit(tmp_path):
    memory = _bank(tmp_path)
    page = memory / "entities" / "alpha.md"
    before_raw = page.read_text()
    rows = span_repair.plan(memory)
    checked = span_repair.apply(memory, rows, sleep_running=lambda: False, check=True)
    assert checked.spans == 1 and page.read_text() == before_raw
    result = span_repair.apply(memory, rows, sleep_running=lambda: False)
    assert result.spans == 1 and result.committed
    claims = {c.id: c for c in parse_claims(markdown_parser.parse(page).body)}
    (ev,) = claims["c1"].evidence
    assert evidence.span_status(V2, end=ev.end, hash=ev.hash) == evidence.SPAN_CURRENT
    assert V2[ev.start:ev.end] == "we target Linux only"
    # The other claim lines are byte for byte as they were; the stale ones stay stale.
    old_lines = [l for l in before_raw.splitlines() if '"id": "c2"' in l or '"id": "c3"' in l]
    assert all(l in page.read_text() for l in old_lines)
    log = subprocess.run(["git", "log", "-1", "--format=%B"], cwd=memory, capture_output=True, text=True).stdout
    assert log.startswith("Stale spans re-anchored: 1 span(s) on 1 page(s)") and "Cicada-Author: cicada" in log
    # Applying the same plan again writes nothing: the span it names is no longer on the page.
    again = span_repair.apply(memory, rows, sleep_running=lambda: False)
    assert again.spans == 0 and not again.committed


def test_apply_refuses_while_sleep_runs_and_skips_an_episode_changed_since(tmp_path):
    memory = _bank(tmp_path)
    rows = span_repair.plan(memory)
    try:
        span_repair.apply(memory, rows, sleep_running=lambda: True)
        raise AssertionError("expected a refusal")
    except span_repair.SleepRunning:
        pass
    markdown_parser.write(memory / "episodes" / f"{EP}.md", {"id": EP, "source": "claude-code"}, V2 + "\nuser: more")
    result = span_repair.apply(memory, rows, sleep_running=lambda: False)
    assert result.spans == 0 and result.skipped == {"episode_changed": 1}


def test_a_span_found_only_by_case_is_not_moved(tmp_path):
    """Only the same bytes move: a span the case-insensitive rung found is left stale."""
    memory = _bank(tmp_path)
    markdown_parser.write(memory / "episodes" / f"{EP}.md", {"id": EP, "source": "claude-code"},
                          V2.replace("we target Linux only", "We Target Linux Only"))
    _commit(memory, "edit")
    rows = {r["claim"]: r for r in span_repair.plan(memory)}
    assert rows["c1"]["outcome"] == span_repair.NOT_EXACT
    result = span_repair.apply(memory, list(rows.values()), sleep_running=lambda: False)
    assert result.spans == 0 and not result.committed


def test_apply_checks_the_bytes_again_and_verify_reads_every_row(tmp_path):
    memory = _bank(tmp_path)
    rows = span_repair.plan(memory)
    forged = [dict(r, cited="000000000000") if r["outcome"] == span_repair.MOVED else r for r in rows]
    result = span_repair.apply(memory, forged, sleep_running=lambda: False)
    assert result.spans == 0 and result.skipped == {"bytes_differ": 1}
    span_repair.apply(memory, rows, sleep_running=lambda: False)
    assert span_repair.verify(memory, rows) == {"moved_current_exact": 1, "no_match_left_stale": 1,
                                                 "no_version_left_stale": 1}


def test_a_page_id_with_any_file_name_character_is_written_and_a_path_out_is_not(tmp_path):
    memory = _bank(tmp_path)
    (memory / "entities" / "alpha.md").rename(memory / "entities" / "~-alpha é.md")
    _commit(memory, "rename")
    rows = span_repair.plan(memory)
    assert {r["page"] for r in rows} == {"~-alpha é"}
    escape = [dict(r, page="../episodes/" + EP) for r in rows]
    assert span_repair.apply(memory, escape, sleep_running=lambda: False).skipped == {"page_missing": 1}
    assert span_repair.apply(memory, rows, sleep_running=lambda: False).spans == 1


def test_verify_tells_a_moved_span_from_a_stale_sibling_at_the_same_offsets(tmp_path):
    """A claim minted on two versions holds two entries at the same offsets; only the row's own (new hash) is checked."""
    memory = _bank(tmp_path)
    rows = span_repair.plan(memory)
    span_repair.apply(memory, rows, sleep_running=lambda: False)
    moved = next(r for r in rows if r["outcome"] == span_repair.MOVED)
    page = memory / "entities" / "alpha.md"
    parsed = markdown_parser.parse(page)
    claims = parse_claims(parsed.body)
    for c in claims:
        if c.id == moved["claim"]:
            c.evidence = [evidence.Evidence(episode=EP, start=moved["new_start"], end=moved["new_end"], kind="user",
                                            hash="ffffffffffff"), *c.evidence]
    markdown_parser.write(page, parsed.frontmatter, write_claims(parsed.body, claims))
    assert span_repair.verify(memory, rows)["moved_current_exact"] == 1
