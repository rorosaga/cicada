"""G182, G92 — update checks and downloads per release, from GitHub's own download counts (no id, nothing sent)."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("update_counts", ROOT / "scripts" / "release" / "update_counts.py")
update_counts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(update_counts)

NOW = datetime(2026, 1, 21, tzinfo=timezone.utc)


def _release(tag: str, published: str | None, assets: dict[str, int], **flags) -> dict:
    return {"tag_name": tag, "published_at": published, **flags,
            "assets": [{"name": n, "download_count": c} for n, c in assets.items()]}


RELEASES = [
    _release("v1.1.0", "2026-01-11T00:00:00Z",
             {"latest.json": 40, "Cicada-1.1.0.zip": 3, "Cicada-1.1.0.zip.sig": 9, "Cicada-macos-arm64.zip": 2}),
    _release("v1.0.0", "2026-01-01T00:00:00Z", {"latest.json": 5, "Cicada-1.0.0.zip": 1}),
    _release("v2.0.0", "2026-01-15T00:00:00Z", {"latest.json": 99}, prerelease=True),
    _release("v3.0.0", None, {"latest.json": 99}, draft=True),
]


def test_checks_belong_to_the_days_a_release_was_the_newest():
    newest, older = update_counts.rows(RELEASES, NOW)
    assert (newest["version"], newest["days_newest"], newest["checks"], newest["checks_per_day"]) == ("1.1.0", 10, 40, 4)
    assert (older["version"], older["days_newest"], older["checks_per_day"]) == ("1.0.0", 10, 0.5)


def test_downloads_are_the_zips_never_the_signature():
    assert [r["downloads"] for r in update_counts.rows(RELEASES, NOW)] == [5, 1]


def test_downloads_count_the_dmg_beside_the_zips():
    [row] = update_counts.rows([_release("v1.2.0", "2026-01-11T00:00:00Z", {
        "Cicada-1.2.0.zip": 2, "Cicada-macos-arm64.zip": 1, "Cicada-1.2.0.dmg": 4, "Cicada-macos-arm64.dmg": 30,
        "Cicada-1.2.0.zip.sig": 9})], NOW)
    assert row["downloads"] == 37


def test_no_manifest_and_a_release_hours_old_say_nothing_rather_than_a_number():
    releases = [_release("v1.0.0", "2026-01-20T12:00:00Z", {"latest.json": 7}),
                _release("v0.9.0", "2026-01-01T00:00:00Z", {})]
    newest, older = update_counts.rows(releases, NOW)
    assert newest["checks_per_day"] is None
    assert older["checks"] is None and older["checks_per_day"] is None


def test_a_saved_reply_prints_a_table(tmp_path, capsys):
    saved = tmp_path / "releases.json"
    saved.write_text(json.dumps(RELEASES), encoding="utf-8")
    assert update_counts.main(["--json", str(saved)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0].split()[0] == "version" and printed[1].split()[0] == "1.1.0" and len(printed) == 3
