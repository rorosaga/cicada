"""Google Antigravity as its own harness: its conversation log read under ``~/.gemini`` only, its camelCase hooks
forwarded as the four fields capture needs, its recall note as an injected system message, and its one plugin built
and read back. The fixtures copy the shapes agy 1.5.18 wrote and sent on 2026-11-30 (a real turn on a scratch
workspace), with synthetic words and paths."""
from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest

from api.hooks import antigravity_plugin as plugin
from api.hooks import capture as capture_hook
from api.hooks import recall as recall_hook
from api.services import agent_catalog, antigravity_integration, markdown_parser
from api.services import transcript_capture as tc
from api.services.transcript_extract import extract_antigravity

FIX = Path(__file__).parent / "fixtures" / "antigravity"
SID = "0b1c2d3e-0000-4000-8000-00000000aaaa"
STOP = json.loads((FIX / "stop-v1.json").read_text())
START = json.loads((FIX / "session-start-v1.json").read_text())
PRE = json.loads((FIX / "pre-invocation-v1.json").read_text())
LOG = (FIX / "transcript_full.jsonl").read_text()


# --- the log ---------------------------------------------------------------------------


def test_the_log_keeps_the_persons_requests_and_each_final_reply():
    conv = extract_antigravity(LOG.splitlines())
    assert [(t.role, t.text) for t in conv.turns] == [
        ("user", "When does alpha-project ship? Check notes.txt."),
        ("assistant", "It ships on Friday."),
        ("user", "Thanks, note that the demo moved to Monday."),
        ("assistant", "Noted: the demo is on Monday."),
    ]
    assert conv.turns[1].model == "gemini-4-hydrogen-high"
    kept = json.dumps([t.text for t in conv.turns])
    # Cicada's own injected note, the tool's output, the harness's metadata and the narration before a tool: never kept.
    for gone in ("SENTINEL-NOTE", "SENTINEL-TOOL-OUTPUT", "ADDITIONAL_METADATA", "Model Selection", "Reading the notes"):
        assert gone not in kept
    assert conv.summary["dropped_messages"]["harness_step"] == 2
    assert conv.summary["dropped_blocks"]["tool_call"] == 1 and conv.summary["dropped_blocks"]["generic"] == 1


def test_a_user_input_from_a_hook_or_without_a_request_is_never_the_persons():
    lines = [json.dumps({"source": "SYSTEM_SDK", "type": "USER_INPUT", "content": "<USER_REQUEST>\nhook\n</USER_REQUEST>"}),
             json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "<ADDITIONAL_METADATA>x"}),
             json.dumps({"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "plain words"})]
    assert [t.text for t in extract_antigravity(lines).turns] == ["plain words"]


# --- the path (R2) -----------------------------------------------------------------------


@pytest.fixture
def gemini(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))   # where Windows reads `~`
    logs = tmp_path / ".gemini" / "antigravity-cli" / "brain" / SID / ".system_generated" / "logs"
    logs.mkdir(parents=True)
    (logs / "transcript_full.jsonl").write_text(LOG)
    (logs / "transcript.jsonl").write_text(LOG)
    return logs


def test_only_the_conversations_own_log_under_gemini_is_read(gemini, tmp_path):
    assert tc.validate_transcript_path("antigravity", SID, str(gemini / "transcript_full.jsonl")) == \
        (gemini / "transcript_full.jsonl").resolve()
    # The compact log is read as its full sibling.
    assert tc.validate_transcript_path("antigravity", SID, str(gemini / "transcript.jsonl")).name == \
        "transcript_full.jsonl"
    other = "99999999-0000-4000-8000-00000000bbbb"
    with pytest.raises(tc.TranscriptRefused) as e:
        tc.validate_transcript_path("antigravity", other, str(gemini / "transcript_full.jsonl"))
    assert e.value.reason == "stem_mismatch"
    stray = tmp_path / ".gemini" / "antigravity-cli" / "brain" / SID / "notes.jsonl"
    stray.write_text("{}\n")
    with pytest.raises(tc.TranscriptRefused) as e:
        tc.validate_transcript_path("antigravity", SID, str(stray))
    assert e.value.reason == "stem_mismatch"
    elsewhere = tmp_path / "x" / "transcript_full.jsonl"
    elsewhere.parent.mkdir()
    elsewhere.write_text("{}\n")
    with pytest.raises(tc.TranscriptRefused) as e:
        tc.validate_transcript_path("antigravity", SID, str(elsewhere))
    assert e.value.reason == "outside_root"


def test_one_episode_per_conversation_with_the_persons_words(gemini, tmp_path, monkeypatch):
    monkeypatch.setattr(tc, "_episode_cache", {})
    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    path = str(gemini / "transcript_full.jsonl")
    first = tc.capture_transcript(memory, harness="antigravity", session_id=SID, transcript_path=path,
                                  cwd="/synthetic/alpha-project", keep_assistant=True)
    again = tc.capture_transcript(memory, harness="antigravity", session_id=SID, transcript_path=path,
                                  cwd="/synthetic/alpha-project", keep_assistant=True)
    assert first.status == "created" and again.status == "unchanged" and again.episode_id == first.episode_id
    ep = markdown_parser.parse(memory / "episodes" / f"{first.episode_id}.md")
    assert ep.frontmatter["harness"] == "antigravity" and ep.frontmatter["session_id"] == SID
    assert "user: When does alpha-project ship?" in ep.body and "SENTINEL" not in ep.body


# --- the capture hook ------------------------------------------------------------------


def _capture(tmp_path, payload):
    sent = []
    token = tmp_path / "api_token"
    token.write_text("synthetic-token")
    out = io.StringIO()
    rc = capture_hook.main(["--harness", "antigravity"], stdin=io.StringIO(json.dumps(payload)), stdout=out,
                           environ={"CICADA_PORT": "49178", "CICADA_HOME": str(tmp_path / "home")},
                           post=lambda url, body, tok, timeout: (sent.append((url, json.loads(body))) or
                                                                  (200, '{"status":"created"}')),
                           log_path=tmp_path / "capture.log", token_path=token)
    assert rc == 0
    return out.getvalue(), sent, (tmp_path / "capture.log").read_text()


def test_stop_forwards_the_conversation_and_its_log_and_never_the_prompt(tmp_path):
    out, [(url, body)], log = _capture(tmp_path, STOP)
    assert json.loads(out) == {} and url == "http://127.0.0.1:49178/capture/transcript"
    body.pop("workspace", None)
    assert body == {"harness": "antigravity", "session_id": SID, "transcript_path": STOP["transcriptPath"],
                    "cwd": "/synthetic/alpha-project", "hook_event": "Stop"}
    assert "SENTINEL-PROMPT" not in json.dumps(body) + log and "antigravity 0b1c2d3e Stop http 200" in log


def test_capture_off_still_prints_json(tmp_path):
    token = tmp_path / "api_token"
    token.write_text("t")
    out = io.StringIO()
    capture_hook.main(["--harness", "antigravity"], stdin=io.StringIO(json.dumps(STOP)), stdout=out,
                      environ={"CICADA_CAPTURE": "off"}, post=lambda *a: pytest.fail("posted"),
                      log_path=tmp_path / "capture.log", token_path=token)
    assert json.loads(out.getvalue()) == {}


# --- the recall hook -------------------------------------------------------------------


def _recall(tmp_path, payload, *, reply=None):
    token = tmp_path / "api_token"
    token.write_text("tok")
    out, calls = io.StringIO(), []

    def post(url, body, tok, timeout):
        calls.append(json.loads(body))
        return 200, json.dumps(reply if reply is not None else
                               {"additionalContext": "From Cicada: a note", "shown": "Cicada added 1 page",
                                "injected": ["alpha-project"], "reason": "injected"})

    rc = recall_hook.main(["--harness", "antigravity"], stdin=io.StringIO(json.dumps(payload)), stdout=out,
                          environ={"HOME": str(tmp_path), "CICADA_HOME": str(tmp_path / "h")}, post=post,
                          log_path=tmp_path / "recall.log", token_path=token)
    assert rc == 0
    return calls, json.loads(out.getvalue())


def test_session_start_and_the_first_invocation_inject_a_system_message(tmp_path):
    calls, out = _recall(tmp_path, START)
    assert calls[0]["event"] == "session_start" and calls[0]["prompt"] is None and calls[0]["session_id"] == SID
    assert out == {"injectSteps": [{"systemMessage": {"systemMessage": "From Cicada: a note",
                                                      "metadata": {"user_markdown": "Cicada added 1 page"}}}]}
    calls, out = _recall(tmp_path, PRE)
    assert calls[0]["event"] == "user_prompt_submit"
    assert calls[0]["prompt"] == PRE["lastUserInput"] and calls[0]["model"] == "gemini-4-hydrogen-high"


def test_a_later_invocation_in_the_turn_asks_nothing_and_prints_json(tmp_path):
    calls, out = _recall(tmp_path, {**PRE, "invocationNum": 2})
    assert calls == [] and out == {}
    calls, out = _recall(tmp_path, START, reply={"additionalContext": None, "reason": "nothing"})
    assert out == {}


# --- the plugin ------------------------------------------------------------------------


def test_the_plugin_carries_the_server_the_hooks_the_skill_and_one_rule(tmp_path):
    server = {"command": "/synthetic/py", "args": ["/synthetic/mcp/server.py"], "env": {"CICADA_MEMORY_PATH": "/m"}}
    built = plugin.files(capture="save-cmd", recall="recall-cmd", server=server, skill="---\nname: cicada\n---\n")
    assert json.loads(built["mcp_config.json"]) == {"mcpServers": {"cicada": server}}
    hooks = json.loads(built["hooks.json"])
    assert hooks["cicada-capture"]["Stop"][0]["command"] == "save-cmd"
    assert {e: hooks["cicada-recall"][e][0]["command"] for e in ("SessionStart", "PreInvocation")} == \
        {"SessionStart": "recall-cmd", "PreInvocation": "recall-cmd"}
    assert built["rules/cicada.md"].startswith("---\ntrigger: always_on\n---\n")
    assert "cicada-recall" not in json.loads(plugin.files(capture="s", recall=None, server=server,
                                                          skill="x")["hooks.json"])


def test_install_builds_in_cicadas_home_and_asks_agy_to_install_it(tmp_path):
    runs = []

    class Done:
        returncode, stdout, stderr = 0, "ok", ""

    def run(argv, **kw):
        runs.append(argv)
        assert kw["env"]["CICADA_CAPTURE"] == "off"
        installed = tmp_path / ".gemini" / "config" / "plugins" / "cicada"
        shutil.copytree(argv[-1], installed)
        return Done()

    skill = tmp_path / "SKILL.md"
    skill.write_text("skill")
    args = plugin.main.__globals__["argparse"].Namespace(
        capture="save-cmd", recall="recall-cmd", server='{"command": "x"}', skill=str(skill), logo=None,
        dir=str(tmp_path / "cicada-home" / "plugins" / "antigravity" / "cicada"), agy="/synthetic/agy")
    assert plugin.install(args, environ={}, run=run) == 0
    assert runs == [["/synthetic/agy", "plugin", "install", args.dir]]
    assert plugin.status(capture="save-cmd", recall="recall-cmd", home=tmp_path) == \
        {"mcp": "on", "capture": "present", "recall": "present"}
    assert plugin.status(capture="newer-cmd", recall=None, home=tmp_path) == \
        {"mcp": "on", "capture": "stale", "recall": "stale"}
    assert plugin.status(capture="save-cmd", recall="recall-cmd", home=tmp_path / "nobody") == \
        {"mcp": "off", "capture": "absent", "recall": "absent"}


# --- the catalog and the row -------------------------------------------------------------


def test_antigravity_is_its_own_way_and_gemini_cli_keeps_its_own():
    assert agent_catalog.way_for_client("antigravity-client") == "antigravity"
    assert agent_catalog.way_for_client("gemini-cli-mcp-client") == "gemini-cli"
    assert agent_catalog.way("gemini-cli").label == "Gemini CLI"
    assert agent_catalog.way("antigravity").setup == ("antigravity",)


def test_the_row_offers_the_one_install_and_reads_the_installed_plugin(tmp_path, monkeypatch):
    monkeypatch.delenv("CICADA_DISTRIBUTION", raising=False)
    py, repo = "/synthetic/py", Path("/synthetic/repo")
    row = antigravity_integration.wiring(home=tmp_path, repo=repo, python=py, memory_root=tmp_path / "m")
    assert row["installed"] is False
    (tmp_path / ".gemini" / "config").mkdir(parents=True)
    row = antigravity_integration.wiring(home=tmp_path, repo=repo, python=py, memory_root=tmp_path / "m")
    assert (row["installed"], row["autosave"], row["autorecall"], row["recall"]) == (True, "off", "off", "off")
    [step] = row["connect"]
    argv = step["argv"]
    assert argv[:3] == [py, str(repo / "api" / "hooks" / "antigravity_plugin.py"), "install"]
    assert argv[argv.index("--capture") + 1] == f'"{py}" "{repo}/api/hooks/capture.py" --harness antigravity'
    assert argv[argv.index("--recall") + 1] == f'"{py}" "{repo}/api/hooks/recall.py" --harness antigravity'
    assert json.loads(argv[argv.index("--server") + 1])["env"] == {"CICADA_MEMORY_PATH": str(tmp_path / "m")}
    setup = antigravity_integration.setup(home=tmp_path, repo=repo, python=py,
                                          spec={"command": py, "env": {"CICADA_MEMORY_PATH": str(tmp_path / "m")}})
    assert setup["argv"] == [argv] and setup["kind"] == "prompt"


def test_agy_is_found_where_its_installer_puts_it_even_with_a_bare_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert plugin.find_agy(tmp_path) is None or not plugin.find_agy(tmp_path).startswith(str(tmp_path))
    agy = tmp_path / ".local" / "bin" / "agy"
    agy.parent.mkdir(parents=True)
    agy.write_text("#!/bin/sh\n")
    agy.chmod(0o755)
    assert plugin.find_agy(tmp_path) == str(agy)
