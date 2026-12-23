"""The steps of Sleep's tail after the web context (2026-12-23): on a big memory none had run to its end on a plan for a
while, since the web context held the event loop until the watchdog restarted the backend. The ones that read every saved
page, every page or every open question do it in a worker thread, so a request made meanwhile is answered."""
from __future__ import annotations

import asyncio
import threading

from _synthetic_bank import _bank, _entity
from test_sleep_link_backfill import _settings

from api.services import (bank_index, engine_select, graph_builder, inbox_questions, link_enrichment, link_recon,
                          sleep_cycle)

DESCRIPTION = "A made up page about Alpha Project, long enough to be read as a description of what it is about. " * 2


def _record(monkeypatch, targets):
    seen: dict[str, set[int]] = {}
    for module, name in targets:
        real = getattr(module, name)

        def wrapper(*a, _real=real, _name=name, **kw):
            seen.setdefault(_name, set()).add(threading.get_ident())
            return _real(*a, **kw)

        monkeypatch.setattr(module, name, wrapper)
    return seen


def test_the_link_backfill_reads_the_bank_off_the_event_loop(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = _bank(tmp_path)
    _entity(memory, "media-made-up", type="media", name="A made up page",
            media={"url": "https://example.com/made-up", "media_type": "bookmark"},
            body=f"## Description\n{DESCRIPTION}\n")
    bank_index.invalidate()
    seen = _record(monkeypatch, [(link_enrichment, "scan_backfill"), (link_recon, "scan_recon"),
                                 (sleep_cycle, "_load_existing_entities"),
                                 (graph_builder, "regenerate_edges_from_claims")])

    async def resolved(settings, **_k):
        return settings, "stub"

    async def extract(_text, _settings):
        return [{"name": "Alpha Project", "type": "project", "confidence": 0.6}]

    monkeypatch.setattr(engine_select, "resolve_settings", resolved)
    monkeypatch.setattr(link_recon, "default_extract", extract)
    monkeypatch.setattr(link_recon, "_default_indexer", lambda _m: None)

    async def go():
        await sleep_cycle._backfill_links_safely(memory, _settings(memory), user_triggered=True)
        return threading.get_ident()

    loop = asyncio.run(go())
    assert set(seen) == {"scan_backfill", "scan_recon", "_load_existing_entities", "regenerate_edges_from_claims"}
    assert [name for name, threads in seen.items() if loop in threads] == []


def test_the_idle_question_refresh_runs_off_the_event_loop(tmp_path, monkeypatch):
    memory = _bank(tmp_path)
    seen = _record(monkeypatch, [(inbox_questions, "refresh_open_questions")])

    async def go():
        await sleep_cycle._refresh_questions_safely(memory, _settings(memory))
        return threading.get_ident()

    loop = asyncio.run(go())
    assert seen["refresh_open_questions"] and loop not in seen["refresh_open_questions"]
