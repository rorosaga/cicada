"""Rail: one tool-call contract on both doors. Every argument the stdio server's schema offers for a tool the backend
door runs must reach that tool's body there too. ``cicada_recall_detail``'s ``include`` did not: an agent on the remote
connector, the CLI or a client machine asked for a page's sources or history and got the bare page. Found by Neon's
review, 2026-12-08."""
from __future__ import annotations

import inspect

from _stdio_server import stdio_server
from api.services import mcp_tools, tool_door


def _dispatch_source() -> dict[str, str]:
    """Each DISPATCH entry's own source text (a lambda's source is its whole line run, so cut at its key)."""
    out = {}
    for name, fn in tool_door.DISPATCH.items():
        src = inspect.getsource(fn)
        start = src.find(f'"{name}"')
        rest = src[start + len(name) + 2:] if start >= 0 else src
        nxt = rest.find('\n    "cicada_')
        out[name] = rest[:nxt] if nxt >= 0 else rest
    return out


def test_every_stdio_argument_reaches_the_door_body():
    schema = {t["name"]: set((t.get("inputSchema") or {}).get("properties") or {}) for t in stdio_server().TOOLS}
    missing = {}
    for name, src in _dispatch_source().items():
        if name not in schema or "**a" in src or ", a)" in src.replace("(c, a)", ""):
            continue                       # a body handed the whole argument dict reads every key itself
        lost = sorted(p for p in schema[name] if f'"{p}"' not in src)
        if lost:
            missing[name] = lost
    assert missing == {}, "forward these arguments in tool_door.DISPATCH"


def test_recall_detail_include_reaches_the_body(monkeypatch):
    seen = {}
    monkeypatch.setattr(mcp_tools, "recall_detail", lambda ctx, entity_id, **kw: seen.update(kw) or "ok")
    tool_door.DISPATCH["cicada_recall_detail"](object(), {"entity_id": "x", "include": ["sources", "history"]})
    assert seen["include"] == ["sources", "history"]


def test_a_client_checks_a_call_before_it_reaches_the_door(monkeypatch):
    """``POST /tools/call`` advertises no schema and runs no ``tool_contract.check`` of its own: it is the transport
    behind the stdio server (which checks against the schema its ``tools/list`` gives, then forwards), the command
    line (``cli_map`` types every argument) and a replica's outbox (a call checked where it was made). So the check
    happens once, on the door that advertises, before anything is sent (G199; Neon's review, 2026-12-09)."""
    server = stdio_server()
    sent = []
    monkeypatch.setattr(server.runtime_layout, "is_client", lambda *a, **k: True)
    monkeypatch.setattr(server, "_remote_call", lambda name, args, options, local=False: sent.append((name, args))
                        or {"text": "ok", "code": None})
    bad = server.call_tool("cicada_recall_detail", {"entity_id": "x", "start": "lots"})
    assert bad.get("isError") is True and sent == []
    good = server.call_tool("cicada_recall_detail", {"entity_id": "x", "start": 3, "bogus": 1})
    assert not good.get("isError") and sent == [("cicada_recall_detail", {"entity_id": "x", "start": 3})]
