"""A copy's sync over a connection that dies without saying so (G132): every wait is bounded by silence
(``sync_bounds``), so a wifi drop or a closed lid costs seconds, never the whole timeout of a pack; a slow home or a
slow link is not a dead one. Each "cut" here holds its sockets open — no FIN, no reset. Nothing reaches the network."""
from __future__ import annotations

import asyncio
import os
import socket
import threading
import time

import pytest

from api.services import sync_bounds, sync_door, sync_relay_link, sync_transport
from test_sync_door import keys, live  # noqa: F401 — the door's own fixtures

#: Far past any bound under test: what a pack asks for.
LONG = 600.0


@pytest.fixture
def short(monkeypatch):
    monkeypatch.setattr(sync_bounds, "STALL_S", 1.5)   # room for a loaded Windows runner
    monkeypatch.setattr(sync_bounds, "WORK_PING_S", 0.1)


class HalfOpen:
    """Forwards to ``target`` until ``cut()``; from then on it swallows every byte and closes nothing."""

    def __init__(self, target: int, after: int | None = None):
        self.after = after                  # cut by itself once this many answer bytes went through
        self.passed = 0
        self.dead = threading.Event()
        self.held: list[socket.socket] = []
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.target = target
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self.listener.accept()
                upstream = socket.create_connection(("127.0.0.1", self.target))
            except OSError:
                return
            self.held += [client, upstream]
            threading.Thread(target=self._pipe, args=(client, upstream, False), daemon=True).start()
            threading.Thread(target=self._pipe, args=(upstream, client, True), daemon=True).start()

    def _pipe(self, src, dst, answers):
        try:
            while data := src.recv(65536):
                if self.dead.is_set():
                    continue
                if answers and self.after is not None and self.passed + len(data) > self.after:
                    dst.sendall(data[:self.after - self.passed])
                    self.dead.set()
                    continue
                if answers:
                    self.passed += len(data)
                dst.sendall(data)
        except OSError:
            pass

    def close(self):
        for s in [self.listener, *self.held]:
            with_shutdown(s)


def with_shutdown(s: socket.socket) -> None:
    for act in (lambda: s.shutdown(socket.SHUT_RDWR), s.close):
        try:
            act()
        except OSError:
            pass


class Answers:
    """An HTTP server that writes ``script(conn)`` to whoever asks, then holds the connection until ``close``."""

    def __init__(self, script):
        self.script = script
        self.held: list[socket.socket] = []
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.base = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            self.held.append(conn)
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn):
        try:
            conn.recv(65536)
            self.script(conn)
        except OSError:
            pass

    def close(self):
        for s in [self.listener, *self.held]:
            with_shutdown(s)


@pytest.fixture
def server(request):
    made = []

    def make(script):
        made.append(Answers(script))
        return made[-1]

    yield make
    for one in made:
        one.close()


HEAD = b"HTTP/1.1 200 OK\r\nContent-Length: 4000\r\n\r\n"


def _pack(base: str, tmp_path, timeout: float = LONG):
    target = tmp_path / "pack.bundle"
    t0 = time.monotonic()
    status, headers, _body = sync_transport.direct(base, "GET", "/sync/pack", to_file=target, timeout=timeout)
    return status, headers, target, time.monotonic() - t0


# --- direct HTTP -------------------------------------------------------------------------------------------------------

def test_a_pack_cut_half_open_ends_by_the_silence_bound_not_its_timeout(server, short, tmp_path):
    home = server(lambda c: c.sendall(HEAD + b"x" * 1000))          # then nothing, and no close
    status, headers, target, took = _pack(home.base, tmp_path)
    assert status is None and headers[sync_transport.NO_ANSWER] == "timeout", (status, headers)
    assert took < 10 and not target.exists(), took                   # never half a bundle


def test_a_pack_cut_short_is_never_taken_as_whole(server, short, tmp_path):
    def cut(c):
        c.sendall(HEAD + b"x" * 1000)
        with_shutdown(c)

    status, headers, target, _ = _pack(server(cut).base, tmp_path)
    assert status is None and headers[sync_transport.NO_ANSWER] == "timeout" and not target.exists()


def test_a_slow_pack_that_keeps_coming_arrives_whole(server, short, tmp_path):
    def trickle(c):
        c.sendall(HEAD)
        for _ in range(10):                      # 3 s in all, past the bound; never near 1.5 s quiet
            time.sleep(0.3)
            c.sendall(b"x" * 400)

    status, _h, target, took = _pack(server(trickle).base, tmp_path)
    assert status == 200 and target.stat().st_size == 4000 and took > sync_bounds.STALL_S


def test_a_home_still_building_is_waited_for_and_keepalive_watches_the_connection(server, short, tmp_path,
                                                                                 monkeypatch):
    watched = []
    real = sync_bounds.keepalive
    monkeypatch.setattr(sync_bounds, "keepalive", lambda s: (real(s), watched.append(
        s.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE))))

    def build(c):
        time.sleep(2.5)                          # quiet past the body bound, before the status line
        c.sendall(HEAD + b"x" * 4000)

    status, _h, _target, _ = _pack(server(build).base, tmp_path)
    assert status == 200 and watched and all(watched)


def test_a_home_that_never_takes_the_connection_is_unreachable_not_a_lost_write(monkeypatch):
    def refuse(self):
        raise TimeoutError("timed out")

    monkeypatch.setattr("http.client.HTTPConnection.connect", refuse)
    status, headers, _ = sync_transport.direct("http://127.0.0.1:9", "POST", "/tools/call", body=b"{}", timeout=LONG)
    assert status is None and headers[sync_transport.NO_ANSWER] == "unreachable"


# --- the door ------------------------------------------------------------------------------------------------------------

def _ask(port, target, ident, path="/big", **kw):
    return sync_door.request("127.0.0.1", port, target, ident, "GET", path, timeout=LONG, pool=kw.pop("pool", None)
                             or sync_door.Pool(), **kw)


@pytest.mark.parametrize("after", [2_000, 700_000], ids=["before the answer", "inside the answer"])
def test_a_door_cut_half_open_drops_by_the_silence_bound(live, short, tmp_path, after):   # noqa: F811
    door, target, ident = live
    wire = HalfOpen(door.port, after=after if after > 2_000 else None)
    try:
        conn = sync_door.connect("127.0.0.1", wire.port, target, ident)
        assert conn.pings
        if after == 2_000:
            wire.dead.set()
        t0 = time.monotonic()
        with pytest.raises(sync_door.Dropped):
            sync_door.call(conn, "GET", "/big", to_file=tmp_path / "out.bin", timeout=LONG)
        assert time.monotonic() - t0 < 10
    finally:
        wire.close()


def _slow(monkeypatch, seconds: float):
    from api.services import sync_inprocess

    async def run(app, **kw):
        await asyncio.sleep(seconds)
        return 200, {"content-type": "application/json"}, b'{"built": true}', None

    monkeypatch.setattr(sync_inprocess, "run_in_process", run)


def test_a_home_slower_than_the_bound_says_it_is_still_working(live, short, monkeypatch):   # noqa: F811
    door, target, ident = live
    _slow(monkeypatch, 3.0)
    status, _h, body = _ask(door.port, target, ident, "/sync/pack")
    assert status == 200 and body == {"built": True}


def test_still_working_does_not_outlast_the_callers_timeout(live, short, monkeypatch):   # noqa: F811
    door, target, ident = live
    _slow(monkeypatch, 30.0)
    conn = sync_door.connect("127.0.0.1", door.port, target, ident)
    t0 = time.monotonic()
    with pytest.raises(sync_door.Dropped):
        sync_door.call(conn, "GET", "/sync/pack", timeout=3.0)
    assert time.monotonic() - t0 < 10


def test_a_client_that_did_not_ask_gets_no_pings(live, short, monkeypatch):   # noqa: F811
    """The phone's reader throws on any frame that is not the answer's."""
    door, target, ident = live
    _slow(monkeypatch, 0.8)      # several pings' worth
    conn = sync_door.connect("127.0.0.1", door.port, target, ident)
    try:
        conn.send(b"Q", b'{"m":"GET","p":"/x","q":"","h":{}}')
        conn.send(b"E")
        conn.sock.settimeout(10)
        assert conn.recv()[0] == b"S"
    finally:
        conn.close()


def test_a_slow_link_that_keeps_taking_is_not_cut_by_the_home(short):
    class Transport:
        size, aborted = 1_000, False

        def get_write_buffer_size(self):
            self.size -= 100
            return self.size

        def abort(self):
            self.aborted = True

    class Writer:
        def __init__(self, seconds):
            self.transport, self.seconds = Transport(), seconds

        async def drain(self):
            await asyncio.sleep(self.seconds)

    door = sync_door.Server.__new__(sync_door.Server)
    slow = Writer(4.0)
    asyncio.run(door._drain(slow))                        # noqa: SLF001
    assert not slow.transport.aborted
    stuck = Writer(60.0)
    stuck.transport.get_write_buffer_size = lambda: 1_000
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(door._drain(stuck))                   # noqa: SLF001
    assert stuck.transport.aborted


# --- the relay -----------------------------------------------------------------------------------------------------------

def test_a_first_copy_over_the_relay_is_given_up_once_the_home_is_not_heard(monkeypatch):
    async def run():
        loop = asyncio.get_running_loop()
        t0 = time.monotonic()
        with pytest.raises(asyncio.TimeoutError):          # nothing arrives at all
            await sync_relay_link.wait_while_heard(loop.create_future(), lambda: t0, LONG, quiet=0.5)
        assert time.monotonic() - t0 < 10
        fut, t1 = loop.create_future(), time.monotonic()   # parts keep arriving for longer than the quiet bound
        loop.call_later(1.5, fut.set_result, "bundle")
        assert await sync_relay_link.wait_while_heard(fut, time.monotonic, LONG, quiet=0.5) == "bundle"
        assert time.monotonic() - t1 >= 1.4
        with pytest.raises(asyncio.TimeoutError):          # and never past the caller's total
            await sync_relay_link.wait_while_heard(loop.create_future(), time.monotonic, 0.5, quiet=0.5)

    asyncio.run(run())


def test_a_delta_the_coalesced_bundle_overtook_stops_waiting(tmp_path):
    """The home's one ``cursor..HEAD`` bundle can cover commits whose own deltas arrive after it: the copy jumps past
    their base and never asks for it (Windows CI, one delta "waiting" for good)."""
    from _sync_home import git, hand_commit

    bank = tmp_path / "bank"
    bank.mkdir()
    git(bank, "init", "-q")
    git(bank, "config", "user.email", "t@cicada.invalid")
    git(bank, "config", "user.name", "t")
    at = [hand_commit(bank, "a.md", f"{i}", f"c{i}") for i in range(6)]
    link = sync_relay_link.Link.__new__(sync_relay_link.Link)
    link.memory_path, link._save = bank, lambda: None     # noqa: SLF001

    def held(base: str, head: str):
        file = tmp_path / f"{base[:8]}-{head[:8]}.bundle"
        file.write_bytes(b"x")
        link._pushed[base] = {"file": str(file), "meta": {"base": base, "head": head, "seq": 1}}   # noqa: SLF001
        return file

    # The copy is at commit 4 (the coalesced bundle brought it there); the delta 3 -> 4 lands late.
    link._pushed = {}                                      # noqa: SLF001
    late, unknown = held(at[3], at[4]), held("f" * 40, "e" * 40)
    assert asyncio.run(link._held_for(at[4])) is None      # noqa: SLF001
    assert not late.exists() and unknown.exists() and list(link._pushed) == ["f" * 40]   # noqa: SLF001

    # A delta that starts behind the copy and goes past it is not thrown away: it brings the copy forward.
    ahead = held(at[3], at[5])
    got = asyncio.run(link._held_for(at[4]))               # noqa: SLF001
    assert got["meta"]["head"] == at[5] and ahead.exists() and at[3] not in link._pushed      # noqa: SLF001
    assert os.path.exists(got["file"])


def test_a_bundle_whose_apply_failed_waits_for_the_next_try(tmp_path, monkeypatch):
    """A sleeping home left one bundle with the relay. The copy took it, its apply failed once (a ``TypeError``, Windows
    CI, 21 Dec), and the bundle was gone: the copy stayed behind until the home woke."""
    from types import SimpleNamespace

    from _sync_home import git, hand_commit

    from api.services import git_service, replica

    bank = tmp_path / "bank"
    bank.mkdir()
    git(bank, "init", "-q")
    git(bank, "config", "user.email", "t@cicada.invalid")
    git(bank, "config", "user.name", "t")
    head = hand_commit(bank, "a.md", "0", "c0")
    link = sync_relay_link.Link.__new__(sync_relay_link.Link)
    link.memory_path, link._save, link._pushed = bank, lambda: None, {}                     # noqa: SLF001
    link.loop = SimpleNamespace(call_soon_threadsafe=lambda fn: fn())
    bundle = tmp_path / "pack.bundle"
    bundle.write_bytes(b"the only one")

    def broken(*a, **k):
        raise TypeError("synthetic")

    monkeypatch.setattr(sync_transport, "_link", lambda: link)
    monkeypatch.setattr(replica, "copy_path", lambda: bank)
    monkeypatch.setattr(replica, "_still_a_copy", lambda: None)
    monkeypatch.setattr(replica, "_fetch_pack", lambda have, folder: (
        bundle, {"X-Cicada-Seq": "7", "X-Cicada-Head": "e" * 40}, {}))
    monkeypatch.setattr(git_service, "fast_forward_sync", broken)
    with pytest.raises(TypeError) as failed:
        replica.apply_once()
    kept = link._pushed[head.strip()]                                                       # noqa: SLF001
    assert open(kept["file"], "rb").read() == b"the only one"
    assert kept["meta"]["seq"] == 7 and kept["meta"]["head"] == "e" * 40
    assert replica._where(failed.value).startswith("test_sync_stalls.py:")                  # noqa: SLF001
