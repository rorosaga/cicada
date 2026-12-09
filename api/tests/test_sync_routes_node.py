"""Ruling 51g g2 (G132): a copy reaches its home's door through its own tailnet node, with no Tailscale app on either
side. The real node's dial (same user only, another user refused) is tested on Tailscale's in-memory control server in
`tailnet/main_test.go`; here the stand-in node from `test_tailnet_node` carries a real door session end to end."""
from __future__ import annotations

import pytest

from api.services import sync_door, sync_routes, sync_transport, tailnet_node
from test_sync_door import keys, live  # noqa: F401 — fixtures
from test_tailnet_node import _running, fake, posix_only  # noqa: F401 — fixtures

NAME = "cicada-mac.tail-scale.ts.net"


@posix_only
def test_a_door_session_runs_through_the_copys_node(live, fake):  # noqa: F811
    server, target, ident = live
    _running(fake)
    status, _h, answer = sync_door.request(NAME, server.port, target, ident, "POST", "/capture/note", body=b"{}",
                                           headers={"Content-Type": "application/json"}, pool=sync_door.Pool(),
                                           dial=tailnet_node.dial)
    assert status == 201 and answer["door"] == "d1"


@posix_only
def test_a_copy_s_request_takes_the_node_route_first(live, fake, monkeypatch):  # noqa: F811
    server, target, ident = live
    _running(fake)
    from api.services import runtime_layout

    monkeypatch.setattr(runtime_layout, "is_replica", lambda: True)
    info = {"port": server.port, "key": "k", "lan": [], "tailnet": [], "node": NAME}
    monkeypatch.setattr(sync_routes, "home_target", lambda: (target, info, []))
    monkeypatch.setattr(sync_door, "own_identity", lambda: ident)
    monkeypatch.setattr(sync_door, "POOL", sync_door.Pool())
    sync_transport.reset_for_tests()
    routes, _t = sync_routes.home_routes("https://home.example.invalid:8443", relay=False, tailnet_ok=False)
    assert [r.kind for r in routes] == ["node"]
    status, _h, answer = sync_transport.request(None, "POST", "/capture/note", body=b"{}",
                                                headers={"Authorization": "Bearer never-sent"})
    assert status == 201 and answer["door"] == "d1" and "authorization" not in answer["headers"]
    assert sync_routes.BOOK.active_kind == "node" and sync_transport.stats()["lastRoute"] == "node"
    tailnet_node.stop()                                     # the node gone: no node route, nothing listed to dial
    assert sync_routes.home_routes(None, relay=False, tailnet_ok=False)[0] == []
    sync_transport.reset_for_tests()


def test_the_home_s_door_names_its_node_only_when_the_node_forwards_it(monkeypatch):
    class Srv:
        port = 50001

        def running(self):
            return True

        def hosts(self):
            return ["127.0.0.1"]

    monkeypatch.setattr(sync_door, "SERVER", Srv())
    monkeypatch.setattr(sync_door, "door_state", lambda create=True: {"pub": "p"})
    monkeypatch.setattr(tailnet_node, "door_name", lambda port: NAME if port == 50001 else None)
    assert sync_door.own_routes()["node"] == NAME
    monkeypatch.setattr(tailnet_node, "door_name", lambda port: None)
    assert "node" not in sync_door.own_routes()
    from api.services import home_move

    monkeypatch.setattr(tailnet_node, "door_name", lambda port: NAME)
    assert home_move.own_door()["node"] == NAME             # what the registry carries for a copy away from home


@pytest.fixture(autouse=True)
def _clean():
    yield
    sync_routes.reset_for_tests()
