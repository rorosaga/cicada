"""The stdio MCP server runs a session's calls on this computer's backend, but only one proven to serve the SAME memory
(G181; Neon's R1, 9 Dec). The import stays light; a copy of the root with the same bank ids (a bench, a verify run)
never reaches another root's backend; a bank switch is refused and asked again; a backend that does not answer gives a
read here and never runs a write twice. A fake backend on a loopback port stands in for the real one. Synthetic only."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from _sync_home import auth, home  # noqa: F401 — the fixture
from api.services import tool_client

BANK_ID = "aabbccdd11223344556677889900aabb"
TOKEN = "t-local-proxy-test"


def _load_server_module():
    path = Path(__file__).resolve().parents[2] / "mcp" / "server.py"
    spec = importlib.util.spec_from_file_location("cicada_mcp_server_proxy_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _root(path: Path) -> Path:
    """A memory root with one bank, `work`, under `banks/` (the shape every install has)."""
    (path / "banks" / "work").mkdir(parents=True)
    (path / "banks.yaml").write_text(f"active: work\nbanks:\n  work:\n    id: {BANK_ID}\n", encoding="utf-8")
    return path


class _Backend:
    """A stand-in backend: `/healthz` names `root` (to the token holder only) and `/tools/call` answers `reply`."""

    def __init__(self, root: Path, *, bank_id: str = BANK_ID, stall_s: float = 0.0, refuse_first: int | None = None):
        self.root, self.bank_id, self.stall_s, self.refuse_first = root, bank_id, stall_s, refuse_first
        self.calls: list[dict] = []
        backend = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path != "/healthz":
                    return self._send(404, {})
                body = {"status": "ok", "version": "0", "bankId": backend.bank_id, "bankIds": [backend.bank_id]}
                if self.headers.get("Authorization") == f"Bearer {TOKEN}":
                    body.update(memoryRoot=str(backend.root), memoryPath=str(backend.root / "banks" / "work"))
                self._send(200, body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(length) or b"{}")
                backend.calls.append({"tool": req.get("tool"), "options": req.get("options"),
                                      "caller": req.get("caller"), "bank": self.headers.get("X-Cicada-Bank"),
                                      "bank_id": self.headers.get("X-Cicada-Bank-Id")})
                if backend.refuse_first:
                    backend.refuse_first -= 1
                    return self._send(409, {"code": "bank_mismatch", "detail": "Memory switched."})
                if backend.stall_s:
                    time.sleep(backend.stall_s)
                self._send(200, {"text": f"backend ran {req.get('tool')}", "code": None, "data": None,
                                 "error": None, "segments": None, "state": req.get("state") or {}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stdio(tmp_path, monkeypatch):
    """A stdio server as main() runs it (proxy on), its memory root under tmp, its own calls stubbed out."""
    home = tmp_path / "chome"
    home.mkdir()
    (home / "api_token").write_text(TOKEN, encoding="utf-8")
    monkeypatch.setenv("CICADA_HOME", str(home))
    for var in ("CICADA_API_TOKEN", "CICADA_MCP_IN_PROCESS", "CICADA_API_BASE", "CICADA_REPLICA_OF"):
        monkeypatch.delenv(var, raising=False)
    srv = _load_server_module()
    monkeypatch.setattr(srv.runtime_layout, "is_client", lambda *a, **k: False)
    monkeypatch.setattr(srv.runtime_layout, "is_replica", lambda *a, **k: False)
    monkeypatch.setattr(tool_client, "where_changed", lambda *a, **k: None)
    here: list[str] = []

    def _here(name, arguments):
        here.append(name)
        return srv.Reply(f"ran here {name}")

    monkeypatch.setattr(srv, "_handle_local_tool", _here)
    srv._LOCAL_PROXY_ENABLED = True
    srv.here = here
    backends: list[_Backend] = []

    def serve(root: Path, **kw) -> _Backend:
        b = _Backend(root, **kw)
        backends.append(b)
        monkeypatch.setenv("CICADA_PORT", str(b.port))
        return b

    srv.serve = serve
    yield srv
    for b in backends:
        b.close()


def test_mcp_server_import_is_lightweight():
    """Importing mcp/server.py pulls no web framework, model, index or tool body: a session that never runs a call
    here stays small."""
    repo_root = str(Path(__file__).resolve().parents[2])
    code = f"""
import importlib.util, json, sys
sys.path.insert(0, {repo_root!r})
spec = importlib.util.spec_from_file_location("mcp_srv", {str(Path(repo_root) / "mcp" / "server.py")!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
heavy = [m for m in (
    "fastapi", "pydantic", "uvicorn", "numpy", "sqlite_vec", "litellm",
    "anthropic", "openai", "coremltools", "onnxruntime", "torch",
    "api.services.bank_index", "api.services.search_index", "api.services.handshake",
) if m in sys.modules]
# The bodies' modules are bound, and not yet run (a lazy module until an attribute of it is read).
heavy += [m for m in ("api.services.mcp_tools", "api.services.agentic_write", "api.services.skill_folders")
          if type(sys.modules.get(m)).__name__ != "_LazyModule"]
print(json.dumps({{"heavy": heavy, "tools": len(mod.TOOLS), "pattern": mod.OBSERVER_PATTERN}}))
"""
    out = subprocess.check_output([sys.executable, "-c", code], text=True)
    data = json.loads(out)
    assert data["heavy"] == [], f"Unexpected eager heavy imports: {data['heavy']}"
    assert data["tools"] > 20
    assert data["pattern"].startswith("^(owner|")


def test_the_skill_agent_list_is_the_wiring_list():
    from api.services import agent_catalog, skill_folders

    assert list(agent_catalog.SKILL_AGENT_IDS) == [a.id for a in skill_folders.AGENTS]


def test_the_bank_headers_are_bank_bindings():
    from api.services import bank_binding

    srv = _load_server_module()
    assert (srv.BANK_HEADER, srv.BANK_ID_HEADER) == (bank_binding.HEADER, bank_binding.ID_HEADER)


def test_off_unless_main_turned_it_on(tmp_path, monkeypatch):
    srv = _load_server_module()
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(_root(tmp_path / "m")))
    assert srv._LOCAL_PROXY_ENABLED is False and srv._local_backend() is None


def test_a_copy_with_the_same_ids_never_reaches_the_other_roots_backend(stdio, tmp_path, monkeypatch):
    """The split-brain class: a bench or verify clone of the person's root (same banks.yaml, same ids) whose own backend
    is not running, while the person's backend answers on the same port. Every call, writes included, runs in the
    copy's own process; the person's backend never sees one."""
    live = _root(tmp_path / "live")
    clone = tmp_path / "clone"
    import shutil

    shutil.copytree(live, clone)
    backend = stdio.serve(live)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(clone))
    assert stdio._local_backend() is None
    for tool, args in (("cicada_recall", {"query": "plans"}), ("cicada_save_episode", {"content": "x"})):
        assert str(stdio.handle_tool(tool, args)) == f"ran here {tool}"
    assert stdio.here == ["cicada_recall", "cicada_save_episode"]
    assert backend.calls == []


def test_the_same_memory_runs_on_the_backend_with_its_bank_named(stdio, tmp_path, monkeypatch):
    root = _root(tmp_path / "live")
    backend = stdio.serve(root)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    assert str(stdio.handle_tool("cicada_recall", {"query": "plans"})) == "backend ran cicada_recall"
    assert stdio.here == []
    call = backend.calls[0]
    assert (call["bank"], call["bank_id"]) == ("work", BANK_ID)
    assert call["caller"]["session_id"] == stdio.SESSION.session_id      # the session rides along (provenance)


def test_a_root_reached_by_another_spelling_is_the_same_memory(stdio, tmp_path, monkeypatch):
    root = _root(tmp_path / "live")
    link = tmp_path / "link"
    link.symlink_to(root)
    backend = stdio.serve(root)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(link))
    assert str(stdio.handle_tool("cicada_recall", {"query": "q"})) == "backend ran cicada_recall"
    assert len(backend.calls) == 1


@pytest.mark.parametrize("change", ["bank_id", "no_token"])
def test_anything_short_of_proof_runs_here(stdio, tmp_path, monkeypatch, change):
    root = _root(tmp_path / "live")
    backend = stdio.serve(root, bank_id="ff" * 16 if change == "bank_id" else BANK_ID)
    if change == "no_token":
        (Path(stdio.runtime_layout.cicada_home()) / "api_token").unlink()   # /healthz names no path to a stranger
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    assert str(stdio.handle_tool("cicada_recall", {"query": "q"})) == "ran here cicada_recall"
    assert backend.calls == []


def test_no_backend_runs_here(stdio, tmp_path, monkeypatch):
    root = _root(tmp_path / "live")
    stdio.serve(root).close()                                        # the port is free again: refused
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    assert str(stdio.handle_tool("cicada_save_episode", {"content": "x"})) == "ran here cicada_save_episode"


def test_in_process_forced(stdio, tmp_path, monkeypatch):
    root = _root(tmp_path / "live")
    backend = stdio.serve(root)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    monkeypatch.setenv("CICADA_MCP_IN_PROCESS", "1")
    assert str(stdio.handle_tool("cicada_recall", {"query": "q"})) == "ran here cicada_recall"
    assert backend.calls == []


def test_a_bank_switch_after_the_probe_is_refused_then_asked_again(stdio, tmp_path, monkeypatch):
    root = _root(tmp_path / "live")
    backend = stdio.serve(root, refuse_first=1)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    assert str(stdio.handle_tool("cicada_save_episode", {"content": "x"})) == "backend ran cicada_save_episode"
    assert len(backend.calls) == 2 and stdio.here == []


def test_a_stalled_backend_gives_a_read_here_and_never_runs_a_write_twice(stdio, tmp_path, monkeypatch):
    """A backend that takes the connection and does not answer (the 100% CPU hang). A read waits the short read
    timeout, then runs here; the calls that follow run here without waiting. A write that went out may have run there:
    the agent is told so and it is not run here as well."""
    root = _root(tmp_path / "live")
    backend = stdio.serve(root, stall_s=2.0)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    monkeypatch.setattr(stdio, "PROXY_READ_TIMEOUT_S", 0.3)
    t = time.monotonic()
    assert str(stdio.handle_tool("cicada_recall", {"query": "q"})) == "ran here cicada_recall"
    assert time.monotonic() - t < 1.5
    t = time.monotonic()
    assert str(stdio.handle_tool("cicada_recall", {"query": "q2"})) == "ran here cicada_recall"
    assert time.monotonic() - t < 0.2 and len(backend.calls) == 1   # paused: not asked again

    stdio._PROXY.update(headers=None, until=0.0)
    monkeypatch.setattr(tool_client, "timeout_for", lambda tool: 0.3)
    result = stdio.call_tool("cicada_save_episode", {"content": "x"})
    assert result.get("isError") is True
    assert "may" in result["content"][0]["text"].lower()                  # it may have been saved: no blind retry
    assert stdio.here == ["cicada_recall", "cicada_recall"]                # the write did not run here too


def test_initialize_asks_the_backend_for_the_cut_primer(stdio, tmp_path, monkeypatch):
    root = _root(tmp_path / "live")
    backend = stdio.serve(root)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(root))
    result = stdio.initialize_result({"clientInfo": {"name": "claude-code", "version": "1"}})
    assert result["instructions"] == "backend ran cicada_handshake"
    assert backend.calls[0]["options"]["delivery"] == "initialize"
    assert backend.calls[0]["options"]["for_initialize"] is True


def test_the_door_stamps_a_primer_at_initialize_as_a_connect_and_a_call_as_a_call(home):  # noqa: F811
    """Onboarding v3: a harness's wiring check initializes and calls nothing, so the primer the stdio server asks the
    backend for at `initialize` is a connect (`mcp`), never a call; a tool call through the door is a call (`tool`)."""
    from api.services import agent_seen

    agent_seen._last.clear()                     # the once-a-minute throttle is per process; earlier tests stamped
    client, master, _bank = home
    caller = {"harness": "claude-code", "session_id": "11111111-2222-4333-8444-555555555555"}
    r = client.post("/tools/call", json={"tool": "cicada_handshake", "caller": caller,
                                         "options": {"delivery": "initialize", "for_initialize": True}},
                    headers=auth(master))
    assert r.status_code == 200 and r.json()["error"] is None, r.text
    assert {row["via"] for row in agent_seen.agents()} == {"mcp"}
    r = client.post("/tools/call", json={"tool": "cicada_timeline", "caller": caller}, headers=auth(master))
    assert r.status_code == 200, r.text
    assert {row["via"] for row in agent_seen.agents()} == {"mcp", "tool"}
    # A call naming another bank's id is refused before anything runs (`bank_binding`).
    r = client.post("/tools/call", json={"tool": "cicada_timeline", "caller": caller},
                    headers={**auth(master), "X-Cicada-Bank-Id": "ff" * 16})
    assert r.status_code == 409


def test_what_moved_for_a_small_start_still_has_one_value():
    """Neon's R1 moved these where the stdio server can read them without the heavy modules; each stays one value."""
    from api.services import handshake, relay_capture, tool_contract, turn_capture

    assert relay_capture.TEXT_MAX_CHARS == turn_capture.TEXT_MAX_CHARS
    assert handshake.variant_for is tool_contract.variant_for
    assert handshake.CLIENT_VARIANTS is tool_contract.CLIENT_VARIANTS
    srv = _load_server_module()
    assert srv.Reply is tool_contract.Reply
