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
