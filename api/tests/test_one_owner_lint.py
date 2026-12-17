"""One owner per concept (G230; found by Neon, Gemini's second agent, 9 Dec): each rule below was spelled out in two to
seven modules, every copy identical, so a fix to one would have left the others behind. Each concept now has one owner;
this lint keeps a second spelling out. A line here names the owner, the spelling it refuses, and the files that may
still hold it, with the reason."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1]


def _sources() -> dict[str, str]:
    out = {}
    for path in API.rglob("*.py"):
        rel = path.relative_to(API).as_posix()
        if rel.startswith(("tests/", ".venv/")) or "/.venv/" in rel:
            continue
        out[rel] = path.read_text(encoding="utf-8")
    return out


SOURCES = _sources()

# (concept, owner, pattern, files allowed besides the owner)
RULES = [
    ("Bearer header parsing: auth.bearer_token (auth.credential also takes DPoP)", "services/auth.py",
     re.compile(r"""(?:\.lower\(\)\.startswith\(["']bearer ["']\)|\[:7\]\.lower\(\)\s*==\s*["']bearer ["'])"""), {}),
    ("SSRF host check: net_guard.is_fetchable_url / is_public_ip", "services/net_guard.py",
     re.compile(r"socket\.getaddrinfo\("),
     {"services/device_jobs/proxy.py": "connects to the address it checked (net_guard.is_public_ip), never a 2nd lookup",
      "remote/reach.py": "probes the person's own public address, not a fetch",
      "harness_tools/read_browser.py": "runs in the harness's own process and imports nothing from api"}),
    ("A Sleep run's id: sleep_cycle.new_cycle_id", "services/sleep_cycle.py",
     re.compile(r"""f["']sleep_\{[^"']*strftime"""), {}),
    ("A paused run is hidden while a run reads: sleep_queue.paused_run", "services/sleep_queue.py",
     re.compile(r"""getattr\(state, ["']tail_only["'], False\)"""),
     {"services/keep_awake.py": "asks whether Sleep is reading to hold the Mac awake, not whether to show a pause"}),
    ("A lingering drain of another bank is hidden: sleep_queue.active_drain", "services/sleep_queue.py",
     re.compile(r"""getattr\(ds, ["']memory_path["'], None\) not in \(None,"""), {}),
    ("Remove a page's claims fence: claims.strip_claims_block", "services/claims.py",
     re.compile(r"""_CLAIMS_BLOCK_RE\.sub\(["']{2},"""), {}),
    ("An episode file name: episode_ids.EPISODE_STEM_RE", "services/episode_ids.py",
     re.compile(r"ep_\[A-Za-z0-9\._-\]\{1,200\}"),
     {"services/auth.py": "inside the phone's route patterns; auth imports nothing from api at module level"}),
    ("A page's Related section: hub_pages.RELATED_SECTION_RE", "services/hub_pages.py",
     re.compile(r"\^## Related\[ \\t\]\*\\n\(\?P<block>"), {}),
]


@pytest.mark.parametrize("concept,owner,pattern,allowed", RULES, ids=[r[0].split(":")[0] for r in RULES])
def test_one_owner(concept, owner, pattern, allowed):
    assert pattern.search(SOURCES[owner]), f"{owner} no longer spells {concept!r}: move this rule with it"
    stray = sorted(rel for rel, text in SOURCES.items() if rel != owner and rel not in allowed and pattern.search(text))
    assert not stray, f"{concept}: a second copy in {stray}; call the owner instead"


def _hashlib_calls(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "hashlib"
               for n in ast.walk(node))


def _content_hash_target(target: ast.AST) -> bool:
    if isinstance(target, ast.Name):
        return target.id == "content_hash"
    return (isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant)
            and target.slice.value == "content_hash")


def test_episode_content_hash_has_one_owner():
    """An episode's ``content_hash`` (the dedup key every writer and Sleep compare) is ``episode_staging.content_hash``:
    thirteen writers spelled the same sha256 prefix inline."""
    stray = []
    for rel, text in SOURCES.items():
        if rel == "services/episode_staging.py" or "content_hash" not in text or "hashlib" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(_content_hash_target(t) for t in targets) and node.value is not None and _hashlib_calls(node.value):
                    stray.append(f"{rel}:{node.lineno}")
    assert not stray, f"an episode content hash spelled inline: {stray}; use episode_staging.content_hash"


TOKEN_STORES = ("remote/store.py", "remote/oauth.py", "services/device_tokens.py")


def test_stored_tokens_hash_through_auth():
    """A token, link secret, pairing code or OAuth value is stored as ``auth.hash_token``: three stores each had a
    ``_hash`` of their own."""
    stray = []
    for rel in TOKEN_STORES:
        for node in ast.walk(ast.parse(SOURCES[rel])):
            if isinstance(node, ast.FunctionDef) and node.name == "_hash" and _hashlib_calls(node):
                stray.append(rel)
    assert not stray, f"a token store hashes on its own: {stray}; use auth.hash_token"


def test_owners_answer_as_the_copies_did():
    """The owners give what the removed copies gave: the same Bearer parse, digests and run id shape."""
    import hashlib
    from datetime import datetime

    from api.services import auth, sleep_cycle

    for header, want in (("Bearer abc", "abc"), ("  bearer   abc  ", "abc"), ("DPoP abc", ""), ("Bearerabc", ""),
                         (None, ""), ("", "")):
        assert auth.bearer_token(header) == want, header
    secret = "cic_dev_abcdefgh_" + "A" * 43
    assert auth.hash_token(secret) == hashlib.sha256(secret.encode("ascii")).hexdigest()
    assert sleep_cycle.new_cycle_id(datetime(2026, 12, 9, 2, 15, 7)) == "sleep_2026-12-09_021507"
