"""What one remote turn costs on the server, tool by tool, on a synthetic bank (mcp_speed, 2026-12-02).

    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.perf.remote_turn --bank <dir>/bank [--runs 7]

Drives ``RemoteRuntime.call`` in process the way the connector's ``/mcp`` does, with every scope a signed-in app holds,
and prints p50/p95 per tool, the reply sizes, and Ask split into its stages: retrieval and prompt (``answer_query`` up
to the model call), the hold-back scan over the prompt, and the model (a stand-in that answers at once, so the figure is
Cicada's own time; the model's time is the engine's and is read from the ledger). Nothing leaves the machine: the
probe blocks sockets, and the search model is the one already on disk under ``--models`` (the person's own, read only)
or none (words only).
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from pathlib import Path

from benchmarks.scale import isolate

QUESTIONS = (
    "what did I decide about alpha3-project",
    "who is owner example working with lately",
    "what is the status of alpha-0042",
)


def _pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p * (len(ordered) - 1)))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True, type=Path)
    ap.add_argument("--runs", type=int, default=7)
    ap.add_argument("--models", type=Path, default=None, help="a folder holding the on-device search model")
    a = ap.parse_args()
    bank = a.bank.resolve()
    isolate.pin_bank(bank)
    if a.models:
        target = isolate.HOME / ".cicada" / "models"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.symlink_to(a.models.resolve())
        os.environ["HF_HUB_OFFLINE"] = "1"

    import socket

    def no_network(*args, **kwargs):
        raise RuntimeError("offline probe forbids network access")
    socket.socket.connect = no_network
    socket.create_connection = no_network

    from api.remote import catalog, runtime as remote_runtime
    from api.services import ask_service, sensitive_hold

    connector = catalog.Connector(id="probe001", label="probe", app="claude", scopes=frozenset(catalog.SCOPES),
                                  created_at="2026-12-02T00:00:00Z", auth="oauth", last_client="claude-ai")
    rt = remote_runtime.RemoteRuntime(memory_path=lambda: bank, sleep_running=lambda: False,
                                      backend_url="http://127.0.0.1:9")

    prompts: list[str] = []
    model_ms: list[float] = []

    def fake_llm(prompt: str) -> str:
        prompts.append(prompt)
        t = time.perf_counter()
        sensitive_hold.hold_back([{"role": "user", "content": prompt}], bank)
        model_ms.append((time.perf_counter() - t) * 1000)
        return json.dumps({"answer": "probe", "confidence": 0.5, "used_entities": [], "gaps": []})

    # The remote ask posts to the backend; here the backend is down, so it answers directly through ask_service.
    ask_service._default_llm_fn = lambda *a, **k: fake_llm   # noqa: SLF001 — the probe's stand-in engine
    ask_service.scoped_llm_fn = lambda resolved: fake_llm
    from api.services import engine_readiness, engine_select

    engine_readiness.key_missing = lambda *a, **k: False

    async def resolved(settings, **kw):
        return settings, "probe"
    engine_select.resolve_settings = resolved
    from loguru import logger

    logger.remove()

    first = rt.call(connector, "cicada_handshake", {})[0]
    handle = str(first).split("conversation=\"", 1)[1].split("\"", 1)[0] if "conversation=\"" in str(first) else ""

    plan = [
        ("cicada_handshake", lambda q: {}),
        ("cicada_capture_turns", lambda q: {"conversation": handle, "message": q, "previous_reply": "ok"}),
        ("cicada_check_nudges", lambda q: {"conversation": handle, "mode": "ask", "topic": q}),
        ("cicada_recall", lambda q: {"conversation": handle, "query": q}),
        ("cicada_ask", lambda q: {"conversation": handle, "query": q}),
        ("cicada_recall_detail", lambda q: {"conversation": handle, "entity_id": "alpha3-project"}),
    ]
    rows = {}
    for tool, args in plan:
        times, sizes, statuses = [], [], set()
        for i in range(a.runs):
            q = QUESTIONS[i % len(QUESTIONS)]
            t = time.perf_counter()
            text, status = rt.call(connector, tool, args(q))
            times.append((time.perf_counter() - t) * 1000)
            sizes.append(len(str(text)))
            statuses.add(status)
        rows[tool] = {"first_ms": round(times[0]), "p50_ms": round(statistics.median(times[1:] or times)),
                      "p95_ms": round(_pct(times[1:] or times, 0.95)), "chars": max(sizes),
                      "status": sorted(statuses)}
    rows["ask:hold_back_scan"] = {"p50_ms": round(statistics.median(model_ms)), "p95_ms": round(_pct(model_ms, .95)),
                                  "prompt_chars": max(len(p) for p in prompts)}
    tools = remote_runtime.catalog.tool_names_for(connector.scopes)
    from api.remote import tools as remote_tools

    listing = json.dumps(remote_tools.tool_defs_for(connector.scopes))
    rows["tools/list"] = {"tools": len(tools), "chars": len(listing)}
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
