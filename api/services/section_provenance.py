"""G118 item links: compact scalars in frontmatter, exact identity on read.

No I/O, engine, indexes, claim IDs or stored quotes. The server owns item
parsing and Unicode code-point ranges. Normalization is lookup only; an exact
text guard is mandatory. Unsupported schemas fail closed and survive writes.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
from collections import Counter
from dataclasses import dataclass, replace

from api.services import entity_body, evidence, fact_policy
from api.services.claims import Evidence

FIELD = 'section_provenance'
INPUTS = '_section_inputs'  # transient, never serialized into a page
#: Transient, never serialized: ``{a Key Fact the writer did not add or dropped: the text that already says it in full}``
#: (`fact_fold`). Its source rows move onto the holder, as an `extends` fold's do.
FOLDS = fact_policy.FOLDS_KEY


def _holds(text: str, holder: str) -> bool:
    """``text`` is the fact a fold named as the holder, or says it word for word and then more (an `extends` fold took
    the holder's place in the same write)."""
    return text == holder or fact_policy.extends(text, holder)
TITLES = {'summary': 'Summary', 'article': 'Article', 'key_facts': 'Key Facts', 'history': 'History',
          'links': 'Links', 'open_questions': 'Open Questions'}
_CODES = {'user': 'u', 'assistant': 'a', 'page': 'p', 'reasoning': 'r', 'speaker': 's', 'media': 'm'}
_KINDS = {v: k for k, v in _CODES.items()}
_HASH = re.compile(r'[0-9a-f]{12}')
_DOC = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,199}')
_ROW = re.compile(r'(s\d+):(-?\d+):(-?\d+):([uaprsm])')
_SOURCE_KEY = re.compile(r's\d+')
_HEADING = re.compile(r'^##\s+(.+?)\s*$')
_FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
_BULLET = re.compile(r'^[-*+]\s+')


@dataclass(frozen=True)
class Item:
    key: str
    text_hash: str
    text: str
    ranges: tuple[tuple[int, int], ...]
    ambiguous: bool = False


def _item(text: str, ranges: tuple) -> Item:
    return Item(evidence.body_hash(entity_body._normalize_fact(text)), evidence.body_hash(text), text, ranges)


def _fragments(body: str) -> tuple[dict, str | None, bool]:
    """Raw sections, actual last heading, and whether any code fence is still open.

    Closed claim contents are excluded regardless of their YAML validity.
    """
    fragments: dict[str, list[list[tuple[int, str, bool]]]] = {}
    title = None
    lines = None
    fence = None
    claims = False
    offset = 0
    for raw in (body or '').splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        marker = _FENCE.match(line)
        was_fenced = fence is not None
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
                if claims:
                    claims = False
                    lines = None
                    offset += len(raw)
                    continue
        elif marker:
            fence = marker[1]
            claims = marker[2].strip() == 'claims'
        if claims:
            offset += len(raw)
            continue
        heading = _HEADING.match(line) if not was_fenced and not marker else None
        if heading:
            title = next((k for k, t in TITLES.items() if t == heading[1]), None)
            lines = None
        elif title:
            if lines is None:
                lines = []
                fragments.setdefault(title, []).append(lines)
            lines.append((offset, raw, was_fenced or marker is not None))
        offset += len(raw)

    return fragments, title, fence is not None


#: The page texts cut so far inside :func:`shared_scans`, each once.
_SCANS: contextvars.ContextVar[dict | None] = contextvars.ContextVar('section_scans', default=None)


@contextlib.contextmanager
def shared_scans():
    """Within the block :func:`scan` cuts the same text once (a write of one page asked nine times). Yields the memo: the
    caller empties it between pages, so it never holds more than one page's texts."""
    token = _SCANS.set({})
    try:
        yield _SCANS.get()
    finally:
        _SCANS.reset(token)


def scan(body: str) -> dict[str, list[Item]]:
    """:func:`_scan`, once per text inside :func:`shared_scans`; the caller's own lists of frozen items."""
    memo = _SCANS.get()
    if memo is None:
        return _scan(body)
    if body not in memo:
        memo[body] = _scan(body)
    return {section: list(items) for section, items in memo[body].items()}


def _scan(body: str) -> dict[str, list[Item]]:
    """Canonical sections, duplicate headings accumulated; fences are not headings.

    Summary is one item. A top-level bullet and its indented continuation
    form one item. Claims never enter fingerprints; offsets index RAW body.
    """
    fragments, _, _ = _fragments(body)

    result = {}
    for key, chunks in fragments.items():
        items = []
        if key == 'summary':
            texts, ranges = [], []
            for chunk in chunks:
                raw = ''.join(row[1] for row in chunk)
                text = raw.strip()
                if text:
                    start = chunk[0][0] + len(raw) - len(raw.lstrip())
                    texts.append(text)
                    ranges.append((start, start + len(text)))
            if texts:
                items.append(_item('\n'.join(texts), tuple(ranges)))
        elif key == 'article':
            # The article (`entity_article`): each paragraph is one item — a run of non-blank lines that are not a
            # `### ` title — the same row the app draws for it, so a line finds its paragraph's sources.
            for chunk in chunks:
                run = []
                for row in chunk + [(None, '', False)]:
                    if row[1].strip() and not row[2] and not row[1].lstrip().startswith('#'):
                        run.append(row)
                        continue
                    if run:
                        raw = ''.join(r[1] for r in run)
                        text = raw.strip()
                        start = run[0][0] + len(raw) - len(raw.lstrip())
                        items.append(_item(text, ((start, start + len(text)),)))
                        run = []
        else:
            for chunk in chunks:
                current = []
                def finish():
                    if current:
                        first = current[0]
                        raw = ''.join(row[1] for row in current)
                        prefix = _BULLET.match(first[1]).end()
                        text = raw[prefix:].rstrip()
                        if text:
                            start = first[0] + prefix
                            items.append(_item(text, ((start, start + len(text)),)))
                        current.clear()
                for row in chunk:
                    if not row[2] and _BULLET.match(row[1]):
                        finish()
                        current.append(row)
                    elif current and (row[1].startswith((' ', '\t')) or not row[1].strip()):
                        current.append(row)
                    else:
                        finish()
                finish()
        counts = Counter(item.key for item in items)
        result[key] = [replace(item, ambiguous=counts[item.key] > 1) for item in items]
    return result


def unavailable_section(body: str) -> str | None:
    _, title, open_fence = _fragments(body)
    return title if open_fence else None


def unavailable_sections(body: str, stored_sections=()) -> set[str]:
    """An open code fence hides its own section and possibly stored later ones.

    The opening can be under a custom heading or before all headings, so a
    missing canonical opening title does not mean the rest of the page is readable.
    """
    fragments, title, open_fence = _fragments(body)
    if not open_fence:
        return set()
    return ({title} if title else set()) | (set(stored_sections) - fragments.keys())


def _refuse_left_out(raw) -> None:
    """A lean ``bank_index`` header's stand-in (the test suite's ``markdown_parser.LEAN_GUARD``) is never "no record"."""
    from api.services.markdown_parser import LEFT_OUT

    if raw is LEFT_OUT:
        LEFT_OUT._refuse()


def decode(raw) -> dict | None:
    """Decode schema 1, rejecting malformed coordinates, unsafe IDs and kinds.

    Scalars use `guard s0:start:end:kind ...`; source scalars use `id hash`.
    Unknown top-level fields are allowed and preserved by refresh.
    """
    _refuse_left_out(raw)
    if not isinstance(raw, dict) or type(raw.get('v')) is not int or raw['v'] != 1:
        return None
    try:
        sources = {}
        for key, value in raw['sources'].items():
            if not re.fullmatch(r's\d+', key) or not isinstance(value, str):
                return None
            doc, hash_ = value.split()
            if not _DOC.fullmatch(doc) or not _HASH.fullmatch(hash_):
                return None
            sources[key] = (doc, hash_)
        result = {}
        for section, items in raw['sections'].items():
            if section not in TITLES or not isinstance(items, dict):
                return None
            result[section] = {}
            for key, value in items.items():
                if not isinstance(key, str) or not _HASH.fullmatch(key) or not isinstance(value, str):
                    return None
                guard, *tokens = value.split()
                if not _HASH.fullmatch(guard) or not tokens:
                    return None
                rows = []
                for token in tokens:
                    row = _ROW.fullmatch(token)
                    if not row or row[1] not in sources:
                        return None
                    start, end, kind = int(row[2]), int(row[3]), _KINDS[row[4]]
                    if not ((kind == 'reasoning' and start == end == -1) or
                            (kind != 'reasoning' and 0 <= start < end)):
                        return None
                    doc, hash_ = sources[row[1]]
                    ev = Evidence(episode=doc, hash=hash_, start=start, end=end, kind=kind)
                    if ev not in rows:
                        rows.append(ev)
                result[section][key] = (guard, rows)
        return result
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def _previous_keys(previous) -> dict:
    """``{(doc, hash): key}`` of a stored record's source table, for :func:`encode` to keep; empty when unreadable."""
    _refuse_left_out(previous)
    table = previous.get('sources') if isinstance(previous, dict) else None
    keys = {}
    if isinstance(table, dict):
        for key, value in table.items():
            if isinstance(key, str) and _SOURCE_KEY.fullmatch(key) and isinstance(value, str):
                doc, _, hash_ = value.partition(' ')
                keys.setdefault((doc, hash_), key)
    return keys


def encode(records: dict, previous=None) -> dict:
    """The stored form of ``records``. ``previous`` (the record this one replaces, as stored): a source still cited keeps
    its key there; a new source takes a key no longer cited (lowest first: a revised conversation's new body takes its
    old body's key, so its rows read as before), then the next number. One fact added or dropped thus rewrites its own
    rows, not every row after it (a page of 340 sources renumbered 190 of them for 4 new, 2026-12-07). The source table
    is in key order. Readers resolve keys through the table only (:func:`decode`), so the numbers carry no meaning."""
    pairs: list = []
    for items in records.values():
        for _guard, evs in items.values():
            for ev in evs:
                if (ev.episode, ev.hash) not in pairs:
                    pairs.append((ev.episode, ev.hash))
    in_use = set(pairs)
    kept = {pair: key for pair, key in _previous_keys(previous).items() if pair in in_use}
    held = {int(key[1:]) for key in _previous_keys(previous).values()}
    free = sorted(held - {int(key[1:]) for key in kept.values()})
    next_n = max(held) + 1 if held else 0
    source_keys = dict(kept)
    for pair in pairs:
        if pair not in source_keys:
            if free:
                source_keys[pair] = f's{free.pop(0)}'
            else:
                source_keys[pair] = f's{next_n}'
                next_n += 1
    sections = {}
    for section, items in records.items():
        stored = {}
        for key, (guard, evs) in items.items():
            tokens = []
            for ev in evs:
                token = f'{source_keys[(ev.episode, ev.hash)]}:{ev.start}:{ev.end}:{_CODES[ev.kind]}'
                if token not in tokens:
                    tokens.append(token)
            if tokens:
                stored[key] = ' '.join([guard, *tokens])
        if stored:
            sections[section] = stored
    sources = {skey: f'{pair[0]} {pair[1]}'
               for pair, skey in sorted(source_keys.items(), key=lambda kv: int(kv[1][1:]))}
    return {'v': 1, 'sources': sources, 'sections': sections}


def matched(frontmatter: dict, body: str) -> dict:
    records = decode(frontmatter.get(FIELD)) or {}
    unavailable = unavailable_section(body)
    return {section: {item.key: records[section][item.key] for item in items
                      if not item.ambiguous and item.key in records.get(section, {})
                      and records[section][item.key][0] == item.text_hash}
            for section, items in scan(body).items() if section in records and section != unavailable}


def attach(entity: dict, episode_id: str, body: str) -> None:
    """Stage 1a-i: link each existing output item to its source, no prompt/call.

    Do not trust model-supplied private fields. Reasoning records inference,
    never an exact quotation, even when the prose resembles the conversation.
    """
    records = []
    ev = evidence.reasoning(episode_id, hash=evidence.body_hash(body)).to_dict()
    for field in ('summary', 'description', 'key_facts'):
        values = entity.get(field) or []
        if field == 'key_facts':
            if not isinstance(values, list):
                continue
        else:
            values = [values]
        for value in values:
            if isinstance(value, str) and value.strip():
                records.append({'field': field, 'text': value.strip(), 'evidence': [dict(ev)]})
    entity[INPUTS] = records


def merge_selected(base: dict, incoming: dict, selected: dict, *, split: bool = False) -> list[dict]:
    """Union source rows for exact selected text, including summary-to-fact carry.

    One record per (field, text), one copy per evidence row. A description
    copied to Summary cannot multiply the carry on the next Stage-2 merge.

    ``split`` (G104 slice 2, 2026-11-04): a selected Key Fact with no row of its own that is a contiguous part of an
    input summary or description — a sentence the merge cut off a summary that lost (`entity_resolver`) — carries
    that summary's rows. Only where every selected text is new (Stage 2's merge of two extractions); a page's own
    writer never passes it, so a fact already on a page is never recertified this way.
    """
    by_text = {}
    orientations = {}
    for record in base.get(INPUTS, []) + incoming.get(INPUTS, []):
        rows = by_text.setdefault(record['text'], {})
        for ev in record['evidence']:
            rows.setdefault(tuple(sorted(ev.items())), ev)
        if split and record.get('field') in ('summary', 'description'):
            key = entity_body._normalize_fact(record['text'])
            for ev in record['evidence']:
                orientations.setdefault(key, {}).setdefault(tuple(sorted(ev.items())), ev)
    extended = fact_policy.Extended(by_text)
    records = {}
    for field in ('summary', 'description', 'key_facts'):
        values = selected.get(field) or []
        if field != 'key_facts':
            values = [values]
        elif not isinstance(values, list):
            continue
        for value in values:
            if isinstance(value, str):
                text = value.strip()
                rows = dict(by_text.get(text) or {})
                if field == 'key_facts':
                    # A fact folded into this one (`fact_policy.extends`) brings its source rows with it.
                    for other in extended.by(text):
                        if other != text:
                            for key, ev in by_text[other].items():
                                rows.setdefault(key, ev)
                    # ... and so does a fact the judge found this one already says (`fact_fold`).
                    for other, holder in (incoming.get(FOLDS) or {}).items():
                        if other != text and _holds(text, holder):
                            for key, ev in (by_text.get(other) or {}).items():
                                rows.setdefault(key, ev)
                    if not rows and split and text:
                        # A sentence cut off a summary that lost the merge carries that summary's rows.
                        part = entity_body._normalize_fact(text)
                        for whole, whole_rows in orientations.items():
                            if part and part in whole:
                                for key, ev in whole_rows.items():
                                    rows.setdefault(key, ev)
                if rows:
                    records.setdefault((field, text), {'field': field, 'text': text, 'evidence': list(rows.values())})
    return list(records.values())


def refresh(frontmatter: dict, original_body: str, body: str, entity: dict, *, synthesized: bool = False,
            fold: bool = True) -> None:
    """Filter links by exact CURRENT old items plus selected incoming text.

    Never repair an unmatched guard. Inaccessible sections retain their raw
    records and guards; readable sections cannot resurrect obsolete pre-edit links.

    ``fold=False``: a fact that now says an old one word for word and more does NOT inherit its rows — a person's or
    an agent's edit (`page_edits`) that adds to a Sleep fact makes it theirs, with no provenance (G104 slice 2: only a
    fact whose rows prove Sleep wrote it is ever rewritten by `revision_prose`).
    """
    raw = frontmatter.get(FIELD)
    decoded = decode(raw)
    if raw is not None and decoded is None:
        return  # preserve unknown/malformed metadata without recertification
    old = matched(frontmatter, original_body)
    texts = {section: {item.key: item.text for item in items}
             for section, items in scan(original_body).items() if section == 'key_facts'}
    incoming = {}
    selected_summary = 'description' if synthesized else ('summary' if entity.get('summary') else 'description')
    for record in entity.get(INPUTS, []) or []:
        field = record['field']
        section = ('summary' if field == selected_summary else
                   'key_facts' if field == 'key_facts' and not synthesized else
                   'article' if field == 'article' else None)
        if not section:
            continue
        text = record['text']
        item = _item(text, ())
        if section == 'key_facts':
            texts.setdefault(section, {}).setdefault(item.key, text)
        entry = incoming.setdefault(section, {}).setdefault(item.key, (item.text_hash, []))
        if entry[0] == item.text_hash:
            for ev in record['evidence']:
                value = Evidence(**ev)
                if value not in entry[1]:
                    entry[1].append(value)
    judged = entity.get(FOLDS) or {}
    decoded = decoded or {}
    unavailable = unavailable_sections(original_body, decoded) | unavailable_sections(body, decoded)
    records = {section: items for section, items in decoded.items() if section in unavailable}
    # An item already on the page with NO rows before this write — a person's typed or edited line, one a page merge
    # carried, legacy prose — never gains rows here, by exact text or by fold (review of #589, B3): only an item this
    # write adds, or one that already had rows, is recorded. Rows are what lets `revision_prose` rewrite a line.
    rowless = {(section, item.key, item.text_hash) for section, items in scan(original_body).items()
               if section not in unavailable for item in items
               if not (item.key in old.get(section, {}) and old[section][item.key][0] == item.text_hash)}
    current = scan(body)
    for section, items in current.items():
        if section in unavailable:
            continue
        # A fact folded into one that says it word for word and then more (`fact_policy.extends`) is gone from the
        # page; its source rows move onto the fact that now holds it, so no source is lost with the repeat.
        present = {item.key for item in items}
        folded = [(key, text) for key, text in texts.get(section, {}).items() if key not in present] if fold else []
        for item in items:
            if item.ambiguous or (section, item.key, item.text_hash) in rowless:
                continue
            evs = []
            for candidates in (old, incoming):
                value = candidates.get(section, {}).get(item.key)
                if value and value[0] == item.text_hash:
                    evs.extend(ev for ev in value[1] if ev not in evs)
            for key, text in folded:
                if fact_policy.extends(item.text, text) or (
                        text in judged and _holds(item.text, judged[text])):
                    for candidates in (old, incoming):
                        value = candidates.get(section, {}).get(key)
                        if value and value[0] == evidence.body_hash(text):
                            evs.extend(ev for ev in value[1] if ev not in evs)
            if evs:
                records.setdefault(section, {})[item.key] = (item.text_hash, evs)
    if records or raw is not None:
        extras = {k: v for k, v in (raw or {}).items() if k not in ('v', 'sources', 'sections')}
        frontmatter[FIELD] = {**extras, **encode(records, raw)}


def remap(frontmatter: dict, body: str, move) -> int:
    """Each row of an item still on the page (its exact-text guard holds) through ``move(section, item text, row)``:
    the row it becomes, or ``None`` to keep it. Records of items no longer on the page, of an unreadable section, and
    unknown fields stay as they are; nothing is recertified. Returns how many rows changed (G104: rows into an edited
    conversation onto its new body, `revision_prose`)."""
    raw = frontmatter.get(FIELD)
    decoded = decode(raw)
    if not decoded:
        return 0
    unavailable = unavailable_sections(body, decoded)
    current = {section: {item.key: item for item in items if not item.ambiguous}
               for section, items in scan(body).items() if section not in unavailable}
    changed = 0
    records = {}
    for section, items in decoded.items():
        out = {}
        for key, (guard, rows) in items.items():
            item = current.get(section, {}).get(key)
            new_rows = []
            for ev in rows:
                moved = move(section, item.text, ev) if item is not None and item.text_hash == guard else None
                if moved is not None and moved != ev:
                    changed += 1
                    ev = moved
                if ev not in new_rows:
                    new_rows.append(ev)
            out[key] = (guard, new_rows)
        records[section] = out
    if changed:
        extras = {k: v for k, v in raw.items() if k not in ('v', 'sources', 'sections')}
        frontmatter[FIELD] = {**extras, **encode(records, raw)}
    return changed
