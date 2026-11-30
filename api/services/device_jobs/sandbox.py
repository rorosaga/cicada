"""The one sandbox launcher every job kind uses (G252 slice 3; machine_sync's design §3).

A job runs as ``argv`` built here, never through a shell of Cicada's own, with exactly these guarantees:

* **Writes** only into the job's own folders (its working copy, its home, its temp folder, its cache); everything else
  read-only (bubblewrap's ``--ro-bind / /``) or refused (sandbox-exec's ``(deny file-write*)``).
* **Reads** of the person's home refused, except the toolchains a test needs (:data:`TOOLCHAINS`, read-only) and the
  job's own folders; the never-list (``device_jobs.NEVER_*``) masked on top, whatever else is allowed.
* **Network** only to the job's registry proxy (:mod:`.proxy`). On Linux the job has its own network namespace with
  nothing but loopback, and a forwarder inside it reaches the proxy through one Unix socket; on a Mac the job may reach
  loopback only, never Cicada's own ports.
* **Processes** — on Linux its own PID, IPC and user namespaces, a new session, no new privileges, dies with Cicada; on
  both, its own process group, killed whole.
* **Environment** built from nothing: ``PATH``, ``HOME`` (the job's), ``TMPDIR``, ``LANG`` and the job's own variables.
  No token, no key, nothing of Cicada's.

When the platform's sandbox is missing (no ``bwrap`` on a Linux machine, no ``sandbox-exec``), :func:`available` says
why and nothing runs: never an unsandboxed fallback.
"""
from __future__ import annotations

import os
import platform
import shutil
from dataclasses import dataclass
from pathlib import Path

from api.services import device_jobs

#: Toolchain folders under the person's home a test may read (never write): Python, Node, Rust and Go installs.
TOOLCHAINS = (".local/share/uv/python", ".pyenv", ".nvm", ".volta", ".bun", ".cargo/bin", ".rustup", "go/bin",
              ".deno", ".sdkman", ".local/bin")
SYSTEM_PATH = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")


@dataclass(frozen=True)
class Layout:
    """A job's folders: ``root`` holds what the job may not change (its profile, the forwarder); the rest it may."""
    root: Path
    work: Path
    home: Path
    tmp: Path
    cache: Path

    @classmethod
    def make(cls, root: Path, cache: Path) -> "Layout":
        layout = cls(root, root / "work", root / "home", root / "tmp", cache)
        for p in (root, layout.home, layout.tmp, cache):
            p.mkdir(parents=True, exist_ok=True, mode=0o700)
        return layout


def system() -> str:
    return platform.system()


def available() -> tuple[bool, str]:
    """(usable, why not). The sandbox is the boundary: without it, nothing runs."""
    if system() == "Darwin":
        return (True, "") if shutil.which("sandbox-exec") else (False, "sandbox-exec is missing on this Mac")
    if system() == "Linux":
        if not shutil.which("bwrap"):
            return False, "bubblewrap (bwrap) is not installed on this computer"
        return _bwrap_works()
    return False, f"jobs are not supported on {system()}"


_BWRAP_PROBE: list[tuple[bool, str]] = []


def _bwrap_works() -> tuple[bool, str]:
    """Installed is not enough: a kernel or AppArmor rule can refuse unprivileged namespaces. One real try, kept."""
    if not _BWRAP_PROBE:
        import subprocess

        try:
            ok = subprocess.run(["bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev",
                                 "--proc", "/proc", "--", "/bin/true"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
        _BWRAP_PROBE.append((True, "") if ok else
                            (False, "bubblewrap is installed but this computer refuses it its own namespaces"))
    return _BWRAP_PROBE[0]


def person_home() -> Path:
    return Path(os.path.expanduser("~")).resolve()


def toolchain_dirs() -> list[Path]:
    base = person_home()
    return [base / t for t in TOOLCHAINS if (base / t).exists()]


def job_path(extra: tuple[str, ...] = ()) -> str:
    return ":".join([*extra, *(str(p) for p in toolchain_dirs() if p.name in ("bin",) or p.name.endswith("bin")),
                     *SYSTEM_PATH])


def base_env(layout: Layout, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {"PATH": job_path(), "HOME": str(layout.home), "TMPDIR": str(layout.tmp), "LANG": "C.UTF-8",
           "LC_ALL": "C.UTF-8", "TERM": "dumb", "CI": "1"}
    env.update(extra or {})
    return env


def _never_paths() -> list[Path]:
    base = person_home()
    return [base / p for p in device_jobs.NEVER_HOME] + [Path(p) for p in device_jobs.NEVER_ABS] + \
        [device_jobs.home().resolve()]


def _sb_str(path: Path | str) -> str:
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _ancestors(paths: list[Path]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        for parent in p.resolve().parents:
            if parent not in out:
                out.append(parent)
    return out


def mac_profile(layout: Layout, *, denied_ports: tuple[int, ...]) -> str:
    """sandbox-exec's profile. Last match wins: the never-list is denied after every allow."""
    home = person_home()
    rw = [layout.work, layout.home, layout.tmp, layout.cache]
    lines = [
        "(version 1)",
        "(allow default)",
        # Every home on the computer, external volumes and other apps' temp folders: never read.
        '(deny file-read* (subpath "/Users") (subpath "/Volumes") (subpath "/private/var/folders"))',
        f"(deny file-read* (subpath {_sb_str(home)}))",
        f"(allow file-read* (literal \"/Users\") (literal {_sb_str(home)}))",
        *(f"(allow file-read* (subpath {_sb_str(p)}))" for p in toolchain_dirs()),
        *(f"(allow file-read* (subpath {_sb_str(p.resolve())}))" for p in [layout.root, layout.cache]),
        "(deny file-write*)",
        *(f"(allow file-write* (subpath {_sb_str(p.resolve())}))" for p in rw),
        '(allow file-write* (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (subpath "/dev/fd"))',
        # Apple's developer tools keep one cache file in the per-user temp folder whatever TMPDIR says: that name only.
        '(allow file-read* file-write* (regex #"^/private/var/folders/[^/]+/[^/]+/T/xcrun_db"))',
        *(f"(deny file-read* file-write* (subpath {_sb_str(p)}))" for p in _never_paths()),
        # The job's own copy lives under Cicada's home, which the never-list denies: give it back, and only it.
        # Resolving a path stats every folder above it: the folders above the job's own may be stat'ed, never listed or read.
        *(f"(allow file-read-metadata (literal {_sb_str(p)}))" for p in _ancestors([layout.root, layout.cache])),
        *(f"(allow file-read* (subpath {_sb_str(p.resolve())}))" for p in [layout.root, layout.cache]),
        *(f"(allow file-write* (subpath {_sb_str(p.resolve())}))" for p in rw),
        # Outbound only to loopback (the proxy, a test's own server): `(local ip …)` would also match an outbound
        # socket's own end and let everything out, so only the remote end is named. Binding and listening stay allowed.
        "(deny network-outbound)",
        '(allow network-outbound (remote ip "localhost:*"))',
        "(allow network-outbound (remote unix-socket))",
        *(f'(deny network-outbound (remote ip "localhost:{port}"))' for port in denied_ports),
        "(deny process-exec (literal \"/usr/bin/sudo\") (literal \"/usr/bin/su\") (literal \"/usr/bin/login\"))",
    ]
    return "\n".join(lines) + "\n"


def mac_argv(layout: Layout, command: list[str], *, denied_ports: tuple[int, ...]) -> list[str]:
    profile = layout.root / "profile.sb"
    profile.write_text(mac_profile(layout, denied_ports=denied_ports), encoding="utf-8")
    os.chmod(profile, 0o400)
    return ["/usr/bin/sandbox-exec", "-f", str(profile), *command]


def linux_argv(layout: Layout, command: list[str], env: dict[str, str], *, socket_dir: Path | None) -> list[str]:
    """bubblewrap: the whole disk read-only, the home masked, the never-list masked, its own namespaces."""
    home = person_home()
    argv = ["bwrap", "--die-with-parent", "--new-session", "--unshare-all", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]
    # Every home and mounted drive masked, then the person's own home as an empty folder the job's paths are bound into.
    # (the job's own folders and the toolchains are bound back in after, so masking a parent of them is safe).
    for shared in ("/home", "/mnt", "/media", "/srv"):
        if Path(shared).is_dir():
            argv += ["--tmpfs", shared]
    argv += ["--tmpfs", str(home)]
    for p in toolchain_dirs():
        argv += ["--ro-bind", str(p), str(p)]
    # The home is a fresh tmpfs already; what lies outside it (Cicada's own home when moved, /etc, …) is masked here.
    for p in _never_paths():
        if p == home or home in p.parents and p != device_jobs.home().resolve():
            continue
        if p.is_dir():
            argv += ["--tmpfs", str(p)]
        elif p.exists():
            argv += ["--ro-bind", "/dev/null", str(p)]
    argv += ["--ro-bind", str(layout.root), str(layout.root)]
    for p in (layout.work, layout.home, layout.tmp, layout.cache):
        argv += ["--bind", str(p), str(p)]
    if socket_dir is not None:
        argv += ["--bind", str(socket_dir), str(socket_dir)]
    for key, value in env.items():
        argv += ["--setenv", key, value]
    argv += ["--chdir", str(layout.work), "--", *command]
    return argv


# --- the read kind's shape (machine_sync's design §3, owner 2026-11-30): the whole disk readable, nothing writable ------
#
# A ``read`` job is Cicada's own agent reading this computer the way Claude Code running here would, read-only: every file
# the person's account can read, minus the never-list, through a Claude Code session that runs inside this sandbox. Unlike
# a ``test`` job it keeps the person's own home readable and its HOME is the person's (Claude Code finds its sign-in there),
# so ``~/.claude`` is the one never-list folder the OS leaves to it: the session's tools are refused it by Claude Code's own
# rules (``read_kind.policy``), and its writes there are Claude Code's own state. Kept apart from :func:`mac_profile` and
# :func:`linux_argv` on purpose: the test kind's shape is pinned by its own tests.

#: The never-list folders the read job's own Claude Code needs at the OS level (its sign-in and state); its tools are denied them.
READ_CLAUDE_STATE = (".claude", ".claude.json")


def _read_never_paths() -> list[Path]:
    home = person_home()
    return [p for p in _never_paths() if p not in {home / n for n in READ_CLAUDE_STATE}]


def _claude_state() -> list[Path]:
    home = person_home()
    return [home / n for n in READ_CLAUDE_STATE if (home / n).exists()]


def mac_read_profile(layout: Layout, *, denied_ports: tuple[int, ...]) -> str:
    """sandbox-exec's profile for a read job. Last match wins: the never-list is denied after every allow, and outbound
    traffic is loopback only (the proxy), never ``(local ip …)``, which would match an outbound socket's own end."""
    home = person_home()
    rw = [layout.tmp, *_claude_state()]
    lines = [
        "(version 1)",
        "(allow default)",
        # Other people's homes and mounted drives: never read. This person's own home is readable.
        '(deny file-read* (subpath "/Users") (subpath "/Volumes"))',
        f"(allow file-read* (literal \"/Users\") (subpath {_sb_str(home)}))",
        "(deny file-write*)",
        *(f"(allow file-write* (subpath {_sb_str(p.resolve())}))" for p in rw),
        '(allow file-write* (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (subpath "/dev/fd"))',
        *(f"(deny file-read* file-write* (subpath {_sb_str(p)}))" for p in _read_never_paths()),
        # The job's own folders live under Cicada's home, which the never-list denies: give back only them.
        *(f"(allow file-read-metadata (literal {_sb_str(p)}))" for p in _ancestors([layout.root])),
        f"(allow file-read* (subpath {_sb_str(layout.root.resolve())}))",
        f"(allow file-write* (subpath {_sb_str(layout.tmp.resolve())}))",
        "(deny network-outbound)",
        '(allow network-outbound (remote ip "localhost:*"))',
        "(allow network-outbound (remote unix-socket))",
        *(f'(deny network-outbound (remote ip "localhost:{port}"))' for port in denied_ports),
        "(deny process-exec (literal \"/usr/bin/sudo\") (literal \"/usr/bin/su\") (literal \"/usr/bin/login\"))",
    ]
    return "\n".join(lines) + "\n"


def mac_read_argv(layout: Layout, command: list[str], *, denied_ports: tuple[int, ...]) -> list[str]:
    profile = layout.root / "profile.sb"
    profile.write_text(mac_read_profile(layout, denied_ports=denied_ports), encoding="utf-8")
    os.chmod(profile, 0o400)
    return ["/usr/bin/sandbox-exec", "-f", str(profile), *command]


def linux_read_argv(layout: Layout, command: list[str], env: dict[str, str], *, socket_dir: Path | None) -> list[str]:
    """bubblewrap for a read job: the whole disk read-only, other homes and the never-list masked, the person's own home
    readable, its own namespaces (no network but loopback, where the forwarder reaches the proxy), no new privileges."""
    home = person_home()
    argv = ["bwrap", "--die-with-parent", "--new-session", "--unshare-all", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]
    # Every other home on the computer, masked; this person's own stays readable.
    for shared in ("/home", "/Users"):
        base = Path(shared)
        if base.is_dir():
            for entry in sorted(base.iterdir()):
                try:
                    real = entry.resolve()
                    # Another person's home is masked; this person's own (or a folder that holds it) stays.
                    if real != home and real not in home.parents and entry.is_dir():
                        argv += ["--tmpfs", str(entry)]
                except OSError:
                    continue
    for p in _read_never_paths():
        if p.is_dir():
            argv += ["--tmpfs", str(p)]
        elif p.exists():
            argv += ["--ro-bind", "/dev/null", str(p)]
    for p in _claude_state():
        argv += ["--bind", str(p), str(p)]           # Claude Code's own sign-in and state; its tools are refused them
    argv += ["--ro-bind", str(layout.root), str(layout.root), "--bind", str(layout.tmp), str(layout.tmp)]
    if socket_dir is not None:
        argv += ["--bind", str(socket_dir), str(socket_dir)]
    for key, value in env.items():
        argv += ["--setenv", key, value]
    argv += ["--chdir", str(home), "--", *command]
    return argv
