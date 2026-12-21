"""G182 — signing with the Developer ID and Apple's notarization, proven without a certificate or an Apple account.

The shell scripts run as written against fake `security`, `xcrun` and `spctl`; `check_signed.py`'s judgement and the
workflow are read as data. The hardened runtime itself is proven by a dry run on CI (release.yml's rehearsal).
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from api.tests import _stubs

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "scripts" / "release"
TEAM, OTHER = "ALPHATEAM1", "OTHERTEAM2"
HASH_A, HASH_B = "A" * 40, "B" * 40

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Mac release's shell scripts")


def _bash(script: str, **env) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", script], env={**os.environ, **env}, capture_output=True, text=True)


def _team(body: str, stdin: str = "", **env) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", f'set -euo pipefail; . "{RELEASE}/apple-team.sh"; {body}'], input=stdin,
                          env={**os.environ, **env}, capture_output=True, text=True)


def _identities(*rows) -> str:
    return "".join(f'  {n}) {h} "{name}"\n' for n, (h, name) in enumerate(rows, 1)) + f"     {len(rows)} valid identities found\n"


# --- the Team ID: one variable, checked ---------------------------------------------------------------------------

def test_the_team_id_must_be_given_and_well_formed():
    assert _team("cicada_require_team", CICADA_TEAM_ID=TEAM).returncode == 0
    for bad in ("", "alphateam1", "ALPHA", TEAM + "X"):
        done = _team("cicada_require_team", CICADA_TEAM_ID=bad)
        assert done.returncode != 0 and "CICADA_TEAM_ID" in done.stderr


def test_a_refused_team_never_signs_even_when_the_variable_names_it():
    refused = hashlib.sha256(f"cicada-refused-team:{OTHER}".encode()).hexdigest()
    setup = f'CICADA_REFUSED_TEAM_HASHES="{refused}"; '
    done = _team(setup + "cicada_require_team", CICADA_TEAM_ID=OTHER)
    assert done.returncode != 0 and "not Cicada's" in done.stderr and OTHER not in done.stderr
    picked = _team(setup + "cicada_pick_developer_id", CICADA_TEAM_ID=OTHER,
                   stdin=_identities((HASH_B, f"Developer ID Application: Example ({OTHER})")))
    assert picked.returncode != 0 and HASH_B not in picked.stdout


def test_the_identity_is_the_given_teams_developer_id_and_no_other():
    listing = _identities((HASH_B, f"Developer ID Application: Example B ({OTHER})"),
                          ("C" * 40, f"Apple Development: Example A ({TEAM})"),
                          (HASH_A, f"Developer ID Application: Example A ({TEAM})"))
    done = _team("cicada_pick_developer_id", CICADA_TEAM_ID=TEAM, stdin=listing)
    assert done.returncode == 0 and done.stdout.strip() == HASH_A, "by hash, so no legal name reaches a public log"
    none = _team("cicada_pick_developer_id", CICADA_TEAM_ID=TEAM, stdin=_identities((HASH_B, f"Developer ID Application: B ({OTHER})")))
    assert none.returncode != 0 and "no valid" in none.stderr and OTHER not in none.stderr


def test_no_refused_team_id_is_written_anywhere_in_the_release_files():
    hashes = set(re.findall(r"^[0-9a-f]{64}$", (RELEASE / "apple-team.sh").read_text(encoding="utf-8"), re.M))
    assert hashes, "at least one team is refused"
    files = [*RELEASE.glob("*"), *(ROOT / ".github" / "workflows").glob("*"), ROOT / "docs" / "RELEASING.md"]
    for path in files:
        if path.is_file():
            for word in set(re.findall(r"\b[A-Z0-9]{10}\b", path.read_text(encoding="utf-8", errors="ignore"))):
                digest = hashlib.sha256(f"cicada-refused-team:{word}".encode()).hexdigest()
                assert digest not in hashes, f"{path.name} names a refused team"


# --- which way CI signs -------------------------------------------------------------------------------------------

SECURITY = """import json, os
with open(os.environ["FAKE_LOG"], "a") as fh: fh.write(json.dumps(_sys.argv[1:]) + "\\n")
if _sys.argv[1] == "find-identity": print(open(os.environ["FAKE_IDENTITIES"]).read())
if _sys.argv[1] == "list-keychains" and "-s" not in _sys.argv: print('    "/example/login.keychain-db"')
"""
ALL = {"MACOS_CERT_P12": base64.b64encode(b"p12").decode(), "MACOS_CERT_PASSWORD": "pw", "NOTARY_KEY_P8": "k",
       "NOTARY_KEY_ID": "K", "NOTARY_ISSUER_ID": "I", "CICADA_TEAM_ID": TEAM}


@pytest.fixture
def ci(tmp_path):
    fake = _stubs.program(tmp_path / "security", _stubs.NAME + SECURITY)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _stubs.program(bindir / "curl", "raise SystemExit(22)\n")   # no network: a missing intermediate is not fatal
    (tmp_path / "ids").write_text(_identities((HASH_A, f"Developer ID Application: Example ({TEAM})")))

    def run(command="setup", **env):
        out = tmp_path / "github_env"
        out.write_text("")
        clean = {k: v for k, v in os.environ.items() if k not in ALL and not k.startswith("CICADA_SIGN")}
        done = subprocess.run(["bash", str(RELEASE / "ci-signing.sh"), command], capture_output=True, text=True, env={
            **clean, "GITHUB_ACTIONS": "true", "RUNNER_TEMP": str(tmp_path), "GITHUB_ENV": str(out), "SECURITY": str(fake),
            "PATH": f"{bindir}:{os.environ['PATH']}", "FAKE_LOG": str(tmp_path / "log"), "FAKE_IDENTITIES": str(tmp_path / "ids"), **env})
        return done, dict(line.split("=", 1) for line in out.read_text().splitlines())
    run.tmp = tmp_path
    return run


def test_no_secrets_signs_ad_hoc_and_opens_no_keychain(ci):
    done, env = ci()
    assert done.returncode == 0, done.stderr
    assert env == {"CICADA_SIGN_MODE": "adhoc", "CICADA_SIGN_IDENTITY": "-"}
    assert not (ci.tmp / "log").exists()


@pytest.mark.parametrize("absent", sorted(ALL))
def test_half_a_set_up_fails_and_names_what_is_missing(ci, absent):
    done, env = ci(**{**ALL, absent: ""})
    assert done.returncode != 0 and absent in done.stderr and env == {}, "never a quiet ad hoc release"


def test_all_six_sign_with_the_teams_certificate(ci):
    done, env = ci(**ALL)
    assert done.returncode == 0, done.stderr
    assert env["CICADA_SIGN_MODE"] == "developer-id" and env["CICADA_SIGN_IDENTITY"] == HASH_A
    calls = [json.loads(line) for line in (ci.tmp / "log").read_text().splitlines()]
    searched = next(c for c in calls if c[0] == "list-keychains" and "-s" in c)
    assert searched[-1] == "/example/login.keychain-db", "the machine's own keychains stay in the list"
    assert not (ci.tmp / "cicada-signing").exists(), "the certificate file is gone once it is imported"
    assert "Example" not in done.stdout + done.stderr, "no legal name in a public log"


def test_a_certificate_of_another_team_stops_the_run(ci):
    (ci.tmp / "ids").write_text(_identities((HASH_B, f"Developer ID Application: Example ({OTHER})")))
    done, env = ci(**ALL)
    assert done.returncode != 0 and env == {}


def test_a_dry_run_rehearses_with_a_throwaway_certificate(ci):
    (ci.tmp / "ids").write_text(_identities((HASH_B, "Cicada Rehearsal")))
    done, env = ci(CICADA_SIGN_REHEARSAL="1")
    assert done.returncode == 0, done.stderr
    assert env["CICADA_SIGN_MODE"] == "self-signed" and env["CICADA_SIGN_IDENTITY"] == HASH_B


def test_ci_signing_refuses_to_run_on_a_persons_mac(ci):
    done, env = ci(GITHUB_ACTIONS="")
    assert done.returncode != 0 and "notarized-app.sh" in done.stderr and env == {}


# --- notarizing ---------------------------------------------------------------------------------------------------

XCRUN = """import json, os
args = _sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as fh: fh.write(json.dumps(args) + "\\n")
status = os.environ["FAKE_STATUS"]
if args[:2] == ["notarytool", "submit"]: print(json.dumps({"id": "sub-1"}))
if args[:2] == ["notarytool", "info"]: print(json.dumps({"id": "sub-1", "status": status}))
if args[:2] == ["notarytool", "log"]:
    issues = [] if status == "Accepted" else [{"severity": "error", "path": "Cicada.zip/Cicada.app/x.so", "architecture": "arm64",
                                               "message": "The signature does not include a secure timestamp."}]
    json.dump({"status": status, "statusSummary": "s", "issues": issues}, open(args[-1], "w"))
"""
SPCTL = """import os
print("x: accepted\\nsource=" + os.environ.get("FAKE_SOURCE", "Notarized Developer ID") + "\\norigin=Developer ID Application: Example", file=_sys.stderr)
"""


@pytest.fixture
def notary(tmp_path):
    app = tmp_path / "Cicada.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _stubs.program(bindir / "ditto", "import sys; open(sys.argv[-1], 'w').write('zip')\n")
    xcrun, spctl = _stubs.program(tmp_path / "xcrun", _stubs.NAME + XCRUN), _stubs.program(tmp_path / "spctl", _stubs.NAME + SPCTL)

    def run(*args, target=None, **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("NOTARY", "CICADA_TEAM"))}
        done = subprocess.run(["bash", str(RELEASE / "notarize.sh"), str(target or app), *args], capture_output=True, text=True, env={
            **clean, "PATH": f"{bindir}:{os.environ['PATH']}", "XCRUN": str(xcrun), "SPCTL": str(spctl), "FAKE_STATUS": "Accepted",
            "FAKE_LOG": str(tmp_path / "log"), "CICADA_TEAM_ID": TEAM, "NOTARY_PROFILE": "cicada-notary", "NOTARY_STAPLE_DELAY": "0", **env})
        log = tmp_path / "log"
        return done, [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return run


def test_an_accepted_app_is_stapled_and_checked(notary):
    done, calls = notary()
    assert done.returncode == 0, done.stderr
    assert [c[:2] for c in calls][:4] == [["notarytool", v] for v in ("submit", "wait", "info", "log")]
    assert [c[1] for c in calls if c[0] == "stapler"] == ["staple", "validate"]
    assert "Example" not in done.stdout + done.stderr


def test_a_refused_app_prints_apples_reasons_and_is_not_stapled(notary):
    done, calls = notary(FAKE_STATUS="Invalid")
    assert done.returncode == 1 and "secure timestamp" in done.stdout and "x.so" in done.stdout
    assert not [c for c in calls if c[0] == "stapler"]


def test_a_slow_answer_says_how_to_finish_the_same_build(notary):
    done, _ = notary(FAKE_STATUS="In Progress")
    assert done.returncode == 75 and "--resume sub-1" in done.stderr
    again, calls = notary("--resume", "sub-1")
    assert again.returncode == 0 and len([c for c in calls if c[1] == "submit"]) == 1, "never a second submission"


def test_a_dmg_is_submitted_as_it_is_and_judged_as_a_download_to_open(notary, tmp_path):
    dmg = tmp_path / "Cicada-macos-arm64.dmg"
    dmg.write_bytes(b"dmg")
    done, calls = notary(target=dmg)
    assert done.returncode == 0, done.stderr
    submit = next(c for c in calls if c[:2] == ["notarytool", "submit"])
    assert submit[2] == str(dmg), "the image itself, never a zip of it"
    assert [c[1:] for c in calls if c[0] == "stapler"] == [["staple", "-q", str(dmg)], ["validate", "-q", str(dmg)]]
    assert not (tmp_path / "Cicada.zip").exists()


def test_gatekeeper_has_the_last_word(notary):
    done, _ = notary(FAKE_SOURCE="Developer ID")
    assert done.returncode == 1 and "notarized" in done.stderr


def test_the_key_comes_from_ci_as_a_file_and_never_on_the_command_line(notary):
    key = "-----BEGIN PRIVATE KEY-----\nalpha\n-----END PRIVATE KEY-----"
    done, calls = notary(NOTARY_PROFILE="", NOTARY_KEY_P8=key, NOTARY_KEY_ID="K", NOTARY_ISSUER_ID="I")
    assert done.returncode == 0, done.stderr
    assert "alpha" not in json.dumps(calls) and calls[0][calls[0].index("--key") + 1].endswith("key.p8")
    assert notary(NOTARY_PROFILE="")[0].returncode == 1


# --- what Apple checks, checked first -----------------------------------------------------------------------------

def _check_signed():
    spec = importlib.util.spec_from_file_location("check_signed", RELEASE / "check_signed.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_signature_judge():
    cs = _check_signed()
    good = cs.parse_display(f"CodeDirectory v=20500 size=1 flags=0x10000(runtime) hashes=1\n"
                            f"Authority=Developer ID Application: Example ({TEAM})\nTimestamp=1 Jan 2027\nTeamIdentifier={TEAM}\n")
    assert cs.judge(good, (26, 0), {}, {}, TEAM) == []
    assert cs.judge(good, (26, 0), {}, {}, OTHER) == ["signed by another team"]
    assert "10.9" in cs.judge(good, (10, 8), {}, {}, TEAM)[0]
    assert "get-task-allow is set" in cs.judge(good, None, {"com.apple.security.get-task-allow": True}, {}, TEAM)
    adhoc = cs.parse_display("flags=0x10002(adhoc,runtime) hashes=1\nTeamIdentifier=not set\n")
    assert cs.judge(adhoc, (26, 0), {}, {}, "") == [], "a rehearsal"
    assert set(cs.judge(adhoc, (26, 0), {}, {}, TEAM)) == {"no secure timestamp", "signed by no team",
                                                         "not signed with a Developer ID Application certificate"}
    bare = cs.parse_display("flags=0x2(adhoc) hashes=1\nTeamIdentifier=not set\n")
    assert cs.judge(bare, (26, 0), {}, {}, "") == ["no hardened runtime"]


# --- what the hardened runtime asks ---------------------------------------------------------------------------------

def test_every_permission_the_app_asks_for_has_its_hardened_runtime_entitlement():
    """Without it macOS refuses with no prompt, and only in a notarized build: no dev or ad hoc build would show it."""
    has = plistlib.loads((RELEASE / "Cicada.entitlements").read_bytes())
    bundle = (ROOT / "app" / "CicadaApp" / "bundle.sh").read_text(encoding="utf-8")
    asked = set(re.findall(r"<key>(NS\w+UsageDescription)</key>", bundle))
    needs = {"NSAppleEventsUsageDescription": "com.apple.security.automation.apple-events",
             "NSContactsUsageDescription": "com.apple.security.personal-information.addressbook",
             "NSCalendarsUsageDescription": "com.apple.security.personal-information.calendars",
             "NSCalendarsFullAccessUsageDescription": "com.apple.security.personal-information.calendars",
             "NSRemindersUsageDescription": "com.apple.security.personal-information.calendars",
             "NSRemindersFullAccessUsageDescription": "com.apple.security.personal-information.calendars",
             "NSCameraUsageDescription": "com.apple.security.device.camera",
             "NSMicrophoneUsageDescription": "com.apple.security.device.audio-input",
             "NSLocationUsageDescription": "com.apple.security.personal-information.location",
             "NSPhotoLibraryUsageDescription": "com.apple.security.personal-information.photos-library"}
    free = {"NSSpeechRecognitionUsageDescription", "NSLocalNetworkUsageDescription"}   # no hardened runtime entitlement exists
    assert asked - free <= set(needs), "a new permission: name its entitlement here, or say it needs none"
    assert {needs[k] for k in asked - free} == set(has), "exactly what the app asks for"


def test_the_bundled_python_keeps_what_it_needs_and_gets_no_personal_permission():
    helper = plistlib.loads((RELEASE / "Cicada-helper.entitlements").read_bytes())
    assert set(helper) == {"com.apple.security.cs.allow-unsigned-executable-memory",
                           "com.apple.security.cs.disable-library-validation"}


# --- the workflow -------------------------------------------------------------------------------------------------

def test_the_release_signs_checks_notarizes_and_only_then_zips():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["build"]["steps"]
    names = [s.get("name", "") for s in steps]
    order = ["Choose the signing identity", "Build the app with its backend", "Every code file is signed as Apple asks",
             "Smoke test in a temp folder", "Notarize and staple", "Delete the signing keychain", "Package and sign the update"]
    assert [n for n in names if n in order] == order, "the zip holds the stapled app"
    by = {s.get("name", ""): s for s in steps}
    assert by["Notarize and staple"]["if"] == "env.CICADA_SIGN_MODE == 'developer-id'"
    assert by["Delete the signing keychain"]["if"] == "always()"
    assert "CICADA_SIGN_IDENTITY" not in by["Build the app with its backend"]["env"], "the chosen identity, never overridden"


def test_the_team_id_is_one_variable():
    for name in ("release.yml", "downloads.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert text.count("vars.CICADA_TEAM_ID") == 1, name
    for path in RELEASE.glob("*.sh"):
        assert not re.search(r"CICADA_TEAM_ID=[A-Z0-9]{10}\b", path.read_text(encoding="utf-8")), path.name


def test_the_notes_say_notarized_only_for_a_notarized_build():
    header = (RELEASE / "release-notes-header-notarized.md").read_text(encoding="utf-8")
    assert "notarized by Apple" in header and "Open Anyway" not in header and "Apple silicon" in header
    publish = (RELEASE / "publish.sh").read_text(encoding="utf-8")
    assert '[ "${CICADA_SIGN_MODE:-}" != "developer-id" ] || HEADER=' in publish
