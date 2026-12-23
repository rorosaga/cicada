"""Sleep's tail (5.5 wikilink edges, 5.6 hubs, 5.7 claim edges) reads each page once per version of it (`tail_reads`).

The outputs stay the ones a full read of every page gives; only a page that changed is read again; the day-dependent
question (is a claim current) is asked on every run; a full read ignores what was kept."""

from __future__ import annotations

import asyncio
import datetime
import os
import shutil

from api.config import Settings
from api.services import bank_index, claim_reads, graph_builder, markdown_parser, sleep_cycle, tail_reads
from api.services.claims import Claim, write_claims
from api.services.graph_builder import regenerate_edges_from_claims
from api.services.hub_builder import regenerate_hubs_and_index
from api.services.wikilink_resolver import materialize_wikilink_edges
from api.tests import drain_harness


def _page(bank, stem, name, prose, claims=(), **fm):
    entities = bank / "entities"
    entities.mkdir(parents=True, exist_ok=True)
    body = write_claims(prose, list(claims)) if claims else prose
    markdown_parser.write(entities / f"{stem}.md", {"name": name, "type": "concept", "status": "active",
                                                    "tags": ["robotics"], **fm}, body)


def _bank(root):
    _page(root, "alpha-project", "Alpha Project", "## Summary\nA robot arm. Uses [[Bravo Tool]].",
          [Claim(id="clm_a", text="uses bravo", subject="alpha-project", predicate="uses", object="bravo-tool")])
    _page(root, "bravo-tool", "Bravo Tool", "## Summary\nA planner for [[Alpha Project]].")
    for i in range(6):
        _page(root, f"topic-page-{i}", f"Topic Page {i}", f"## Summary\nPage {i} about [[Bravo Tool]].")
    return root


def _tail(bank):
    settings = Settings(memory_path=str(bank))
    materialize_wikilink_edges(bank, [], settings)
    regenerate_hubs_and_index(bank, settings)
    regenerate_edges_from_claims(bank)


def _outputs(bank):
    files = {"graph_edges.yaml": (bank / "graph_edges.yaml").read_bytes(), "_index.md": (bank / "_index.md").read_bytes()}
    files.update({f"hubs/{p.name}": p.read_bytes() for p in sorted((bank / "hubs").glob("*.md"))})
    return files


def _change(bank):
    _page(bank, "bravo-tool", "Bravo Tool", "## Summary\nNow a scheduler, linked from [[Topic Page 3]].",
          [Claim(id="clm_b", text="part of alpha", subject="bravo-tool", predicate="part-of", object="alpha-project")])


def test_the_tail_after_one_page_changed_writes_what_a_full_read_writes(tmp_path):
    kept, full = _bank(tmp_path / "kept"), None
    _tail(kept)
    full = tmp_path / "full"
    shutil.copytree(kept, full)
    _change(kept)
    _change(full)

    _tail(kept)
    tail_reads.clear()
    bank_index.invalidate()
    with tail_reads.full_read():
        _tail(full)

    a, b = _outputs(kept), _outputs(full)
    assert a == b
    assert b"clm_b" in a["graph_edges.yaml"]
    assert b"scheduler" in a["hubs/concepts.md"]


def test_only_a_page_that_changed_is_read_again(tmp_path):
    bank = _bank(tmp_path)
    _tail(bank)
    before = tail_reads.reads
    _tail(bank)
    assert tail_reads.reads == before   # nothing changed: nothing read

    _change(bank)
    _tail(bank)
    assert tail_reads.reads == before + 1

    with tail_reads.full_read():
        _tail(bank)
    assert tail_reads.reads == before + 1 + 8   # every page, once for the three stages


def test_a_claim_turns_current_on_its_day_with_no_page_changed(tmp_path, monkeypatch):
    bank = tmp_path
    _page(bank, "alpha-project", "Alpha Project", "Alpha.",
          [Claim(id="clm_later", text="moves to bravo", subject="alpha-project", predicate="uses",
                 object="bravo-tool", valid_from="2031-01-01")])
    _page(bank, "bravo-tool", "Bravo Tool", "Bravo.")
    regenerate_edges_from_claims(bank)
    assert b"clm_later" not in (bank / "graph_edges.yaml").read_bytes()

    monkeypatch.setattr(graph_builder, "current_day", lambda: datetime.date(2031, 1, 2))
    regenerate_edges_from_claims(bank)
    assert b"clm_later" in (bank / "graph_edges.yaml").read_bytes()


def test_graph_edges_is_rewritten_only_when_its_bytes_would_change(tmp_path):
    path = tmp_path / "graph_edges.yaml"
    rows = {"edges": [{"source": "a", "target": "b", "label": "uses"}]}
    assert markdown_parser.write_yaml_if_changed(path, rows) is True
    stamp = path.stat().st_ino, path.stat().st_mtime_ns
    assert markdown_parser.write_yaml_if_changed(path, {"edges": [{"source": "a", "target": "b", "label": "uses"}]}) \
        is False
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == stamp

    # Equal by ==, dumped otherwise: keys in another order, a value of another type.
    reordered = {"edges": [{"target": "b", "source": "a", "label": "uses"}]}
    assert markdown_parser.write_yaml_if_changed(path, reordered) is True
    assert path.read_text().index("target") < path.read_text().index("source")
    assert markdown_parser.write_yaml_if_changed(path, {"edges": [{"target": "b", "source": "a", "label": 1.0}]})
    assert markdown_parser.write_yaml_if_changed(path, {"edges": [{"target": "b", "source": "a", "label": True}]})

    # Another writer's file is rewritten, so the bytes are always the dump's.
    path.write_text("edges:\n- {source: a, target: b, label: uses}\n")
    assert markdown_parser.write_yaml_if_changed(path, rows) is True
    assert path.read_text() == "edges:\n- source: a\n  target: b\n  label: uses\n"


def _behind_its_stamp(page, old, new):
    """The page's words changed and its size and time as they were: the one change no stamp shows."""
    st = page.stat()
    text = page.read_text()
    assert old in text and len(old) == len(new)
    page.write_text(text.replace(old, new))
    os.utime(page, ns=(st.st_atime_ns, st.st_mtime_ns))


def test_the_audit_reads_again_what_was_answered_from_memory_and_counts_what_differs(tmp_path):
    bank = _bank(tmp_path)
    _tail(bank)
    tail_reads.audit(bank)
    assert not tail_reads.owed(bank)
    _tail(bank)
    assert tail_reads.owed(bank)
    assert tail_reads.audit(bank) == (8, 0) and tail_reads.audit(bank) == (0, 0)

    _behind_its_stamp(bank / "entities" / "bravo-tool.md", "A planner", "A sorting")
    _behind_its_stamp(bank / "entities" / "topic-page-1.md", "Topic Page 1", "Topic Leaf 1")   # its header
    _tail(bank)
    assert b"A planner" in _outputs(bank)["hubs/concepts.md"]
    assert tail_reads.audit(bank) == (8, 2)
    _tail(bank)
    assert b"A sorting" in _outputs(bank)["hubs/concepts.md"] and b"Topic Leaf 1" in _outputs(bank)["hubs/concepts.md"]


def test_a_run_draws_the_edges_and_hubs_again_when_its_pass_finds_a_difference(tmp_path, monkeypatch):
    def seed(root):
        _bank(root)   # and one page no batch writes: never charged by decay
        _page(root, "bravo-tool", "Bravo Tool", "## Summary\nA planner for [[Alpha Project]].", confidence=0.9,
              decay_class="evergreen")

    memory = drain_harness.seed_bank(tmp_path, drain_harness.episode_ids(6), extra=seed)
    rig = drain_harness.install(monkeypatch)
    settings = Settings(CICADA_MEMORY_PATH=str(memory), sleep_max_episodes_per_cycle=2, link_enrich_enabled=False)
    assert settings.memory_path == memory

    async def change(batch_no, _episodes):
        if batch_no == 3:
            _behind_its_stamp(memory / "entities" / "bravo-tool.md", "A planner", "A sorting")
    rig.on_extract = change
    asyncio.run(sleep_cycle.run(settings, "sleep_t", user_triggered=True, drain=True))
    assert sleep_cycle.get_sleep_state().edge_differences == 1
    assert b"A sorting" in _outputs(memory)["hubs/concepts.md"]
    assert drain_harness.git(memory, "log", "--format=%s", "--", "hubs").splitlines()[0].startswith("Edges redrawn")
    assert not [ln for ln in drain_harness.git(memory, "status", "--porcelain").splitlines()
                if "hubs/" in ln or "graph_edges" in ln]


def test_the_audit_checks_the_claims_and_the_parsed_pages_a_run_answered_from_too(tmp_path):
    bank = _bank(tmp_path)
    page = bank / "entities" / "alpha-project.md"
    claim_reads.clear()
    claim_reads.bank_claims(bank)
    tail_reads.audit(bank)
    claim_reads.bank_claims(bank)
    assert tail_reads.owed(bank) and tail_reads.audit(bank) == (8, 0)

    claim_reads.bank_claims(bank)
    _behind_its_stamp(page, "uses bravo", "owns bravo")   # its size and time say nothing changed
    assert claim_reads.bank_claims(bank)["alpha-project"][0].text == "uses bravo"
    assert tail_reads.audit(bank) == (8, 1)
    assert claim_reads.bank_claims(bank)["alpha-project"][0].text == "owns bravo"
    tail_reads.audit(bank)

    with markdown_parser.page_cache(bank, run_long=True) as run:
        assert not tail_reads.owed(bank)
        markdown_parser.parse(page), markdown_parser.parse(page)
        assert tail_reads.owed(bank)   # a run that ends here, before its tail, is checked too
        assert tail_reads.audit(bank) == (1, 0)
        markdown_parser.parse(page)
        ((key, held),) = next(iter(run.entries.values())).items()   # what no stamp could show: the kept copy itself is off
        run.entries[next(iter(run.entries))] = {key: (*held[:3], held[3].replace("robot", "ro-bo"))}
        assert tail_reads.audit(bank) == (1, 1)
        assert "robot" in markdown_parser.parse(page).body


def test_a_page_whose_claims_are_in_its_ledger_is_no_difference(tmp_path):
    bank = _bank(tmp_path)
    _page(bank, "alpha-project", "Alpha Project", "## Summary\nA robot arm.",
          [Claim(id=f"clm_{i}", text=f"uses part {i} " + "of the long arm " * 8, subject="alpha-project", predicate="uses",
                 object=f"part-{i}") for i in range(400)])
    page = bank / "entities" / "alpha-project.md"
    assert markdown_parser.parse(page).frontmatter["claims_ledger"]["read"]
    with markdown_parser.page_cache(bank, run_long=True):
        for _ in range(2):
            _tail(bank), claim_reads.bank_claims(bank), markdown_parser.parse(page)
        assert tail_reads.audit(bank) == (8, 0)
