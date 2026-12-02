"""A scratch remote connector on a loopback port, for driving a real MCP client against it (mcp_speed, 2026-12-02).

    SCALE_SCRATCH=<dir> api/.venv/bin/python -m benchmarks.perf.remote_serve --bank <dir>/bank --port 8799 \\
        --token-file <dir>/token [--ask-ms 8000]

Serves the connector's own app (``api.remote.app.build_app``: the gate, the token check, ``/mcp``) on 127.0.0.1 over a
synthetic bank, with one link connector holding every scope, its token written to ``--token-file``. Ask's model is a
stand-in that waits ``--ask-ms`` (the owner's Sonnet took 7 to 12 s) and answers from the first page it was shown, so a
client's steps are counted with the model's time in place and nothing is billed. The run is isolated like every scale
probe (``benchmarks.scale.isolate``).
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from benchmarks.scale import isolate


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True, type=Path)
    ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--token-file", required=True, type=Path)
    ap.add_argument("--ask-ms", type=int, default=8000)
    a = ap.parse_args()
    isolate.pin_bank(a.bank.resolve())
    import os

    os.environ["CICADA_TELEMETRY"] = "on"   # the scratch home's own ledger: the probe reads each call's duration
    import uvicorn

    from api.remote import app as remote_app, runtime as remote_runtime, store as remote_store
    from api.services import ask_service, engine_readiness

    def stand_in(prompt: str) -> str:
        time.sleep(a.ask_ms / 1000)
        ids = re.findall(r"entity_id[\"=: ]+([a-z0-9-]+)", prompt)
        return json.dumps({"answer": f"From memory: {ids[0] if ids else 'nothing found'}.", "confidence": 0.6,
                           "used_entities": ids[:1], "gaps": []})

    ask_service._default_llm_fn = lambda *x, **k: stand_in   # noqa: SLF001 — the probe's engine
    ask_service.scoped_llm_fn = lambda resolved: stand_in
    engine_readiness.key_missing = lambda *x, **k: False

    store = remote_store.ConnectorStore(isolate.HOME / ".cicada" / "remote" / "connectors.db")
    _, token = store.create(app="claude", label="probe", scopes=["search", "read", "record", "sources", "answer",
                                                                  "ask"], expires_in_days=7)
    a.token_file.write_text(token)
    runtime = remote_runtime.RemoteRuntime(memory_path=lambda: a.bank.resolve(), sleep_running=lambda: False,
                                           backend_url="http://127.0.0.1:9")
    uvicorn.run(remote_app.build_app(store, runtime=runtime), host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
