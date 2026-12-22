"""G245 (owner 2026-12-21): the name of a folder a save sits in is filing, never the person's words, whoever chose it (his
were chosen by an agent he asked). Nothing reads one as said, liked or known; the reason he gives a folder himself is his."""
from __future__ import annotations

import pytest

from _reading_fixtures import reading  # noqa: F401 — `reading` is a fixture
from test_grouped_save_read import Fake, _run, _save
from api.services import evidence, inbox_ask_gate, promotion, save_folders, saved_reading, saved_why

NAME = "Dreaming of Lisbon"


def _filed(k: int, line: str) -> dict:
    save = _save(k)
    return {**save, "content": save["content"].replace("**Saved:**", f"{line} {NAME}\n**Saved:**")}


@pytest.mark.parametrize("line", evidence.LABEL_FIELDS)
def test_sleeps_model_never_sees_the_name_and_every_quote_still_lands(line):
    fake = Fake()
    results = _run([_filed(1, line)], fake)
    assert fake.calls and all(NAME not in user and NAME not in system for system, user in fake.calls)
    spans = [e for r in results[0]["relationships"] for e in r["evidence"]]
    text = _filed(1, line)["content"]
    assert spans and all(text[e["start"]:e["end"]] == "alpha-co-1 ships alpha-tool-1 every Friday" for e in spans)


def test_a_folder_named_for_a_thing_is_no_mention_of_it():
    body = _filed(1, "**Folder:**")["content"]
    assert not any(NAME in words or NAME in whole for words, whole in promotion.exchanges(body))
    assert not inbox_ask_gate.named_in({"entity_name": NAME}, body)
    assert inbox_ask_gate.named_in({"entity_name": NAME}, body + f"\n{NAME} again")
    start = body.index(NAME)
    assert evidence.in_label(body, start) and not saved_reading.person_text(body)


def test_a_name_alone_is_no_reason_and_the_one_he_gives_is(reading):  # noqa: F811
    from test_more_lists_g245 import _entry, _on, _record, IG_A

    server, memory = reading
    _on("instagram")
    _record(server, "instagram", items=[{"url": IG_A, "author": "alice", "text": "words"}], folder_names=[NAME], reached_end=True)
    _record(server, "instagram", items=[{"url": IG_A}], folder=NAME, continues=True, reached_end=True)
    episode = _entry(memory, IG_A)["episode_id"]
    assert saved_why.reason_of(memory, [episode]) is None
    save_folders.set_reason(memory, site="instagram", folder=NAME,
                            answer=saved_why.Answer(reasons=[], text="a trip we plan", project=None, project_name=None))
    said = saved_why.reason_of(memory, [episode])
    assert "a trip we plan" in said.text and said.inherited_from == (NAME,)
