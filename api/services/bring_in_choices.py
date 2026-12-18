"""The second home's own things, brought in with its pages (G132 slice "bring-in" 6, ruling 109): open questions, backlog
items, reminders, uploaded pictures, looks, site captures and maps, groups of saves, what is already saved, and the
person's preferences.

Each kind goes in through its own store's ``carry_in`` (one writer per store); this module decides only where a thing
lands and re-points the ids it names. It runs inside ``bring_in_apply``'s ``choices`` step: the doors are closed, the
commit is the step's, with the ``Cicada-Merge`` trailer.

**Where a thing lands.** A picture and a look go to the page's import id: a join moves both (``entity_picture``,
``design_refs.repoint``), and undoing that join moves them back. Backlog items, reminders, captures, groups' saves and
questions go to the page the ticks end on, since a join moves none of those.

**An answer is not a thing to carry.** A question the person answered is gone from the inbox; what they said is a claim on
its page and an episode, and both came over already. What Sleep settled (``inbox/settled``) and closed decisions
(``inbox/decided``) stay in the kept history: their undo reads a commit of the other home's line.

**Cut short.** :func:`begin` remembers what was already uncommitted; :func:`clear` puts everything else back, so a
re-run starts clean and an abort leaves nothing.

**Taken back later.** A whole undo is refused when a page the merge wrote changed since. A shared file (the saved-links
index, the groups, a site's map, the kept-apart pairs) changes in daily use and must not block it: :func:`take_back`
removes only what the merge added and keeps what came after. Logs carry kinds and counts, never a title or text.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import yaml
from loguru import logger

from api.services import osproc, private_store

#: What the ``choices`` step may write. Nothing else does while the doors are closed.
GRAPH_EDGES = "graph_edges.yaml"
PENDING = "pending_entities.jsonl"
ROOTS = (GRAPH_EDGES, PENDING, "backlog", "reminders", "design", "assets", "captures", "groups", "inbox", "sources", "entities",
         "_preferences.md", "_merge_rejected.yaml", "_redirects.yaml")
BEFORE_DIR = "choices-before"
DIRTY_KEY = "choicesDirty"
URL_INDEX = "sources/url_index.json"
PREFERENCES = "_preferences.md"
#: Frontmatter words of a question that are never a page's id, even when they read like one.
_PLAIN_KEYS = frozenset({"kind", "status", "required_input", "predicate", "canonical_predicate", "uncertainty_type",
                         "asks", "trigger", "title", "question", "label", "hint", "type", "entity_name", "why"})


# ------------------------------------------------------------------------------------------------- a step cut short

def _dirty(a: Path) -> dict[str, str]:
    out = subprocess.run(["git", "-C", str(a), "status", "--porcelain", "-z", "-uall", "--no-renames", "--", *ROOTS],
                         capture_output=True)
    return {rec[3:]: rec[:2] for rec in out.stdout.decode("utf-8", "replace").split("\0") if len(rec) > 3}


def begin(a: Path, j: dict) -> None:
    """Remember what was uncommitted before the step wrote anything (the caller saves the journal)."""
    if DIRTY_KEY in j or not (a / ".git").exists():
        return
    keep = Path(j["folder"]) / BEFORE_DIR
    held = []
    with private_store.raw("keeps a byte copy of what a step cut short could leave half written"):
        for rel in _dirty(a):
            if (a / rel).is_file():
                (keep / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(a / rel, keep / rel)
            held.append(rel)
    j[DIRTY_KEY] = held


def clear(a: Path, j: dict) -> None:
    """Put back what a step cut short left uncommitted: a file it made goes, one it changed is as it was."""
    from api.services import git_service

    if DIRTY_KEY not in j or not (a / ".git").exists():
        return
    held, keep = set(j[DIRTY_KEY]), Path(j["folder"]) / BEFORE_DIR
    for rel, status in _dirty(a).items():
        if rel in held:
            if (keep / rel).is_file():
                with private_store.raw("puts a kept byte copy back"):
                    shutil.copy2(keep / rel, a / rel)
        elif status == "??":
            (a / rel).unlink(missing_ok=True)
        else:
            git_service.run_git_write_sync(a, "checkout", "HEAD", "--", rel)


def tidy(folder: Path) -> None:
    osproc.rmtree(Path(folder) / BEFORE_DIR)


# -------------------------------------------------------------------------------------------------------- carrying

class _Carry:
    def __init__(self, a: Path, b: Path, plan: dict, bank_id: str, j: dict):
        from api.services import bring_in_apply, delete_tombstone

        self.a, self.b, self.bank_id = a, b, bank_id
        self.imported = {r["b"]: r["import_id"] for r in plan["pages"]["rows"] if r.get("import_id")}
        ticks = j.get("ticks")
        self.final = {}
        for row in plan["pages"]["rows"]:
            if row.get("import_id"):
                into = ticks.get(row["b"], row.get("join_into")) if ticks is not None else row.get("join_into")
                self.final[row["b"]] = into or row["import_id"]
        episodes, tokens = bring_in_apply._ep_map(j), bring_in_apply._tokens(j)   # noqa: SLF001 - one merge, two modules
        reminted = plan["claims"]["reminted"]
        self.at_import = bring_in_apply._Maps(bank_id, episodes, self.imported, reminted, tokens)   # noqa: SLF001
        self.at_final = bring_in_apply._Maps(bank_id, episodes, self.final, reminted, tokens)       # noqa: SLF001
        self.tomb = delete_tombstone.index(a)
        self.paths: list[str] = []
        self.counts: dict[str, int] = {}

    def clean(self, v):
        """Free text as every writer here keeps it: secrets scrubbed, a deleted topic masked. A string with no space is
        an id, a hash or a link, which the other home's writer already cleaned, and is left as it is."""
        from api.services import delete_tombstone, episode_scrub

        if isinstance(v, list):
            return [self.clean(x) for x in v]
        if isinstance(v, dict):
            return {k: self.clean(x) for k, x in v.items()}
        if not isinstance(v, str) or " " not in v:
            return v
        text, _ = episode_scrub.scrub(v)
        return delete_tombstone.mask_text(text, self.tomb)[0] if self.tomb is not None else text

    def words(self, text: str, maps=None) -> str:
        """Free text with the ids it names re-pointed (once: an id here may read like another id there)."""
        return self.clean((maps or self.at_final).text(str(text or "")))

    def record(self, fm: dict, body: str, maps) -> tuple[dict, str]:
        """A frontmatter record: page ids under the keys that hold one, the ids in its text, its words cleaned."""
        return self.clean(maps.value(fm)), self.words(body, maps)

    def note(self, kind: str, paths: list[str], n: int | None = None) -> None:
        if paths:
            self.paths += paths
            self.counts[kind] = self.counts.get(kind, 0) + (len(paths) if n is None else n)


def carry(a: Path, b: Path, plan: dict, bank_id: str, j: dict) -> tuple[dict[str, int], list[str]]:
    """Every kind, once. ``(counts by kind, memory-relative paths written)``."""
    c = _Carry(Path(a), Path(b), plan, bank_id, j)
    looks = _looks(c)
    for kind in (_relationships, _held_names, _pictures, _backlog, _reminders, _captures, _saved_index, _questions, _preferences):
        kind(c)
    _groups(c, looks)
    logger.info(f"bring_in: carried {c.counts}")
    return c.counts, list(dict.fromkeys(c.paths))


def _relationships(c: _Carry) -> None:
    """The graph's relationships are only in this file: without them the pages would come in unconnected."""
    from api.services import entity_merge, markdown_parser

    path = c.b / GRAPH_EDGES
    if not path.is_file():
        return
    rows = []
    for row in (markdown_parser.load_yaml(private_store.read_text(path)) or {}).get("edges") or []:
        ends = [c.final.get(row.get(end)) for end in ("source", "target")] if isinstance(row, dict) else [None]
        if all(ends):
            rows.append({**c.at_final.value(row), "source": ends[0], "target": ends[1]})
    if n := entity_merge.carry_in_edges(c.a, rows):
        c.note("relationships", [GRAPH_EDGES], n)


def _held_names(c: _Carry) -> None:
    """What was said of a name heard once, waiting for its page. A held claim's id is minted again: it is on no page,
    so the plan never compared it with the ones here."""
    from api.services import bring_in, bring_in_apply, pending_store

    texts, counts = bring_in_apply._Texts(c.a, c.b), {k: 0 for k in ("same", "moved", "reasoning", "broken_in_b")}   # noqa: SLF001
    lines = []
    for entry in pending_store.load(c.b):
        raw = entry.to_dict()
        held = raw.pop("held_claims", None) or []
        out = c.clean(c.at_final.value(raw))
        if held:
            out["held_claims"] = []
            for claim in held:
                row = json.loads(bring_in_apply._claim_line(json.dumps(claim), c.at_final, texts, counts))   # noqa: SLF001
                out["held_claims"].append({**row, "id": bring_in._remint(str(claim.get("id") or ""), c.bank_id)})   # noqa: SLF001
        lines.append(pending_store.PendingEntity.from_dict(out))
    if lines:
        c.note("held", [PENDING], pending_store.carry_in(c.a, lines))


def _pictures(c: _Carry) -> None:
    from api.services import entity_picture, markdown_parser

    folder = c.b.joinpath(*entity_picture.PICTURES_DIR)
    for old in sorted({p.stem for p in private_store.paths(folder, "*")} & set(c.imported)) if folder.is_dir() else []:
        path, new = c.b / "entities" / f"{old}.md", c.imported[old]
        fm = markdown_parser.parse(path, ledger=False).frontmatter or {}
        if fm.get("picture") and (rel := entity_picture.carry_in(c.a, c.b, old, new, fm)):
            c.note("pictures", [rel])


def _looks(c: _Carry) -> dict[str, str]:
    from api.services import design_refs

    ids, paths = design_refs.carry_in(c.a, c.b, lambda fm, body: c.record(fm, body, c.at_import))
    new = {i for i in ids.values() if f"{design_refs.DESIGN_DIR}/{i}.md" in paths}
    if paths:
        refs = design_refs.list_refs(c.a)
        for page in sorted({r.entity for r in refs if r.id in new and r.entity}):
            if (rel := design_refs.sync_page(c.a, page, refs)) is not None:
                paths.append(rel)
        paths += design_refs.sync_techniques(c.a, refs)
    c.note("design", paths, len(new))
    return ids


def _backlog(c: _Carry) -> None:
    from api.services import backlog

    root = c.b / backlog.BACKLOG_DIR
    for folder in [p for p in private_store.paths(root, "*") if p.is_dir()]:
        project = c.final.get(folder.name)
        if project is None:
            continue
        items = [i for p in private_store.paths(folder, "*.md") if backlog.ID_RE.match(p.stem) and (i := backlog._read(p, folder.name))]   # noqa: SLF001
        for item in sorted(items, key=lambda i: (int(backlog.ID_RE.match(i.id).group(2)), i.id)):
            item.title, item.description = c.words(item.title), c.words(item.description)
            for note in item.notes:
                note.text = c.words(note.text)
            item.links = [{**link, "ref": c.final.get(link.get("ref"), link.get("ref"))}
                          if link.get("kind") == "entity" else link for link in item.links]
            item.extra = {**c.at_final.value(item.extra), "merged_from": f"{c.bank_id}/{folder.name}/{item.id}"}
            c.note("backlog", [backlog.carry_in(c.a, project, item)])


def _reminders(c: _Carry) -> None:
    from api.services import reminders

    for item in sorted(reminders.list_items(c.b), key=lambda r: int(r.id[1:])):
        item.what, item.quote = c.words(item.what), c.words(item.quote)
        if rel := reminders.carry_in(c.a, item):
            c.note("reminders", [rel])


def _captures(c: _Carry) -> None:
    from api.services import site_captures, site_map

    root = c.b / site_captures.CAPTURES_DIR
    for folder in [p for p in private_store.paths(root, "*") if p.is_dir()]:
        page = c.final.get(folder.name)
        if page is not None:
            paths = site_captures.carry_in(c.a, c.b, folder.name, page, lambda fm, body: c.record(fm, body, c.at_final))
            c.note("captures", paths, sum(p.endswith(".md") for p in paths))
    for path in private_store.paths(c.b.joinpath(*site_map.DIR), "*.md"):
        if rel := site_map.carry_in(c.a, c.b, path.stem, lambda smap: c.record(smap, "", c.at_final)[0]):
            c.note("captures", [rel], 0)


def _groups(c: _Carry, looks: dict[str, str]) -> None:
    from api.services import saved_groups

    c.note("groups", saved_groups.carry_in(c.a, c.b, {**c.final, **looks}))


def _saved_index(c: _Carry) -> None:
    """What is already saved: without its row, saving the same link again here would make a second page."""
    from api.services import media_ingestor

    theirs, mine = media_ingestor.load_url_index(c.b), media_ingestor.load_url_index(c.a)
    added = {}
    for key, row in theirs.items():
        page = c.final.get(row.get("media_entity_id")) if isinstance(row, dict) else None
        if key not in mine and page is not None:
            added[key] = {**row, "media_entity_id": page}
    if added:
        media_ingestor.save_url_index(c.a, {**mine, **added})
        c.note("sources", [URL_INDEX])


def _questions(c: _Carry) -> None:
    from api.services import inbox_generator, markdown_parser

    renamed = {k: v for k, v in c.final.items() if k != v}

    def ids(v, key=None):
        if isinstance(v, str):
            return renamed[v] if v in renamed and key not in _PLAIN_KEYS else c.at_final.text(v)
        if isinstance(v, list):
            return [ids(x, key) for x in v]
        return {renamed.get(k, k): ids(x, k) for k, x in v.items()} if isinstance(v, dict) else v

    questions = []
    for path in private_store.paths(c.b / "inbox", "inbox-*.md"):
        try:
            parsed = markdown_parser.parse(path, ledger=False)
        except Exception as exc:  # noqa: BLE001 - one unreadable question never stops the rest
            logger.debug(f"bring_in: a question could not be read ({type(exc).__name__})")
            continue
        raw = dict(parsed.frontmatter or {})
        if str(raw.get("status") or "pending") not in ("pending", "deferred"):
            continue
        subject, other = raw.get("entity_id"), raw.get("merge_target_hint")
        if subject and subject not in c.final and (c.b / "entities" / f"{subject}.md").exists():
            continue        # its page was left out
        if subject and other and c.final.get(subject, subject) == c.final.get(other, other):
            continue        # "are these two the same?": the ticks answered it
        questions.append((c.clean(ids(raw)), c.words(parsed.body)))
    if questions:
        c.note("inbox", inbox_generator.carry_in(c.a, questions))


def _preferences(c: _Carry) -> None:
    """The person's own block: the lines this memory does not say yet, after the ones it does."""
    source, target = c.b / PREFERENCES, c.a / PREFERENCES
    if not source.is_file():
        return
    mine = target.read_text(encoding="utf-8") if target.is_file() else ""
    have = {ln.strip() for ln in mine.splitlines()}
    new = [ln for ln in c.words(private_store.read_text(source)).splitlines() if ln.strip() and ln.strip() not in have]
    if new:
        target.write_text(mine.rstrip("\n") + "\n\n" + "\n".join(new) + "\n" if mine.strip() else "\n".join(new) + "\n",
                          encoding="utf-8")
        c.note("preferences", [PREFERENCES])


# ------------------------------------------------------------------------------------------------------ taken back

def is_shared(rel: str) -> bool:
    """A file daily use writes too: a change since the merge never blocks the undo, :func:`take_back` handles it."""
    return (rel in (URL_INDEX, PREFERENCES, GRAPH_EDGES, PENDING, "_merge_rejected.yaml", "_redirects.yaml")
            or rel.startswith(("groups/", "captures/_sites/", "design/techniques/", "reminders/", "inbox/inbox-")))


def is_choice(rel: str) -> bool:
    """A file :func:`take_back` knows how to take the merge out of (a look included)."""
    return is_shared(rel) or rel.startswith("design/")


def blocks(rel: str, now: bytes | None, after: bytes | None) -> bool:
    """Whether a change to ``rel`` since the merge (``after`` to ``now``) is the person's own work, which an undo must
    not take: a page, a backlog item. Not a shared file, and not a look whose only news is the reading Sleep gave it."""
    if now == after or is_shared(rel):
        return False
    if rel.startswith("design/") and now is not None and after is not None:
        return _look(now) != _look(after)
    return True


def _look(raw: bytes) -> tuple[dict, str]:
    from api.services import design_refs, markdown_parser

    head, body = markdown_parser.split_frontmatter(raw.decode("utf-8")) or ("", "")
    fm = yaml.safe_load(head) or {}
    return {k: v for k, v in fm.items() if k != "reading"}, design_refs._section(body, design_refs.LIKED_HEAD)   # noqa: SLF001


def _subtract(now, after, before):
    """``now`` without what ``before -> after`` added, with what it took out put back; anything newer stays."""
    if isinstance(now, dict) and isinstance(after, dict):
        before = before if isinstance(before, dict) else {}
        out = {}
        for key, value in now.items():
            if key not in after or after[key] == before.get(key, _NONE):
                out[key] = value
            elif value == after[key]:
                if key in before:
                    out[key] = before[key]
            elif isinstance(value, (dict, list)):
                out[key] = _subtract(value, after[key], before.get(key))
            else:
                out[key] = value
        for key, value in before.items():
            if key not in after and key not in now:
                out[key] = value
        return out
    if isinstance(now, list) and isinstance(after, list):
        # By each row's own text, counted: a graph's edges are tens of thousands of rows.
        was, came, here = (Counter(_row(x) for x in side) for side in (before or [], after, now))
        added, gone, out = came - was, was - came - here, []
        for x in now:
            if added[_row(x)] > 0:
                added[_row(x)] -= 1
            else:
                out.append(x)
        return out + [x for x in before or [] if gone[_row(x)] > 0]
    return now


_NONE = object()


def _row(x) -> str:
    return json.dumps(x, sort_keys=True, default=str)


def take_back(rel: str, now: bytes | None, after: bytes | None, before: bytes | None) -> bytes | None:
    """A shared file with the merge's own part out of it (``None``: the file goes). ``before`` and ``after``: the file
    around the merge; ``now``: as it is. Raises ``ValueError`` when a side cannot be read."""
    from api.services import markdown_parser

    if now == after or now is None:
        return before if now is not None else None
    if rel.startswith(("inbox/", "reminders/", "design/")) and not rel.startswith("design/techniques/"):
        return before           # the merge brought it whole: a question re-worded since, a reminder ticked, a look read
    if rel.startswith("design/techniques/"):
        return now              # rendered from the looks: written again by the caller once they are back
    text = {"now": now, "after": after or b"", "before": before or b""}
    text = {k: v.decode("utf-8") for k, v in text.items()}
    if rel.endswith((".jsonl", PREFERENCES)):
        added, gone = (_added_lines(text[x], text[y]) for x, y in (("after", "before"), ("before", "after")))
        kept = []
        for line in text["now"].splitlines(keepends=True):
            if added.get(line.rstrip("\r\n"), 0) > 0:
                added[line.rstrip("\r\n")] -= 1
            else:
                kept.append(line)
        if not any(added.values()):     # a line the merge wrote over (a name heard again) is as it was
            kept += [line + "\n" for line in gone]
        return "".join(kept).encode("utf-8")
    if rel.endswith(".json"):
        out = _subtract(*(json.loads(text[k] or "{}") for k in ("now", "after", "before")))
        return json.dumps(out, indent=2, ensure_ascii=False).encode("utf-8")
    if rel.endswith(".yaml"):
        out = _subtract(*(markdown_parser.load_yaml(text[k]) or {} for k in ("now", "after", "before")))
        head = "".join(ln for ln in text["now"].splitlines(keepends=True) if ln.startswith("#"))
        dumped = yaml.dump(out, Dumper=markdown_parser._SAFE_DUMPER, allow_unicode=True, sort_keys=False)   # noqa: SLF001
        return (head + dumped).encode("utf-8")
    if rel.startswith("captures/_sites/"):
        return _take_back_map(text)
    raise ValueError(rel)


def _added_lines(after: str, before: str) -> dict[str, int]:
    count: dict[str, int] = {}
    for line in after.splitlines():
        count[line] = count.get(line, 0) + 1
    for line in before.splitlines():
        if count.get(line):
            count[line] -= 1
    return {k: v for k, v in count.items() if v and k.strip()}


def _take_back_map(text: dict[str, str]) -> bytes | None:
    """A site's map: the pages and visits only the merge listed go, unless a visit here has seen the page since."""
    from api.services import markdown_parser, site_map

    def read(raw: str) -> dict:
        parts = markdown_parser.split_frontmatter(raw) if raw else None
        fm = (yaml.safe_load(parts[0]) if parts else None) or {}
        return {**fm, "pages": list(fm.get("pages") or []), "visits": list(fm.get("visits") or [])}

    now, after, before = (read(text[k]) for k in ("now", "after", "before"))
    known = {p["url"] for p in before["pages"]}
    came = {p["url"]: p for p in after["pages"] if p["url"] not in known}
    visits = [v for v in after["visits"] if v not in before["visits"]]
    now["pages"] = [p for p in now["pages"] if came.get(p["url"]) != p]
    now["visits"] = [v for v in now["visits"] if v not in visits]
    if not now["pages"] and not now["visits"]:
        return None
    head = yaml.safe_dump(now, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{head}\n---\n\n{site_map.body(now)}".encode("utf-8")
