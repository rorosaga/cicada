"""Two real backends, one bring-in (G132 slice "bring-in", ruling 109): pairing, the seal, the bundle, the stores, the
apply, the follow and the whole undo over real HTTP, with nothing faked.

    api/.venv/bin/python -m benchmarks.bring_in.two_homes <scratch folder> [direct cut-short relay crashes]

Each computer is its own process with its own ``HOME``, ``CICADA_HOME``, bank and port; both banks are synthetic
(`bring_in_pair`). The home (A) shares its memory and shows a code; the second computer (B), which already holds a
memory of its own, redeems it and keeps a copy of A, as the Devices page does; then A brings B's own memory in. Four
scenarios: the whole exchange and its undo, crashes around the plan and the end, the same exchange with B reachable
only through a relay, and A killed at every journal point. Prints each one's checks; exit 1 when one is false. Never the person's install: ports 8000 and 8765 are refused, the
environment is built from nothing, and only processes started here are stopped.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NEVER = {8000, 8765}


def free_port() -> int:
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in NEVER:
            return port


class Computer:
    """One scratch computer: its folders, its environment and the backend it runs."""

    def __init__(self, root: Path, name: str):
        self.root, self.name, self.port, self.proc = root / name, name, free_port(), None
        self.home, self.bank = self.root / "cicada-home", self.root / "memory"
        for d in (self.root / "home", self.home):
            d.mkdir(parents=True, exist_ok=True)
        keep = {k: os.environ[k] for k in ("PATH", "TMPDIR", "LANG", "USER", "LOGNAME") if k in os.environ}
        git = {f"GIT_{who}_{what}": val for who in ("AUTHOR", "COMMITTER")
               for what, val in (("NAME", "Two Homes"), ("EMAIL", "two-homes@example.invalid"))}
        self.env = {**keep, **git, "HOME": str(self.root / "home"), "CICADA_HOME": str(self.home),
                    "CICADA_MEMORY_PATH": str(self.bank), "CICADA_PORT": str(self.port), "PYTHONPATH": str(REPO),
                    "CICADA_REMOTE_PORT": str(free_port()), "CICADA_DEVICE_URL": self.url, "LITELLM_MODE": "PRODUCTION",
                    "CLAUDE_CONFIG_DIR": str(self.root / "home/.claude"), "HF_HUB_OFFLINE": "1",
                    "CICADA_ALLOW_CONNECTOR_FETCH": "off", "CICADA_ALLOW_LOGO_FETCH": "off",
                    "CICADA_ALLOW_FEED_FETCH": "off", "OMP_NUM_THREADS": "2"}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, timeout: float = 90) -> None:
        log = open(self.root / "backend.log", "ab")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port",
                                      str(self.port)], cwd=REPO, env=self.env, stdout=log, stderr=log,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
        self.wait_up(timeout)

    def wait_up(self, timeout: float = 90) -> None:
        until(lambda: self.call("GET", "/healthz")[0] == 200, timeout, f"{self.name} up")

    def kill(self) -> None:
        """``kill -9``: a crash, not a stop."""
        if self.proc is not None:
            os.kill(self.proc.pid, signal.SIGKILL)
            self.proc.wait()

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.kill()

    def call(self, method: str, path: str, body=None, timeout: float = 60, token: str | None = None):
        try:
            token = token if token is not None else (self.home / "api_token").read_text().strip()
            req = urllib.request.Request(self.url + path, method=method,
                                         data=None if body is None else json.dumps(body).encode())
            req.add_header("Content-Type", "application/json")
            req.add_header("Authorization", f"Bearer {token}")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, json.loads(raw) if raw[:1] in (b"{", b"[") else raw
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            return exc.code, json.loads(raw) if raw[:1] in (b"{", b"[") else raw
        except (OSError, ValueError):
            return None, None

    def peer(self) -> dict:
        """``GET /sync/peer`` as a device of the group asks it, with this computer's own device token."""
        try:
            f = self.home / "device_token"
            token = (f if f.exists() else self.home / "sync" / "self_token").read_text().strip()
        except OSError:
            return {}
        status, answer = self.call("GET", "/sync/peer", timeout=2, token=token)
        return answer if status == 200 and isinstance(answer, dict) else {}

    def ok(self, method: str, path: str, body=None, **kw):
        status, answer = self.call(method, path, body, **kw)
        if status is None or status >= 300:
            raise AssertionError(f"{self.name} {method} {path}: {status} {answer}")
        return answer

    def job(self, kind: str, timeout: float = 300) -> dict:
        """The bring-in job once it ends."""
        got: dict = {}

        def ended() -> bool:
            got.clear()
            got.update(self.call("GET", "/sync/bring-in")[1] or {})
            return got.get("kind") == kind and got.get("running") is False

        until(ended, timeout, f"{kind} ended")
        return got


def until(test, timeout: float, what: str, every: float = 0.25) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return
        time.sleep(every)
    raise AssertionError(f"timed out: {what}")


def git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=True).stdout.strip()


def tree(path: Path) -> str:
    """Every committed file and its bytes, but ``_state.md``: the cursor a home regenerates, committed alone."""
    return "\n".join(ln for ln in git(path, "ls-tree", "-r", "HEAD").splitlines() if not ln.endswith("\t_state.md"))


def pair(a: Computer, b: Computer, *, relay: str | None = None) -> str:
    """The person's own steps: A shares and shows a code, B keeps a copy of A. Returns B's device id on A."""
    a.ok("PUT", "/sync/publish", {"publish": True})
    if relay:       # the home's link starts once its memory is shared; B's when it starts as a copy
        a.ok("PUT", "/sync/relay", {"url": relay})
        until(lambda: (a.ok("GET", "/sync/relay").get("link") or {}).get("connected") is not False, 30, "A's relay link")
    code = a.ok("POST", "/devices/pairing", {"kind": "full"})["code"]
    b.ok("PUT", "/sync/replica", {"home": a.url, "code": code})
    b.ok("POST", "/sync/replica/restart")
    time.sleep(1.5)
    b.wait_up()
    found: dict = {}
    me = a.peer().get("device")

    def announced() -> bool:
        """B holds its first copy and told A where it is reached and the key it signs with."""
        rows = (a.call("GET", "/sync/devices")[1] or {}).get("devices") or []
        found.update(next((r for r in rows if r.get("id") and r["id"] != me
                           and (r.get("address") == b.url if not relay else r.get("relay_ed"))), {}))
        return bool(found.get("id"))

    until(announced, 90, "B paired")
    # B copies A's memory and its device list first; until then it answers nobody. The app waits on the same question.
    until(lambda: (a.call("GET", f"/sync/bring-in/offer?device={found['id']}")[1] or {}).get("state") == "ready", 90,
          "B says it holds a memory of its own")
    return found["id"]


def copy_bank(b: Computer) -> Path | None:
    """The copy of A that B keeps."""
    return next((d for d in sorted((b.bank / "banks").glob("*")) if (d / ".git").exists()), None)


def copy_head(b: Computer) -> str | None:
    bank = copy_bank(b)
    return git(bank, "rev-parse", "HEAD") if bank else None


#: One captured conversation, synthetic: what a harness hook posts.
def turn(session: str) -> dict:
    return {"harness": "cursor", "session_id": session, "turn_id": "t1",
            "messages": [{"speaker": "user", "text": f"Alpha-project ships on day 5 ({session})."},
                         {"speaker": "assistant", "text": "Noted."}]}


class Probe:
    """Every 100 ms: how many of the two computers call themselves the home (design test 7: never two)."""

    def __init__(self, *computers: Computer):
        self.computers, self.most, self.asked, self._stop = computers, 0, 0, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self) -> None:
        while not self._stop.wait(0.1):
            roles = [c.peer() for c in self.computers]
            self.asked += 1
            self.most = max(self.most, sum(1 for r in roles if r.get("role") == "home"))

    def stop(self) -> None:
        self._stop.set()
        self._t.join(10)


class Pair:
    """A scenario's two computers, paired, and what must hold at its end."""

    def __init__(self, scratch: Path, relay: str | None = None):
        from api.tests.bring_in_pair import add_choices, make_pair

        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir(parents=True)
        bank_a, bank_b, self.facts = make_pair(scratch / "banks")
        add_choices(bank_a, bank_b)
        self.a, self.b = Computer(scratch, "a"), Computer(scratch, "b")
        for c, bank in ((self.a, bank_a), (self.b, bank_b)):
            shutil.move(str(bank), c.bank)
        if relay:           # B has no address: only the relay reaches it
            self.b.env.pop("CICADA_DEVICE_URL")
            self.b.env["CICADA_SYNC_RELAY"] = relay
        try:
            self.a.start()
            self.b.start()
            self.device = pair(self.a, self.b, relay=relay)
        except BaseException:       # nothing is left running when they never paired
            self.a.stop()
            self.b.stop()
            raise
        self.pre = tree(self.a.bank)
        self.probe = Probe(self.a, self.b)

    def plan(self) -> dict:
        self.a.ok("POST", "/sync/bring-in/plan", {"device": self.device})
        job = self.a.job("plan")
        if job.get("state") != "done":
            raise AssertionError(f"plan: {job}")
        return job["result"]

    def apply(self, mid: str, ticks: dict | None = None) -> dict:
        self.a.ok("POST", f"/sync/bring-in/{mid}/apply", {"ticks": ticks} if ticks is not None else {})
        return self.a.job("apply")

    def undo(self, mid: str) -> dict:
        self.a.ok("POST", f"/sync/bring-in/{mid}/undo")
        return self.a.job("undo")

    def followed(self) -> bool:
        return [k["removable"] for k in (self.b.call("GET", "/sync/bring-in/kept")[1] or {}).get("kept") or []] == [False]

    def close(self) -> None:
        self.probe.stop()
        self.a.stop()
        self.b.stop()


def b_state(b: Computer) -> str:
    """Every tracked byte of B's own bank: its head, and that nothing tracked differs from it."""
    return git(b.bank, "rev-parse", "HEAD") + git(b.bank, "status", "--porcelain", "--untracked-files=no")


def whole(scratch: Path, relay: str | None = None) -> dict:
    """Plan, a home that keeps working while the review is open, apply, follow, the whole undo."""
    p, c = Pair(scratch, relay), {}
    a, b = p.a, p.b
    try:
        r = p.plan()
        mid, sealed = r["mergeId"], b_state(b)
        c["a_unchanged_by_plan"] = tree(a.bank) == p.pre
        c["review_route"] = a.ok("GET", f"/sync/bring-in/{mid}")["pairs"] == r["pairs"]
        c["b_still_captures_to_a"] = b.call("POST", "/capture/turn", turn("two-homes-b-0001"))[0] == 200
        # The home moves on while the person reads the review: a commit of its own.
        moved = a.call("PUT", "/settings/owner", {"name": "Owner Example Two"})[0]
        pre = git(a.bank, "rev-parse", "HEAD")
        c["home_moved_on"] = moved == 200 and tree(a.bank) != p.pre
        pre_tree = tree(a.bank)
        out = p.apply(mid, {x["b"]: x["a"] if x["ticked"] else None for x in r["pairs"]})
        c["apply_done"] = out.get("state") == "done" and (out.get("result") or {}).get("followed") is True
        c["a_clean"] = git(a.bank, "status", "--porcelain", "--untracked-files=no") == ""
        rows = a.ok("GET", "/sync/bring-in/history")["rows"]
        c["history_row"] = bool(rows) and rows[0]["mergeId"] == mid and bool(rows[0]["undoUntil"])
        c["b_kept_for_undo"] = p.followed()
        c["nothing_of_b_left_outside"] = not list((a.home / "merge" / mid).glob("b")) and \
            not (a.home / "merge" / mid / "stores.json").exists()
        head = git(a.bank, "rev-parse", "HEAD")
        until(lambda: copy_head(b) == head, 120, "B's copy caught up with the bring-in")
        refs = git(copy_bank(b), "for-each-ref", "--format=%(refname)", "refs/cicada/merged")
        c["b_copy_has_the_kept_history"] = bool(refs)
        out = p.undo(mid)
        c["undo_done"] = out.get("state") == "done" and out["result"].get("sourceRestored") is True
        c["a_tree_back"] = tree(a.bank) == pre_tree and pre != head
        c["nothing_kept_on_b"] = b.ok("GET", "/sync/bring-in/kept")["kept"] == []
        c["b_never_written"] = b_state(b) == sealed
        c["again_after_undo"] = p.apply(p.plan()["mergeId"]).get("state") == "done"
        c["transport"] = a.ok("GET", "/sync/transport")["requests"]
    finally:
        p.close()
    c["never_two_homes"] = p.probe.most <= 1 and p.probe.asked > 5
    return c


def cut_short(scratch: Path) -> dict:
    """Crashes around the plan and the end (``kill -9``): neither computer is ever left stuck."""
    p, c = Pair(scratch), {}
    a, b = p.a, p.b
    try:
        p.plan()
        a.kill()                       # the review was open; nobody cancels that plan
        a.start()
        r = p.plan()                   # the same home asks again: the old seal is its own
        sealed = b_state(b)
        c["plan_again_after_a_crash"] = len(list((a.home / "merge").glob("bi_*"))) == 1
        b.kill()
        out = p.apply(r["mergeId"])
        c["applied_with_b_down"] = out.get("state") == "done" and out["result"]["followed"] is False
        b.start()
        until(p.followed, 100, "B told later")
        c["b_told_later"] = b_state(b) == sealed
        b.kill()
        out = p.undo(r["mergeId"])
        c["undone_with_b_down"] = out.get("state") == "done" and out["result"]["sourceRestored"] is False
        c["a_tree_back"] = tree(a.bank) == p.pre
        b.start()
        until(lambda: (b.call("GET", "/sync/bring-in/kept")[1] or {}).get("kept") == [], 100, "B restored later")
        c["b_restored_later"] = b_state(b) == sealed
        r = p.plan()
        b.kill()                       # B dies with its memory frozen, then the person cancels
        a.ok("POST", f"/sync/bring-in/{r['mergeId']}/cancel")
        b.start()
        c["plan_after_a_cancel_b_missed"] = p.plan()["conversations"]["new"] > 0
    finally:
        p.close()
    c["never_two_homes"] = p.probe.most <= 1 and p.probe.asked > 5
    return c


CRASHES = [f"{s}:{w}" for s in ("stores", "episodes", "pages", "choices", "joins", "history")
           for w in ("before", "after")] + ["episodes:written", "pages:written", "choices:written", "joins:one"]


def crashes(scratch: Path, points: list[str]) -> dict:
    """A dies at each journal point; its next start finishes the bring-in before its doors open; then B follows."""
    p, c = Pair(scratch), {}
    a = p.a
    try:
        want = None
        for point in points:
            r = p.plan()
            a.stop()
            a.env["CICADA_BRING_IN_CRASH"] = point
            a.start()
            a.ok("POST", f"/sync/bring-in/{r['mergeId']}/apply", {})
            a.proc.wait(120)
            a.env.pop("CICADA_BRING_IN_CRASH")
            a.start()
            until(lambda: any(h["mergeId"] == r["mergeId"] and h["state"] == "done"
                              for h in (a.call("GET", "/sync/bring-in/history")[1] or {}).get("rows") or []),
                  120, f"finished after {point}")
            until(p.followed, 100, f"B told after {point}")
            pages = sorted(x.name for x in (a.bank / "entities").glob("*.md"))
            want = want or pages
            undone = p.undo(r["mergeId"])
            c[point] = pages == want and undone.get("state") == "done" and tree(a.bank) == p.pre
    finally:
        p.close()
    c["never_two_homes"] = p.probe.most <= 1 and p.probe.asked > 5
    return c


def writes_during(scratch: Path, runs: int = 5) -> dict:
    """Test 11: an agent on B (a copy of A) keeps saving through B's own outbox while the memories are brought
    together and taken apart again; every save is on A once, and how long A's doors were closed."""
    p, c = Pair(scratch), {}
    a, b = p.a, p.b
    sent: list[str] = []
    stop = threading.Event()

    def save() -> None:
        while not stop.wait(0.15):
            mark = f"kite-{len(sent):05d}"
            status, _ = b.call("POST", "/tools/call", {
                "tool": "cicada_save_episode", "arguments": {"content": f"Decided to fly {mark}.", "title": mark},
                "caller": {"harness": "claude-code", "session_id": "11111111-2222-4333-8444-555555555555"}})
            if status == 200:
                sent.append(mark)

    def landed() -> dict[str, int]:
        seen: dict[str, int] = {}
        for f in (a.bank / "episodes").glob("*.md"):
            for mark in set(re.findall(r"fly (kite-\d{5})", f.read_text(encoding="utf-8"))):
                seen[mark] = seen.get(mark, 0) + 1
        return seen

    t = threading.Thread(target=save, daemon=True)
    windows = []
    try:
        t.start()
        for _ in range(runs):
            r = p.plan()
            job = p.apply(r["mergeId"])
            c["applied"] = c.get("applied", True) and job.get("state") == "done"
            j = json.loads((a.home / "merge" / r["mergeId"] / "journal.json").read_text())
            windows.append(j["windowSeconds"])
            until(p.followed, 60, "B told")
            c["undone"] = c.get("undone", True) and p.undo(r["mergeId"]).get("state") == "done"
        stop.set()
        t.join(60)
        until(lambda: len(landed()) >= len(sent), 120, "the outbox is empty")
        seen = landed()
    finally:
        stop.set()
        p.close()
    print(f"    windows {sorted(windows)} s; {len(sent)} saves sent, {len(seen)} on A", flush=True)
    c["sent_is_applied_once"] = set(seen) == set(sent) and set(seen.values()) == {1} and len(sent) > 20
    c["window_under_120_s"] = max(windows) <= 120
    c["never_two_homes"] = p.probe.most <= 1 and p.probe.asked > 5
    return c


def through_the_relay(scratch: Path) -> dict:
    """B has no address of its own: every question to it, the bundle included, goes sealed through a local relay."""
    port = free_port()
    scratch.mkdir(parents=True, exist_ok=True)
    log = open(scratch.parent / "relay.log", "ab")
    relay = subprocess.Popen([sys.executable, "-m", "cicada_relay"], cwd=REPO / "relay", stdout=log, stderr=log,
                             stdin=subprocess.DEVNULL, env={
                                 "PATH": os.environ["PATH"], "RELAY_HOST": "127.0.0.1", "RELAY_PORT": str(port),
                                 "RELAY_DB_PATH": str(scratch.parent / "relay.db"), "PYTHONPATH": str(REPO / "relay")})
    try:
        c = whole(scratch, f"ws://127.0.0.1:{port}")
        c["went_through_the_relay"] = c["transport"]["relay"] > 0
        return c
    finally:
        relay.terminate()


def main(argv: list[str]) -> int:
    scratch = Path(argv[0]).resolve() / "two-homes"
    wanted = argv[1:] or ["direct", "cut-short", "relay", "writes", "crashes"]
    out: dict = {}
    for name in wanted:
        t0 = time.monotonic()
        try:
            got = {"direct": lambda: whole(scratch / "direct"), "cut-short": lambda: cut_short(scratch / "cut"),
                   "relay": lambda: through_the_relay(scratch / "relay"),
                   "writes": lambda: writes_during(scratch / "writes"),
                   "crashes": lambda: crashes(scratch / "crashes", CRASHES)}[name]()
        except AssertionError as exc:
            got = {"stopped": False, "why": str(exc)}
        out[name] = {**got, "seconds": round(time.monotonic() - t0, 1)}
        print(json.dumps({name: out[name]}, indent=1), flush=True)
    failed = [f"{n}.{k}" for n, checks in out.items() for k, v in checks.items() if v is False]
    print(json.dumps({"failed": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
