"""G187: the web UI end to end on a scratch backend, with screenshots. Used by CI's Windows job and by hand on a Mac.

    python api/web/test/smoke.py --out <dir>          (needs node, and playwright-core in SMOKE_NODE_MODULES)

A synthetic bank (placeholder names only) and its own CICADA_HOME in a temp folder, the backend on a free loopback
port, a pairing code minted with that home's master token, then `smoke.mjs` types the code in a headless browser
(Edge on Windows, Chrome elsewhere, a fresh profile), searches, opens a page, asks, and saves light and dark shots.
The backend is stopped and the temp folder removed on every exit. Nothing reaches the network.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

ARTICLE = """# Alpha Project

Alpha Project is the prototype you are building with [[bob-example]] at [[delta-studio]]. You started it in
October to test whether a small team can ship a working version in six weeks.

## Where it stands

- The first build runs end to end.
- The open question is whether to keep the data in **one file** or a small database.

You said you want a demo ready before the end of the year.
"""


def seed(memory: Path) -> None:
    from api.services import facts_ledger, markdown_parser, predicates

    for sub in ("entities", "episodes", "inbox", "hubs"):
        (memory / sub).mkdir(parents=True, exist_ok=True)
    predicates.install_predicate_map(memory)

    def page(eid, name, kind, body, **fm):
        base = {"name": name, "type": kind, "status": "active", "confidence": 0.8, "created": "2026-10-01",
                "last_referenced": "2026-12-01", "decay_rate": 0.05, "source_episodes": ["ep_2026-10-05_001"],
                "tags": [], "related": [], "version": 1}
        base.update(fm)
        markdown_parser.write(memory / "entities" / f"{eid}.md", base, body)

    page("alpha-project", "Alpha Project", "project", ARTICLE, related=["bob-example", "delta-studio"])
    page("bob-example", "Bob Example", "person",
         "Bob Example works with you on [[alpha-project]]. He prefers short weekly check-ins.\n",
         related=["alpha-project"])
    page("delta-studio", "Delta Studio", "place",
         "Delta Studio is the shared workspace where the [[alpha-project]] team meets on Thursdays.\n",
         related=["alpha-project"])
    page("concise-summaries", "Concise summaries", "skill", "Prefers concise summaries over long reports.\n")
    # A page past `facts_ledger.FACTS_MAX`: its older facts stand beside it (G290), once the person's own run moved them.
    with facts_ledger.go(True):
        page("garden-frame", "Garden frame", "concept", "## Key Facts\n" + "\n".join(
            f"- Part {i:03d} of the garden frame is cut to {100 + i} mm" for i in range(520)) + "\n")
    # One of Cicada's questions, for the Questions view (placeholder names only).
    markdown_parser.write(memory / "inbox" / "inbox-001.md",
                          {"kind": "decay", "status": "pending", "entity_id": "delta-studio",
                           "entity_name": "Delta Studio", "title": "Still meeting at Delta Studio?",
                           "created_date": "2026-10-05"}, "ctx")
    # The graph's edges (its one canonical edge file), so the graph view draws links.
    (memory / "graph_edges.yaml").write_text(
        "edges:\n"
        "  - {source: bob-example, target: alpha-project, label: works on}\n"
        "  - {source: alpha-project, target: delta-studio, label: based at}\n", encoding="utf-8")
    markdown_parser.write(memory / "episodes" / "ep_2026-10-05_001.md",
                          {"id": "ep_2026-10-05_001", "timestamp": "2026-10-05T09:00:00+00:00", "processed": True,
                           "session_id": "11111111-2222-4333-8444-555555555555", "harness": "claude-code",
                           "title": "Planning the alpha prototype"},
                          "user: Let's plan the alpha prototype with Bob at Delta Studio.\n"
                          "assistant: Here is a six-week plan.")
    for args in (["init", "-q"], ["config", "user.email", "smoke@example.com"], ["config", "user.name", "smoke"],
                 ["config", "core.autocrlf", "false"], ["add", "."], ["commit", "-q", "-m", "seed"]):
        subprocess.run(["git", "-C", str(memory), *args], check=True, capture_output=True)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(url: str, token: str | None = None, body: dict | None = None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {token}"} if token else {})},
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.loads(res.read() or b"null")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--hold", type=int, default=0, help="keep the scratch backend up this many seconds and write "
                    "ready.json (its base, port and home) to --out, instead of driving a browser: the desktop shell's "
                    "check on the runner")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cicada-webui-") as tmp:
        root = Path(tmp)
        memory, home = root / "memory", root / "home"
        home.mkdir()
        port = free_port()
        env = {**os.environ, "CICADA_HOME": str(home), "CICADA_MEMORY_PATH": str(memory), "CICADA_PORT": str(port),
               "HOME": str(root), "USERPROFILE": str(root), "PYTHONPATH": str(REPO), "CICADA_SYNC_DOOR": "off",
               "CICADA_ALLOW_CONNECTOR_FETCH": "off", "CICADA_ALLOW_LOGO_FETCH": "off",
               "CICADA_ALLOW_FEED_FETCH": "off", "HF_HUB_OFFLINE": "1", "PYTHONUTF8": "1"}
        browser_env = dict(os.environ)   # the browser keeps the real profile folders: Chromium on Windows needs them
        os.environ.update({"CICADA_HOME": str(home), "CICADA_MEMORY_PATH": str(memory)})
        seed(memory)
        log = open(args.out / "backend.log", "wb")
        backend = subprocess.Popen([sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1",
                                    "--port", str(port)], cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            deadline = time.time() + 120
            while True:
                if backend.poll() is not None:
                    print(f"the backend exited with {backend.returncode}; see backend.log", file=sys.stderr)
                    return 1
                try:
                    http(f"{base}/healthz")
                    break
                except OSError:
                    if time.time() > deadline:
                        print("the backend did not answer in 120 s", file=sys.stderr)
                        return 1
                    time.sleep(0.5)
            if args.hold:
                (args.out / "ready.json").write_text(json.dumps({"base": base, "port": port, "home": str(home)}))
                deadline = time.time() + args.hold
                while time.time() < deadline and backend.poll() is None and not (args.out / "done").exists():
                    time.sleep(1)
                return 0
            master = (home / "api_token").read_text().strip()
            code = http(f"{base}/devices/pairing", master, {"kind": "full"})["code"]
            node = subprocess.run(["node", str(Path(__file__).with_name("smoke.mjs")), base, code, str(args.out)],
                                  env=browser_env, timeout=300)
            return node.returncode
        finally:
            backend.terminate()
            try:
                backend.wait(timeout=20)
            except subprocess.TimeoutExpired:
                backend.kill()
                backend.wait()
            log.close()


if __name__ == "__main__":
    raise SystemExit(main())
