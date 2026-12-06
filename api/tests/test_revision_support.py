"""G104 (2026-12-06): before an edit withdraws a fact, where it is still said is looked for (`revision_support`)."""
from __future__ import annotations

from pathlib import Path

import pytest

from api.services import episode_revision as er, evidence, revision_support as rs
from api.services.claims import Claim

EP = "ep_2026-11-03_001"
OTHER = "ep_2026-11-10_001"
PRIOR = "user: I'm learning to bake sourdough.\nassistant: How are the loaves?\nuser: Decent. I also signed up for a " \
        "woodcarving evening course."
BODY = "user: I'm learning to bake sourdough.\nassistant: How are the loaves?\nuser: Decent."
OTHER_BODY = "user: Alpha, who lives in Bergen, is visiting at Christmas.\nassistant: Wonderful!"


def _rev(prior: str = PRIOR, body: str = BODY) -> er.Revision:
    rev = er.build({"id": EP, "content": body}, prior)
    assert rev is not None
    return rev


def _unplaced(rev: er.Revision, cid: str = "c1") -> Claim:
    """A value whose quote never located: only a ``reasoning`` entry minted on the version read."""
    return Claim(id=cid, text="Woodcarving course status: registered", subject="woodcarving-course",
                 predicate="value-of-status", object="registered", object_kind="literal",
                 evidence=[evidence.reasoning(EP, hash=rev.prior_hash)], source_episodes=[EP], valid_from="2026-11-03")


def _spanned(rev: er.Revision, quote: str, cid: str = "c2") -> Claim:
    ev = evidence.verify(None, EP, quote, text=rev.prior)
    assert ev.is_span()
    return Claim(id=cid, text=quote, subject="alpha", predicate="lives-in", object="bergen", object_kind="node",
                 evidence=[ev], source_episodes=[EP], valid_from="2026-11-03")


def _reader(answers: dict[str, list[tuple[str, str]]], log: list | None = None):
    def fn(prompt: str) -> dict:
        if log is not None:
            log.append(prompt)
        return {"facts": [{"fact": f, "quotes": [{"conversation": c, "words": w} for c, w in qs]}
                          for f, qs in answers.items()]}
    return fn


def _read(monkeypatch, cands, small, main, tmp_path: Path, docs: dict[str, str] | None = None) -> rs.Reading:
    monkeypatch.setattr(rs, "candidates", lambda memory_path, revisions: cands)
    for doc, body in (docs or {}).items():
        (tmp_path / "episodes").mkdir(exist_ok=True)
        (tmp_path / "episodes" / f"{doc}.md").write_text(f"---\nid: {doc}\n---\n{body}", encoding="utf-8")
    return rs.read(tmp_path, {c.rev.episode_id: c.rev for c in cands}, small, main)


# --------------------------------------------------------------------------- which claims are asked about


def test_kinds():
    rev = _rev()
    assert rs.kind_of(_unplaced(rev), rev) == rs.UNPLACED
    gone = _spanned(rev, "I also signed up for a woodcarving evening course")
    kept = _spanned(rev, "I'm learning to bake sourdough", cid="c3")
    assert rs.kind_of(gone, rev) == rs.GONE and rs.kind_of(kept, rev) is None
    assert gone.evidence[0].hash == rev.prior_hash          # read only: the probe re-anchored a copy
    two = _unplaced(rev, cid="c4")
    two.source_episodes.append(OTHER)                        # another conversation already holds it
    human = _unplaced(rev, cid="c5")
    human.source_trust, human.origin = "user_stated", "manual_edit"
    assert rs.kind_of(two, rev) is None and rs.kind_of(human, rev) is None
    grown = er.build({"id": EP, "content": PRIOR + "\nuser: more."}, PRIOR)
    assert rs.kind_of(_unplaced(grown), grown) is None       # nothing was taken out


# --------------------------------------------------------------------------- an unplaced claim, the version read


def test_unplaced_claim_whose_words_were_removed_is_withdrawn_on_two_readings(monkeypatch, tmp_path):
    rev = _rev()
    claim = _unplaced(rev)
    cand = rs.Candidate(claim, rev, rs.UNPLACED, [])
    said = {"F1": [("A", "I also signed up for a woodcarving evening course")]}
    reading = _read(monkeypatch, [cand], _reader(said), _reader(said), tmp_path)
    assert reading.calls == 2 and reading.removed_only == 1
    assert rs.apply([claim], reading.found) == 1
    (ev,) = claim.evidence
    assert ev.is_span() and rev.prior[ev.start:ev.end] == "I also signed up for a woodcarving evening course"
    plan = er.reanchor({"woodcarving-course": [claim]}, {EP: rev})
    assert plan.revised_out == {"c1": EP}                    # the ordinary rule withdraws it now


@pytest.mark.parametrize("second", [{}, {"F1": [("A", "Decent.")]}, None])
def test_one_reading_alone_never_withdraws(monkeypatch, tmp_path, second):
    rev = _rev()
    claim = _unplaced(rev)
    cand = rs.Candidate(claim, rev, rs.UNPLACED, [])
    first = _reader({"F1": [("A", "I also signed up for a woodcarving evening course")]})
    main = None if second is None else _reader(second)
    reading = _read(monkeypatch, [cand], first, main, tmp_path)
    rs.apply([claim], reading.found)
    # Only both readings count: the second's other line, its silence or its failure leaves the claim as it was.
    assert reading.found == {} and claim.evidence == [evidence.reasoning(EP, hash=rev.prior_hash)]
    assert er.reanchor({"x": [claim]}, {EP: rev}).revised_out == {}


def test_unplaced_claim_on_an_unchanged_line_gets_its_span_and_stays(monkeypatch, tmp_path):
    rev = _rev()
    claim = _unplaced(rev)
    said = {"F1": [("A", "i'm learning to bake sourdough")]}
    assert _read(monkeypatch, [rs.Candidate(claim, rev, rs.UNPLACED, [])], _reader(said), _reader({}),
                 tmp_path).found == {}                       # one reading places nothing
    reading = _read(monkeypatch, [rs.Candidate(claim, rev, rs.UNPLACED, [])], _reader(said), _reader(said), tmp_path)
    assert reading.calls == 2
    rs.apply([claim], reading.found)
    plan = er.reanchor({"x": [claim]}, {EP: rev})
    (ev,) = claim.evidence
    assert plan.revised_out == {} and ev.hash == rev.hash and rev.body[ev.start:ev.end] == "I'm learning to bake sourdough"


def test_a_quote_that_does_not_locate_is_nothing(monkeypatch, tmp_path):
    rev = _rev()
    claim = _unplaced(rev)
    reading = _read(monkeypatch, [rs.Candidate(claim, rev, rs.UNPLACED, [])],
                    _reader({"F1": [("A", "registered for a woodcarving course")]}), _reader({}), tmp_path)
    assert reading.found == {} and rs.apply([claim], reading.found) == 0


# --------------------------------------------------------------------------- another conversation says it


def test_a_fact_another_conversation_states_is_kept_with_that_span(monkeypatch, tmp_path):
    prior = "user: My sister Alpha lives in Bergen and works as a sailmaker."
    rev = _rev(prior, "user: My sister Alpha works as a sailmaker.")
    claim = _spanned(rev, "My sister Alpha lives in Bergen")
    log: list[str] = []
    reading = _read(monkeypatch, [rs.Candidate(claim, rev, rs.GONE, [OTHER])],
                    _reader({"F1": [("A", "Alpha, who lives in Bergen"), ("B", "nothing")]}, log),
                    _reader({"F1": [("A", "who lives in Bergen")]}), tmp_path, docs={OTHER: OTHER_BODY})
    assert "CONVERSATION A:\nuser: Alpha, who lives in Bergen" in log[0] and "(look in: A)" in log[0]
    assert rs.apply([claim], reading.found) == 1 and rs.apply([claim], reading.found) == 0   # idempotent
    assert claim.source_episodes == [EP, OTHER]
    assert [OTHER_BODY[e.start:e.end] for e in claim.evidence if e.episode == OTHER] == [
        "Alpha, who lives in Bergen", "who lives in Bergen"]
    assert er.reanchor({"alpha": [claim]}, {EP: rev}).revised_out == {}


def test_a_gone_claim_is_never_placed_on_the_version_read(monkeypatch, tmp_path):
    prior = "user: My sister Alpha lives in Bergen and works as a sailmaker."
    rev = _rev(prior, "user: My sister Alpha works as a sailmaker.")
    claim = _spanned(rev, "My sister Alpha lives in Bergen")
    reading = _read(monkeypatch, [rs.Candidate(claim, rev, rs.GONE, [OTHER])],
                    _reader({"F1": [("A", "My sister Alpha works as a sailmaker")]}), None, tmp_path,
                    docs={OTHER: OTHER_BODY})
    assert reading.found == {}
    assert er.reanchor({"alpha": [claim]}, {EP: rev}).revised_out == {"c2": EP}


def test_no_candidate_no_call(monkeypatch, tmp_path):
    calls: list[str] = []
    assert _read(monkeypatch, [], _reader({}, calls), _reader({}, calls), tmp_path).calls == 0 and not calls


def test_a_failed_or_unreadable_reading_finds_nothing(monkeypatch, tmp_path):
    rev = _rev()
    claim = _unplaced(rev)

    def boom(prompt):
        raise RuntimeError("engine")

    cand = rs.Candidate(claim, rev, rs.UNPLACED, [])
    assert _read(monkeypatch, [cand], boom, boom, tmp_path).found == {}
    assert _read(monkeypatch, [cand], lambda p: {"facts": "no"}, boom, tmp_path).found == {}


def test_a_span_beside_a_reasoning_entry_is_looked_for(monkeypatch, tmp_path):
    """Two quotes, one located: the ``reasoning`` entry alone kept the claim from the re-anchor's close (r13)."""
    rev = _rev()
    claim = _unplaced(rev)
    claim.evidence.insert(0, evidence.verify(None, EP, "I also signed up for a woodcarving evening course", text=PRIOR))
    assert er.reanchor({"x": [_unplaced(rev)]}, {EP: rev}).revised_out == {}
    assert rs.kind_of(claim, rev) == rs.UNPLACED
    beside = _unplaced(rev, cid="c9")
    beside.evidence.insert(0, evidence.verify(None, EP, "I'm learning to bake sourdough", text=PRIOR))
    assert rs.kind_of(beside, rev) is None                    # its located words are still there: it stays anyway
    said = {"F1": [("A", "signed up for a woodcarving evening course")]}
    reading = _read(monkeypatch, [rs.Candidate(claim, rev, rs.UNPLACED, [])], _reader(said), _reader(said), tmp_path)
    rs.apply([claim], reading.found)
    assert all(e.is_span() for e in claim.evidence)
    assert er.reanchor({"x": [claim]}, {EP: rev}).revised_out == {"c1": EP}


def test_another_conversation_counts_only_where_both_readings_place_it(monkeypatch, tmp_path):
    prior = "user: My sister Alpha lives in Bergen and works as a sailmaker."
    rev = _rev(prior, "user: My sister Alpha works as a sailmaker.")
    claim = _spanned(rev, "My sister Alpha lives in Bergen")
    cand = rs.Candidate(claim, rev, rs.GONE, [OTHER])
    first = _reader({"F1": [("A", "Alpha, who lives in Bergen")]})
    for second in (_reader({}), _reader({"F1": [("A", "Wonderful!")]}), None):
        assert _read(monkeypatch, [cand], first, second, tmp_path, docs={OTHER: OTHER_BODY}).found == {}
    assert er.reanchor({"alpha": [claim]}, {EP: rev}).revised_out == {"c2": EP}


def test_the_other_conversations_looked_in(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from api.services import bank_index, pending_store

    pages = {"me": ({"owner": True, "source_episodes": ["e1", "e2", "e3"]}),
             "alpha": {"source_episodes": [EP, "e1", "e2", "e4"]}, "bergen": {"source_episodes": [EP, "e2"]}}
    monkeypatch.setattr(bank_index, "files", lambda m, sub: [SimpleNamespace(path=tmp_path / f"{k}.md", frontmatter=v)
                                                             for k, v in pages.items()])
    monkeypatch.setattr(pending_store, "load", lambda m: [])
    others = rs._others_of(tmp_path)  # noqa: SLF001
    assert others(["alpha", "bergen"], EP) == ["e2", "e1", "e4"]   # both things first, then the more particular one
    assert others(["me"], EP) == [] and others(["alpha", "me"], EP) == ["e1", "e2", "e4"]
