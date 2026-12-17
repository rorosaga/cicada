"""G104 shape 3 (2026-12-06): the same-slot rule never replaces a claim the person picked in the inbox.

Driven through the resolver the route calls (`inbox_service.resolve`) and real Sleep passes on a scratch bank, with the
story harness of `test_revision_pairs`."""
from __future__ import annotations

import asyncio
import re

from api.services import markdown_parser
from api.tests.test_revision_cascade_sleep import _claims_of, _commit, _git, _revise, _run
from api.tests.test_revision_pairs import EP, LIA, _moves, _open_days, lia, story

PICK = LIA.replace("She leaves on 5 December,", "She leaves on 5 December, or maybe 8 December,")


def _plans(chunk):
    """The first read writes both plans (two wordings, so two slots); a re-read writes what the edit says."""
    out = lia(reread="is moving to")(chunk)
    maybe = re.search(r"or maybe (\d+) December", chunk)
    if maybe:
        out["relationships"].append({"source": "Lia Prueba", "target": "Valencia", "label": "moves to",
                                     "starts": f"2026-12-{int(maybe[1]):02d}",
                                     "evidence_quote": "Lia Prueba moves to Valencia"})
    return out


def _settings(memory):
    return type("S", (), {"memory_path": memory, "inbox_defer_days": 30, "litellm_model": "test-model",
                          "litellm_disambiguation_model": "", "consolidation_model": "", "llm_mode": "byok",
                          "effective_consolidation_model": "test-model"})()


def _pick(memory, monkeypatch, key):
    """The person answers a two-option question about the two plans: ``a`` the 5th, ``b`` the 8th."""
    from api.models.schemas import InboxResolveRequest
    from api.services import inbox_service

    _git(memory, "config", "user.email", "test@cicada.local")
    _git(memory, "config", "user.name", "Cicada Test")
    first, other = sorted((c for c in _claims_of(memory, "lia-prueba") if c.object == "valencia"),
                          key=lambda c: str(c.valid_from))
    (memory / "inbox").mkdir(exist_ok=True)
    markdown_parser.write(memory / "inbox" / "inbox-901.md", {
        "kind": "conflict", "required_input": "choice", "status": "pending", "priority": 0.8,
        "entity_id": "lia-prueba", "entity_name": "Lia Prueba", "title": "When does Lia Prueba move?",
        "question": "When does Lia Prueba move?", "created_date": "2026-11-08", "predicate": first.predicate,
        "allow_other": True, "allow_defer": True,
        "options": [{"key": "a", "label": "valencia", "claim_id": first.id, "observed_at": "2026-11-07"},
                    {"key": "b", "label": "valencia", "claim_id": other.id, "observed_at": "2026-11-07"}]},
        "Two days for one move.")
    _commit(memory, "question")

    async def _no_synthesis(**kw):
        return kw["new_description"]

    monkeypatch.setattr("api.services.conflict_resolver._synthesize_entity_update", _no_synthesis)
    asyncio.run(inbox_service.resolve("inbox-901", InboxResolveRequest(action="resolve", optionKey=key),
                                      _settings(memory)))
    _commit(memory, "answer")
    return first, other


def test_an_edit_of_a_picked_claims_day_in_its_own_slot_never_replaces_the_pick(tmp_path, monkeypatch):
    memory, _ = story(tmp_path, monkeypatch, [(PICK, _plans)])
    first, other = _pick(memory, monkeypatch, "b")
    assert _open_days(memory) == ["2026-12-08"]                      # the person's pick
    edited = PICK.replace("or maybe 8 December", "or maybe 10 December")
    _revise(memory, EP, PICK, edited)
    _run(memory, monkeypatch, _plans)
    _commit(memory, "Sleep cycle")
    # origin/dev (2026-12-06): the same-slot rule closed the pick and made the 10th current. Now the pick stands and
    # the re-read's day meets it as a restatement, as before that rule existed.
    assert _open_days(memory) == ["2026-12-08"]
    kept = next(c for c in _claims_of(memory, "lia-prueba") if c.id == other.id)
    assert kept.valid_to is None and kept.picked


def test_the_pick_is_written_on_the_winner_only_and_round_trips(tmp_path, monkeypatch):
    from api.services.claims import parse_claims, write_claims

    memory, _ = story(tmp_path, monkeypatch, [(PICK, _plans)])
    first, other = _pick(memory, monkeypatch, "b")
    claims = {c.id: c for c in _claims_of(memory, "lia-prueba")}
    assert claims[other.id].picked and claims[first.id].picked is None
    body = write_claims("## Summary\nX.\n", list(claims.values()))
    again = {c.id: c for c in parse_claims(body, strict=True)}
    assert again[other.id].picked == claims[other.id].picked and "picked" not in again[first.id].to_dict()


# ---- unit: each revision rule that could close a picked claim ----

def _value(cid, quote, value, body, **kw):
    from api.services import evidence
    from api.services.claims import Claim

    ev = evidence.verify(None, EP, quote, text=body)
    return Claim(id=cid, text=quote, subject="alpha", predicate="value-of-review-day", object=value,
                 object_kind="literal", evidence=[ev], source_episodes=[EP], valid_from="2026-11-03",
                 recorded_at="2026-11-03", decayed_through="2026-11-03", **kw)


def _settings_unit():
    from types import SimpleNamespace

    return SimpleNamespace(memory_path=None, litellm_model="fake", archive_threshold=0.2, decay_nudge_threshold=0.4)


def _rev(prior, body):
    from api.services import episode_revision as er

    return er.build({"id": EP, "content": body}, prior)


def test_a_picked_value_the_edit_took_out_is_asked_about_never_replaced():
    from api.services import episode_revision as er
    from api.services.claim_reconciler import reconcile_stage3

    body = "user: the review is on Thursday."
    rev = _rev("user: the review is on Friday.", body)
    old = _value("old", "the review is on Friday", "Friday", rev.prior, picked="2026-11-03")
    pages = {"alpha": [old]}
    plan = er.reanchor(pages, {EP: rev})
    assert plan.revised_out == {"old": EP}
    new = _value("new", "the review is on Thursday", "Thursday", body)
    out, nudges, audit = reconcile_stage3([new], pages, _settings_unit(), now_date="2026-11-04", decay=False,
                                          revised=plan.revised_out)
    assert old.valid_to is None and old.superseded_by is None
    assert len(nudges) == 1 and {n["claim_id"] for n in nudges} == {"new"}
    assert {"action": "revision_kept", "kept": "old", "why": "picked", "asked": "new"} in audit
    assert er.settle(out, plan, {EP: rev}, "2026-11-04", audit) == 0 and old.valid_to is None


def test_a_picked_claim_whose_words_were_removed_is_kept_not_withdrawn():
    from api.services import episode_revision as er

    rev = _rev("user: the review is on Friday.\nwe target Linux only.", "user: the review is on Friday.")
    linux = _value("linux", "we target Linux only", "Linux", rev.prior, picked="2026-11-03")
    pages = {"alpha": [linux]}
    plan = er.reanchor(pages, {EP: rev})
    assert plan.revised_out == {"linux": EP}
    audit: list = []
    assert er.settle(pages, plan, {EP: rev}, "2026-11-04", audit) == 0
    assert linux.valid_to is None and {"action": "revision_kept", "kept": "linux", "why": "picked"} in audit


def test_a_picked_claim_is_never_a_pair_even_with_no_link_to_its_loser():
    from api.services import revision_pairs
    from api.tests.test_revision_pairs import _claim

    assert revision_pairs.won_elsewhere(_claim("old", "is-moving-to", "2026-12-05", picked="2026-11-08"), EP, [])
    assert not revision_pairs.won_elsewhere(_claim("old", "is-moving-to", "2026-12-05"), EP, [])
