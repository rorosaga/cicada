"""A project that moves to another machine closes the old one; one that adds a machine keeps both (G98, #679).

Until 2026-11-07 ``runs-on`` was single-valued, so a second machine closed the first whatever was said. #679 made it
multi-valued (a thing runs on several platforms at once), and the system benchmark's history check, which only ever
said a second machine, read every run since as "history lost" without anything in CI running it. What closes a
``runs-on`` now is the person saying it moved (the seed's ``uses`` endings, whose ``also_ends`` names ``runs-on``),
closed with ``valid_to`` on the day it was said. Synthetic data only.
"""
from __future__ import annotations

import pytest

from api.services import claim_pipeline
from api.tests.test_new_user_endings import PROJECT, _bank, _claims, _settings

DAY1, DAY2 = "2026-09-24", "2026-11-08"


def _said(memory, day, relationships):
    ep = f"ep_{day}_001"
    rows = [{"source": "alpha-project", "target": target, "label": label, "source_episode": ep,
             "source_episode_timestamp": f"{day}T10:00:00"} for label, target in relationships]
    extracted = [{"episode_id": ep, "episode_timestamp": f"{day}T10:00:00", "origin": "chatgpt",
                  "entities": [{"name": "alpha-project", "type": "project", "source_episode": ep, "values": []}],
                  "relationships": rows}]
    claim_pipeline.run_claim_pipeline(extracted, [], memory, _settings(memory), now_date=day)


def _machines(memory):
    return {c.object: c.valid_to for c in _claims(memory, PROJECT, "runs-on")}


@pytest.mark.parametrize("move", ["moved from", "migrated off", "moved off"])
def test_a_stated_move_closes_the_old_machine_on_the_day_it_was_said(tmp_path, move):
    memory = _bank(tmp_path)
    _said(memory, DAY1, [("runs on", "primary-machine")])
    _said(memory, DAY2, [("runs on", "secondary-machine"), (move, "primary-machine")])
    machines = _machines(memory)
    assert machines.get("primary-machine") == DAY2, machines
    assert "secondary-machine" in machines and machines["secondary-machine"] is None, machines


def test_a_second_machine_alone_is_a_second_machine(tmp_path):
    memory = _bank(tmp_path)
    _said(memory, DAY1, [("runs on", "primary-machine")])
    _said(memory, DAY2, [("runs on", "secondary-machine")])
    assert _machines(memory) == {"primary-machine": None, "secondary-machine": None}
