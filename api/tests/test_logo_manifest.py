"""T6 (R-L7) — the committed brand marks are the ones the manifest claims.

No network: this test proves only that `Resources/logos/` and
`logos.manifest.json` and `LOGOS.md` agree. The fetch itself is
`scripts/fetch-logos.sh`, run by hand on a maintainer's Mac (R-L2), because a
vendor mark that changed upstream must never land unreviewed — and because the
app must add no runtime network path to show a logo.

A hand-edited PNG, an asset committed without an attribution row, or an
attribution row whose licence no longer matches the manifest all fail here.
"""

import hashlib
import json
from pathlib import Path
from api.tests._app_source import app_source

_REPO_ROOT = Path(__file__).resolve().parents[2]
_LOGOS = app_source("Resources/logos")
_MANIFEST = _LOGOS / "logos.manifest.json"
_ATTRIBUTION = _LOGOS / "LOGOS.md"


def _manifest() -> dict:
    return json.loads(_MANIFEST.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_every_committed_png_has_a_manifest_entry_and_vice_versa():
    """R1 — the manifest describes exactly what is committed, and nothing else."""
    declared = {a["file"] for a in _manifest()["assets"]}
    committed = {p.name for p in _LOGOS.glob("*.png")}
    assert declared == committed, (
        f"undeclared: {sorted(committed - declared)}; missing file: {sorted(declared - committed)}"
    )


def test_every_committed_png_matches_its_recorded_sha256():
    for asset in _manifest()["assets"]:
        path = _LOGOS / asset["file"]
        assert _sha256(path) == asset["sha256"], (
            f"{asset['file']} changed without re-running scripts/fetch-logos.sh"
        )


def test_attribution_table_names_every_asset_with_the_same_licence():
    """LOGOS.md is the repo's NOTICE for third-party marks — the repo has a
    LICENSE but nothing else covering vendor art."""
    text = _ATTRIBUTION.read_text(encoding="utf-8")
    for asset in _manifest()["assets"]:
        assert f"`{asset['id']}`" in text, f"{asset['id']} has no attribution row"
        assert asset["licence"] in text, f"{asset['id']}'s licence line is not in LOGOS.md"


def test_ids_are_unique_and_dark_siblings_declare_their_base():
    """R4 — a `-dark` file is a variant of a base mark, never a standalone one."""
    assets = _manifest()["assets"]
    ids = [a["id"] for a in assets]
    assert len(ids) == len(set(ids))
    for ident in ids:
        if ident.endswith("-dark"):
            assert ident[: -len("-dark")] in ids, f"{ident} has no base mark"


def test_the_manifest_records_a_licence_and_a_restriction_for_every_asset():
    for asset in _manifest()["assets"]:
        assert asset["licence"].strip(), asset["id"]
        assert asset["restrictions"].strip(), asset["id"]
        assert asset["origin"] in {"commons", "repo", "set", "recut", "legacy"}, asset["id"]


def test_a_repo_mark_is_pinned_to_a_commit_on_the_vendor_s_own_repository():
    """R-AG9 — a vendor-repo mark is fetched from one immutable commit, never a
    branch, and carries the same upstream-drift guard (`svgSha256`) a Commons
    mark does: a redraw on the vendor's `main` must never reach the app unreviewed."""
    import re

    pinned = re.compile(r"^https://raw\.githubusercontent\.com/[^/]+/[^/]+/[0-9a-f]{40}/.+\.svg$")
    repo_assets = [a for a in _manifest()["assets"] if a["origin"] == "repo"]
    # G217 (2026-10-22): the curated set replaced the three repo marks (opencode, opencode-dark, openrouter).
    assert repo_assets == []
    for asset in repo_assets:
        assert pinned.match(asset["sourceUrl"]), asset["id"]
        assert re.fullmatch(r"[0-9a-f]{64}", asset.get("svgSha256", "")), asset["id"]


def test_the_two_identical_claude_rasters_are_retired():
    """R-AG8 (amended 2026-12-02: no `>_` badge) — Claude Code draws the plain Claude mark; the two
    byte-identical legacy rasters are unlicensed dead bytes once nothing draws them."""
    ids = {a["id"] for a in _manifest()["assets"]}
    assert not ids & {"claude-code", "claude-desktop"}


def test_a_set_mark_is_built_from_its_committed_reviewed_source():
    """G217 — one mark per umbrella from `app/assets/logo-set/`, rebuilt offline: the source is the reviewed one."""
    set_assets = [a for a in _manifest()["assets"] if a["origin"] == "set"]
    assert len(set_assets) >= 45
    for asset in set_assets:
        source = _REPO_ROOT / asset["setFile"]
        assert source.is_file(), asset["id"]
        assert _sha256(source) == asset["svgSha256"], f"{asset['id']}: its source changed without a rebuild"
        assert asset["sourceUrl"].startswith("https://"), asset["id"]


def test_one_mark_per_umbrella_the_duplicates_are_retired():
    """G217 (owner 2026-10-22): Codex and ChatGPT sit under OpenAI's mark, Gemini CLI under Gemini's."""
    ids = {a["id"] for a in _manifest()["assets"]}
    assert not ids & {"codex", "codex-dark", "chatgpt", "chatgpt-dark", "gemini-cli"}
    assert {"openai", "openai-dark", "gemini", "claude", "grok", "muse", "copilot", "instagram"} <= ids
    # Owner 2026-10-26: Muse wears its own mark, not Meta's; GitHub Copilot its own, not VS Code's; the agents that
    # left the provider table leave the set.
    assert not ids & {"meta", "vscode", "poke", "cline", "cline-dark", "goose", "kiro"}


def test_every_umbrella_logo_in_the_provider_table_ships():
    from api.services import agent_catalog

    ids = {a["id"] for a in _manifest()["assets"]}
    for umbrella in agent_catalog.UMBRELLAS:
        if umbrella.logo:
            assert umbrella.logo in ids, umbrella.id
