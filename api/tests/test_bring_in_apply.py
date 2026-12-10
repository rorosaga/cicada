"""G132 slice "bring-in" 2 (ruling 109): applying the plan writes only through the home's own writers, one step a
commit, under a window that closes the doors; a crash resumes or takes back; the whole merge undoes to the byte.
Synthetic pair only (`bring_in_pair`)."""
import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from api.services import bank_index, bring_in, bring_in_apply, evidence, home_move, markdown_parser, page_redirects
from api.services import write_admission
from api.services.claims import parse_claims
from api.tests.bring_in_pair import Spec, make_pair


def _git_dir_hash(path: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in (path / ".git").rglob("*") if p.is_file()):
        if f.name == "index" and f.parent.name == ".git":
            continue
        h.update(str(f.relative_to(path)).encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def _files(path: Path, sub: str) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted((path / sub).glob("*.md"))}


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True).stdout.strip()


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_HOME", str(tmp_path / "home"))
    bank_index.invalidate()
    page_redirects.invalidate()
    a, b, facts = make_pair(tmp_path / "banks")
    p = bring_in.plan(a, b, merge_id="bi_test")
    yield a, b, facts, p
    bring_in_apply._close_window()


def test_one_writer_b_untouched_and_every_commit_is_the_persons(pair):
    """Test 1: B's .git is byte-identical after the whole merge; every commit in A's new range is authored ``user``
    with the merge's trailer (A's own writers, one step a commit)."""
    a, b, _, _ = pair
    before_b = _git_dir_hash(b)
    pre = _git(a, "rev-parse", "HEAD")
    j = bring_in_apply.apply(a, "bi_test", name="Laptop")
    assert j["state"] == "done"
    assert _git_dir_hash(b) == before_b
    bodies = _git(a, "log", "--format=%B%x1e", f"{pre}..HEAD").split("\x1e")
    bodies = [x for x in bodies if x.strip()]
    assert bodies and all("Cicada-Author: user" in x for x in bodies)
    assert all("Cicada-Merge: bi_test" in x for x in bodies)
    assert _git(a, "rev-parse", "refs/cicada/merged/" + j["bankId"]) == _git(b, "rev-parse", "HEAD")
    assert _git(a, "merge-base", "--is-ancestor", _git(b, "rev-parse", "HEAD"), "HEAD") == ""
    # B's history is kept on the ref, never a parent of A's line.
    assert subprocess.run(["git", "-C", str(a), "merge-base", "--is-ancestor", _git(b, "rev-parse", "HEAD"), "HEAD"],
                          capture_output=True).returncode != 0
    assert "Cicada-Merged-From: " in _git(a, "log", "-1", "--format=%B")


def test_episodes_new_ids_max_plus_one_and_nothing_else_rewritten(pair):
    """Test 2: A gains exactly new + diverged files, ids max+1 for their day, every A episode byte-identical except
    the ones B heard further (a ``revised`` record), and the words of a conversation A deleted appear nowhere."""
    a, b, facts, p = pair
    before = _files(a, "episodes")
    bring_in_apply.apply(a, "bi_test")
    after = _files(a, "episodes")
    gained = set(after) - set(before)
    assert len(gained) == facts["new"] + facts["diverged"]
    changed = {k for k in before if after.get(k) != before[k]}
    cont = {r["a"] + ".md" for r in p["episodes"]["rows"] if r["class"] == "continues" and r.get("update")}
    assert changed == cont
    for name in cont:
        fm = markdown_parser.parse(a / "episodes" / name).frontmatter
        assert fm["revised"]["count"] >= 1 and fm["processed"] is False
    by_day: dict[str, list[int]] = {}
    for name in before:
        d, n = name[3:13], int(name[:-3].rsplit("_", 1)[1])
        by_day.setdefault(d, []).append(n)
    for name in sorted(gained):
        d, n = name[3:13], int(name[:-3].rsplit("_", 1)[1])
        assert n == max(by_day.get(d, [0])) + 1
        by_day.setdefault(d, []).append(n)
    sentinel = "deleted topic 0"
    assert not any(sentinel in f.read_text(encoding="utf-8") for f in a.rglob("*.md"))


def test_ledger_only_gains_and_every_b_claim_arrives(pair):
    """Test 3: per page, claims after = A's before + B's imported (never fewer); every B claim id is present as an
    id or as ``merged_from``."""
    a, b, _, p = pair
    before = {f.stem: len(parse_claims(markdown_parser.parse(f).body)) for f in (a / "entities").glob("*.md")}
    bring_in_apply.apply(a, "bi_test")
    ids, merged_from = set(), set()
    for f in (a / "entities").glob("*.md"):
        for c in parse_claims(markdown_parser.parse(f).body):
            ids.add(c.id)
        for line in f.read_text(encoding="utf-8").splitlines():
            if '"merged_from"' in line:
                merged_from.add(json.loads(line)["merged_from"].split("/", 1)[1])
    for row in p["claims"]["ledger"]:
        page = row["page"]
        target = page_redirects.resolve(a, page) or page
        n = len(parse_claims(markdown_parser.parse(a / "entities" / f"{target}.md").body))
        assert n >= before.get(page, 0) + row["b_imported"] or target != page
    b_ids = {c.id for f in (b / "entities").glob("*.md") for c in parse_claims(markdown_parser.parse(f).body)}
    assert b_ids <= (ids | merged_from)
    assert set(p["claims"]["reminted"]) <= merged_from


def test_spans_that_held_in_b_hold_in_a_never_fuzzily(pair):
    """Test 4: every imported span cites A's text at offsets whose quote is B's quote, under A's text hash."""
    a, b, _, p = pair
    j = bring_in_apply.apply(a, "bi_test")
    b_ids = {c.id for f in (b / "entities").glob("*.md") for c in parse_claims(markdown_parser.parse(f).body)}
    b_ids |= set(p["claims"]["reminted"].values())
    held = 0
    for f in (a / "entities").glob("*.md"):
        for c in parse_claims(markdown_parser.parse(f).body):
            if c.id not in b_ids or (c.id in p["claims"]["reminted"] and not c.merged_from):
                continue   # A's own claims (the fixture's are made up)
            for ev in c.evidence or []:
                if not ev.is_span() or not evidence.is_episode_id(ev.episode):
                    continue
                text = evidence.source_text(a, ev.episode)
                assert text is not None and ev.hash == evidence.body_hash(text)
                assert 0 <= ev.start < ev.end <= len(text)
                held += 1
    spans = j["steps"]["pages"]["spans"]
    assert spans["broken_in_b"] == 0
    assert spans["same"] + spans["moved"] == p["claims"]["spans"]["same"] + p["claims"]["spans"]["moved"]
    assert held >= spans["same"]


def test_each_join_is_its_own_commit_and_undoes_alone(pair):
    """Test 5: one commit per ticked pair; undoing each leaves its files byte-identical to before the join."""
    from api.services import page_join

    a, _, _, p = pair
    j = bring_in_apply.apply(a, "bi_test")
    joins = j["steps"]["joins"]["joins"]
    assert len(joins) == p["pages"]["ticked"]
    sha = joins[-1]
    paths = [x for x in _git(a, "diff-tree", "-r", "--no-commit-id", "--name-only", sha).splitlines() if x]
    before = {rel: _git(a, "show", f"{sha}^:{rel}") for rel in paths}
    page_join.undo(a, sha)
    for rel in paths:
        now = (a / rel).read_text(encoding="utf-8") if (a / rel).exists() else ""
        assert now.strip() == before[rel].strip()


def test_whole_undo_restores_the_tree_and_refuses_when_changed(pair):
    """Test 6: on an A untouched since, Undo makes A's tree equal to its pre-merge tree (by new commits, never a
    reset); B is untouched. A page the merge wrote changed since: refused whole, nothing written, the page named."""
    a, b, _, _ = pair
    pre_tree = bring_in_apply.tree_hash(a)
    pre_head = _git(a, "rev-parse", "HEAD")
    b_hash = _git_dir_hash(b)
    j = bring_in_apply.apply(a, "bi_test")
    post_head = _git(a, "rev-parse", "HEAD")
    # changed since: refused, nothing written
    page = a / "entities" / "b-page-0.md"
    page.write_text(page.read_text(encoding="utf-8") + "\nAn edit.\n", encoding="utf-8")
    with pytest.raises(bring_in_apply.ApplyRefused) as exc:
        bring_in_apply.undo(a, "bi_test")
    assert exc.value.code == "changed_since" and "b-page-0" in exc.value.changed
    assert _git(a, "rev-parse", "HEAD") == post_head
    _git(a, "checkout", "HEAD", "--", "entities/b-page-0.md")
    out = bring_in_apply.undo(a, "bi_test")
    assert out["state"] == "undone"
    # The joins are taken back too, each by page_join.undo's own reverse commit.
    from api.services import page_join

    joins = j["steps"]["joins"]["joins"]
    assert joins and all(page_join.undone(a, sha) for sha in joins)
    assert bring_in_apply.tree_hash(a) == pre_tree
    assert _git(a, "merge-base", "--is-ancestor", pre_head, "HEAD") == ""   # history only grew
    assert _git(a, "rev-parse", "--verify", "--quiet", "refs/cicada/merged/" + j["bankId"]) == ""
    assert _git_dir_hash(b) == b_hash


def test_whole_undo_is_one_commit_and_every_join_reads_undone(pair):
    """The whole undo of an untouched merge is one exact commit (thousands of joins took 39 minutes one by one): it
    names every commit it takes back, so each join reads as undone in its page's History."""
    from api.services import page_join

    a, _, _, _ = pair
    pre_tree = bring_in_apply.tree_hash(a)
    j = bring_in_apply.apply(a, "bi_test")
    post_head = _git(a, "rev-parse", "HEAD")
    out = bring_in_apply.undo(a, "bi_test")
    assert out["undoneInOne"] is True
    assert _git(a, "rev-list", "--count", f"{post_head}..HEAD") == "1"
    assert bring_in_apply.tree_hash(a) == pre_tree
    for loser, row in j["joins"].items():
        assert page_join.undone(a, row["commit"])
        assert page_join.latest(a, row["winner"]) is None


def test_whole_undo_keeps_an_edit_made_between_joins(pair, monkeypatch):
    """A commit not the merge's touched a file the merge wrote, between two joins: the one-commit undo would put the
    file back over that edit, so the undo goes one commit at a time and the edit stays."""
    from api.services import page_join

    a, _, _, _ = pair
    real = page_join.merge
    seen: list[dict] = []

    def merge(*args, **kw):
        if len(seen) == 1:
            red = a / "_redirects.yaml"
            red.write_text(red.read_text(encoding="utf-8") + "  an-old-name: a-page-of-a\n", encoding="utf-8")
            _git(a, "commit", "-q", "-m", "A redirect from the app", "--", "_redirects.yaml")
        out = real(*args, **kw)
        seen.append({"winner": args[2]})
        return out

    monkeypatch.setattr(page_join, "merge", merge)
    j = bring_in_apply.apply(a, "bi_test")
    assert len(seen) >= 2
    out = bring_in_apply.undo(a, "bi_test")
    assert out["state"] == "undone" and not out.get("undoneInOne")
    assert "an-old-name: a-page-of-a" in (a / "_redirects.yaml").read_text(encoding="utf-8")
    assert all(page_join.undone(a, row["commit"]) for row in j["joins"].values() if row.get("commit"))


def test_the_window_closes_the_doors_but_not_to_the_merge(pair, monkeypatch):
    """During apply the doors answer ``home_merging`` and a guarded writer in another thread is refused; the merge's
    own thread writes. After it, the doors open."""
    a, _, _, _ = pair
    seen = {}
    real = bring_in_apply._step_choices

    def spy(*args, **kw):
        seen["closed"] = home_move.writes_closed()
        seen["code"] = home_move.closed_code()
        seen["text"] = home_move.closed_text()
        seen["mine"] = write_admission.holding()
        box = {}

        def other():
            box["other"] = write_admission.holding()

        t = threading.Thread(target=other)
        t.start()
        t.join()
        seen["other"] = box["other"]
        return real(*args, **kw)

    real_history = bring_in_apply._step_history

    def spy_history(*args, **kw):
        # The joins and the history run with the doors open, Sleep still held.
        seen["joining"] = (home_move.writes_closed(), home_move.sleep_closed(), write_admission.holding())
        return real_history(*args, **kw)

    monkeypatch.setattr(bring_in_apply, "_step_choices", spy)
    monkeypatch.setattr(bring_in_apply, "_step_history", spy_history)
    j = bring_in_apply.apply(a, "bi_test", name="Laptop")
    assert seen.pop("joining") == (False, True, False)
    assert j["windowSeconds"] <= j["applySeconds"]
    assert not home_move.sleep_closed()
    assert seen == {"closed": True, "code": "home_merging", "text": seen["text"], "mine": False, "other": True}
    assert "Laptop" in seen["text"] and "—" not in seen["text"]
    assert not home_move.writes_closed() and not write_admission.holding()


def test_no_model_and_sleep_reads_only_the_unread(pair, monkeypatch):
    """Test 10: no network and no engine module touched in apply; A's next Sleep reads exactly B's unread episodes
    plus the ones B heard further."""
    a, _, facts, p = pair

    def refuse(*a_, **k):
        raise AssertionError("the bring-in opened a connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    loaded = set(sys.modules)
    unread_before = sum(1 for f in (a / "episodes").glob("*.md")
                        if not markdown_parser.parse(f).frontmatter.get("processed"))
    bring_in_apply.apply(a, "bi_test")
    assert not {m for m in set(sys.modules) - loaded if m.split(".")[0] in ("litellm", "anthropic", "openai")}
    unread_after = sum(1 for f in (a / "episodes").glob("*.md")
                       if not markdown_parser.parse(f).frontmatter.get("processed"))
    assert unread_after - unread_before == facts["unread"] + facts["continues"] == p["episodes"]["sleepReads"]


def test_a_stale_plan_or_a_changed_source_is_refused_with_nothing_written(pair):
    a, b, _, _ = pair
    (b / "episodes" / "extra.md").write_text("---\nid: x\n---\nhi\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(b), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(b), "commit", "-qm", "later"], check=True)
    head = _git(a, "rev-parse", "HEAD")
    with pytest.raises(bring_in_apply.ApplyRefused) as exc:
        bring_in_apply.apply(a, "bi_test")
    assert exc.value.code == "sha_mismatch" and _git(a, "rev-parse", "HEAD") == head
    assert bring_in_apply.window() is None


_CRASH_POINTS = [f"{s}:{w}" for s in bring_in_apply.STEPS for w in ("before", "after")] + ["episodes:written",
                                                                                           "pages:written", "choices:written", "joins:one"]


@pytest.mark.parametrize("point", _CRASH_POINTS)
def test_a_crash_at_any_step_ends_pre_or_post_merge(pair, tmp_path, point):
    """Test 7: the process killed at each journal step; the next start finishes it. The tree ends equal to the
    pre-merge tree (taken back) or holds the whole merge (finished), never in between, and the window is closed."""
    a, _, facts, _ = pair
    pre_tree = bring_in_apply.tree_hash(a)
    n_before = len(list((a / "episodes").glob("*.md")))
    env = {**os.environ, "CICADA_BRING_IN_CRASH": point, "PYTHONPATH": str(Path(__file__).resolve().parents[2])}
    code = ("import sys; from pathlib import Path; from api.services import bring_in_apply as m; "
            f"m.apply(Path({str(a)!r}), 'bi_test')")
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=300)
    assert proc.returncode == 137, proc.stderr[-800:]
    assert home_move.sleep_closed()            # Sleep stays held (and the doors closed) until the start finishes it
    bring_in_apply._WCACHE.clear()
    assert bring_in_apply.resume_at_start() in ("finished", "taken_back")
    assert bring_in_apply.window() is None
    j = bring_in_apply.journal("bi_test")
    if j["state"] == "done":
        eps = len(list((a / "episodes").glob("*.md")))
        assert eps == n_before + facts["new"] + facts["diverged"]
        assert _git(a, "status", "--porcelain") == ""
        assert _git(a, "log", "-1", "--format=%s").startswith("Brought in ")
    else:
        assert bring_in_apply.tree_hash(a) == pre_tree


def test_every_join_and_the_history_write_under_admission(pair, monkeypatch):
    """Orchestrator condition 1: with the doors open again, each join and the history's fetch and commit run inside
    ``write_admission`` (a shared hold), like any writer of the home; none runs inside the merge's own closed window."""
    from api.services import git_service, page_join

    a, _, _, p = pair
    seen = {"join": [], "history": []}
    real_merge, real_git = page_join.merge, git_service.run_git_write_sync

    def merge(*args, **kw):
        seen["join"].append((write_admission.holders(a), bring_in_apply.mine()))
        return real_merge(*args, **kw)

    def git(path, *args):
        if args and args[0] in ("fetch", "commit"):
            seen["history"].append((args[0], write_admission.holders(a), bring_in_apply.mine()))
        return real_git(path, *args)

    monkeypatch.setattr(page_join, "merge", merge)
    monkeypatch.setattr(git_service, "run_git_write_sync", git)
    bring_in_apply.apply(a, "bi_test")
    assert len(seen["join"]) == p["pages"]["ticked"]
    assert all(h >= 1 and not mine for h, mine in seen["join"])
    assert [x[0] for x in seen["history"]] == ["fetch", "commit"]
    assert all(h >= 1 and not mine for _, h, mine in seen["history"])


def test_sleep_cannot_start_until_the_last_join_even_across_a_restart(pair):
    """Orchestrator condition 2: killed after the first join, the next start finds Sleep held (both start paths ask
    ``home_move.sleep_closed``) while the doors are open; finishing the joins at start is what lets Sleep run."""
    import inspect

    from api.routers import sleep as sleep_router
    from api.services import sleep_cycle

    assert "home_move.sleep_closed()" in inspect.getsource(sleep_cycle.run)
    assert "home_move.sleep_closed()" in inspect.getsource(sleep_router)
    a, _, _, p = pair
    env = {**os.environ, "CICADA_BRING_IN_CRASH": "joins:one", "PYTHONPATH": str(Path(__file__).resolve().parents[2])}
    code = f"from pathlib import Path; from api.services import bring_in_apply as m; m.apply(Path({str(a)!r}), 'bi_test')"
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, timeout=300)
    assert proc.returncode == 137, proc.stderr[-800:]
    bring_in_apply._WCACHE.clear()
    j = bring_in_apply.journal("bi_test")
    assert len(j["joins"]) == 1 < p["pages"]["ticked"]
    assert home_move.sleep_closed() and not home_move.writes_closed()   # the doors open, Sleep held
    assert bring_in_apply.window()["phase"] == bring_in_apply.JOINING
    assert bring_in_apply.resume_at_start() == "finished"
    j = bring_in_apply.journal("bi_test")
    assert j["state"] == "done" and j["steps"]["joins"]["joined"] == p["pages"]["ticked"]
    assert not home_move.sleep_closed()
