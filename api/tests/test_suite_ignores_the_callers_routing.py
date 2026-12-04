"""The suite gives one answer whatever shell runs it (text audit 2026-12-04).

An agent Cicada spawns has CICADA_CAPTURE and CICADA_RECALL off; a client machine has CICADA_API_BASE. Before
``conftest._no_caller_routing_env`` those failed 209 tests in an agent's shell that pass in a clean one. This runs a
test from each family that broke, in a child pytest with the switches set, and asks for a pass.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from conftest import CALLER_ROUTING_ENV

ROOT = Path(__file__).resolve().parents[2]
ONCE_BROKEN = (
    "api/tests/test_cli_unit2.py::test_save_takes_the_episode_lock_and_stays_in_the_pinned_bank",
    "api/tests/test_runtime_layout.py::test_the_port_is_cicada_port_or_8000",
    "api/tests/test_question_order.py::test_the_table",
    "api/tests/test_saved_another_way.py::test_the_overview_card_of_a_source_with_no_channel_counts_each_post_once",
    "api/tests/test_cli_app.py::test_a_person_command_refuses_from_an_agents_shell",
)


def test_an_agents_routing_switches_change_no_test_result():
    env = {**os.environ, "CICADA_API_BASE": "http://127.0.0.1:9", "CICADA_CAPTURE": "off", "CICADA_RECALL": "off"}
    assert set(CALLER_ROUTING_ENV) <= set(env)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
                        *ONCE_BROKEN], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:]
