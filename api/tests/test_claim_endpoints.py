"""Tests for M5b Part 2 — claim read endpoints + transclusion resolver.

Per ``docs/goals/d2-companion-showcase.md`` (the authoritative API contract):

- ``GET /entities/{id}/claims`` → ``ClaimListResponse {claims}``
- ``GET /entities/{id}/timeline?predicate=&context=`` → ``ClaimTimeline``
- ``GET /transclude?ref=<urlencoded>`` → ``TransclusionPayload``

All hermetic: tmp memory workspaces, router functions called directly with a
fake Settings (the pattern from test_contributors.py). No live app, no models.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from api.services import markdown_parser
from api.services.claims import Claim, write_claims
from api.services.transclusion_resolver import resolve_transclusion


def run(coro):
    return asyncio.run(coro)


class _FakeSettings:
    def __init__(self, memory_path: Path):
        self.memory_path = memory_path


def _write_page(memory_path, stem, name, claims, body_prose="A page.", **fm_extra):
    entities_dir = memory_path / "entities"
    entities_dir.mkdir(parents=True, exist_ok=True)
    fm = {"name": name, "type": "concept", "status": "active"}
    fm.update(fm_extra)
    markdown_parser.write(entities_dir / f"{stem}.md", fm, write_claims(body_prose, claims))


# --------------------------------------------------------------------------- #
# GET /entities/{id}/claims
# --------------------------------------------------------------------------- #


def test_claims_endpoint_returns_valid_claims_only_by_default(tmp_path):
    from api.routers import claims as claims_router

    _write_page(
        tmp_path,
        "cicada",
        "Cicada",
        [
            Claim(id="clm_v", text="Cicada uses sqlite-vec.", subject="cicada",
                  predicate="uses", object="sqlite-vec", context="engineering"),
            Claim(id="clm_c", text="Cicada used postgres.", subject="cicada",
                  predicate="uses", object="postgres", context="engineering",
                  valid_from="2026-01-15", valid_to="2026-05-05", superseded_by="clm_v"),
        ],
    )
    resp = run(claims_router.get_entity_claims("cicada", settings=_FakeSettings(tmp_path)))
    ids = [c.id for c in resp.claims]
    assert ids == ["clm_v"]


def test_claims_endpoint_includes_superseded_when_asked(tmp_path):
    from api.routers import claims as claims_router

    _write_page(
        tmp_path,
        "cicada",
        "Cicada",
        [
            Claim(id="clm_v", text="Cicada uses sqlite-vec.", subject="cicada",
                  predicate="uses", object="sqlite-vec"),
            Claim(id="clm_c", text="Cicada used postgres.", subject="cicada",
                  predicate="uses", object="postgres", valid_to="2026-05-05"),
        ],
    )
    resp = run(claims_router.get_entity_claims(
        "cicada", include_superseded=True, settings=_FakeSettings(tmp_path)
    ))
    assert {c.id for c in resp.claims} == {"clm_v", "clm_c"}


def test_claims_endpoint_missing_entity_404(tmp_path):
    from fastapi import HTTPException

    from api.routers import claims as claims_router

    (tmp_path / "entities").mkdir()
    try:
        run(claims_router.get_entity_claims("nope", settings=_FakeSettings(tmp_path)))
        assert False, "expected 404"
    except HTTPException as exc:
        assert exc.status_code == 404


def test_claims_endpoint_wire_fields_camelcase(tmp_path):
    from api.routers import claims as claims_router

    _write_page(
        tmp_path,
        "cicada",
        "Cicada",
        [Claim(id="clm_v", text="x", subject="cicada", object_kind="node",
               valid_from="2026-05-05", source_episodes=["ep_1"], authored_by="seed")],
    )
    resp = run(claims_router.get_entity_claims("cicada", settings=_FakeSettings(tmp_path)))
    dumped = resp.model_dump(by_alias=True)["claims"][0]
    assert "objectKind" in dumped
    assert "validFrom" in dumped
    assert "sourceEpisodes" in dumped
    assert "authoredBy" in dumped


# --------------------------------------------------------------------------- #
# GET /entities/{id}/timeline
# --------------------------------------------------------------------------- #


def test_timeline_returns_superseded_chain_newest_first(tmp_path):
    from api.routers import claims as claims_router

    _write_page(
        tmp_path,
        "cicada",
        "Cicada",
        [
            Claim(id="clm_old", text="Cicada uses postgres.", subject="cicada",
                  predicate="uses", object="postgres", context="engineering",
                  valid_from="2026-01-15", valid_to="2026-05-05",
                  superseded_by="clm_new"),
            Claim(id="clm_new", text="Cicada uses sqlite-vec.", subject="cicada",
                  predicate="uses", object="sqlite-vec", context="engineering",
                  valid_from="2026-05-05", valid_to=None, supersedes="clm_old"),
            # a different key that must NOT appear in this timeline
            Claim(id="clm_other", text="Cicada relates to fastapi.", subject="cicada",
                  predicate="relates-to", object="fastapi", context="engineering"),
        ],
    )
    tl = run(claims_router.get_entity_timeline(
        "cicada", predicate="uses", context="engineering",
        settings=_FakeSettings(tmp_path),
    ))
    assert tl.subject == "cicada"
    assert tl.predicate == "uses"
    assert tl.context == "engineering"
    # newest first: the currently-valid claim leads, the closed one follows
    assert [c.id for c in tl.claims] == ["clm_new", "clm_old"]


def test_timeline_empty_key_returns_empty_claims(tmp_path):
    from api.routers import claims as claims_router

    _write_page(
        tmp_path, "cicada", "Cicada",
        [Claim(id="clm_v", text="x", subject="cicada", predicate="uses",
               object="sqlite-vec", context="engineering")],
    )
    tl = run(claims_router.get_entity_timeline(
        "cicada", predicate="values", context="family",
        settings=_FakeSettings(tmp_path),
    ))
    assert tl.claims == []
    assert tl.predicate == "values"


def test_timeline_missing_entity_404(tmp_path):
    from fastapi import HTTPException

    from api.routers import claims as claims_router

    (tmp_path / "entities").mkdir()
    try:
        run(claims_router.get_entity_timeline(
            "nope", predicate="uses", context="general",
            settings=_FakeSettings(tmp_path),
        ))
        assert False, "expected 404"
    except HTTPException as exc:
        assert exc.status_code == 404


# --------------------------------------------------------------------------- #
# transclusion resolver (the service) + GET /transclude
# --------------------------------------------------------------------------- #


def test_transclude_bare_subject(tmp_path):
    _write_page(
        tmp_path, "cicada", "Cicada",
        [Claim(id="clm_v", text="Cicada uses sqlite-vec.", subject="cicada",
               predicate="uses", object="sqlite-vec")],
        body_prose="Cicada is a memory system.",
    )
    payload = resolve_transclusion(tmp_path, "cicada")
    assert payload.kind == "entity"
    assert payload.resolved is True
    assert payload.title == "Cicada"
    assert payload.summary  # a one-liner summary


def test_transclude_facet(tmp_path):
    _write_page(
        tmp_path, "rodrigo", "Rodrigo",
        [
            Claim(id="clm_eng", text="Rodrigo values shipping fast.", subject="rodrigo",
                  predicate="values", object="speed", context="engineering"),
            Claim(id="clm_fam", text="Rodrigo values presence.", subject="rodrigo",
                  predicate="values", object="presence", context="family"),
        ],
    )
    payload = resolve_transclusion(tmp_path, "rodrigo#engineering")
    assert payload.kind == "facet"
    assert payload.resolved is True
    assert {c.id for c in payload.claims} == {"clm_eng"}


def test_transclude_single_claim(tmp_path):
    _write_page(
        tmp_path, "cicada", "Cicada",
        [Claim(id="clm_2026-05-05_009", text="Cicada uses sqlite-vec.", subject="cicada",
               predicate="uses", object="sqlite-vec")],
    )
    payload = resolve_transclusion(tmp_path, "claim:clm_2026-05-05_009")
    assert payload.kind == "claim"
    assert payload.resolved is True
    assert [c.id for c in payload.claims] == ["clm_2026-05-05_009"]


def test_transclude_context_query(tmp_path):
    _write_page(
        tmp_path, "rodrigo", "Rodrigo",
        [
            Claim(id="clm_eng", text="Rodrigo values speed.", subject="rodrigo",
                  predicate="values", object="speed", context="engineering"),
            Claim(id="clm_fam", text="Rodrigo values presence.", subject="rodrigo",
                  predicate="values", object="presence", context="family"),
        ],
    )
    payload = resolve_transclusion(tmp_path, "rodrigo?context=engineering")
    # a perspective slice = all valid claims in that context
    assert {c.id for c in payload.claims} == {"clm_eng"}
    assert payload.resolved is True


def test_transclude_missing_subject_soft_stub(tmp_path):
    (tmp_path / "entities").mkdir()
    payload = resolve_transclusion(tmp_path, "ghost")
    assert payload.resolved is False
    assert payload.ref == "ghost"
    # never raises; returns a stub the UI renders as "⚠ not found"


def test_transclude_missing_claim_soft_stub(tmp_path):
    _write_page(
        tmp_path, "cicada", "Cicada",
        [Claim(id="clm_real", text="x", subject="cicada")],
    )
    payload = resolve_transclusion(tmp_path, "claim:clm_ghost")
    assert payload.resolved is False


def test_transclude_excludes_superseded_facet_claims(tmp_path):
    _write_page(
        tmp_path, "cicada", "Cicada",
        [
            Claim(id="clm_v", text="uses sqlite-vec", subject="cicada",
                  predicate="uses", object="sqlite-vec", context="engineering"),
            Claim(id="clm_c", text="used postgres", subject="cicada",
                  predicate="uses", object="postgres", context="engineering",
                  valid_to="2026-05-05"),
        ],
    )
    payload = resolve_transclusion(tmp_path, "cicada#engineering")
    assert {c.id for c in payload.claims} == {"clm_v"}


def test_transclude_depth_cap_does_not_loop(tmp_path):
    # a page that transcludes itself by context must not recurse infinitely
    _write_page(
        tmp_path, "cicada", "Cicada",
        [Claim(id="clm_v", text="x", subject="cicada", context="engineering")],
        body_prose="![[cicada#engineering]]",
    )
    # depth-cap + cycle-guard: resolving still returns (no hang / no RecursionError)
    payload = resolve_transclusion(tmp_path, "cicada", depth=0)
    assert payload.resolved is True


def test_transclude_cycle_guard(tmp_path):
    payload = resolve_transclusion(tmp_path, "cicada", visited={"cicada"})
    # already-visited ref degrades to an unresolved stub rather than recursing
    assert payload.resolved is False


def test_transclude_endpoint_urlencoded_ref(tmp_path):
    from api.routers import claims as claims_router

    _write_page(
        tmp_path, "rodrigo", "Rodrigo",
        [Claim(id="clm_eng", text="Rodrigo values speed.", subject="rodrigo",
               context="engineering")],
    )
    # the router receives the already-decoded query param ("rodrigo#engineering")
    payload = run(claims_router.get_transclusion(
        ref="rodrigo#engineering", settings=_FakeSettings(tmp_path)
    ))
    assert payload.kind == "facet"
    assert payload.resolved is True


def test_transclude_endpoint_empty_ref_soft_stub(tmp_path):
    from api.routers import claims as claims_router

    (tmp_path / "entities").mkdir()
    payload = run(claims_router.get_transclusion(ref="", settings=_FakeSettings(tmp_path)))
    assert payload.resolved is False


# --------------------------------------------------------------------------- #
# G118 slice 1 — `evidence` rides the claim projections, camelCase, additive
# --------------------------------------------------------------------------- #


def test_claims_endpoint_projects_evidence_camelcase(tmp_path):
    from api.routers import claims as claims_router
    from api.services.claims import Evidence

    _write_page(tmp_path, "alpha-project", "Alpha Project", [
        Claim(id="clm_e", text="alpha-project uses sqlite-vec", subject="alpha-project", predicate="uses",
              object="sqlite-vec", context="engineering",
              evidence=[Evidence(episode="ep_2026-09-01_001", start=6, end=40, kind="user", hash="0123456789ab")]),
        Claim(id="clm_legacy", text="alpha-project uses git", subject="alpha-project", predicate="uses",
              object="git", context="engineering"),
    ])
    resp = run(claims_router.get_entity_claims("alpha-project", settings=_FakeSettings(tmp_path)))
    by_id = {c.id: c for c in resp.claims}
    assert by_id["clm_legacy"].evidence == []
    (ev,) = by_id["clm_e"].evidence
    assert (ev.episode, ev.start, ev.end, ev.kind, ev.hash) == ("ep_2026-09-01_001", 6, 40, "user", "0123456789ab")
    wire = {c["id"]: c for c in resp.model_dump(by_alias=True)["claims"]}
    assert wire["clm_legacy"]["evidence"] == []
    # Round 4 C3 adds `model`/`effort`, derived at read (null for a `user` span); ruling 34 adds the `day` it was said.
    assert set(wire["clm_e"]["evidence"][0]) == {"episode", "start", "end", "kind", "hash", "model", "effort", "day"}
    assert "sourceEpisodes" in wire["clm_e"]  # the rest of the shape is untouched (camelCase)
    tl = run(claims_router.get_entity_timeline("alpha-project", predicate="uses", context="engineering",
                                               settings=_FakeSettings(tmp_path)))
    assert {c.id: len(c.evidence) for c in tl.claims} == {"clm_e": 1, "clm_legacy": 0}


# --------------------------------------------------------------------------- #
# G141 R-PJB10 — event claims only with include_events
# --------------------------------------------------------------------------- #


def test_claims_endpoint_hides_events_unless_asked(tmp_path):
    """The shipped card calls any (predicate, context) key with two claims
    "contested" — two happenings would grow a bogus row, so events are opt-in."""
    from api.routers import claims as claims_router

    _write_page(
        tmp_path, "alpha-project", "Alpha Project",
        [
            Claim(id="clm_u", text="Alpha uses sqlite-vec.", subject="alpha-project",
                  predicate="uses", object="sqlite-vec"),
            Claim(id="clm_h1", text="Started the arm rewrite", subject="alpha-project", predicate="happened",
                  object="started the arm rewrite", object_kind="literal", valid_from="2026-09-20",
                  status="ongoing", date_basis="written"),
            Claim(id="clm_m1", text="First grasp", subject="alpha-project", predicate="milestone",
                  object="first-grasp", object_kind="literal", valid_from="2026-09-20", status="planned",
                  target="2026-10-01", participants=[{"role": "with", "entity": "hana-example"}]),
        ],
    )
    settings = _FakeSettings(tmp_path)
    resp = run(claims_router.get_entity_claims("alpha-project", settings=settings))
    assert [c.id for c in resp.claims] == ["clm_u"]
    resp = run(claims_router.get_entity_claims("alpha-project", include_events=True, settings=settings))
    assert [c.id for c in resp.claims] == ["clm_u", "clm_h1", "clm_m1"]
    wire = resp.claims[2].model_dump(by_alias=True)
    assert (wire["status"], wire["target"], wire["participants"]) == (
        "planned", "2026-10-01", [{"role": "with", "surface": None, "entity": "hana-example", "url": None}])
    assert wire["dateBasis"] is None and "expectedEnd" in wire


def test_the_model_join_never_runs_on_the_event_loop(tmp_path, monkeypatch):
    """Round 4 final review #2: the C3 model join scans the episode index and
    reads cited capture bodies — seconds cold on a big bank. `/claims`,
    `/timeline` and `/transclude` build it in the threadpool, never on the loop
    where it would stall SSE and every other request."""
    from api.routers import claims as claims_router
    from api.services import turn_authorship

    _write_page(tmp_path, "cicada", "Cicada", [
        Claim(id="clm_v", text="Cicada uses sqlite-vec.", subject="cicada",
              predicate="uses", object="sqlite-vec", context="engineering")])
    real = turn_authorship.TurnAuthorship
    seen: list[bool] = []

    def spy(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append(True)
        except RuntimeError:
            seen.append(False)
        return real(*args, **kwargs)

    monkeypatch.setattr(turn_authorship, "TurnAuthorship", spy)
    s = _FakeSettings(tmp_path)
    run(claims_router.get_entity_claims("cicada", settings=s))
    run(claims_router.get_entity_timeline("cicada", predicate="uses", context="engineering", settings=s))
    run(claims_router.get_transclusion(ref="cicada", settings=s))
    assert seen and not any(seen), "the model join must not run on the event loop"


def test_claims_endpoint_answer_is_kept_until_the_page_moves(tmp_path):
    """A page's claim list is kept between reads (2026-11-09) and rebuilt the moment the page is written."""
    from api.routers import claims as claims_router

    claims_router._MEMO.clear()
    settings = _FakeSettings(tmp_path)
    one = Claim(id="clm_a", text="Alpha uses sqlite-vec.", subject="alpha-project", predicate="uses", object="sqlite-vec")
    _write_page(tmp_path, "alpha-project", "Alpha Project", [one])
    first = run(claims_router.get_entity_claims("alpha-project", settings=settings))
    assert run(claims_router.get_entity_claims("alpha-project", settings=settings)) is first
    two = Claim(id="clm_b", text="Alpha uses FTS5.", subject="alpha-project", predicate="uses", object="fts5")
    _write_page(tmp_path, "alpha-project", "Alpha Project", [one, two])
    assert [c.id for c in run(claims_router.get_entity_claims("alpha-project", settings=settings)).claims] == ["clm_a", "clm_b"]
