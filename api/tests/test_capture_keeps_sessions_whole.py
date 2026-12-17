"""Ruling 100 (2026-12-04, amends G110 A2/B2 and ruling 20 B): capture keeps a session whole up to a 1M ceiling.

Measured on 234 real sessions before the change (counts only): the 2k turn cap and the 100k session cap left 27.9% of
the distinctive facts of what was captured only in text capture dropped; with a 16k turn cap and a 1M session the
measured loss was 0.0%. Sleep consolidates the whole body (12k chunks; a recaptured session's new turns as a
revision, G104), so nothing digests a session before Sleep reads it. Over the ceiling the head + gap + tail shape
stays, and the ledger row says the cap was hit."""
from __future__ import annotations

import pytest

from api.services import telemetry, transcript_extract as tx
from api.tests.test_capture_retention import MARKER, capture, lines

HARNESSES = ("claude-code", "codex", "antigravity")


def test_the_caps_are_the_ruling_s():
    assert tx.TURN_CAP_CHARS == tx.FIRST_USER_CAP_CHARS == 16_000
    assert tx.SESSION_CAP_CHARS == 1_000_000
    assert tx.SESSION_CAP_CHARS * tx.HEAD_SHARE[0] // tx.HEAD_SHARE[1] == 600_000


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_long_reply_and_a_long_later_turn_are_kept_whole(harness):
    reply = "report-head " + "context " * 1500 + "report-tail-sentinel"          # ~12k: was cut at 2k
    later = "pasted-head " + "detail " * 1500 + "pasted-tail-sentinel"
    conv = tx.extract(harness, lines(harness, [("user", "brief"), ("assistant", reply), ("user", later),
                                               ("assistant", "ok")]))
    texts = [t.text for t in conv.turns]
    assert texts[1] == reply.strip() and texts[2] == later.strip()
    assert MARKER not in "".join(texts) and conv.summary["truncated_turns"] == 0


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_reply_over_16k_still_keeps_head_gap_and_tail(harness):
    reply = "head-sentinel " + "context " * 3000 + "tail-sentinel"
    conv = tx.extract(harness, lines(harness, [("user", "brief"), ("assistant", reply)]))
    kept = conv.turns[1].text
    assert len(kept) <= tx.TURN_CAP_CHARS and MARKER in kept
    assert kept.startswith("head-sentinel") and kept.endswith("tail-sentinel")


def test_a_session_over_the_old_cap_is_kept_whole(tmp_path, monkeypatch):
    """150k characters of turns, which the old 100k cap cut, are one whole episode: no gap, every turn."""
    turns = [("user" if i % 2 == 0 else "assistant", f"turn {i:03d} " + "word " * 290) for i in range(100)]
    _memory, result, doc = capture(tmp_path, monkeypatch, "claude-code", turns)
    assert result.status == "created"
    assert "capture_gap" not in doc.frontmatter and doc.frontmatter["turn_count"] == 100
    assert "turn 050 " in doc.body and "turn 099 " in doc.body


def test_over_the_ceiling_the_head_and_tail_shape_stays_and_the_ledger_says_so(tmp_path, monkeypatch):
    rows = []
    monkeypatch.setattr(telemetry, "record", lambda ev: rows.append(ev))
    turns = [("user" if i % 2 == 0 else "assistant", f"turn {i:04d} " + "word " * 2500) for i in range(90)]
    _memory, result, doc = capture(tmp_path, monkeypatch, "claude-code", turns)   # ~1.13M characters of turns
    gap = doc.frontmatter["capture_gap"]
    assert gap["dropped_turns"] > 0 and "turn 0000 " in doc.body and "turn 0089 " in doc.body
    assert len(doc.body) < tx.SESSION_CAP_CHARS + 10_000
    meta = [ev.refs or {} for ev in rows if ev.kind == "capture"]
    assert any(m.get("session_cap_hit") is True and m.get("refused_turns", 0) > 0 for m in meta), meta
