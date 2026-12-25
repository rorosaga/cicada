"""The one-time repair of turns another agent typed (`scripts/agent_typed_repair.py`, G253). Synthetic banks only."""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import agent_typed_repair as repair  # noqa: E402

from api.services import bank_index, forget_reach, markdown_parser, who_typed  # noqa: E402
from api.tests._modes import has_mode  # noqa: E402
from api.tests.test_inbox_tend import _commit, _git, memory  # noqa: E402,F401
from api.tests.test_who_typed import salt  # noqa: E402,F401 (autouse)
from api.tests.test_who_typed_scripts import _chat, _team  # noqa: E402

OLD = "ep_2026-10-02_006.md"


@pytest.fixture
def bank(memory):
    _team(memory)
    _chat(memory, 6, [(700, "Word from upstairs: the slot is yours"), (800, "is it, really?")], processed=True)
    held = memory / "episodes" / OLD
    parsed = markdown_parser.parse(held)      # captured before the record existed: no key at all
    fm = {k: v for k, v in parsed.frontmatter.items() if k != who_typed.KEY}
    markdown_parser.write(held, {**fm, "processed_by": "sleep"}, parsed.body)   # as Sleep leaves it: after the turns
    _commit(memory)
    bank_index.invalidate()
    return memory


def _run(bank, capsys, *args):
    bank_index.invalidate()
    code = repair.main(["--memory", str(bank), "--no-sleep-check", *map(str, args)])
    said = capsys.readouterr().out.strip()
    bank_index.invalidate()
    return json.loads(said.splitlines()[0]) if code == 0 else said


def _bytes(bank):
    return {p.name: p.read_bytes() for p in (bank / "episodes").glob("*.md")}


def test_the_plan_and_an_apply_without_write_change_nothing(bank, tmp_path, capsys):
    before, plan = _bytes(bank), tmp_path / "plan.jsonl"
    assert _run(bank, capsys, "--plan", plan)["turns"] == 6
    assert "slot" not in plan.read_text() and has_mode(plan, 0o600)
    said = _run(bank, capsys, "--apply", plan)
    assert (said["marked"], said["files"], said["written"]) == (6, 6, False)
    assert _bytes(bank) == before and _git(bank, "status", "--porcelain", "episodes") == ""


def test_the_repair_marks_the_plan_once_and_the_undo_leaves_no_difference(bank, tmp_path, capsys):
    before, plan = _bytes(bank), tmp_path / "plan.jsonl"
    _run(bank, capsys, "--plan", plan)
    done = _run(bank, capsys, "--apply", plan, "--write")
    backup = Path(done["backup"])
    assert done["written"] and backup.parent == tmp_path / "home" / "repairs" / bank.name
    assert all(has_mode(p, 0o700) for p in (backup, backup.parent)) and all(has_mode(p, 0o600) for p in backup.iterdir())
    assert markdown_parser.parse(bank / "episodes" / OLD).frontmatter[who_typed.KEY] == [{"offset": 0}]
    assert {p.name: p.read_bytes() for p in backup.glob("*.md")} == {k: v for k, v in before.items() if "_900" not in k}
    assert _git(bank, "status", "--porcelain", "episodes") == ""
    assert _run(bank, capsys, "--apply", plan, "--write") == {
        "already_marked": 6, "files": 0, "written": False}
    assert _run(bank, capsys, "--undo", backup) == {"as_before": 6, "files": 6}
    assert _bytes(bank) == before


def test_the_undo_keeps_what_a_conversation_gained_since(bank, tmp_path, capsys):
    plan = tmp_path / "plan.jsonl"
    _run(bank, capsys, "--plan", plan)
    backup = _run(bank, capsys, "--apply", plan, "--write")["backup"]
    held = bank / "episodes" / OLD
    parsed = markdown_parser.parse(held)
    at = len(parsed.body) + 1
    fm = {**parsed.frontmatter, who_typed.KEY: [{"offset": 0}, {"offset": at}]}
    markdown_parser.write(held, fm, f"{parsed.body}\nuser: a later order")
    _run(bank, capsys, "--undo", backup)
    after = markdown_parser.parse(held)
    assert after.frontmatter[who_typed.KEY] == [{"offset": at}] and "a later order" in after.body


def test_a_turn_that_changed_and_a_running_sleep_are_left_alone(bank, tmp_path, capsys, monkeypatch):
    plan = tmp_path / "plan.jsonl"
    _run(bank, capsys, "--plan", plan)
    held = bank / "episodes" / OLD
    parsed = markdown_parser.parse(held)
    markdown_parser.write(held, parsed.frontmatter, parsed.body.replace("yours", "his"))
    _commit(bank)
    before = _bytes(bank)
    said = _run(bank, capsys, "--apply", plan)
    assert (said["turn_changed"], said["marked"]) == (1, 5)
    monkeypatch.setattr(repair, "sleep_is_running", lambda base: True)
    bank_index.invalidate()
    assert repair.main(["--memory", str(bank), "--apply", str(plan), "--write"]) == 2
    assert _bytes(bank) == before and not (tmp_path / "home" / "repairs").exists()


def test_the_backup_says_when_it_goes_and_only_a_backup_is_ever_removed(bank, tmp_path, capsys):
    plan = tmp_path / "plan.jsonl"
    _run(bank, capsys, "--plan", plan)
    assert repair.main(["--memory", str(bank), "--no-sleep-check", "--apply", str(plan), "--write"]) == 0
    said = capsys.readouterr().out
    backup = Path(json.loads(said.splitlines()[0])["backup"])
    assert str(date.today() + timedelta(days=7)) in said and f'--remove-backup "{backup}"' in said
    for wrong in (bank, backup.parent, tmp_path):
        assert "is not a backup" in _run(bank, capsys, "--remove-backup", wrong) and wrong.is_dir()
    assert _run(bank, capsys, "--remove-backup", backup)["copies"] == 6 and not backup.exists()


def test_a_conversation_deleted_for_good_leaves_the_backup_too(bank, tmp_path, capsys):
    plan = tmp_path / "plan.jsonl"
    _run(bank, capsys, "--plan", plan)
    backup = Path(_run(bank, capsys, "--apply", plan, "--write")["backup"])
    gone = forget_reach.Deleted(pages=frozenset(), episodes=frozenset({OLD[:-3]}), sessions=frozenset(), titles=frozenset())
    assert forget_reach.sweep(bank, gone)["failed"] == 0
    assert not (backup / OLD).exists() and len(list(backup.glob("*.md"))) == 5
    assert OLD not in (backup / repair.DONE).read_text()
    assert _run(bank, capsys, "--undo", backup)["files"] == 5
