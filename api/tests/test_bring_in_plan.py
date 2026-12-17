"""G132 slice "bring-in", plan (ruling 51a's added sentence): the plan of bringing a second home's memory into the home
is read-only on both banks, model-free, and answers item by item. Synthetic pair only (`bring_in_pair`)."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from api.services import bank_index, bring_in, page_redirects
from api.tests.bring_in_pair import OWNER, Spec, make_pair


def _tree(path: Path) -> str:
    """A hash of every file in the bank, its .git included: a write anywhere changes it."""
    h = hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file()):
        if f.name == "index" and f.parent.name == ".git":
            continue   # git status may refresh the index's stat cache; content is in the objects
        h.update(str(f.relative_to(path)).encode())
        h.update(f.read_bytes())
    return h.hexdigest()


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    bank_index.invalidate()
    page_redirects.invalidate()
    a, b, facts = make_pair(tmp_path / "banks")
    return a, b, facts


def _plan(a, b, tmp_path, **kw):
    return bring_in.plan(a, b, folder=tmp_path / "home" / "merge" / "t", **kw)


def test_episodes_are_classed_by_the_id_rule(pair, tmp_path):
    a, b, facts = pair
    p = _plan(a, b, tmp_path)
    counts = p["episodes"]["counts"]
    for key in ("new", "already", "continues", "diverged", "deleted_here"):
        assert counts[key] == facts[key], key
    assert counts["unreadable"] == 0
    assert p["episodes"]["revised"] == facts["continues"]
    # Every episode Sleep reads, it reads once: B's unread new ones and the conversations B heard further.
    assert p["episodes"]["sleepReads"] == facts["unread"] + facts["continues"]
    assert p["modelCalls"] == 0


def test_deleted_here_is_refused_and_never_named(pair, tmp_path):
    a, b, facts = pair
    p = _plan(a, b, tmp_path)
    rows = [r for r in p["episodes"]["rows"] if r["class"] == "deleted_here"]
    assert len(rows) == facts["deleted_here"]
    stored = (Path(p["folder"]) / bring_in.PLAN_FILE).read_text()
    assert "deleted topic" not in stored   # no words of a deleted conversation in the plan


def test_plan_writes_nothing_to_either_bank(pair, tmp_path):
    a, b, _ = pair
    before = (_tree(a), _tree(b))
    p = _plan(a, b, tmp_path)
    assert (_tree(a), _tree(b)) == before
    folder = Path(p["folder"])
    if sys.platform == "win32":
        return   # POSIX mode bits only; Windows keeps the folder under the user's own profile ACL
    assert oct(folder.stat().st_mode & 0o777) == "0o700"
    assert oct((folder / bring_in.PLAN_FILE).stat().st_mode & 0o777) == "0o600"


def test_pages_same_maybe_new_and_kept_apart(pair, tmp_path):
    a, b, facts = pair
    p = _plan(a, b, tmp_path)
    rows = {r["b"]: r for r in p["pages"]["rows"]}
    assert len(rows) == facts["b_pages"]
    assert rows[OWNER]["join_into"] == OWNER and rows[OWNER]["pairs"][0]["why"] == "owner"
    assert rows["shared-page-0"]["class"] == "same" and rows["shared-page-0"]["join_into"] == "shared-page-0"
    # Same id, another type: enters under its own free id, offered but never ticked.
    clash = rows["clash-0"]
    assert clash["import_id"] == "clash-0-2" and clash["class"] == "maybe" and clash["join_into"] is None
    # Same name, another id: offered, unticked. A pair B kept apart is never offered.
    assert rows["name-b-1"]["class"] == "maybe" and not rows["name-b-1"]["pairs"][0]["ticked"]
    assert rows["name-b-0"]["class"] == "new" and rows["name-b-0"]["pairs"] == []
    assert rows["b-page-0"]["class"] == "new" and rows["b-page-0"]["import_id"] == "b-page-0"
    assert p["pages"]["counts"]["same"] == facts["same_pages"]
    assert p["pages"]["counts"]["maybe"] == facts["maybe_pages"]
    imports = [r["import_id"] for r in rows.values()]
    assert len(imports) == len(set(imports))


def test_claims_ledger_spans_and_reminted_ids(pair, tmp_path):
    a, b, facts = pair
    p = _plan(a, b, tmp_path)
    c = p["claims"]
    assert c["total"] == facts["claims"]
    assert len(c["reminted"]) == facts["reminted"]
    assert all(new.startswith("clm_2026-01-03_m") for new in c["reminted"].values())
    assert len(set(c["reminted"].values())) == len(c["reminted"])
    assert p["ledgerHolds"]
    assert sum(r["b_imported"] for r in c["ledger"]) == facts["claims"]
    # Every span that held in B holds in A; none was found fuzzily, none fell to reasoning.
    assert c["spans"]["broken_in_b"] == 0 and c["spans"]["reasoning"] == 0
    # A span on a conversation A's person deleted cites nothing A holds: counted apart, the claim still comes over.
    assert c["spans"]["deleted_here"] == facts["spans_on_deleted"] == 1
    assert c["spans"]["same"] + c["spans"]["moved"] + c["spans"]["deleted_here"] == facts["claims"]


def test_a_copy_of_the_same_bank_is_refused(pair, tmp_path):
    a, _, _ = pair
    copy = tmp_path / "copy"
    subprocess.run(["git", "clone", "-q", str(a), str(copy)], check=True)
    with pytest.raises(bring_in.BringInRefused) as err:
        _plan(a, copy, tmp_path)
    assert err.value.code == "same_bank"


def test_from_a_bundle_and_its_sha(pair, tmp_path):
    a, b, facts = pair
    bundle = tmp_path / "b.bundle"
    subprocess.run(["git", "-C", str(b), "bundle", "create", "-q", str(bundle), "HEAD"], check=True)
    head = subprocess.run(["git", "-C", str(b), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    with pytest.raises(bring_in.BringInRefused) as err:
        _plan(a, bundle, tmp_path, expected_sha="0" * 40)
    assert err.value.code == "sha_mismatch"
    p = _plan(a, bundle, tmp_path, expected_sha=head)
    assert p["source"]["head"] == head and p["episodes"]["counts"]["new"] == facts["new"]
    emap = json.loads((Path(p["folder"]) / bring_in.EPISODE_MAP_FILE).read_text())
    assert sum(1 for v in emap.values() if v and v.startswith("new:")) == facts["new"] + facts["diverged"]
    assert sum(1 for v in emap.values() if v is None) == facts["deleted_here"]


def test_summary_has_no_titles_or_text(pair, tmp_path):
    a, b, _ = pair
    text = bring_in.summary_text(_plan(a, b, tmp_path))
    assert "topic" not in text and "B Page" not in text and "—" not in text
    assert "Nothing was written." in text


def test_cli_plan(pair, tmp_path, monkeypatch, capsys):
    from _cli import free_port

    from api import cli
    from api.config import Settings

    a, b, facts = pair
    before = Settings.model_config.get("env_file")
    monkeypatch.setenv("CICADA_PORT", str(free_port()))
    monkeypatch.setenv("LITELLM_MODE", "PRODUCTION")
    monkeypatch.delenv("CICADA_MEMORY_ROOT", raising=False)
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(a))
    try:
        code = cli.main(["--json", "home", "bring-in", str(b), "--plan"])
    finally:
        Settings.model_config["env_file"] = before
    out = json.loads(capsys.readouterr().out)
    assert code == 0, out
    assert out["data"]["episodes"]["counts"]["new"] == facts["new"]
    assert "rows" not in out["data"]["episodes"]
