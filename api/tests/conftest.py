"""Suite-wide fixtures.

The local API now requires a bearer token (api/services/auth.py). The existing
tests hit ``TestClient(main.app)`` without headers, so auth is switched off for
every test by default; ``test_auth.py`` re-enables it explicitly.

Logo fetching (G59) is likewise off for the whole suite: no test may reach the
network. The tests that exercise the fetch ladder inject their own fetcher,
which runs regardless of this flag — the same seam ``feed_registry`` uses.

The logo fetch ladder also runs an SSRF host check (G59 round 1) ahead of
every request and redirect hop, resolving each hostname via an injectable
``resolver``. That check runs even when a test injects its own fake
``fetcher`` — the domain still gets resolved — so a default resolver that hit
real DNS would make every ``*.example``/``*.com`` fixture domain in the suite
fail closed (unresolvable in a network-less sandbox = refused). Default it to
a fixed public address instead; the handful of tests that exercise the guard
itself pass their own ``resolver=``, which always wins over this default.
"""
import os
from pathlib import Path

import json
import re
import shutil
import subprocess
import sys

import pytest

# The suite never writes under the real home, whatever the caller's environment (follow-ups 2026-10-19). Machine-local
# state — `$CICADA_HOME/sleep/<bank>/admission.lock` (write admission, G183), the catch-up stamps, the hook hints — is
# resolved when it is written, and the per-test `CICADA_HOME` below only covers a test's own body: a module-scoped
# fixture (set up before any function fixture), a thread or job that outlives its test's monkeypatch, a test that
# deletes `CICADA_HOME` to exercise the `~/.cicada` default, and a subprocess that inherits the environment all
# resolved the caller's real `~/.cicada` — hundreds of `sleep/memory-<hash>/admission.lock` directories, one per tmp
# bank named `memory`. So before anything is imported, the whole process (and every child it spawns) gets its own
# `HOME` and `CICADA_HOME` under one session tmp dir; the per-test default still gives each test its own on top.
# `test_suite_home_isolation.py` holds it.
import atexit as _atexit
import shutil as _shutil
import tempfile as _tempfile


def _account_home() -> str:
    """The account's own home, whatever ``HOME`` says: the user database on POSIX, the profile on Windows."""
    if sys.platform == "win32":
        return os.environ.get("USERPROFILE") or ""
    import pwd

    return pwd.getpwuid(os.getuid()).pw_dir


_SUITE_ROOT = Path(_tempfile.mkdtemp(prefix="cicada-suite-")).resolve()
os.environ["CICADA_SUITE_CALLER_HOMES"] = os.pathsep.join(
    dict.fromkeys(p for p in (os.environ.get("HOME"), _account_home()) if p))
(_SUITE_ROOT / "home").mkdir()
os.environ["CICADA_SUITE_ROOT"] = str(_SUITE_ROOT)
os.environ["HOME"] = str(_SUITE_ROOT / "home")
if sys.platform == "win32":   # Windows resolves `~` from USERPROFILE, and Cicada's folder locks live in LOCALAPPDATA
    os.environ["USERPROFILE"] = os.environ["HOME"]
    os.environ["LOCALAPPDATA"] = str(_SUITE_ROOT / "home" / "AppData" / "Local")


    def _windows_child_environment() -> None:
        """A test that starts a child with an environment of its own names ``HOME`` and little else, as a POSIX child
        needs. A Windows child needs more: without ``SYSTEMROOT`` Python cannot open a socket, and ``~`` is
        ``USERPROFILE``, never ``HOME``. Every child the suite starts with such an environment gets those, with the
        profile (and the folder locks under it) at the ``HOME`` the test named. What the product itself hands a child
        is not changed: this fills only what the test's own dictionary left out."""
        import subprocess

        start = subprocess.Popen.__init__

        def init(self, *args, **kwargs):
            env = kwargs.get("env")
            if env is not None:
                env = {str(k): str(v) for k, v in dict(env).items()}
                upper = {k.upper() for k in env}
                for name in ("SYSTEMROOT", "COMSPEC", "PATHEXT", "TEMP", "TMP"):
                    if name not in upper and os.environ.get(name):
                        env[name] = os.environ[name]
                home = next((v for k, v in env.items() if k.upper() == "HOME"), "")
                if home and "USERPROFILE" not in upper:
                    env["USERPROFILE"] = home
                    if "LOCALAPPDATA" not in upper:
                        env["LOCALAPPDATA"] = os.path.join(home, "AppData", "Local")
                kwargs["env"] = env
            start(self, *args, **kwargs)

        subprocess.Popen.__init__ = init

    _windows_child_environment()
os.environ["CICADA_HOME"] = str(_SUITE_ROOT / "home" / ".cicada")
# G187 W5: on Windows the keys live in Credential Manager, which no temp folder holds. Each test process keeps its
# own there and clears it when it ends (`pytest_unconfigure`), so a run leaves nothing in the account's store.
os.environ["CICADA_CREDENTIAL_NAMESPACE"] = f"Cicada-test-{os.getpid()}"
# Ruling 51f: a door any test opens binds loopback only — never this computer's LAN, tailnet or a wildcard address.
os.environ["CICADA_SYNC_DOOR_HOST"] = "127.0.0.1"
os.environ["CICADA_TAILNET"] = "off"      # ruling 51g: no test starts a real tailnet node
# No git process outlives the command a test ran. By default `git commit` leaves `git maintenance --auto` running
# detached, and when it decides to repack (about 1 demo-bank build in 10) it deletes loose objects while
# `_demo_scenario.demo` is copying the bank: `shutil.Error` in whichever test copied it. In the foreground the same
# maintenance still runs, and the command returns when it is done. `test_suite_home_isolation.py` holds it.
_n = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
for _i, _key in enumerate(("maintenance.autoDetach", "gc.autoDetach"), _n):
    os.environ[f"GIT_CONFIG_KEY_{_i}"], os.environ[f"GIT_CONFIG_VALUE_{_i}"] = _key, "false"
os.environ["GIT_CONFIG_COUNT"] = str(_n + 2)
if sys.platform == "win32":
    # G187: Git for Windows installs `core.autocrlf=true` system-wide. A fixture that builds a bank with plain git
    # commands would get CRLF pages back from a checkout; the product sets the bank's own config
    # (`git_service.keep_bank_bytes`), and `test_winmode.py` proves that against a global `autocrlf=true`. The suite's
    # own system file stands in instead, holding only the identity Linux CI's `/etc/gitconfig` gives a test's own
    # `git init` bank: git cannot guess one on Windows (no host domain).
    _system = _SUITE_ROOT / "gitconfig-system"
    _system.write_text("[user]\n\tname = Cicada CI\n\temail = ci@cicada.invalid\n", encoding="utf-8")
    os.environ["GIT_CONFIG_SYSTEM"] = str(_system)

if sys.platform == "win32":
    import ctypes as _ctypes
    import time as _time

    def _windows_tzset() -> None:
        """The suite's stand-in for ``time.tzset`` on Windows (G187), which Python does not have there: 30 test files
        set ``TZ`` and call it. The C runtime re-reads ``TZ`` and local time follows. It knows ``UTC`` and the POSIX
        forms, not a zone's IANA name, so a test that asks for one is skipped: it would run in the wrong zone."""
        zone = os.environ.get("TZ") or ""
        if "/" in zone:
            pytest.skip(f"Windows' C runtime knows no zone named {zone}")
        _ctypes.CDLL("ucrtbase")._tzset()

    _time.tzset = _windows_tzset
_atexit.register(_shutil.rmtree, _SUITE_ROOT, ignore_errors=True)

# A lean `bank_index` header leaves an entity page's `section_provenance` out (2026-12-09): in the suite it holds a
# stand-in that raises on any use, so a reader or writer that needed the block from a cached header fails here instead
# of reading "no provenance" or writing a page without it.
from api.services import markdown_parser as _markdown_parser

_markdown_parser.LEAN_GUARD = True

# G281 stage 2, slice 1: a conversation reached outside `private_store` raises in the suite, and the test that did it
# fails even when the code swallowed the error (`_conversations_through_the_door`). Files still moving to the door are on
# `private_direct.STILL_DIRECT`.
from api.services import private_store as _private_store

_private_store.install("raise")

# A developer checkout's settings file (`api/.env`, `api/settings_file.py`) never reaches the suite: off before any
# module builds `Settings` or imports the backend's entry. A test that wants it turns it back on for itself.
from api import settings_file as _settings_file

_settings_file.disable()

from api import config as _config  # noqa: E402

_config.Settings.model_config["env_file"] = None

from api.services import logo_service  # noqa: E402
from api.tests import _hook_children  # noqa: E402
from api.services import codex_app_server as _codex_app_server
from api.services.connections import base as _conn_base

#: Captured at import, before `_no_real_agent_spawn` replaces it per test —
#: `fake_cli` restores it so a test can drive the genuine subprocess path
#: against a binary that can never reach a vendor.
_REAL_RUN_CLI_SYNC = _conn_base.run_cli_sync
#: The genuine app-server transport, captured before `_no_real_codex_app_server`
#: replaces it per test (R-E18).
_REAL_STDIO_TRANSPORT = _codex_app_server._stdio_transport


@pytest.fixture(scope="session", autouse=True)
def _forget_the_developers_dotenv():
    """Stop `api/.env` leaking into the suite through litellm.

    `litellm/__init__.py` calls `load_dotenv()` at import time, so the first
    test that transitively imports it — anything reaching `api.main` — copies
    the developer's own `api/.env` into `os.environ` for the rest of the
    process. Every later bare `Settings()` then reads that machine's config
    instead of the packaged defaults, which is order-dependent by construction:
    the same test passes alone and fails in the full run, and which tests fail
    depends on collection order and on what the developer happens to have
    configured. It cost this session a false attribution before it was found.

    Import litellm here so its side effect is done deterministically, then drop
    exactly the names `api/.env` defines. A test that wants one of them sets it
    with `monkeypatch.setenv`, which runs after this and still wins.
    """
    try:
        import litellm  # noqa: F401  (imported for its load_dotenv side effect)
    except Exception:
        litellm = None

    # Round 4 (orchestrator): `load_dotenv()` searches upward from litellm's own file, so it finds the `.env`
    # beside the virtualenv it is installed in — in a git worktree that shares the main checkout's venv, the
    # MAIN checkout's `api/.env`, never this tree's. Only dropping this tree's names leaked the developer's
    # engine choice into every worktree run (test_sleep_engine_prefs read `auto` from it).
    dotenvs = [Path(__file__).resolve().parents[1] / ".env"]
    if litellm is not None and getattr(litellm, "__file__", None):
        for parent in Path(litellm.__file__).resolve().parents:
            if (parent / ".env").is_file():
                dotenvs.append(parent / ".env")
                break
    for dotenv in dotenvs:
        if not dotenv.exists():
            continue
        for line in dotenv.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            os.environ.pop(line.split("=", 1)[0].removeprefix("export ").strip(), None)


@pytest.fixture(autouse=True)
def _fresh_pairing_limit(monkeypatch):
    """`POST /pair` answers ten a minute from one bucket per process, and every call takes from it, so one test's
    pairings were another's 429 (`KeyError: 'device'`, by test order). A module not imported yet has no bucket."""
    devices = sys.modules.get("api.routers.devices")
    if devices is not None:
        monkeypatch.setattr(devices, "_WRONG_CODES", None)


@pytest.fixture(autouse=True)
def _no_real_apps(monkeypatch):
    """ROR-52: `/Applications` is the one place `resolve_binary` looks that the suite's own HOME doesn't move, so no
    test finds, let alone spawns, a tool inside a real app on the machine running it. A test of it points this at tmp."""
    monkeypatch.setattr(_conn_base, "APP_DIRS", ())


@pytest.fixture(autouse=True)
def _suite_reads_with_a_chosen_key(request):
    """2026-10-19 (owner: "OpenRouter, eliminate it as the default"): the shipped ``llm_mode`` is ``auto`` — a plan,
    else the local model, never a metered key by itself. Most of this suite was written when a bare ``Settings()``
    meant "the API key, nobody chose", and drives Sleep's stages with fake model calls behind that key; for those
    tests a bare ``Settings()`` still reads as a chosen key (never marked env-explicit, so a test's prefs still win).
    A test of the shipped engine selection opts out with ``@pytest.mark.shipped_engine_default``."""
    if request.node.get_closest_marker("shipped_engine_default"):
        yield
        return
    from api.config import Settings

    field = Settings.model_fields["llm_mode"]
    shipped = field.default
    field.default = "byok"
    Settings.model_rebuild(force=True)
    try:
        yield
    finally:
        field.default = shipped
        Settings.model_rebuild(force=True)


@pytest.fixture(autouse=True)
def _default_cicada_home(tmp_path, monkeypatch):
    """G117: `owner_identity.resolve_observer` now sits on the observer/
    claim-write hot path (`agentic_write.write_claim`, `telegram_capture`,
    `inbox_service._owner_observer`), so it calls `cicada_home()` — reading
    `~/.cicada/owner.json` — on every claim write those functions make.
    Without a default here, any test exercising those call sites without
    setting `CICADA_HOME` itself would read (and `cicada_home()`'s own
    ``mkdir`` would touch) the developer's REAL ``~/.cicada`` — the same
    class of leak `_disable_connector_fetch` below already guards against
    for `secrets.env`. A test that wants a specific `CICADA_HOME` still
    wins: `monkeypatch.setenv` inside the test body runs after fixture
    setup and simply overwrites this default.
    """
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "_default_cicada_home"))


@pytest.fixture(autouse=True)
def _conversations_through_the_door():
    """G281: a test whose code opened, listed or moved a conversation without `private_store` fails, with each place."""
    _private_store.take_hits()
    _private_store.forget_checks()
    yield
    hits = _private_store.take_hits()
    assert not hits, f"conversations reached outside private_store: {sorted(set(hits))}"


@pytest.fixture(autouse=True)
def _off_switches_stay_in_their_test():
    """A benchmark's `main()` turns these off for its own process with `os.environ.setdefault`. Called from a test, that
    silently turned reads and capture off for every test after it in the run, which is why `test_question_order` failed in
    a full run and passed alone."""
    names = ("CICADA_TELEMETRY", "CICADA_CAPTURE", "CICADA_RECALL")
    before = {name: os.environ.get(name) for name in names}
    yield
    for name, value in before.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture(autouse=True)
def _engine_keys_stay_in_their_test():
    """`secrets.set_secret` and `load_secrets` export a key into `os.environ`. A test that cleared the name with
    `monkeypatch.delenv(raising=False)` on an absent variable has nothing for the monkeypatch to restore, so the key
    outlived the test and every later one in the shard saw a chosen engine: Ask's loop ran for real in
    `test_mcp_stdio_golden` (dev's full CI, 5 Dec, a different shard each time files moved). Whatever a test leaves in
    the credential variables is removed, and what it changed is put back."""
    def keys() -> dict[str, str]:
        return {k: v for k, v in os.environ.items() if k.endswith(("_API_KEY", "_AUTH_TOKEN", "_API_TOKEN"))}

    before = keys()
    yield
    for name in set(keys()) - set(before):
        os.environ.pop(name, None)
    os.environ.update(before)


@pytest.fixture(autouse=True)
def _no_real_agent_home(tmp_path, monkeypatch):
    """G138: the handshake and GET /skills/recommended look for SKILL.md files
    and plugin ids under the agents' home. The suite must never read the
    developer's own `~/.claude` — every test gets an empty tmp home."""
    from api.services import skill_catalog

    home = tmp_path / "_agent_home"
    monkeypatch.setattr(skill_catalog, "agent_home", lambda: home)


@pytest.fixture(autouse=True)
def _no_real_skill_tools_or_network(monkeypatch):
    """The Skills page runs `uv`, a tool's `skill` and `doctor`, and fetches GitHub. No test may run a real tool on
    the developer's Mac or reach the network: every command answers "not found" and every fetch fails, unless the
    test installs its own fakes."""
    from api.services import skill_sources, skill_tools
    from api.services.connections import base

    async def no_tool(argv, **kwargs):
        return base.CliResult(127, "", f"{argv[0]}: not found (test)")

    async def no_network(url, accept=None):
        raise OSError("no network in tests")

    monkeypatch.setattr(skill_tools, "RUNNER", no_tool)
    monkeypatch.setattr(skill_tools, "WHICH", lambda name: None)
    monkeypatch.setattr(skill_sources, "FETCH", no_network)
    skill_tools.clear_cache()
    skill_sources._PLANS.clear()


@pytest.fixture(scope="session", autouse=True)
def _no_hook_process_outlives_the_run(tmp_path_factory):
    """A hook's detached child has no handle a test can wait on. A test that starts one ends it
    (`_hook_children.stop`); this ends any that is left and names it."""
    yield
    left = _hook_children.stop(tmp_path_factory.getbasetemp(), _SUITE_ROOT, grace=10)
    assert not left, f"a test left hook processes running (killed now); stop them in its own teardown: {left}"


@pytest.fixture(autouse=True)
def _no_real_tailscale(monkeypatch, tmp_path_factory):
    """No test may run the developer's Tailscale: `PUT /remote/settings {"enabled": false}` closes a public address, and
    `reach`'s `run=subprocess.run` defaults were bound at import, so only the process start itself is a seam for all of
    them. Anything named tailscale that isn't a stand-in a test made in its own temp folder answers as a missing binary
    does. A `run=` a test injects never gets here."""
    made_here = tmp_path_factory.getbasetemp().resolve()

    def is_real(word, env) -> bool:
        name = Path(word).name.lower()
        if name.removesuffix(".exe").removesuffix(".cmd").removesuffix(".bat") != "tailscale":   # Windows: `tailscale.exe`
            return False
        found = shutil.which(word, path=(env if env is not None else os.environ).get("PATH"))
        return found is None or not Path(found).resolve().is_relative_to(made_here)

    class Guarded(subprocess.Popen):
        def __init__(self, args, *rest, **kwargs):
            many = not isinstance(args, (str, bytes, os.PathLike))
            words = [os.fsdecode(a) for a in (args if many else [args])]
            shell = kwargs.get("shell") or (len(words) > 2 and Path(words[0]).name in ("sh", "bash", "zsh")
                                            and words[1] == "-c")
            if shell and re.search(r"(?i)\btailscale\b", " ".join(words)):
                raise FileNotFoundError(f"no real tailscale in tests: {words}")
            run = words
            if words and Path(words[0]).name == "bwrap" and "--" in words:
                # G252: a sandbox masks `/var/lib/tailscale` by path; only the command it runs (after `--`) is a program.
                run = words[words.index("--") + 1:]
            if any(is_real(word, kwargs.get("env")) for word in run):
                raise FileNotFoundError(f"no real tailscale in tests: {words[0]}")
            super().__init__(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", Guarded)


@pytest.fixture(autouse=True)
def _no_real_plan_account(monkeypatch):
    """A Sleep stage on the Claude plan reads the signed-in account (`engine_identity`) to keep it out of memory. No
    test may run the developer's `claude auth status`: every test reads no account unless it installs a placeholder."""
    from api.services import engine_identity

    monkeypatch.setattr(engine_identity, "reader", lambda: frozenset())
    engine_identity.clear()
    yield
    engine_identity.clear()


@pytest.fixture(autouse=True)
def _machine_online_and_awake(monkeypatch):
    """A Sleep run asks this machine whether it has a network and whether it slept (`machine_state`, 2026-11-03). No
    test may read the runner's own route table or a lid closed mid-suite: every test is online and awake unless it
    says otherwise (`test_sleep_offline.py`)."""
    import threading

    from api.services import keep_awake, machine_state, sleep_drain

    monkeypatch.setattr(machine_state, "has_route", lambda: True)
    monkeypatch.setattr(machine_state, "slept_s", lambda since: 0.0)
    # The wake watch is a real thread that outlives the test that booted the app: it would read a later test's faked
    # sleep as a wake and refuse every scheduled run for two minutes ("only just woke"). A stand-in that is never
    # started keeps `register` from starting it, and every test begins with no wake seen.
    monkeypatch.setattr(keep_awake, "_wake_thread", threading.Thread(target=lambda: None, name="test-no-wake-watch"))
    monkeypatch.setattr(keep_awake, "_last_woke", None)
    monkeypatch.setattr(keep_awake, "_tick_mark", None)
    # A run that waits for the network waits in milliseconds here, never the shipped seconds and minutes.
    monkeypatch.setattr(sleep_drain, "OFFLINE_POLL_S", 0.001)
    monkeypatch.setattr(sleep_drain, "OFFLINE_WAIT_S", 0.01)
    monkeypatch.setattr(sleep_drain, "OFFLINE_SETTLE_S", 0.001)
    monkeypatch.setattr(sleep_drain, "CONNECTION_BACKOFF_S", (0.001, 0.001, 0.001))


@pytest.fixture(autouse=True)
def _no_real_auto_tool_rungs(monkeypatch):
    """Ruling 46: Auto's last rungs read the person's own Cursor and OpenCode. No test may find the developer's own
    install of either: the rungs are empty unless a test puts them back (with stub tools on a scratch PATH), and the
    tools' status cache is cleared around every test."""
    from api.services import cli_engines

    monkeypatch.setattr(cli_engines, "AUTO_SPECS", ())
    cli_engines.invalidate()
    yield
    cli_engines.invalidate()


@pytest.fixture(autouse=True)
def _no_live_sleep_probe(monkeypatch):
    """G135 final review: a stdio `cicada_write_claim` asks the backend's
    `GET /sleep/status` before committing. Unpinned, every such test would hit
    whatever backend is listening on 127.0.0.1:8000 — the developer's live
    one included — and a cycle running there would change the test's outcome.
    Pinned to "not running"; the test for the gate patches it back."""
    from api.services import mcp_tools

    monkeypatch.setattr(mcp_tools, "_backend_sleep_running", lambda url, headers: False)


@pytest.fixture(autouse=True)
def _disable_api_auth(monkeypatch):
    monkeypatch.setenv("CICADA_API_AUTH", "off")


@pytest.fixture(autouse=True)
def _disable_logo_fetch(monkeypatch):
    monkeypatch.setenv("CICADA_ALLOW_LOGO_FETCH", "off")
    # G159 (2026-10-09): a person's public-profile photo has its own gate too; no test ever asks the real services.
    monkeypatch.setenv("CICADA_ALLOW_PERSON_PHOTO_FETCH", "off")
    monkeypatch.setenv("CICADA_ALLOW_PERSON_PHOTO_PROXY", "off")
    # G251: the post-capture chat-follow read stays out of every other test's bank (test_chat_follow turns it on).
    monkeypatch.setenv("CICADA_CHAT_FOLLOW", "off")


@pytest.fixture(autouse=True)
def _default_public_logo_resolver(monkeypatch):
    monkeypatch.setattr(logo_service, "_resolve_host", lambda host: ["93.184.216.34"])


@pytest.fixture(autouse=True)
def _default_public_net_guard_resolver(monkeypatch):
    """G135 R-R10: `net_guard` resolves every hostname a fetcher is about to
    request, exactly as the logo ladder above does — so the same fixed public
    address stands in for DNS, or every `example.com` fixture would fail closed
    in a network-less run. Tests of the guard itself pass `resolver=`."""
    from api.services import net_guard

    monkeypatch.setattr(net_guard, "_resolve_host", lambda host: ["93.184.216.34"])


@pytest.fixture(autouse=True)
def _no_background_reindex(monkeypatch):
    """EmbeddingGemma 2 (2026-10-09): the backend re-embeds a bank in a background thread after a model change,
    started from the lifespan, a choice, a download and the end of every Sleep run. Off for the suite, so no
    TestClient's lifespan starts a thread that writes a test's index; the re-embed's own tests turn it on.
    A long embed's child process (``embed_worker``) is off too: a child never sees a test's fakes, so the suite
    embeds in-process and the worker's own tests turn it on with a stand-in the child can import."""
    monkeypatch.setenv("CICADA_BACKGROUND_REINDEX", "off")
    monkeypatch.setenv("CICADA_EMBED_WORKER", "off")
    # G149: the recall process (`hook_worker`) is a child too; a lifespan never starts one, its own tests do.
    monkeypatch.setenv("CICADA_HOOK_SERVER", "off")
    # G207: the job after capture (an embed, a quick read) is off too — its own tests turn it on.
    monkeypatch.setenv("CICADA_AWAKE_READ", "off")
    # Vision item 4: the model catalogue's background `claude --help` read — its own tests run it with a stub.
    monkeypatch.setenv("CICADA_MODEL_CATALOGUE_REFRESH", "off")


@pytest.fixture(autouse=True)
def _disable_telemetry(monkeypatch):
    monkeypatch.setenv("CICADA_TELEMETRY", "off")


@pytest.fixture(autouse=True)
def _no_gc_freeze(monkeypatch):
    """Every TestClient lifespan would freeze the suite's heap once (`gc_tuning`): off, its own test turns it on."""
    monkeypatch.setenv("CICADA_GC_FREEZE", "off")


@pytest.fixture(autouse=True)
def _stdio_client_info_isolated():
    """The stdio server is one module object shared by the whole run (`_stdio_server`), and `initialize_result` records
    the client's name in its module-level ``CLIENT_INFO``: a test that initialises as a client left it for every later
    test (``test_run_events`` failed after ``test_agent_first_call``). Each test starts from no client and leaves none."""
    import sys

    from _stdio_server import _NAME

    module = sys.modules.get(_NAME)
    if module is not None:
        module.CLIENT_INFO.clear()
    yield
    module = sys.modules.get(_NAME)
    if module is not None:
        module.CLIENT_INFO.clear()


@pytest.fixture(autouse=True)
def _fresh_inbox_build():
    """`load_inbox` keeps its built list per bank on the stamps of what it reads, and the cut excerpts and untimed ids
    on theirs (speed 2026-10-29); a test that patches a reader (the clock aside, which is in the key) starts from
    none of them."""
    from api.routers import status as status_router
    from api.services import episode_time, inbox_context, inbox_service, mcp_tools, origin_stats, project_timeline

    def clear():
        inbox_service.reset_built()
        inbox_context._EXCERPTS.clear()
        episode_time._UNTIMED.clear()
        origin_stats._MEMO.clear()
        project_timeline._EPOCHS.clear()
        project_timeline._ENTITY_EPOCHS.clear()
        project_timeline._LISTS.clear()
        status_router._EPISODE_COUNTS.clear()
        mcp_tools._PAGE_CLAIMS.clear()

    clear()
    yield
    clear()


@pytest.fixture(autouse=True)
def _disable_connector_fetch(monkeypatch):
    """G71: no test may reach Pinterest, Reddit, or X's default transport.

    Connector transports are injected in tests, but the default transport is
    additionally gated on this variable so a developer who has real credentials
    in ``~/.cicada/secrets.env`` — which `cicada_home()` resolves to by default
    — cannot have a shell export turn a test run into live API traffic.

    Final-review H2: the gate flipped from opt-IN to opt-OUT (default ON,
    mirroring ``CICADA_ALLOW_LOGO_FETCH``), so belt-and-braces this explicitly
    to "off" — deleting the var (the old opt-in-era approach) would now leave
    it at its new default of allowed. Every connector test still injects its
    own ``http_fn`` regardless (which bypasses this gate entirely), so this is
    a second, redundant layer, not the only thing standing between the suite
    and the network — same posture as ``_disable_logo_fetch`` above.
    """
    monkeypatch.setenv("CICADA_ALLOW_CONNECTOR_FETCH", "off")


@pytest.fixture(autouse=True)
def _disable_harness_agent(monkeypatch):
    """Ruling 84's agent starts a background run after a Sleep cycle. No test's cycle may start one (it would outlive
    the test and log while the interpreter shuts down); the agent's own tests build their settings and call it directly.
    The switch only reaches real ``Settings``: a stand-in without the field still starts a run, which woke 5 s later
    inside another test (dev CI 2026-12-08), so what a test started is stopped when it ends."""
    monkeypatch.setenv("CICADA_HARNESS_AGENT", "off")
    yield
    questions = sys.modules.get("api.services.harness_questions")
    if questions is not None and any(t.is_alive() for t in questions._THREADS):
        questions._stop_runs()          # wakes a run still waiting out its delay; it leaves without running
        questions._STOPPING.clear()


@pytest.fixture(autouse=True)
def _no_wikidata(monkeypatch):
    """Ruling 40: no test may ask Wikidata. The person's click (``/maintenance/verify-sites``) is ungated by design, so
    the default getter answers "no answer" here; ``org_sites``' own tests inject theirs."""
    from api.services import org_sites

    async def _none(params):
        return None

    monkeypatch.setattr(org_sites, "wikidata_get", _none)


@pytest.fixture(autouse=True)
def _no_real_agent_spawn(monkeypatch):
    """G74(a): no test may spawn the real `claude` CLI.

    Every agent-engine test injects a runner; this makes a missed injection
    fail loudly at the seam instead of quietly shelling out (and spending the
    developer's plan quota) on whatever machine runs the suite.
    """
    from api.services.connections import base

    def _boom(*args, **kwargs):  # pragma: no cover - the guard itself
        raise AssertionError(
            "a test reached the real `claude` runner — inject a runner instead"
        )

    monkeypatch.setattr(base, "run_cli_sync", _boom)


@pytest.fixture(autouse=True)
def _no_real_codex_app_server(monkeypatch):
    """R-E18: no test may spawn the real `codex app-server`. The default
    transport degrades to "unavailable" (→ every caller falls back to `codex
    login status`), deterministically; a test that wants a snapshot injects
    one. The cache is cleared around every test."""
    async def _unavailable(*, timeout):
        raise FileNotFoundError("codex app-server is not spawned in tests — inject a transport")

    monkeypatch.setattr(_codex_app_server, "_stdio_transport", _unavailable)
    _codex_app_server.invalidate()
    yield
    _codex_app_server.invalidate()


@pytest.fixture
def real_app_server_transport():
    """The genuine stdio transport, for the one test that drives it against a
    fake `codex app-server` script (never the real binary)."""
    return _REAL_STDIO_TRANSPORT


@pytest.fixture(autouse=True)
def _no_plan_override_env(monkeypatch):
    """R-E6: a developer's shell must not leak an ANTHROPIC_BASE_URL or a
    CODEX_API_KEY into `how` sentences the suite pins verbatim."""
    for key in (*_conn_base.CLAUDE_PLAN_OVERRIDE_ENV, *_conn_base.CODEX_PLAN_OVERRIDE_ENV,
                "CODEX_HOME", "CLAUDE_CODE_RETRY_WATCHDOG"):
        monkeypatch.delenv(key, raising=False)


# The caller's routing switches (text audit 2026-12-04): an agent Cicada spawns runs with CICADA_CAPTURE and
# CICADA_RECALL off, and a client machine sets CICADA_API_BASE; with them in the shell 209 tests failed for reasons
# that had nothing to do with the change, and agents spent their runs proving it. A test that wants one sets it.
CALLER_ROUTING_ENV = ("CICADA_API_BASE", "CICADA_CAPTURE", "CICADA_RECALL")


@pytest.fixture(autouse=True)
def _no_caller_routing_env(monkeypatch):
    for key in CALLER_ROUTING_ENV:
        monkeypatch.delenv(key, raising=False)


_FAKE_CLI = r'''#!@PYTHON@
"""A stand-in vendor CLI for hermetic tests: it records what it was given
and prints a recorded stream. It can never reach a vendor."""
import json, os, sys, time
watch = json.loads(os.environ.get("CICADA_FAKE_WATCH") or "[]")
record = {"argv": sys.argv[1:], "env": {k: os.environ.get(k) for k in watch},
          "stdin": sys.stdin.read()}
with open(os.environ["CICADA_FAKE_SEEN"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(record) + "\n")
with open(os.environ["CICADA_FAKE_STDOUT"], encoding="utf-8") as fh:
    sys.stdout.write(fh.read())
sys.stdout.flush()
time.sleep(float(os.environ.get("CICADA_FAKE_SLEEP") or 0))
sys.exit(int(os.environ.get("CICADA_FAKE_RC") or 0))
'''


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    """Install a fake `claude`/`codex` behind `resolve_binary`'s
    `CICADA_<NAME>_CLI` override and restore the REAL `run_cli_sync`, so the
    genuine argv/env/stdin path runs. Returns
    `install(name, stdout, *, rc=0, sleep=0.0, watch=()) -> read_seen`, where
    `read_seen()` is every invocation's `{argv, env (watched names), stdin}`.
    The `CICADA_FAKE_*` variables pass the scrub by design (not in any list)."""
    monkeypatch.setattr(_conn_base, "run_cli_sync", _REAL_RUN_CLI_SYNC)
    bindir = tmp_path / "fakebin"
    bindir.mkdir(exist_ok=True)

    def install(name, stdout, *, rc=0, sleep=0.0, watch=()):
        from api.tests import _stubs

        script = _stubs.program(bindir / name, _FAKE_CLI.split("\n", 1)[1])   # on Windows a real program (G187)
        out = tmp_path / f"{name}.stdout"
        out.write_text(stdout, encoding="utf-8")
        seen = tmp_path / f"{name}.seen.jsonl"
        monkeypatch.setenv(f"CICADA_{name.upper()}_CLI", str(script))
        monkeypatch.setenv("CICADA_FAKE_STDOUT", str(out))
        monkeypatch.setenv("CICADA_FAKE_SEEN", str(seen))
        monkeypatch.setenv("CICADA_FAKE_RC", str(rc))
        monkeypatch.setenv("CICADA_FAKE_SLEEP", str(sleep))
        monkeypatch.setenv("CICADA_FAKE_WATCH", json.dumps(list(watch)))

        def read_seen():
            if not seen.exists():
                return []
            return [json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()
                    if line.strip()]

        return read_seen

    return install


@pytest.fixture(autouse=True)
def _reset_connections_registry():
    """G74(a) fix round 1 (M1): ``sleep_cycle._probe_engine_cheaply`` now
    reads ``connections.registry``'s process-global, 30 s-TTL status cache
    before ever considering a spawn. Reset the singleton around every test
    so a status one test warms (e.g. probing claude-plan) can never leak
    into another's assertions — mirrors ``_reset_agent_engine_state`` below
    for the same class of process-global leak."""
    from api.services.connections import registry as connections_registry

    connections_registry.reset_registry()
    yield
    connections_registry.reset_registry()


@pytest.fixture
def agent_envelopes():
    """Envelopes recorded from `claude` 2.1.252 (spec §9) plus the three
    failure shapes the spec could not produce on demand.

    `success` is the V2b/V1d call: input_tokens 2 with 19,631 cache-creation
    tokens, and a haiku side-call alongside the requested sonnet.
    """
    return {
        "success": {
            "type": "result", "subtype": "success", "is_error": False,
            "result": '{"entities": [], "relationships": []}',
            "stop_reason": "end_turn", "terminal_reason": None,
            "session_id": "ses-fixture", "num_turns": 1,
            "usage": {"input_tokens": 2, "cache_creation_input_tokens": 19631,
                      "cache_read_input_tokens": 0, "output_tokens": 57},
            "modelUsage": {
                "claude-sonnet-5": {"canonicalModel": "claude-sonnet-5", "inputTokens": 2,
                                    "outputTokens": 57, "cacheReadInputTokens": 0,
                                    "cacheCreationInputTokens": 19631,
                                    "costUSD": 0.0917, "costBasis": "list"},
                "claude-haiku-4-5": {"canonicalModel": "claude-haiku-4-5", "inputTokens": 120,
                                     "outputTokens": 8, "costUSD": 0.0003, "costBasis": "list"},
            },
            "total_cost_usd": 0.092, "duration_ms": 1600,
            "api_error_status": None, "permission_denials": [], "uuid": "u-1",
        },
        "structured": {
            "type": "result", "subtype": "success", "is_error": False,
            "result": '{"ok": true}', "structured_output": {"ok": True},
            "stop_reason": "end_turn", "terminal_reason": None,
            "usage": {"input_tokens": 781, "output_tokens": 6},
            "modelUsage": {"claude-haiku-4-5": {"canonicalModel": "claude-haiku-4-5",
                                                "inputTokens": 781, "outputTokens": 6,
                                                "costUSD": 0.0003, "costBasis": "list"}},
            "total_cost_usd": 0.0003, "duration_ms": 900,
        },
        "schema_constrained_success": {
            # Review fix round 1, nit 2: the exact live-verified ground-truth
            # shape for a --json-schema call (spec §9 V1b) — `stop_reason`
            # "tool_use" with `is_error: False`, `subtype: "success"` and
            # `terminal_reason: "completed"`. This is THE specific trap: code
            # that (wrongly) treated `stop_reason == "tool_use"` as a failure
            # would break every structured call.
            "type": "result", "subtype": "success", "is_error": False,
            "result": '{"decision": "same"}', "structured_output": {"decision": "same"},
            "stop_reason": "tool_use", "terminal_reason": "completed",
            "usage": {"input_tokens": 3, "output_tokens": 12},
            "modelUsage": {"claude-haiku-4-5": {"canonicalModel": "claude-haiku-4-5",
                                                "inputTokens": 3, "outputTokens": 12,
                                                "costUSD": 0.0001, "costBasis": "list"}},
            "total_cost_usd": 0.0001, "duration_ms": 500,
        },
        "budget_exhausted": {
            "type": "result", "subtype": "error", "is_error": True,
            "terminal_reason": "budget_exhausted",
            "result": "Budget exhausted for this window.", "stop_reason": None,
        },
        "model_not_found": {
            "type": "result", "subtype": "error", "is_error": True,
            "terminal_reason": "api_error", "api_error_status": 404,
            "result": "model not found: claude-nope", "stop_reason": None,
        },
        "rate_limited": {
            "type": "result", "subtype": "error", "is_error": True,
            "terminal_reason": "api_error", "api_error_status": 429,
            "result": "rate limit exceeded, please retry later", "stop_reason": None,
        },
        "not_logged_in": {
            "type": "result", "subtype": "error", "is_error": True,
            "terminal_reason": "api_error", "api_error_status": None,
            "result": "Not logged in. Run `claude auth login`.", "stop_reason": None,
        },
        "unclassified_error": {
            "type": "result", "subtype": "error", "is_error": True,
            "terminal_reason": "something_new", "result": "unknown failure", "stop_reason": None,
        },
    }


@pytest.fixture
def claude_stream(agent_envelopes):
    """`claude -p --output-format stream-json --verbose` stdout (R-E1).
    `system/init` and `rate_limit_event` are shaped from claude-agent-sdk
    0.2.157's own parser tests (R1 §2.7), `system/api_retry` from
    code.claude.com/docs/en/headless; the `result` line is an
    `agent_envelopes` entry verbatim. `result=None` omits it (a truncated
    stream). The live-recorded twin is fixtures/claude_stream_live.jsonl."""
    def make(result="success", *, rate_limits=(), retries=(), api_key_source="none"):
        lines = [{"type": "system", "subtype": "init", "session_id": "ses-fixture",
                  "model": "claude-sonnet-5", "tools": [], "mcp_servers": [],
                  "permissionMode": "default", "apiKeySource": api_key_source}]
        for retry in retries:
            lines.append({"type": "system", "subtype": "api_retry", "attempt": 1,
                          "max_retries": 2, "retry_delay_ms": 500, **retry})
        for info in rate_limits:
            lines.append({"type": "rate_limit_event", "rate_limit_info": info,
                          "uuid": "u-fixture", "session_id": "ses-fixture"})
        if result is not None:
            lines.append(agent_envelopes[result])
        return "\n".join(json.dumps(line) for line in lines) + "\n"

    return make


@pytest.fixture
def codex_events():
    """`codex exec --json` stdout recorded on codex-cli 0.154.0 (2026-09-23).
    `ok` is R2's trivial structured run (ids replaced); `signed_out` is a real
    signed-out run against an empty isolated home (cf-ray / request ids
    dropped) — note the top-level `error` RETRY NOTICES before `turn.failed`
    (R-E16). `usage_limit` and `reconnected_then_ok` are shaped from those two;
    the exact usage-limit text could not be produced on demand."""
    def lines(*objs):
        return "\n".join(json.dumps(o) for o in objs) + "\n"

    started = ({"type": "thread.started", "thread_id": "t-fixture"}, {"type": "turn.started"})
    warning = {"type": "item.completed", "item": {"id": "item_0", "type": "error", "message":
               "Skill descriptions were shortened to fit the skills context budget. Codex can "
               "still see every skill, but some descriptions are shorter."}}

    def answer(text):
        return {"type": "item.completed", "item": {"id": "item_1", "type": "agent_message", "text": text}}

    done = {"type": "turn.completed", "usage": {"input_tokens": 11589, "cached_input_tokens": 0,
            "cache_write_input_tokens": 0, "output_tokens": 15, "reasoning_output_tokens": 0}}
    unauthorized = ("unexpected status 401 Unauthorized: Missing bearer or basic authentication "
                    "in header, url: https://api.openai.com/v1/responses")
    extraction = {"entities": [{
        "name": "alpha-project", "type": "project", "aliases": [],
        "summary": "A backend project moving from PostgreSQL to SQLite.",
        "key_facts": ["The demo is due on 2026-10-15."], "history_entries": [],
        "links": [{"url": "https://example.com/alpha-project", "title": "alpha-project repository",
                   "note": "Repository for the project."}],
        "open_questions": [], "tags": ["backend"], "confidence": 0.9, "decay_class": "active"}],
        "relationships": [{"source": "alpha-project", "target": "2026-10-15", "label": "due",
                           "evidence_quote": None}]}
    return {
        "ok": lines(*started, warning, answer('{"ok":true}'), done),
        "extraction": lines(*started, answer(json.dumps(extraction)), done),
        "signed_out": lines(
            *started,
            {"type": "error", "message": "Reconnecting... 2/5 (unexpected status 401 Unauthorized: "
             "Missing bearer or basic authentication in header, url: wss://api.openai.com/v1/responses)"},
            {"type": "item.completed", "item": {"id": "item_0", "type": "error", "message":
             "Falling back from WebSockets to HTTPS transport. " + unauthorized.replace("https://", "wss://")}},
            {"type": "error", "message": unauthorized},
            {"type": "turn.failed", "error": {"message": unauthorized}}),
        "usage_limit": lines(*started, {"type": "turn.failed", "error": {
            "message": "You've hit your usage limit. Try again later."}}),
        "reconnected_then_ok": lines(
            *started, {"type": "error", "message": "Reconnecting... 1/5 (stream disconnected before completion)"},
            answer('{"ok":true}'), done),
        "no_answer": lines(*started, done),
    }


@pytest.fixture
def agent_runner():
    """Factory: `agent_runner(envelope_or_result, ...)` -> a recording runner.

    Each positional argument is either a dict (returned as a rc-0 JSON
    envelope) or a ready-made ``CliResult``. The last one repeats once the
    list is exhausted, so a fan-out of N calls needs only one fixture.
    """
    import json as _json

    from api.services.connections.base import CliResult

    def _make(*responses):
        queue = list(responses) or [CliResult(0, "{}", "")]

        class _Runner:
            def __init__(self):
                self.calls: list[dict] = []

            def __call__(self, argv, *, stdin=None, timeout=None, cwd=None, env_overrides=None):
                self.calls.append({"argv": list(argv), "stdin": stdin,
                                   "timeout": timeout, "cwd": cwd,
                                   "env_overrides": env_overrides})
                item = queue[min(len(self.calls) - 1, len(queue) - 1)]
                if isinstance(item, CliResult):
                    return item
                if isinstance(item, BaseException):
                    raise item
                return CliResult(0, _json.dumps(item), "")

        return _Runner()

    return _make


@pytest.fixture(autouse=True)
def _reset_agent_engine_state():
    """The models-used ledger is process-global; a tripped breaker or a
    leftover model leaking into the next test would make it fail-fast (or
    misattribute a commit trailer) for free.

    The breaker is now scoped (Devin PR #25 round 1, finding 1) — `_BREAKER`
    is keyed by whatever scope string a test used, not a single slot — so a
    plain unscoped `reset_breaker()` only clears the DEFAULT bucket. Clearing
    the dict directly catches every scope a test may have tripped (custom
    scope names included), the same blanket guarantee the old single-slot
    reset gave for free.
    """
    from api.services import agent_engine

    agent_engine._BREAKER.clear()
    agent_engine.reset_models_used()
    yield
    agent_engine._BREAKER.clear()
    agent_engine.reset_models_used()


@pytest.fixture(autouse=True)
def _sleep_drain_state_never_leaks():
    """A test that reserves a person-started run (or fakes one) must not leave
    ``drain_run`` set — the bank routes answer 409 while it is, which would fail
    every later bank test with no trace of why."""
    from api.services import sleep_cycle

    yield
    sleep_cycle._state.drain = None
    sleep_cycle._state.drain_run = False


@pytest.fixture(autouse=True)
def _fresh_query_vector_cache():
    """Audit 2026-10-05 P2-8's query-vector cache is process memory: one test's
    fake embedder must never answer another's query."""
    from api.services import vector_index

    vector_index.clear_query_cache()
    yield
    vector_index.clear_query_cache()


def pytest_configure(config):
    # Also declared in api/pyproject.toml beside the `-m 'not bench and not slow'` addopts; kept here for a run from another rootdir.
    config.addinivalue_line(
        "markers", "crucial: guards a CLAUDE.md rail; the daily tier (`make test-crucial`, listed in crucial.txt)")
    config.addinivalue_line(
        "markers", "bench: a wall-clock budget or a benchmark run; `make test-bench` and `make test`, never the default run")
    config.addinivalue_line(
        "markers", "slow: takes 5 s or more (several backends, a demo bank); CI's shards, `make test-slow` and `make test`")
    config.addinivalue_line(
        "markers", "shipped_engine_default: a bare Settings() keeps the shipped llm_mode (auto) instead of the suite's key")
    config.addinivalue_line(
        "markers", "windows_pending: in a file `windows-pending.txt` names; not yet held to pass on Windows (G187)")


def pytest_unconfigure(config):
    if sys.platform == "win32":
        from api.services import wincred

        try:
            wincred.clear(os.environ["CICADA_CREDENTIAL_NAMESPACE"] + "/")
        except OSError:
            pass


def pytest_collection_modifyitems(config, items):
    """The crucial tier (owner 2026-10-19): every test `crucial.txt` names carries the `crucial` marker, so
    `pytest -m crucial` runs exactly the list. The list is the one place a test joins or leaves the tier."""
    from api.tests import _crucial

    entries = _crucial.backend_entries()
    for item in items:
        inner = item.nodeid.split("::")[1:]
        if inner:
            inner[-1] = inner[-1].split("[", 1)[0]
        if _crucial.is_crucial(item.path.name, tuple(inner), entries):
            if item.get_closest_marker("bench") is not None:
                # The daily tier never waits on a wall-clock budget (suite cut 3): a rail's guard asserts behaviour.
                raise pytest.UsageError(f"crucial.txt names a `bench` test: {item.nodeid}")
            item.add_marker(pytest.mark.crucial)
    # G187: the Windows job runs `-m "crucial and not windows_pending"` and must pass; the pending files run apart,
    # and `_windows_pending.py` fails the job when one of them has stopped failing, so the list only shrinks.
    from api.tests import _windows_pending

    pending = _windows_pending.files()
    for item in items:
        if item.path.name in pending:
            item.add_marker(pytest.mark.windows_pending)


@pytest.fixture
def pinned_clock(monkeypatch):
    """The wall clock pinned to `_clock.PINNED_NOW` (noon, 2026-12-05 UTC) for this test: `date.today()`,
    `datetime.now()` and `time.time()` start there and tick. For any test that mixes fixture dates with "today"; a
    file opts in whole with `pytestmark = pytest.mark.usefixtures("pinned_clock")` and takes its day from
    `_clock.PINNED_DAY`. `test_clock_pin.py` holds the rule and the lint."""
    from api.tests import _clock

    clock = _clock.install(monkeypatch)
    yield clock
    _clock.release_strays()


@pytest.fixture(autouse=True)
def _env_clock(request, monkeypatch):
    """`CICADA_TEST_NOW=<iso instant>` pins every test that has not pinned itself to that instant: the way to prove a
    file does not care what day it is, e.g. `CICADA_TEST_NOW=2026-12-05T23:59:58+00:00 pytest api/tests/test_x.py`."""
    raw = os.environ.get("CICADA_TEST_NOW")
    if not raw or "pinned_clock" in request.fixturenames:
        yield
        return
    from api.tests import _clock

    _clock.install(monkeypatch, raw)
    yield
    _clock.release_strays()


@pytest.fixture
def pair_conversations(monkeypatch):
    """Opt-in (owner 2026-11-04, `pair_evidence`): treat a duplicate question's own conversation as naming both sides.
    For tests about HOW a lead between two people is found (G209), whose synthetic conversations are ids with no text;
    whether a conversation really names both is `test_pair_evidence`'s. The owner rule still holds."""
    from api.services import pair_evidence

    monkeypatch.setattr(pair_evidence, "pair_episode",
                        lambda memory_path, a_names, b_names, *, first="", also=(), fresh=True: first or None)


@pytest.fixture(autouse=True)
def _background_pages_stay_in_their_test():
    """A save through a route asks list and media pages to be written on a short timer (#940 turned list pages on). A
    timer still pending when its test ends fired inside a later test, parsing and writing another bank while that test
    counted parses or cache passes (dev CI 2026-11-26: ``test_origin_stats`` and ``test_source_streams`` failed once
    each). Each test's timers are cancelled and its runs waited out when it ends."""
    yield
    import threading

    from api.services import list_pages, media_pages

    for module in (list_pages, media_pages):
        with module._GUARD:
            runners = list(module._RUNNERS.values())
            module._RUNNERS.clear()
        for runner in runners:
            runner.again = False
            # A test may install its own stand-in timer or thread: only a real one is cancelled or waited for.
            if isinstance(runner.timer, threading.Timer):
                runner.timer.cancel()
            if isinstance(runner.thread, threading.Thread) and runner.thread.is_alive():
                runner.thread.join(timeout=10)


@pytest.fixture
def old_capture_caps(monkeypatch):
    """Ruling 100 (2026-12-04) raised capture's caps: 2k to 16k a turn, 100k to 1M a session. The head + gap + tail
    mechanism (G110 A2/B2) is unchanged, and the tests that exercise it with small inputs pin the sizes they were
    written against, in every module that reads them."""
    from api.services import session_post, transcript_extract, turn_capture

    for mod in (transcript_extract, session_post, turn_capture):
        if hasattr(mod, "TURN_CAP_CHARS"):
            monkeypatch.setattr(mod, "TURN_CAP_CHARS", 2000)
        if hasattr(mod, "SESSION_CAP_CHARS"):
            monkeypatch.setattr(mod, "SESSION_CAP_CHARS", 100_000)


@pytest.fixture(scope="session", autouse=True)
def _lock_order_is_strict():
    """G266: a thread that holds a bank's git writer lock and asks for its write admission or page lock for the first
    time fails its test, rather than logging once as production does."""
    from api.services import git_service

    git_service.STRICT_LOCK_ORDER = True
    yield
