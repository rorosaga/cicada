"""The browser kept only for agents (ROR-162, owner 2026-11-30): what the backend may know about it.

The browser itself, its one folder and its one port are ``api/hooks/agent_browser.py`` (the launcher an agent or the
app runs). **This module never starts it** (CLAUDE.md: Cicada's backend never spawns a browser): it asks the loopback
port whether it answers, reads and writes the person's switch, and lists the sites agents read, each with the page
where the person signs in to it — the app's setup step opens those through the launcher, on the person's click —
and records the person's *Allow* to carry their everyday Chrome's sign-ins to those sites over (the app does the copy).

Nothing here reads a cookie, a password, a page or a profile file of the browser.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from api.hooks import agent_browser as launcher
from api.services import reading_hosts, reading_settings
from api.services.auth import cicada_home

#: Where a person signs in to each site agents read (opened in the agent browser on their click). A site with no row
#: opens its home page.
SIGN_IN = {
    "x": "https://x.com/i/flow/login",
    "instagram": "https://www.instagram.com/accounts/login/",
    "linkedin": "https://www.linkedin.com/login",
    "reddit": "https://www.reddit.com/login/",
    "pinterest": "https://www.pinterest.com/login/",
    "tiktok": "https://www.tiktok.com/login",
    "facebook": "https://www.facebook.com/login/",
    "spotify": "https://accounts.spotify.com/login",
    "goodreads": "https://www.goodreads.com/user/sign_in",
    "youtube": "https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fwww.youtube.com%2F",
    "substack": "https://substack.com/sign-in",
}
#: The cookie that exists only while a person is signed in to each site, by name, and the domains it is set on. The app
#: checks whether a cookie of that name exists in the agent browser's own profile (its names and domains, **never a
#: value**) to show "Signed in"; a site with no row shows nothing. Never read here: the backend opens no profile file.
SESSION_COOKIES = {
    "x": (("x.com", "twitter.com"), ("auth_token",)),
    "instagram": (("instagram.com",), ("sessionid",)),
    "linkedin": (("linkedin.com",), ("li_at",)),
    "reddit": (("reddit.com",), ("reddit_session",)),
    "tiktok": (("tiktok.com",), ("sessionid",)),
    "facebook": (("facebook.com",), ("c_user",)),
    "spotify": (("spotify.com",), ("sp_dc",)),
    "youtube": (("youtube.com",), ("LOGIN_INFO",)),
    "substack": (("substack.com",), ("substack.sid",)),
}
#: The cookie domains of each site agents read: what the app carries over from the person's everyday Chrome when they
#: allowed it (``carrySignins``), and nothing else. YouTube is ``youtube.com`` alone, never ``google.com``: the Google
#: account itself (mail, files) stays out of the agent browser.
SITE_DOMAINS = {
    "x": ("x.com", "twitter.com"),
    "instagram": ("instagram.com",),
    "linkedin": ("linkedin.com",),
    "reddit": ("reddit.com",),
    "pinterest": ("pinterest.com",),
    "tiktok": ("tiktok.com",),
    "facebook": ("facebook.com",),
    "spotify": ("spotify.com",),
    "goodreads": ("goodreads.com",),
    "youtube": ("youtube.com",),
    "substack": ("substack.com",),
}
NAMES = {**reading_hosts.HOST_LABELS, "pinterest": "Pinterest", "spotify": "Spotify", "goodreads": "Goodreads",
         "youtube": "YouTube", "substack": "Substack"}


def _env() -> dict:
    return {**os.environ, "CICADA_HOME": str(cicada_home())}


def sites() -> list[dict]:
    """The sites agents read with the person's browser, in a stable order: the ones they let an agent read
    (``agent_sites``), the saved lists they keep current (``x-likes`` is X), the YouTube and Substack lists; never a site
    they said never to explore. Empty while the master switch "Let an agent read pages for you" is off."""
    if not reading_settings.agent_enabled():
        return []
    keys = set(reading_settings.allowed_sites())
    keys |= {k.split("-")[0] for k in reading_settings.saved_lists()}
    if reading_settings.youtube_lists():
        keys.add("youtube")
    if reading_settings.substack_lists():
        keys.add("substack")
    keys -= set(reading_settings.never_explore())
    out = []
    for key in sorted(keys):
        url = SIGN_IN.get(key) or (f"https://{key}/" if "." in key else "")
        if url:
            cookie = SESSION_COOKIES.get(key)
            domains = SITE_DOMAINS.get(key) or ((key,) if "." in key else ())
            out.append({"site": key, "name": NAMES.get(key, key), "signInUrl": url, "domains": list(domains),
                        "session": {"domains": list(cookie[0]), "names": list(cookie[1])} if cookie else None})
    return out


def launcher_command() -> str:
    """The command an agent runs to start it: the release launcher in a release, else this checkout's script under the
    interpreter running Cicada."""
    import shlex
    import sys

    from api.services import runtime_layout

    if runtime_layout.is_release():
        return runtime_layout.launcher("cicada-agent-browser")
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(Path(launcher.__file__).resolve()))}"


def for_agents() -> bool:
    return launcher.for_agents(_env())


def carry_signins() -> bool:
    return launcher.carry_signins(_env())


def _store_switches(data: dict) -> None:
    """Only what differs from the defaults is stored; nothing left removes the file."""
    path = cicada_home() / launcher.SWITCH_NAME
    if not data:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".agent-browser.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _switches_with(key: str, value: bool, default: bool) -> dict:
    held = {k: v for k, v in launcher.switches(_env()).items() if k in ("for_agents", "carry_signins")}
    if value == default:
        held.pop(key, None)
    else:
        held[key] = value
    return held


def set_for_agents(on: bool) -> None:
    """The person's switch. Off is stored; on is the default."""
    _store_switches(_switches_with("for_agents", on, True))


def set_carry_signins(on: bool) -> None:
    """The person's *Allow* (on) or its withdrawal (off). Only recorded here: the app copies the sign-ins and restarts the
    browser on the same click, and every later start keeps them readable (``launcher.flags``). The backend opens no
    profile file."""
    _store_switches(_switches_with("carry_signins", on, False))


def in_use() -> bool:
    """Do agents use it by default (set up on this machine and the switch on)? Cicada's own agent asks this."""
    env = _env()
    return launcher.set_up(env) and launcher.for_agents(env)


def harness_env() -> dict:
    return launcher.harness_env()


def status() -> dict:
    env = _env()
    return {"setUp": launcher.set_up(env), "running": launcher.answers(environ=env), "address": launcher.address(),
            "port": launcher.PORT, "forAgents": launcher.for_agents(env), "carrySignins": launcher.carry_signins(env),
            "launcher": launcher_command(), "sites": sites()}
