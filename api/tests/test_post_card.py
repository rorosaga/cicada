"""G249 (owner 2026-11-30) — a saved link's episode read as the post it is: who posted it, when, its words, the picture
Cicada holds, the person's reason and the real link. Read only; nothing fetched or guessed. Fixtures are synthetic."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import config, main
from api.services import bank_index, markdown_parser, media_ingestor, post_card, site_later
from api.services.media_ingestor import MediaMeta

LI_URL = "https://www.linkedin.com/posts/example-person_activity-7400000000000000001-abcd"
WORDS = "We wrapped the hackathon.\n\nForty teams, three days.\n\n1. Small teams win.\n2. Demos beat decks."


def _body(url: str, *, channel: str | None = None, description: str = "", folder: str | None = "Saved Items",
          reason: str | None = None, title: str = "We wrapped the hackathon.") -> str:
    meta = MediaMeta(title=title, description=description, site="linkedin.com", media_type="url", channel=channel)
    return media_ingestor._episode_body(meta, url, "2026-11-30", None, folder=folder, reason=reason)


def test_a_list_read_save_is_its_author_words_and_link(tmp_path: Path):
    fm = {"url": LI_URL, "posted": "2026-11-27", "folder": "Saved Items", "title": "We wrapped the hackathon."}
    post = post_card.of(tmp_path, "ep_2026-11-30_001", fm, _body(LI_URL, channel="Ada Example", description=WORDS))
    assert post["platform"] == "linkedin"
    assert post["author"] == "Ada Example"
    assert post["text"] == WORDS, "the words keep their line breaks"
    assert post["url"] == LI_URL and post["placeholder"] is False
    assert (post["posted"], post["folder"], post["saved"]) == ("2026-11-27", "Saved Items", "2026-11-30")
    assert post["title"] is None, "a title that is the words' own start is not said twice"
    assert post["context"] == [] and post["preview"] is None


def test_a_notch_save_has_no_link_yet_and_no_author_guessed_from_its_words(tmp_path: Path):
    url = site_later.later_url("linkedin", "833ce45ff15574cf")
    block = "Feed post\nAda Example likes this\nGrace Sample\nFounder at alpha-project\n5m • Edited •\n" + WORDS
    post = post_card.of(tmp_path, "ep_2026-11-30_002", {"url": url}, _body(url, description=block))
    assert post["placeholder"] is True and post["url"] is None
    assert post["author"] is None, "a feed block's line order is not stable: no line is the author"
    assert post["context"] == ["Ada Example likes this", "Grace Sample", "Founder at alpha-project"]
    assert post["text"] == WORDS


def test_a_block_with_no_time_line_keeps_every_line_as_the_posts(tmp_path: Path):
    url = site_later.later_url("linkedin", "aaaa")
    post = post_card.of(tmp_path, "ep_2026-11-30_003", {"url": url}, _body(url, description="Feed post\n" + WORDS))
    assert post["context"] == [] and post["text"] == WORDS


def test_an_x_author_is_a_handle(tmp_path: Path):
    url = "https://x.com/example_dev/status/1900000000000000001"
    meta = MediaMeta(title="Hot take", description="Hot take: forget on purpose.", site="x.com", media_type="url",
                     channel="example_dev")
    post = post_card.of(tmp_path, "ep_2026-11-30_004", {"url": url},
                        media_ingestor._episode_body(meta, url, "2026-11-30", None))
    assert post["platform"] == "x" and post["author"] == "@example_dev"


def test_the_reason_section_is_the_persons_reason(tmp_path: Path):
    post = post_card.of(tmp_path, "ep_2026-11-30_005", {"url": LI_URL},
                        _body(LI_URL, description=WORDS, reason="for the alpha-project demo day"))
    assert post["reason"] == "for the alpha-project demo day"


def test_no_url_is_no_post(tmp_path: Path):
    assert post_card.of(tmp_path, "ep_2026-11-30_006", {}, "user: hello") is None


def test_the_brief_is_a_few_words(tmp_path: Path):
    long = "word " * 100
    brief = post_card.brief(tmp_path, "ep_2026-11-30_007", {"url": LI_URL},
                            _body(LI_URL, channel="Ada Example", description=long))
    assert brief["author"] == "Ada Example"
    assert len(brief["excerpt"]) <= post_card.EXCERPT_MAX + 1 and brief["excerpt"].endswith("…")


@pytest.fixture
def memory(tmp_path: Path, monkeypatch) -> Path:
    memory = tmp_path / "memory"
    (memory / "episodes").mkdir(parents=True)
    (memory / "entities").mkdir()
    markdown_parser.write(memory / "episodes" / "ep_2026-11-30_001.md",
                          {"id": "ep_2026-11-30_001", "timestamp": "2026-11-30T10:00:00+00:00", "source": "url",
                           "origin": "linkedin-saved", "title": "We wrapped the hackathon.", "url": LI_URL,
                           "processed": False},
                          _body(LI_URL, channel="Ada Example", description=WORDS))
    markdown_parser.write(memory / "episodes" / "ep_2026-11-30_002.md",
                          {"id": "ep_2026-11-30_002", "timestamp": "2026-11-30T11:00:00+00:00",
                           "source": "claude-code", "origin": "claude-code", "session_id": "s-example-1",
                           "processed": False},
                          "user: hello\nassistant: hi")
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(memory))
    monkeypatch.delenv("CICADA_API_TOKEN", raising=False)
    config.get_settings.cache_clear()
    bank_index.invalidate()
    yield memory
    config.get_settings.cache_clear()


def test_the_reader_gets_a_saves_post_and_nothing_for_a_conversation(memory):
    with TestClient(main.app) as client:
        save = client.get("/episodes/ep_2026-11-30_001/text").json()
        chat = client.get("/episodes/ep_2026-11-30_002/text").json()
    assert save["post"]["author"] == "Ada Example" and save["post"]["url"] == LI_URL
    assert save["post"]["text"] == WORDS
    assert chat["post"] is None


def test_the_queue_row_of_a_save_carries_its_brief(memory):
    with TestClient(main.app) as client:
        rows = {r["id"]: r for r in client.get("/sleep/episodes", params={"processed": "false"}).json()}
    assert rows["ep_2026-11-30_001"]["post"]["author"] == "Ada Example"
    assert rows["ep_2026-11-30_001"]["post"]["placeholder"] is False
    assert rows["ep_2026-11-30_002"]["post"] is None


def test_a_title_cut_from_the_middle_of_the_words_is_not_said_twice(tmp_path: Path):
    words = "First line of the post.\nSecond line, with a twist."
    body = _body(LI_URL, description=words, title="Second line, with a…")
    assert post_card.of(tmp_path, "ep_2026-11-30_008", {"url": LI_URL, "title": "Second line, with a…"}, body)["title"] is None


def test_a_queue_row_says_when_its_save_was_taken_off_its_list(memory):
    path = memory / "episodes" / "ep_2026-11-30_001.md"
    parsed = markdown_parser.parse(path)
    markdown_parser.write(path, {**parsed.frontmatter, "left_site_at": "2026-11-30T16:08:07Z"}, parsed.body)
    bank_index.invalidate()
    with TestClient(main.app) as client:
        rows = {r["id"]: r for r in client.get("/sleep/episodes").json()}
    assert rows["ep_2026-11-30_001"]["unsavedAt"].startswith("2026-11-30T16:08:07")
    assert rows["ep_2026-11-30_002"]["unsavedAt"] is None
