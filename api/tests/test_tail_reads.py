"""Sleep's tail (5.5 wikilink edges, 5.6 hubs, 5.7 claim edges) reads each page once per version of it (`tail_reads`).

The outputs stay the ones a full read of every page gives; only a page that changed is read again; the day-dependent
question (is a claim current) is asked on every run; a full read ignores what was kept."""

from __future__ import annotations

import datetime
import shutil

from api.config import Settings
from api.services import bank_index, graph_builder, markdown_parser, tail_reads
from api.services.claims import Claim, write_claims
from api.services.graph_builder import regenerate_edges_from_claims
from api.services.hub_builder import regenerate_hubs_and_index
from api.services.wikilink_resolver import materialize_wikilink_edges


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
