"""How many model steps a real MCP client takes to answer one question over the remote connector (mcp_speed, 2026-12-02).

    python benchmarks/perf/remote_client_steps.py --url http://127.0.0.1:8799/mcp --token-file <file> \\
        --question "what did I decide about alpha3-project?" [--runs 3] [--model sonnet]

Runs ``claude -p`` on the person's plan as the client (the closest stand-in for claude.ai's own model that bills
nothing extra), with the scratch connector (``benchmarks.perf.remote_serve``) as its only MCP server, no built-in tools,
no settings, plugins or hooks (``--setting-sources ""``), and Cicada's own capture and recall switched off, so nothing
reaches the person's memory. Prints, per run, each step's tool calls and when it ended, and the time to the answer.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import tempfile
import time


def one_run(url: str, token: str, question: str, model: str) -> dict:
    config = {"mcpServers": {"cicada": {"type": "http", "url": url, "headers": {"Authorization": f"Bearer {token}"}}}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(config, handle)
    argv = ["claude", "-p", "--model", model, "--output-format", "stream-json", "--verbose",
            "--mcp-config", handle.name, "--strict-mcp-config", "--setting-sources", "", "--tools", "",
            "--allowedTools", "mcp__cicada", "--no-session-persistence"]
    env = {**os.environ, "CICADA_CAPTURE": "off", "CICADA_RECALL": "off"}
    for key in [k for k in env if k.startswith("CLAUDE_CODE_") or k in ("CLAUDECODE", "AI_AGENT")]:
        env.pop(key, None)
    started = time.monotonic()
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            env=env, cwd=tempfile.gettempdir())
    proc.stdin.write(question)
    proc.stdin.close()
    steps, answer_at = [], None
    for line in proc.stdout:
        at = time.monotonic() - started
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "assistant":
            message = event.get("message") or {}
            content = message.get("content") or []
            tools = [b.get("name", "").removeprefix("mcp__cicada__") for b in content if b.get("type") == "tool_use"]
            if tools:
                # One model step is one message id: the client streams its blocks as separate events.
                if steps and steps[-1]["id"] == message.get("id"):
                    steps[-1]["tools"] += tools
                else:
                    steps.append({"id": message.get("id"), "at_s": round(at, 1), "tools": tools})
            elif any(b.get("type") == "text" and b.get("text", "").strip() for b in content):
                answer_at = round(at, 1)
        elif event.get("type") == "result":
            answer_at = answer_at or round(at, 1)
    proc.wait()
    os.unlink(handle.name)
    for step in steps:
        step.pop("id", None)
    return {"steps": steps, "tool_steps": len(steps), "answer_s": answer_at,
            "stderr": proc.stderr.read()[-300:] if proc.returncode else ""}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--question", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--model", default="sonnet")
    a = ap.parse_args()
    token = open(a.token_file).read().strip()
    runs = [one_run(a.url, token, a.question, a.model) for _ in range(a.runs)]
    for r in runs:
        print(json.dumps(r))
    answers = [r["answer_s"] for r in runs if r["answer_s"]]
    print(json.dumps({"tool_steps_median": statistics.median(r["tool_steps"] for r in runs),
                      "answer_s_median": statistics.median(answers) if answers else None}))


if __name__ == "__main__":
    main()
