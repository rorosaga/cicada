"""ROR-136: the same-person pairs a person spots at a glance, found from the record alone.

Synthetic names only (`texim`/`tikzim` stand for a misspelling and its right spelling). No word lists: letter classes."""
from datetime import date

import pytest

from api.services import bank_index, inbox_catchup, markdown_parser, person_duplicates as pd, pair_evidence


def test_sound_key_joins_a_mishearing_to_the_right_spelling():
    assert pd.sound_key("Texim") == pd.sound_key("Tikzim") == "tksm"
    assert pd.word_match("texim", "tikzim") == "sound"
    assert pd.word_match("daniel", "daniela") == "ending"       # a vowel ending is two names, only a lead
    assert pd.word_match("john", "mary") is None


def test_name_signals():
    assert pd.name_signals("Texim", "Tikzim") == ["sound"]
    assert "short_in_full" in pd.name_signals("Dana", "Dana Example")
    assert pd.name_signals("Sam", "Samantha") == ["short_in_full"]
    assert pd.name_signals("Anna Smith", "Anna Smyth") in (["spelling"], ["sound"])
    assert pd.name_signals("Chris Alpha", "Chris Beta") == []
    assert pd.name_signals("Zed", "Maria") == []


def _page(memory, eid, name, **fm):
    markdown_parser.write(memory / "entities" / f"{eid}.md",
                          {"name": name, "type": "person", "status": "active", **fm}, f"## Summary\n{name}.\n")


@pytest.fixture
def bank(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "bank"
    for d in ("entities", "episodes", "inbox"):
        (memory / d).mkdir(parents=True)
    _page(memory, "texim", "Texim", source_episodes=["ep_2026-01-01_001"])
    _page(memory, "tikzim", "Tikzim", source_episodes=["ep_2026-01-02_001", "ep_2026-01-03_001"])
    _page(memory, "dana", "Dana", aliases=["he", "Dana's brother"])          # pronoun / relation aliases: not names
    _page(memory, "dana-example", "Dana Example")
    _page(memory, "chris-alpha", "Chris Alpha", aliases=["Chris"])
    _page(memory, "chris-beta", "Chris Beta")
    _page(memory, "partner", "Partner", owner_roles=["partner"])
    _page(memory, "former-partner", "Former partner", owner_roles=["former-partner"])
    bank_index.invalidate()
    return memory


def test_candidates_finds_the_pairs_and_leaves_the_rest(bank):
    pairs = {tuple(sorted((p.a, p.b))): p for p in pd.candidates(bank)}
    assert ("texim", "tikzim") in pairs and "sound" in pairs[("texim", "tikzim")].signals
    assert ("dana", "dana-example") in pairs
    assert not any({"chris-alpha", "chris-beta"} == {p.a, p.b} for p in pairs.values())   # two fuller names that differ
    assert not any({"partner", "former-partner"} == {p.a, p.b} for p in pairs.values())   # role_people's, not ours
    assert all(p.score <= 0.95 for p in pairs.values())


def test_a_pair_the_person_called_two_people_is_never_listed(bank):
    from api.services import merge_rejections

    merge_rejections.add_rejected(bank, "texim", "tikzim")
    assert not any({"texim", "tikzim"} == {p.a, p.b} for p in pd.candidates(bank))


def test_propose_writes_one_ordinary_merge_question(bank, monkeypatch):
    monkeypatch.setattr(pair_evidence, "judge", lambda *a, **k: pair_evidence.Verdict(True, "", None, 0.4))
    report = pd.propose(bank, date(2026, 11, 6), budget=inbox_catchup.Budget(1))
    assert len(report.written) == 1 and report.skipped.get("drain_budget") is None or report.written
    card = markdown_parser.parse(bank / report.written[0]).frontmatter
    assert card["kind"] == "merge_suggestion" and card["detected"] == "person_duplicate"
    assert card["merge_target_hint"] and card["entity_id"] and card["suggested_confidence"] <= 0.4
    again = pd.propose(bank, date(2026, 11, 6), budget=inbox_catchup.Budget(5))
    assert all(w != report.written[0] for w in again.written)           # the pair with a question is not asked twice


# --------------------------------------------------------------------------- ruling 74: two independent signals join


def test_names_that_sound_alike_are_one_signal_never_two():
    assert pd.kinds_of(["sound", "short_in_full", "spelling"]) == ["name"]
    assert pd.kinds_of(["sound", "alias"]) == ["name"]                     # an alias is a name (owner 2026-11-08)
    assert pd.kinds_of(["alias", "shared_source"]) == ["name", "contact"]


def test_the_name_and_an_alias_alone_never_join_but_a_shared_account_does(bank):
    _page(bank, "tomas", "Tomás", source_episodes=["ep_2026-01-01_001", "ep_2026-01-02_001"])
    _page(bank, "tom", "Tom", aliases=["Tomás"], source_episodes=["ep_2026-01-03_001"])
    _page(bank, "noor", "Noor", source_episodes=["ep_2026-04-01_001"],
          sources=[{"ref": "https://example.com/u/noor-example"}])
    _page(bank, "nur", "Nur", aliases=["Noor"], source_episodes=["ep_2026-04-02_001"],
          sources=[{"ref": "https://example.com/u/noor-example"}])
    bank_index.invalidate()
    pairs = {tuple(sorted((p.a, p.b))): p for p in pd.candidates(bank)}
    assert pairs[("texim", "tikzim")].joinable is False                    # the name is all they share
    assert pairs[("tom", "tomas")].joinable is False                       # an alias is still only the name
    assert pd.join_reason(bank, "tomas", "tom") == ""
    assert pairs[("noor", "nur")].joinable is True                         # the name and the same account
    assert pd.join_reason(bank, "noor", "nur").startswith("2 independent signals")
    assert pd.join_reason(bank, "texim", "tikzim") == ""


def test_named_together_a_relation_titled_page_or_a_second_candidate_never_joins(bank):
    _page(bank, "tomas", "Tomás", source_episodes=["ep_2026-01-01_001"])
    _page(bank, "tom", "Tom", aliases=["Tomás"], source_episodes=["ep_2026-01-01_001"])      # one conversation names both
    _page(bank, "mia", "Mia", aliases=["Mía"], source_episodes=["ep_2026-02-01_001"])
    _page(bank, "mía", "Mía", source_episodes=["ep_2026-02-02_001"])
    _page(bank, "mi-a", "Mía Example", source_episodes=["ep_2026-02-03_001"])               # a second page "Mía" could be
    _page(bank, "partner", "Partner", owner_roles=["partner"], aliases=["Zed"])
    _page(bank, "zed", "Zed", source_episodes=["ep_2026-03-01_001"])
    bank_index.invalidate()
    assert pd.join_reason(bank, "tom", "tomas") == ""
    assert pd.join_reason(bank, "mia", "mía") == ""
    assert pd.join_reason(bank, "partner", "zed") == ""


def test_a_pair_the_person_called_two_people_never_joins(bank):
    from api.services import merge_rejections

    _page(bank, "noor", "Noor", source_episodes=["ep_2026-04-01_001"],
          sources=[{"ref": "https://example.com/u/noor-example"}])
    _page(bank, "nur", "Nur", aliases=["Noor"], source_episodes=["ep_2026-04-02_001"],
          sources=[{"ref": "https://example.com/u/noor-example"}])
    bank_index.invalidate()
    assert pd.join_reason(bank, "nur", "noor")
    merge_rejections.add_rejected(bank, "nur", "noor")
    assert pd.join_reason(bank, "nur", "noor") == ""


def test_a_pair_sleep_split_is_never_a_lead_but_two_same_titled_pages_that_were_not_are(bank):
    """2026-11-23 (`same_name_people`): Sleep records each pair it decided is two people (`merge_rejections.add_split`),
    and only those are left alone. A chat participant's `<id>-person` page beside a same-named page from a conversation was
    never decided, and is exactly the pair one person across sources needs to be brought together."""
    from api.services import merge_rejections

    _page(bank, "marc", "Marc", source_episodes=["ep_2026-01-01_001"])
    _page(bank, "marc-2", "Marc", source_episodes=["ep_2026-01-05_001"])
    _page(bank, "marc-person", "Marc", source_episodes=["ep_2026-01-09_001"])
    bank_index.invalidate()
    pairs = {frozenset((p.a, p.b)) for p in pd.candidates(bank)}
    assert {frozenset(("marc", "marc-2")), frozenset(("marc", "marc-person")),
            frozenset(("marc-2", "marc-person"))} <= pairs, "as on dev: an undecided same-titled pair is a lead"
    merge_rejections.add_split(bank, "marc", "marc-2")
    merge_rejections.add_split(bank, "marc-2", "marc-person")
    bank_index.invalidate()
    pairs = {frozenset((p.a, p.b)) for p in pd.candidates(bank)}
    assert frozenset(("marc", "marc-2")) not in pairs and frozenset(("marc-2", "marc-person")) not in pairs
    assert frozenset(("marc", "marc-person")) in pairs, "the pair nobody split stays a lead"


# --------------------------------------------------------------------------- ruling 74c: a plain misspelling is never asked


def test_one_name_written_two_ways_is_never_asked_but_a_short_name_in_a_full_one_still_is(bank, monkeypatch):
    monkeypatch.setattr(pair_evidence, "judge", lambda *a, **k: pair_evidence.Verdict(True, "", None, 0.4))
    report = pd.propose(bank, date(2026, 11, 24), budget=inbox_catchup.Budget(9))
    asked = {tuple(sorted(p)) for p in report.pairs}
    assert ("texim", "tikzim") not in asked and report.skipped.get("typo_pair") == 1   # held for Sleep to read, no question
    assert ("dana", "dana-example") in asked                                           # a short name in a full one: as before


def test_a_pair_that_differs_only_in_how_a_name_ends_is_asked_as_before_not_held_for_the_typo_join(bank, monkeypatch):
    """Review 2026-11-24: `typo_join.variant` refuses Maria / Mario, so `propose` does not skip it as a plain misspelling."""
    _page(bank, "maria-quinn", "Maria Quinn", source_episodes=["ep_2026-01-01_001"])
    _page(bank, "mario-quinn", "Mario Quinn", source_episodes=["ep_2026-01-02_001"])
    bank_index.invalidate()
    monkeypatch.setattr(pair_evidence, "judge", lambda *a, **k: pair_evidence.Verdict(True, "", None, 0.4))
    pair = next(p for p in pd.candidates(bank, floor=pd.ASK_FLOOR) if {p.a, p.b} == {"maria-quinn", "mario-quinn"})
    report = pd.propose(bank, date(2026, 11, 24), budget=inbox_catchup.Budget(9))
    assert report.skipped.get("typo_pair") == 1                 # only texim / tikzim, never this pair
    assert any(frozenset(p) == frozenset((pair.a, pair.b)) for p in report.pairs)


# --- 2026-12-10: the pair scan reads only pages that share a lead (a scan of every pair took minutes on ~8,500 people) ---


def _crowd(memory, seed, n):
    """Synthetic people from a tiny set of letters, so near spellings, sound alikes, one-word names inside fuller ones,
    nicknames, aliases, shared accounts and shared beliefs are all common."""
    import random
    from types import SimpleNamespace

    rng = random.Random(seed)
    heads = ["ka", "ko", "ki", "tex", "tix", "sam", "sa", "dan", "mar", "ph", "f", "xe", "ze", "cle", "kle"]
    tails = ["", "a", "o", "im", "zim", "kim", "antha", "iel", "iela", "s", "ck", "k", "ie", "ée"]

    def word():
        return (rng.choice(heads) + rng.choice(tails)).capitalize()

    facts = {f"p{i:03d}": [] for i in range(n)}
    for i in range(n):
        name = " ".join(word() for _ in range(rng.choice([1, 1, 2, 2, 3])))
        fm = {"aliases": [" ".join(word() for _ in range(rng.choice([1, 2]))) for _ in range(rng.choice([0, 0, 1, 2]))],
              "source_episodes": [f"ep_{rng.randint(1, 9)}" for _ in range(rng.randint(0, 3))]}
        if rng.random() < 0.25:
            fm["sources"] = [{"ref": f"example.org/in/acct{rng.randint(1, 12)}"}]
        if rng.random() < 0.1:
            fm["owner_roles"] = ["partner"]
        _page(memory, f"p{i:03d}", name, **fm)
        mine = [SimpleNamespace(predicate="works-at", object=f"org{rng.randint(1, 15)}", valid_to=None)
                for _ in range(rng.randint(0, 4))]
        if i and rng.random() < 0.12:       # a page that repeats three beliefs only one other page holds
            mine += [SimpleNamespace(predicate="lives-in", object=f"town{i}-{k}", valid_to=None) for k in range(3)]
            facts[f"p{rng.randrange(i):03d}"] += [SimpleNamespace(predicate="lives-in", object=f"town{i}-{k}", valid_to=None)
                                                  for k in range(3)]
        facts[f"p{i:03d}"] = mine + facts.get(f"p{i:03d}", [])
    return facts


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_the_lead_scan_finds_exactly_what_the_scan_of_every_pair_finds(tmp_path, monkeypatch, seed):
    from api.services import entity_relations

    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    memory = tmp_path / "bank"
    for d in ("entities", "episodes", "inbox"):
        (memory / d).mkdir(parents=True)
    facts = _crowd(memory, seed, 140)
    bank_index.invalidate()
    monkeypatch.setattr(entity_relations, "_page_claims", lambda _memory, pid: facts.get(pid, []))
    quick = pd.candidates(memory, floor=0.0)
    monkeypatch.setattr(pd, "_possible_pairs",
                        lambda pages, *_: [(i, j) for i in range(len(pages)) for j in range(i + 1, len(pages))])
    assert quick == pd.candidates(memory, floor=0.0)
    kinds = {s for p in quick for s in p.signals}
    assert {"sound", "spelling", "short_in_full", "alias", "shared_source", "shared_facts"} <= kinds       # the crowd does exercise every name lead
    assert len(quick) > 20
