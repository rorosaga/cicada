"""A page's prose once per run, not once per batch (cost lever 1, `prose_owed`): a drain's batches merge and stamp,
the finishing pass writes each owed page once, and nothing the updates said is lost on the way."""
import asyncio
import json
from types import SimpleNamespace

import yaml

from api.config import Settings
from api.services import conflict_resolver as cr, entity_article, entity_body as body, markdown_parser as md
from api.services import prose_owed
from api.services import section_provenance as sp
from api.tests.test_page_articles_sleep import ARTICLE_MARK, PAGE

SAID = "alpha-project syncs over the local network."


def _reply(prompt: str) -> dict:
    """Cites every input; one paragraph repeats each 'said' input word for word, so the article carries it."""
    data = json.loads(prompt.partition("\nDATA:\n")[2])
    by_kind: dict[str, list] = {}
    for item in data["INPUT"]:
        by_kind.setdefault(item["kind"], []).append(item)
    paragraphs = [{"text": "It syncs through [[SQLite]] and runs on a laptop.",
                   "from": [i["id"] for i in by_kind.get("fact", [])]}]
    for item in by_kind.get("said", []):
        paragraphs.append({"text": item["text"], "from": [item["id"]]})
    return {"summary": {"text": "alpha-project is a notes app bob-example builds, first prototyped in January 2026.",
                        "from": [i["id"] for i in by_kind.get("earlier", []) + by_kind.get("history", [])]},
            "sections": [{"title": "How it works", "paragraphs": paragraphs}]}


class _Engine:
    def __init__(self):
        self.prompts: list[str] = []
        self.reply = _reply

    async def __call__(self, **kwargs):
        text = "\n\n".join(m["content"] for m in kwargs["messages"])
        self.prompts.append(text)
        content = json.dumps(self.reply(text)) if ARTICLE_MARK in text else json.dumps({})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    @property
    def articles(self) -> int:
        return sum(ARTICLE_MARK in p for p in self.prompts)


def _bank(tmp_path, monkeypatch, *, fm=None, page=PAGE):
    monkeypatch.setenv("CICADA_MEMORY_PATH", str(tmp_path))
    (tmp_path / "entities").mkdir(parents=True, exist_ok=True)
    frontmatter = {"name": "alpha-project", "type": "project", "source_episodes": ["ep_2026-01-10_001"],
                   "last_referenced": "2026-01-10", **(fm or {})}
    md.write(tmp_path / "entities/alpha-project.md", frontmatter, page)
    md.write(tmp_path / "entities/sqlite.md", {"name": "SQLite", "type": "tool"}, "## Summary\nA database.")
    engine = _Engine()
    monkeypatch.setattr(cr.litellm, "acompletion", engine)
    return engine


def _existing(tmp_path) -> list[dict]:
    out = []
    for path in sorted((tmp_path / "entities").glob("*.md")):
        parsed = md.parse(path)
        out.append({"id": path.stem, "frontmatter": parsed.frontmatter, "body": parsed.body, "filepath": path})
    return out


def _update(episode: str, day: str, **fields) -> dict:
    entity = {"key_facts": [], "history_entries": [], **fields}
    sp.attach(entity, episode, "user: synthetic")
    return {"id": "alpha-project", "action": "update", "entity": entity, "source_episodes": [episode],
            "source_episode_timestamps": [f"{day}T10:00:00+00:00"]}


def _stage(tmp_path, changes, prose, **settings_over) -> list[dict]:
    settings = Settings(_env_file=None, page_articles_enabled=True, sleep_writer_light_tier=False, **settings_over)
    out = asyncio.run(cr.resolve_and_prune(changes, _existing(tmp_path), settings, decay=False, prose=prose))
    cr.apply_changes(out, tmp_path)
    return out


def _page(tmp_path):
    return md.parse(tmp_path / "entities/alpha-project.md")


def test_two_batches_and_the_finishing_pass_make_one_article_call(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", key_facts=["Runs on a laptop."],
                              history_entries=[{"date": "2026-03-02", "event": "Beta."}])], "defer")
    _stage(tmp_path, [_update("ep_2026-03-05_001", "2026-03-05", summary=SAID, key_facts=["Has 40 users."])], "defer")
    assert engine.articles == 0
    held = _page(tmp_path)
    facts = body._bullet_lines(body.parse_sections(held.body)["Key Facts"])
    # Everything both updates said is on the page before any prose is written.
    assert {"Runs on a laptop.", "Has 40 users.", SAID} <= set(facts)
    assert "2026-03-02: Beta." in body.parse_sections(held.body)["History"]
    stamp = held.frontmatter[prose_owed.KEY]
    assert stamp["days"] == ["2026-03-02", "2026-03-05"] and stamp["said"] == [prose_owed.said_hash(SAID)]

    out = _stage(tmp_path, [], "all")   # the finishing pass: no episode, the owed page only
    assert engine.articles == 1
    assert [c["action"] for c in out] == ["prose"]
    page = _page(tmp_path)
    sections = body.parse_sections(page.body)
    assert prose_owed.KEY not in page.frontmatter
    assert entity_article.stamped(page.frontmatter, sections)
    # The said sentence reached the writer as said, on its days; the article carries it, so it leaves Key Facts.
    data = json.loads(engine.prompts[-1].partition("\nDATA:\n")[2])
    assert [i["kind"] for i in data["INPUT"] if i["text"] == SAID] == ["said"]
    assert data["THIS_UPDATE_SAID_ON"] == ["2026-03-02", "2026-03-05"]
    assert SAID in sections["Article"]
    facts = body._bullet_lines(sections["Key Facts"])
    assert SAID not in facts and {"Runs on a laptop.", "Has 40 users.", "Uses SQLite for sync."} <= set(facts)
    # No mention moved: the pass said nothing new about the page.
    assert page.frontmatter["last_referenced"] == held.frontmatter["last_referenced"]


def test_a_said_sentence_the_article_does_not_carry_stays_a_key_fact(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", summary=SAID, key_facts=["Runs on a laptop."])],
           "defer")

    def no_said(prompt):
        answer = _reply(prompt)
        answer["sections"][0]["paragraphs"] = answer["sections"][0]["paragraphs"][:1]
        return answer

    engine.reply = no_said
    _stage(tmp_path, [], "all")
    assert engine.articles == 1
    assert SAID in body._bullet_lines(body.parse_sections(_page(tmp_path).body)["Key Facts"])


def test_the_stamp_holds_no_words(tmp_path, monkeypatch):
    _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", summary=SAID, key_facts=["Runs on a laptop."])],
           "defer")
    stamp = yaml.safe_dump(_page(tmp_path).frontmatter[prose_owed.KEY])
    for word in ("syncs", "network", "laptop", "alpha"):
        assert word not in stamp


def test_a_cut_run_leaves_the_page_owed_and_the_next_run_writes_it_with_its_own_update(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", summary=SAID, key_facts=["Runs on a laptop."])],
           "defer")
    # The run stopped here. The next run's batch updates the page again and writes it once, with both updates.
    _stage(tmp_path, [_update("ep_2026-03-09_001", "2026-03-09", key_facts=["Has 40 users."])], "all")
    assert engine.articles == 1
    data = json.loads(engine.prompts[-1].partition("\nDATA:\n")[2])
    assert data["THIS_UPDATE_SAID_ON"] == ["2026-03-02", "2026-03-09"]
    page = _page(tmp_path)
    assert prose_owed.KEY not in page.frontmatter and page.frontmatter["last_referenced"] == "2026-03-09"


def test_a_batch_on_the_lighter_model_leaves_owed_pages_to_the_persons_model(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", key_facts=["Runs on a laptop."])], "defer")
    out = _stage(tmp_path, [], "own")
    assert engine.articles == 0 and out == []
    assert prose_owed.owed(_page(tmp_path).frontmatter)


def test_an_owed_page_edited_by_hand_since_is_owed_no_more_with_no_call(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", key_facts=["Runs on a laptop."])], "defer")
    page = _page(tmp_path)
    page.frontmatter["human_edited"] = True
    md.write(tmp_path / "entities/alpha-project.md", page.frontmatter, page.body + "\n\n## My notes\n- Mine.")
    _stage(tmp_path, [], "all")
    assert engine.articles == 0
    after = _page(tmp_path)
    assert prose_owed.KEY not in after.frontmatter and "- Mine." in after.body


def test_an_owed_page_the_person_dropped_since_is_owed_no_more_with_no_call(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", key_facts=["Runs on a laptop."])], "defer")
    page = _page(tmp_path)
    page.frontmatter["status"] = "dropped"
    md.write(tmp_path / "entities/alpha-project.md", page.frontmatter, page.body)
    _stage(tmp_path, [], "all")
    assert engine.articles == 0
    assert prose_owed.KEY not in _page(tmp_path).frontmatter


def test_a_new_page_is_born_merged_and_written_once_in_the_pass(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    entity = {"name": "beta-tool", "type": "tool", "summary": "beta-tool is a command line tool.",
              "key_facts": ["Written in Rust.", "Ships weekly.", "Has a plugin API.", "Runs offline."],
              "history_entries": [{"date": "2026-03-02", "event": "First release."}]}
    sp.attach(entity, "ep_2026-03-02_001", "user: synthetic")
    create = {"id": "beta-tool", "action": "create", "entity": entity,
              "source_episodes": ["ep_2026-03-02_001", "ep_2026-03-03_001"],
              "source_episode_timestamps": ["2026-03-02T10:00:00+00:00"]}
    _stage(tmp_path, [create], "defer")
    assert engine.articles == 0
    born = md.parse(tmp_path / "entities/beta-tool.md")
    assert prose_owed.owed(born.frontmatter) and "Written in Rust." in born.body
    _stage(tmp_path, [], "all")
    assert engine.articles == 1
    written = md.parse(tmp_path / "entities/beta-tool.md")
    assert prose_owed.KEY not in written.frontmatter
    assert entity_article.stamped(written.frontmatter, body.parse_sections(written.body))


def test_a_plain_cycle_writes_as_before(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", key_facts=["Runs on a laptop."])], "all")
    assert engine.articles == 1 and prose_owed.KEY not in _page(tmp_path).frontmatter


def test_a_page_the_light_tier_writes_is_written_in_its_own_batch(tmp_path, monkeypatch):
    engine = _bank(tmp_path, monkeypatch)

    class _Light:
        def note(self, *a, **k):
            pass

        def tier_of(self, job, sources):
            return cr.writer_tier.LIGHT, "saves_only"

        async def write(self, job, *, sources, write_main, write_light, compose):
            return await write_main()

        def close(self):
            pass

    monkeypatch.setattr(cr.writer_tier.Live, "start", classmethod(lambda cls, *a, **k: _Light()))
    _stage(tmp_path, [_update("ep_2026-03-02_001", "2026-03-02", key_facts=["Runs on a laptop."])], "defer")
    assert engine.articles == 1 and prose_owed.KEY not in _page(tmp_path).frontmatter
