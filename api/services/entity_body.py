"""Entity body v2 — the section grammar (parse / render / compose / merge).

Single source of truth for the ordered, section-aware entity body layout
(``layout_version: 2``). Extractor, conflict_resolver, the routers, the
backfill script, and the vector index all share this implementation.

A v2 body is a sequence of H2 sections in a fixed canonical order. Any
section may be absent (rendered + parsed as empty). No prose lives above the
first H2 — a v1 flat body's leading paragraph is lifted into ``## Summary``.

    ## Summary        ## Key Facts        ## History
    ## Related        ## Links            ## Open Questions

All functions are pure string logic — no LLM, no I/O — so they are safe to
call on every read and in tight loops.
"""

from __future__ import annotations

import re

from api.services import fact_policy, link_views, summary_policy

CANONICAL_SECTIONS = [
    "Summary",
    # The article (`entity_article`): `### <title>` sections of prose under the Summary lead, written by the article
    # writer from the record below it. Canonical, so no merge folds it away or mistakes it for human prose; a person's
    # edit of it is still seen, through its frontmatter stamp (:func:`has_human_prose`).
    "Article",
    "Key Facts",
    "History",
    "Related",
    "Links",
    # The looks the page shows (owner 2026-10-20): written only by `design_refs` from the look records that name this
    # page — a rendering, never prose. Canonical so every merge carries it as it is and no writer reads it as a hand edit.
    "Looks",
    "Open Questions",
]

# H2 heading matcher. Captures the trimmed title after "## ".
_H2 = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
# A link's URL, titled or not (`[T](url "bookmark")` — the link-view grammar, `link_views`): `## Links` dedups by it.
_URL_IN_LINK = re.compile(r"\]" + link_views.LINK_TAIL)


def parse_sections(body: str) -> dict[str, str]:
    """Split a markdown body into ``{section_title: section_markdown}``.

    Lines before the first H2 are returned under a synthetic ``""`` key
    (legacy lead prose). Section bodies are stripped of surrounding
    whitespace. Works on both v1 (flat prose + optional ``## History``) and
    v2 bodies.
    """
    body = (body or "").strip()
    if not body:
        return {}

    matches = list(_H2.finditer(body))
    sections: dict[str, str] = {}

    if not matches:
        # Pure flat body — all prose, no headings.
        sections[""] = body
        return sections

    lead = body[: matches[0].start()].strip()
    if lead:
        sections[""] = lead

    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        content = body[start:end].strip()
        # Later duplicate headings of the same title accumulate (defensive).
        if title in sections and sections[title]:
            sections[title] = (sections[title] + "\n" + content).strip()
        else:
            sections[title] = content
    return sections


def render_sections(sections: dict[str, str]) -> str:
    """Serialize a section dict to canonical-order markdown, dropping empties.

    Any non-canonical keys (other than the synthetic ``""`` lead key, which
    is folded into Summary if Summary is empty) are appended after the
    canonical sections so no content is silently lost.
    """
    sections = dict(sections or {})
    lead = (sections.pop("", "") or "").strip()
    if lead and not (sections.get("Summary") or "").strip():
        sections["Summary"] = lead
    elif lead:
        # Both exist — preserve lead by prepending to Summary.
        sections["Summary"] = (lead + "\n\n" + sections["Summary"]).strip()

    blocks: list[str] = []
    for title in CANONICAL_SECTIONS:
        content = (sections.get(title, "") or "").strip()
        if content:
            blocks.append(f"## {title}\n{content}")

    # Preserve any unexpected extra sections.
    for title, content in sections.items():
        if title in CANONICAL_SECTIONS:
            continue
        content = (content or "").strip()
        if content:
            blocks.append(f"## {title}\n{content}")

    return "\n\n".join(blocks).strip()


def _bullet_lines(content: str) -> list[str]:
    """Top-level bullet items, including their indented continuations."""
    lines: list[str] = []
    indent = 0
    for raw in (content or "").splitlines():
        stripped = raw.strip()
        depth = len(raw) - len(raw.lstrip())
        if lines and depth > indent:
            lines[-1] += '\n' + raw
        elif stripped.startswith(("- ", "* ")):
            indent = depth
            lines.append(stripped[2:].strip())
        elif lines and not stripped:
            lines[-1] += '\n'
    lines = [line.rstrip() for line in lines]
    return lines


def has_human_prose(frontmatter: dict, sections: dict[str, str]) -> bool:
    """A page a person wrote or edited: the frontmatter says so, it has a heading no machine writer emits, or its
    Summary/Article no longer match the stamp the article writer left (`entity_article.edited`) — an edit of a machine
    article makes the page the person's, additive-only, like any other hand edit."""
    from api.services import entity_article

    return bool(frontmatter.get('human_edited')) or any(
        title and title not in CANONICAL_SECTIONS for title in sections) or entity_article.edited(frontmatter, sections)


def retain_orientation(sections: dict[str, str], text: str, *, names=(), before: str = '') -> int:
    """Keep what a displaced orientation says that the page does not, as Key Facts.

    An orientation that lost the Summary (an incoming one beside a usable
    Summary, a replaced or overlong one) is split into facts that each stand
    alone (`fact_policy.standalone`: a sentence that leans on the one before it
    — "he had the application form filled in" after one naming the event — stays
    joined to it); a fact the Summary or a Key Fact already holds, as the same text
    (`fact_policy.restates`), is dropped, every other one becomes a Key Fact, so its
    words survive once. Re-introducing the thing is what a Summary is for, once;
    History is a timeline, not a drawer for orientations (the "Undated background"
    bullets this replaced repeated Key Facts word for word). ``before``: the
    sentence that preceded ``text`` where it was written (the Summary's last one,
    when :func:`lead` kept it), so the first sentence can lean on it too. Never
    assigns a date. Returns the facts added."""
    text = (text or '').strip()
    if not text:
        return 0
    kept = _summary_sentences(sections.get('Summary', '')) + _bullet_lines(sections.get('Key Facts', ''))
    keys = {_normalize_fact(k) for k in kept}
    before = ' '.join((before or '').split())
    facts = fact_policy.standalone(f'{before} {text}' if before else text, names)
    if before and facts and facts[0] == before:
        facts = facts[1:]  # the first sentence stands alone: `before` stays where it is
    fresh = []
    for sentence in facts:
        if _normalize_fact(sentence) in keys or _said(sentence, kept, names):
            continue
        fresh.append(sentence)
        kept.append(sentence)
        keys.add(_normalize_fact(sentence))
    if fresh:
        sections['Key Facts'] = _merge_facts(sections.get('Key Facts', ''), fresh)
    return len(fresh)


def _said(sentence: str, kept: list[str], names=()) -> bool:
    """A displaced orientation sentence the page already holds as the same text in one item
    (`fact_policy.restates`). Anything less is kept: a duplicate is cheaper than a lost fact."""
    return fact_policy.covered(sentence, kept)


def adds_anything(body: str, summary: str, facts=()) -> bool:
    """True unless every sentence of ``summary`` and every one of ``facts`` is equal
    (`fact_policy.normalized`) to a Summary sentence or Key Fact already on the page —
    whether a re-read of a conversation still needs a model's merge (`conflict_resolver`)."""
    from api.services.claims import strip_claims_block

    sections = parse_sections(strip_claims_block(body or ''))
    on_page = {fact_policy.normalized(k) for k in
               _summary_sentences(sections.get('Summary', '')) + _bullet_lines(sections.get('Key Facts', ''))}
    incoming = _summary_sentences(summary) + [str(f) for f in facts or [] if str(f).strip()]
    return any(fact_policy.normalized(item) not in on_page for item in incoming)


def _summary_sentences(summary: str) -> list[str]:
    return [s for p in re.split(r'\n\s*\n', summary or '') for s in fact_policy.sentences(p)]


def lead(text: str, *, names=()) -> tuple[str, str]:
    """``(summary, rest)``: the orientation a machine Summary keeps, and what it moves out.

    Whole sentences of the first paragraph, in order, while they fit the
    600-character budget (`summary_policy`), skipping a sentence an earlier kept
    one repeats and every second (re-)introduction of the thing ("X is a CI
    platform. … X is a CI/CD automation platform."): several conversations'
    orientations glued together keep the first. Never clips a sentence;
    ``summary`` is empty when the first sentence alone is over budget. ``rest``
    is every sentence not kept and every later paragraph, for
    :func:`retain_orientation`."""
    text = (text or '').strip()
    if not text:
        return '', ''
    paragraphs = [p for p in re.split(r'\n\s*\n', text) if p.strip()]
    kept: list[str] = []
    rest: list[str] = []
    introduced, full = False, False
    previous, moved = '', False
    for sentence in fact_policy.sentences(paragraphs[0]):
        intro = fact_policy.introduces(sentence, names)
        # A sentence that leans on one moved out goes with it (`fact_policy.standalone`), never into the Summary.
        follows = (moved and fact_policy.names_of(previous, names) and fact_policy.leans(sentence, names, previous))
        previous = sentence
        if (full or follows or (intro and introduced) or fact_policy.covered(sentence, kept)
                or _normalize_fact(sentence) in {_normalize_fact(k) for k in kept}):
            rest.append(sentence)
            moved = True
            continue
        moved = False
        if len(' '.join(kept + [sentence])) > summary_policy.MAX_CHARS:
            full = True  # the Summary is a prefix: nothing after an over-budget sentence
            rest.append(sentence)
            continue
        kept.append(sentence)
        introduced = introduced or intro
    remainder = '\n\n'.join(part for part in [' '.join(rest)] + paragraphs[1:] if part.strip())
    return ' '.join(kept), remainder


def bound_summary(sections: dict[str, str], *, previous: str = '', name: str = '',
                  entity_type: str = '', names=()) -> dict[str, str]:
    """Bound machine prose: one orientation in Summary, what it displaces kept as Key Facts.

    The Summary keeps its leading whole sentences that fit the budget, once each
    (:func:`lead`); the rest goes through :func:`retain_orientation`. With no
    sentence to keep: a usable ``previous`` Summary, else the identity fallback.
    Human Summaries never come here (callers check). A page with an Article keeps its lead as written: the article
    writer owns it, at whatever length the material gave it (`entity_article`)."""
    sections = dict(sections)
    if (sections.get('Article') or '').strip():
        return sections
    names = [n for n in (name, *names) if n]
    lead_text = sections.pop('', '').strip()
    candidate = sections.get('Summary', '').strip()
    candidate = '\n\n'.join(part for part in (lead_text, candidate) if part)
    if not candidate:
        return sections
    kept, rest = lead(candidate, names=names)
    before = ''
    if not kept:
        sections['Summary'] = previous if summary_policy.usable(previous) else summary_policy.fallback(
            name=name, entity_type=entity_type)
        rest = candidate
    elif kept == ' '.join(candidate.split()) and summary_policy.usable(candidate):
        sections['Summary'] = candidate  # nothing moved: keep the exact text (and its G118 guard)
        rest = ''
    else:
        sections['Summary'] = kept
        before = (_summary_sentences(kept) or [''])[-1]
    retain_orientation(sections, rest, names=names, before=before)
    return sections


def _normalize_fact(text: str) -> str:
    """Normalized key for dedup: lowercased, wikilink-unwrapped, despaced."""
    text = re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", text or "")
    text = re.sub(r"[`*_]", "", text)
    return " ".join(text.lower().split())


def _bullets_block(items: list[str]) -> str:
    # A carried orientation can have several lines/paragraphs. Indent fresh
    # continuation lines so the next union/read treats the complete text as
    # one item. Existing indentation is stable across repeated merges.
    blocks = []
    for item in items:
        if not item.strip():
            continue
        lines = item.split('\n')
        lines[1:] = [line if not line or line[:1].isspace() else '  ' + line for line in lines[1:]]
        blocks.append('- ' + '\n'.join(lines))
    return '\n'.join(blocks)


def _history_sort_key(line: str):
    """History entries sort chronologically; undated entries sort last."""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", line.strip())
    if m:
        return (0, m.group(1), line)
    return (1, "", line)


def _merge_history_bullets(existing: str, new_entries: list[dict]) -> str:
    """Merge dated history bullets, dedupe exact lines, sort chronologically."""
    lines = _bullet_lines(existing)
    seen = {_normalize_fact(line) for line in lines}
    for entry in new_entries or []:
        event_date = str(entry.get("date", "")).strip()
        event = str(entry.get("event", "")).strip()
        if not event:
            continue
        line = f"{event_date}: {event}" if event_date else event
        key = _normalize_fact(line)
        if key in seen:
            continue
        seen.add(key)
        lines.append(line)
    lines = sorted(lines, key=_history_sort_key)
    return _bullets_block(lines)


def _merge_facts(existing: str, new_facts: list[str], *, extend_existing: bool = True,
                 folds: dict[str, str] | None = None) -> str:
    """Existing fact bullets, then every new fact that is not a repeat.

    A new fact equal to one already there (case, accents, whitespace, wikilink
    brackets and trailing punctuation aside: `fact_policy.union`) is skipped; one
    that another fact says word for word and then more (`fact_policy.extends`) is
    folded into it — the longer one takes the shorter's place, so no word, date or
    number is lost; everything else is kept. ``extend_existing=False`` (a page a
    person edited) leaves every existing bullet exactly as it is. ``folds``
    (`fact_fold`, a judged and code-checked step): an existing bullet that a fact
    on the page already says in full goes, its holder named."""
    items = _bullet_lines(existing)
    seen = {_normalize_fact(it) for it in items}
    fresh: list[str] = []
    for fact in new_facts or []:
        fact = str(fact).strip()
        key = _normalize_fact(fact)
        if not fact or key in seen:
            continue
        seen.add(key)
        fresh.append(fact)
    items, _ = fact_policy.union(items, fresh, extend_existing=extend_existing)
    if folds and extend_existing:
        items = fact_policy.drop_folded(items, folds)
    return _bullets_block(items)


def _link_url(line: str) -> str:
    m = _URL_IN_LINK.search(line)
    return m.group(1).strip() if m else _normalize_fact(line)


def _link_bullet(link: dict | str) -> str:
    if isinstance(link, str):  # `sections_to_fields` hands a page's own Links over as its bullet lines
        return link.strip() if _URL_IN_LINK.search(link) else ""
    url = str(link.get("url", "")).strip()
    if not url:
        return ""
    title = str(link.get("title", "")).strip() or url
    note = str(link.get("note", "")).strip()
    bullet = f"[{title}]({url})"
    if note:
        bullet += f": {note}"
    return bullet


def _merge_links(existing: str, new_links: list[dict | str]) -> str:
    """Union of link bullets, deduped by URL."""
    items = _bullet_lines(existing)
    seen = {_link_url(it) for it in items}
    for link in new_links or []:
        bullet = _link_bullet(link)
        if not bullet:
            continue
        url = _link_url(bullet)
        if url in seen:
            continue
        seen.add(url)
        items.append(bullet)
    return _bullets_block(items)


def _merge_open_questions(existing: str, new_questions: list[str]) -> str:
    """Union of open-question bullets, deduped by normalized text."""
    items = _bullet_lines(existing)
    seen = {_normalize_fact(it) for it in items}
    for q in new_questions or []:
        q = str(q).strip()
        if not q:
            continue
        key = _normalize_fact(q)
        if key in seen:
            continue
        seen.add(key)
        items.append(q)
    return _bullets_block(items)


def compose_body_v2(
    summary: str,
    key_facts: list[str],
    history_entries: list[dict],
    related: list[tuple[str, str]],
    links: list[dict],
    open_questions: list[str],
    *, name: str = '', entity_type: str = '',
) -> str:
    """Build a fresh v2 body from extracted fields (Stage-1 create path)."""
    sections: dict[str, str] = {}
    summary = (summary or "").strip()
    if summary:
        sections["Summary"] = summary

    facts = _merge_facts("", key_facts or [])
    if facts:
        sections["Key Facts"] = facts

    history = _merge_history_bullets("", history_entries or [])
    if history:
        sections["History"] = history

    related_block = _related_bullets(related or [])
    if related_block:
        sections["Related"] = related_block

    link_block = _merge_links("", links or [])
    if link_block:
        sections["Links"] = link_block

    oq = _merge_open_questions("", open_questions or [])
    if oq:
        sections["Open Questions"] = oq

    if summary:
        # A fact the Summary already says is not repeated under it ("Do NOT re-narrate the summary").
        said = _summary_sentences(summary)
        facts = [item for item in _bullet_lines(sections.get('Key Facts', ''))
                 if _normalize_fact(item) != _normalize_fact(summary) and not fact_policy.covered(item, said)]
        if facts:
            sections['Key Facts'] = _bullets_block(facts)
        else:
            sections.pop('Key Facts', None)
        sections = bound_summary(sections, name=name, entity_type=entity_type)
    return render_sections(sections)


def merge_sections_fallback(existing: dict[str, str], new_fields: dict, *,
                            human_edited: bool = False) -> dict[str, str]:
    """Non-LLM section-aware merge used when synthesis is unavailable.

    Union Key Facts / Links / Open Questions (a new fact equal to one on the page
    is skipped, `fact_policy`), append+dedupe History, keep
    the existing usable Summary. A distinct orientation is never concatenated:
    what it says that the page does not becomes Key Facts
    (:func:`retain_orientation`). Human Summary is exempt and exact.

    ``new_fields`` keys (all optional): ``summary``, ``key_facts``,
    ``history_entries``, ``links``, ``open_questions``.
    """
    merged = dict(existing or {})

    new_summary = str(new_fields.get("summary", "") or "").strip()
    old_summary = merged.get('Summary', '')
    names = [str(new_fields.get('name') or ''),
             *(str(a) for a in (new_fields.get('aliases') or []) if isinstance(new_fields.get('aliases'), list))]
    if (merged.get('Article') or '').strip() and old_summary:
        # An article page's lead is the article writer's, at any length (`entity_article`): kept exactly; what an
        # incoming orientation says lands in Key Facts below, until the writer next rewrites the lead.
        pass
    elif not human_edited:
        if summary_policy.usable(old_summary):
            merged['Summary'] = old_summary
        elif summary_policy.usable(new_summary):
            merged['Summary'] = new_summary
        elif old_summary or new_summary:
            merged['Summary'] = (lead(old_summary, names=names)[0] or lead(new_summary, names=names)[0]
                                 or summary_policy.fallback(name=names[0], entity_type=str(new_fields.get('type') or '')))
    new_facts = list(new_fields.get("key_facts", []) or [])
    # A displaced orientation's sentences join the incoming facts, so one union
    # skips a sentence the page already holds (`retain_orientation`'s rule).
    for text, at_end in ((old_summary, False), (new_summary, True)):
        if text and _normalize_fact(text) != _normalize_fact(merged.get('Summary', '')):
            displaced = fact_policy.standalone(text, names)
            new_facts = new_facts + displaced if at_end else displaced + new_facts
    # Existing prose (including human facts) remains untouched. Only suppress
    # an incoming fact the retained orientation already says; an exact copy's
    # source row can follow the Summary through the writer's selected-input mapping.
    said = _summary_sentences(merged.get('Summary', ''))
    new_facts = [item for item in new_facts
                 if _normalize_fact(str(item)) != _normalize_fact(merged.get('Summary', ''))
                 and not fact_policy.covered(str(item), said)]
    if new_facts or merged.get("Key Facts"):
        facts = _merge_facts(merged.get("Key Facts", ""), new_facts, extend_existing=not human_edited,
                             folds=new_fields.get(fact_policy.FOLDS_KEY))
        if facts:
            merged["Key Facts"] = facts

    new_history = list(new_fields.get("history_entries", []) or [])
    if new_history or merged.get("History"):
        history = _merge_history_bullets(merged.get("History", ""), new_history)
        if history:
            merged["History"] = history

    new_links = list(new_fields.get("links", []) or [])
    if new_links or merged.get("Links"):
        link_block = _merge_links(merged.get("Links", ""), new_links)
        if link_block:
            merged["Links"] = link_block

    new_oq = list(new_fields.get("open_questions", []) or [])
    if new_oq or merged.get("Open Questions"):
        oq = _merge_open_questions(merged.get("Open Questions", ""), new_oq)
        if oq:
            merged["Open Questions"] = oq

    return merged


def adopt_rewrite(original: dict[str, str], rewritten: dict[str, str]) -> dict[str, str]:
    """What a whole-body rewrite (legacy synthesis) may change: the Summary, and
    History lines it adds that no line already says. Every other section stays
    as ``original`` had it, item for item, so a fact the rewrite left out or
    rephrased is neither lost nor doubled; the extraction's own items are merged
    after (:func:`merge_sections_fallback`)."""
    merged = dict(original)
    merged.pop('', None)
    summary = '\n\n'.join(part for part in ((rewritten.get('') or '').strip(),
                                              (rewritten.get('Summary') or '').strip()) if part)
    if summary:
        merged['Summary'] = summary
    lines = _bullet_lines(merged.get('History', ''))
    for line in _bullet_lines(rewritten.get('History', '')):
        if _normalize_fact(line) not in {_normalize_fact(x) for x in lines} and not fact_policy.covered(line, lines):
            lines.append(line)
    if lines:
        merged['History'] = _bullets_block(sorted(lines, key=_history_sort_key))
    return merged


def merge_sections_human_safe(
    existing: dict[str, str], new_fields: dict, *, human_edited: bool
) -> dict[str, str]:
    """Section-aware merge that NEVER rewrites or removes human prose (rule 3c).

    On an agent-only page (``human_edited=False``) this is the normal
    :func:`merge_sections_fallback` (union Key Facts / Links / Open Questions,
    bounded Summary, dedupe History).

    On a **human-edited** page (``human_edited=True`` — the frontmatter carries
    ``human_edited: true``, or the page has non-canonical hand-added headings) the
    merge is **additive only**: every existing section (canonical or not) is
    preserved, with Summary exact. What an incoming orientation adds becomes Key
    Facts; it may never replace or extend the person's Summary.
    This is the prose-level mirror of the Stage-3 ``COEXIST_FLAG`` rule (an agent
    may not regenerate-away human prose any more than it may close a human claim).
    """
    if not human_edited:
        return merge_sections_fallback(existing, new_fields)

    existing = dict(existing or {})
    # Snapshot every human-authored (non-canonical) section so the additive merge
    # below cannot touch it.
    human_sections = {
        title: content
        for title, content in existing.items()
        if title not in CANONICAL_SECTIONS and title != ""
    }

    merged = merge_sections_fallback(existing, new_fields, human_edited=True)

    # Re-assert the human sections verbatim — they are never rewritten.
    for title, content in human_sections.items():
        merged[title] = content
    return merged


def upgrade_legacy_to_v2(body: str, entity_type: str) -> dict[str, str]:
    """Lift a v1 flat body into a v2 section dict (pure string transform).

    Leading prose -> Summary, an existing ``## History`` is preserved, any
    other recognized H2 sections are kept under their canonical key. No LLM.
    Used by lazy migration and the structural backfill.
    """
    parsed = parse_sections(body)
    sections: dict[str, str] = {}

    lead = (parsed.get("", "") or "").strip()
    summary = (parsed.get("Summary", "") or "").strip()
    if summary and lead:
        sections["Summary"] = (lead + "\n\n" + summary).strip()
    elif summary:
        sections["Summary"] = summary
    elif lead:
        sections["Summary"] = lead

    for title, content in parsed.items():
        if title in ("", "Summary"):
            continue
        content = (content or "").strip()
        if not content:
            continue
        if title in CANONICAL_SECTIONS:
            sections[title] = content
        else:
            # Non-canonical heading from a hand-edited page — fold into Key
            # Facts as bullets so nothing is lost and traversal still works.
            existing_kf = sections.get("Key Facts", "")
            sections["Key Facts"] = (existing_kf + f"\n- {title}: {content}").strip()
    return sections


def _related_bullets(related: list[tuple[str, str]]) -> str:
    """Render ``[[Name]] — verb phrase`` bullets, deduped by display name."""
    items: list[str] = []
    seen: set[str] = set()
    for entry in related or []:
        if isinstance(entry, (tuple, list)) and len(entry) >= 1:
            name = str(entry[0]).strip()
            verb = str(entry[1]).strip() if len(entry) >= 2 else ""
        else:
            name = str(entry).strip()
            verb = ""
        if not name:
            continue
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        bullet = f"[[{name}]]"
        if verb:
            bullet += f": {verb}"
        items.append(bullet)
    return _bullets_block(items)


#: A page linked to more pages than this is a hub (the owner's page links ~2,000): its ``## Related`` rolls up.
RELATED_MAX = 60
#: A verb a page holds for at most this many pages, in no activity family, is a relation of its own ("sibling of").
RELATION_FAMILY_MAX = 3
#: Names a rolled-up line shows.
ROLLUP_NAMES = 8

#: What a relation label MEANS, not how it is spelled (hub rollup, 2026-10-14). The real owner page's labels are
#: free-form — "asked how to use", "asked for explanation of", "planned to use", "received recommendation for": hundreds
#: of verbs, the commonest three times each — so grouping by exact verb left 1,676 of 2,024 lines.
#:
#: A label is read in this order (:func:`relation_family`), the first answer winning:
#:
#: 1. ``strong`` when the label folds exactly (the bank's predicate map, else the seed's synonyms) to one of
#:    :data:`STRONG_PREDICATES` — ``works-at``, ``located-in``, ``part-of`` …: the vocabulary always wins.
#: 2. an activity family when the label STARTS with an activity or intent verb (:data:`_LEADING`).
#: 3. ``strong`` when it says a fact in another inflection (:data:`_STRONG`: "studying at", "living in", "got a job
#:    at", "received a degree from", "graduate of", "sibling of"). Never a log.
#: 4. an activity family — ``asked``, ``planned``, ``built``, ``used`` — when an activity verb says so positively,
#:    whatever preposition follows ("learned from", "received recommendation from" are activity).
#: 5. ``relation`` — a weaker fact word with no activity verb ("colleague", "mentor", "joined", "founded").
#: 6. ``other`` — anything nobody claims. When unsure, a label is a fact (review 2026-10-14).
STRONG_PREDICATES = frozenset({
    "works-at", "studies-at", "lives-in", "located-in", "based-in", "born-in", "from", "part-of", "member-of",
    "is-a", "employed-by", "graduated-from", "alumnus-of", "founder-of", "owner-of", "citizen-of", "married-to",
    "partner-of", "spouse-of", "sibling-of", "brother-of", "sister-of", "parent-of", "mother-of", "father-of",
    "child-of", "son-of", "daughter-of", "cousin-of", "relative-of", "grandparent-of", "grandchild-of",
})
_STRONG = re.compile(
    r"\b((stud(y|ies|ied|ying)|work(s|ed|ing)?|intern(s|ed|ing)?|teach(es|ing)?|taught|lectur(es|ed|ing)|"
    r"employed|hired|enrolled|enrolls?|enrolling) (at|for|in)|"
    r"(liv(e|es|ed|ing)|resid(e|es|ed|ing)|based|located|born|raised|grew up|settled|moved|relocated|relocating) "
    r"(in|to|at)|"
    r"(got|landed|accepted|started|began|took|holds?|held|has|had) (a |an |the )?(new )?(job|position|role|offer|"
    r"internship|post)|"
    r"(received|earned|got|completed|finished|obtained|holds?|has) (a |an |the |his |her |their )?"
    r"(degree|diploma|phd|doctorate|master'?s|bachelor'?s|mba|certificate|certification|license)|"
    r"(employee|graduate|alumn\w*|founder|co-?founder|owner|ceo|cto|member|student|citizen|resident|native) "
    r"(of|at|in|from)|graduated( from)?|co-?founded|(is|are|comes|came|was) from|"
    r"(married|engaged) to|spouse of|partner of|(sibling|brother|sister|parent|mother|father|son|daughter|child|"
    r"cousin|aunt|uncle|niece|nephew|grandmother|grandfather|grandparent|grandson|granddaughter|relative) of)\b")
_ACTIVITY: tuple[tuple[str, str, re.Pattern], ...] = tuple((key, label, re.compile(pattern)) for key, label, pattern in (
    ("asked", "asked or learned about",
     r"\b(ask(s|ed|ing)?|question(s|ed|ing)?|learn(s|ed|t|ing)?|explain\w*|explanation|research\w*|read|reads|"
     r"reading|explor\w*|curious|inquir\w*|look(ed|ing|s)? (into|up|at)|wonder\w*|understand\w*|clarif\w*|how to|"
     r"what (is|are)|recommend\w*|advice|help with|received|sought|seek(s|ing)?|discuss\w*|talk(s|ed|ing)? about|"
     r"interested in|mention\w*|search\w*|watch\w*|listen\w*|review\w*|heard)\b"),
    ("planned", "planned or considered",
     r"\b(plan(s|ned|ning)?|consider\w*|intend\w*|want(s|ed|ing)?|appl(y|ied|ies|ying)|think(s|ing)? (about|of)|"
     r"thought (about|of)|evaluat\w*|compar\w*|decid\w*|schedul\w*|aim(s|ed|ing)?|hop(e|es|ed|ing)|prepar\w*|"
     r"weigh\w*|choos\w*|chose|pick(s|ed|ing)?|propos\w*|expect\w*|wish\w*)\b"),
    ("built", "built or wrote",
     r"\b(buil(d|ds|t|ding)|creat\w*|develop\w*|writ(e|es|ing|ten)|wrote|implement\w*|design\w*|made|mak(e|es|ing)|"
     r"draft\w*|publish\w*|launch\w*|ship(s|ped|ping)?|cod(e|ed|es|ing)|prototyp\w*|author\w*|produc\w*|"
     r"compos\w*|generat\w*|refactor\w*|redesign\w*)\b"),
    ("used", "used or worked with",
     r"\b(us(e|es|ed|ing)|tr(y|ied|ies|ying)|test(s|ed|ing)?|install\w*|configur\w*|set(s|ting)? up|setup|"
     r"run(s|ning)?|ran|deploy\w*|debug\w*|fix(es|ed|ing)?|troubleshoot\w*|integrat\w*|migrat\w*|maintain\w*|"
     r"operat\w*|practi[cs]\w*|adopt\w*|switch\w*|upgrad\w*|connect\w*|host(s|ed|ing)?|play(s|ed|ing)?|"
     r"visit\w*|bought|buy(s|ing)?|subscrib\w*|follow(s|ed|ing)?|track(s|ed|ing)?|edit(s|ed|ing)?|analy[sz]\w*|"
     r"measur\w*|benchmark\w*|work(s|ed|ing)? (on|with))\b"),
))
_WEAK = re.compile(
    r"\b(friends? (of|with)|best friend|colleague|coworker|co-worker|classmate|roommate|flatmate|mentor|mentee|"
    r"advisor|advised by|supervisor|supervised by|manages|managed by|reports to|joined|belongs to|founded|owns|"
    r"owned by|dating|neighbou?r|teammate|member|employer|employs|attend(s|ed|ing)?)\b")
#: A label that STARTS with an activity or intent verb is activity, whatever follows: "considered studying at",
#: "planned to move to", "asked about working at" (re-check 2026-10-14) — after the vocabulary's own fold, which always
#: wins. Received or earned a degree, a job or a role is a fact said with a verb of receiving; "got" is no activity
#: verb ("got hired at", "got married to").
_LEADING = re.compile(
    r"^(consider(s|ed|ing)?|plan(s|ned|ning)?|ask(s|ed|ing)?|learn(s|ed|t|ing)?|want(s|ed|ing)?|wish(es|ed|ing)?|"
    r"hop(e|es|ed|ing)|intend(s|ed|ing)?|think(s|ing)? (of|about)|thought (of|about)|appl(y|ies|ied|ying)|"
    r"tr(y|ies|ied|ying)|research(es|ed|ing)?|explor(e|es|ed|ing)|look(s|ed|ing)? (into|at|up)|compar(e|es|ed|ing)|"
    r"evaluat(e|es|ed|ing)|decid(e|es|ed|ing)|discuss(es|ed|ing)?|talk(s|ed|ing)? about|mention(s|ed|ing)?|"
    r"heard|read|curious|interested|wonder(s|ed|ing)?|search(es|ed|ing)?|"
    r"(receiv(e|es|ed|ing)|earn(s|ed|ing)?)"
    r"(?! (a |an |the |his |her |their |new )?(degree|diploma|phd|doctorate|master'?s|bachelor'?s|mba|certificate|"
    r"certification|license|job|position|role|offer|internship|post)))\b")


#: The families a line can roll into, with the words a rolled line says.
FAMILIES: tuple[tuple[str, str], ...] = (
    ("strong", "facts"), *((key, label) for key, label, _p in _ACTIVITY), ("relation", "relations"),
)
#: Families whose links are activity: a conversation touching a page, not a fact about the person.
ACTIVITY_FAMILIES = frozenset(key for key, _l, _p in _ACTIVITY)
#: Of the 60 lines, how many facts may take — strong ones first, then the weaker — so people keep the rest.
FACT_LINES_MAX = 40


def _seed_normalize(label: str) -> str:
    """The seed vocabulary's fold of a label (``predicates-seed.yaml``), for a caller with no bank map in hand."""
    from api.services import predicates

    key = " ".join(re.sub(r"[-_]+", " ", str(label or "")).lower().split())
    synonyms = (predicates._load_seed_map().get("synonyms") or {})
    folded = synonyms.get(key)
    return str(folded) if folded else predicates._slugify_predicate(key)


def relation_family(label: str, normalize=None) -> str:
    """The family a relation label or predicate belongs to: ``strong``, ``asked``, ``planned``, ``built``, ``used``,
    ``relation`` or ``other`` (the order above :data:`STRONG_PREDICATES`). ``normalize`` folds a label to its
    canonical predicate (the bank's ``predicates.load_normalizer``); without one, the seed's synonyms. Predicates are
    slugs: ``asked-how-to-use`` reads as "asked how to use"."""
    text = " ".join(re.sub(r"[-_]+", " ", str(label or "")).lower().split())
    if not text:
        return "other"
    try:
        canonical = (normalize or _seed_normalize)(text)
    except Exception:  # noqa: BLE001 - a map that cannot be read costs the fold, never the family
        canonical = ""
    if canonical in STRONG_PREDICATES:   # the vocabulary's own fold always wins ("got hired at" → works-at)
        return "strong"
    if _LEADING.search(text):
        for key, _label, pattern in _ACTIVITY:
            if pattern.search(text.split(" ", 1)[0]) or pattern.search(text):
                return key
        return "planned"   # an intent verb no activity family spells ("hoped", "wished")
    if _STRONG.search(text):
        return "strong"
    for key, _label, pattern in _ACTIVITY:
        if pattern.search(text):
            return key
    if _WEAK.search(text):
        return "relation"
    return "other"


def is_log(label: str, objects: int, normalize=None) -> bool:
    """Is a label a log of activity rather than a fact about the page? Only when its stems positively say activity
    (:data:`ACTIVITY_FAMILIES`) AND the page holds more than :data:`RELATION_FAMILY_MAX` objects under that family —
    ``objects`` counts the family, not the exact spelling, since the real labels are free-form. Anything else is a
    fact: when unsure, a label is a fact (review 2026-10-14). One rule for a hub's Related, the ledger's spill order
    and the article's inputs."""
    return relation_family(label, normalize) in ACTIVITY_FAMILIES and objects > RELATION_FAMILY_MAX


def _rolled_up(pairs: list[tuple[str, str]], id_types: dict[str, str], normalize=None,
               ended: frozenset[str] = frozenset()) -> str:
    """A hub page's Related (owner page, 2026-10-14; families and the reviews of 2026-10-14): never more than
    :data:`RELATED_MAX` lines, family lines included. In order of right:

    1. its strong facts (``strong``: the vocabulary's facts — works at, studies at, lives in, part of, family), up to
       :data:`FACT_LINES_MAX`; any more go on one "facts" line, never dropped;
    2. its weaker facts (``relation``, ``other``, and an activity family the page holds for few objects), the latest
       first, in what is left of :data:`FACT_LINES_MAX`;
    3. its people, the latest, in the room left.

    Everything else is one line per family of meaning, the people who did not fit on a "people" line, each with the
    latest few names. Related is a view of ``graph_edges.yaml`` (rebuilt on every write), so nothing is lost: each
    rolled-up link is still an edge, still on the linked page's own Related and in its family line, and its claims,
    with their evidence, are still this page's (its ledger, ``claims_ledger``).

    ``ended`` (lowercased names, 2026-10-23): links whose every claim is closed (``conflict_resolver.related_edges``).
    They come after every current link for a kept line and count as the oldest in a family line's "latest" — a job
    left never takes a line from one held now."""
    family = {v: relation_family(v, normalize) for v in {v for _n, v in pairs if v}}
    if ended:   # the oldest first: "latest" below is the end of the list, "earliest" its start
        is_ended = {(n, v): n.lower() in ended for n, v in pairs}
        by_age = [p for p in pairs if is_ended[p]] + [p for p in pairs if not is_ended[p]]
    else:
        is_ended, by_age = {}, pairs
    counts: dict[str, int] = {}
    for _n, v in pairs:
        if v:
            counts[family[v]] = counts.get(family[v], 0) + 1
    strong = [(n, v) for n, v in pairs if v and family[v] == "strong"]
    strong = [p for p in strong if not is_ended.get(p)] + [p for p in strong if is_ended.get(p)]
    weak = [(n, v) for n, v in by_age if v and family[v] != "strong"
            and not (family[v] in ACTIVITY_FAMILIES and counts[family[v]] > RELATION_FAMILY_MAX)]
    taken = set(strong) | set(weak)
    people = [(n, v) for n, v in by_age if (n, v) not in taken and id_types.get(n.lower()) == "person"]
    people_set = set(people)

    def plan(budget: int) -> tuple[set, dict[str, list[str]]]:
        keep = strong[:min(FACT_LINES_MAX, budget)]           # the earliest strong facts: they were said first
        room = min(FACT_LINES_MAX, budget) - len(keep)
        if room > 0:
            keep += weak[-room:]
        room = budget - len(keep)
        if room > 0:
            keep += people[-room:]
        kept = set(keep)
        rolled: dict[str, list[str]] = {}
        for name, verb in by_age:
            if (name, verb) not in kept:
                key = "people" if (name, verb) in people_set else (family[verb] if verb else "")
                rolled.setdefault(key, []).append(name)
        return kept, rolled

    budget = RELATED_MAX
    while True:   # family lines count against the 60: give up a line for each until the block fits
        kept, rolled = plan(budget)
        if len(kept) + len(rolled) <= RELATED_MAX or budget == 0:
            break
        budget -= 1
    lines = [pair for pair in pairs if pair in kept]
    labels = dict(FAMILIES) | {"other": "other links", "": "linked", "people": "people"}
    out = _related_bullets(lines)
    rows = []
    for key, names in sorted(rolled.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        latest = names[-ROLLUP_NAMES:][::-1]
        shown = ", ".join(f"[[{n}]]" for n in latest)
        more = f" and {len(names) - len(latest):,} more" if len(names) > len(latest) else ""
        what = labels.get(key) or key
        rows.append(f"- {what}: {len(names):,} page{'s' if len(names) != 1 else ''}, latest {shown}{more}")
    return "\n".join(part for part in (out, "\n".join(rows)) if part)


def render_related(related_slugs: list[str], edges: list[dict], id_to_name: dict,
                   id_to_type: dict | None = None, normalize=None) -> str:
    """Build the ``## Related`` bullet block from the related slug list +
    ``graph_edges.yaml`` labels.

    ``edges`` is the raw ``graph_edges.yaml`` edge list (``{source, target,
    label}`` dicts) filtered to this entity, ``id_to_name`` maps entity id ->
    display name. Wikilinks stay in sync with structured edges. The verb
    phrase comes from the edge label when available; ``related`` slugs without
    an edge still produce a plain wikilink.
    """
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()

    # Edge-derived bullets first (they carry a verb phrase).
    for edge in edges or []:
        target_id = str(edge.get("target", "")).strip()
        label = str(edge.get("label", "")).strip()
        if not target_id or target_id in seen:
            continue
        name = str(id_to_name.get(target_id, target_id.replace("-", " ").title()))
        seen.add(target_id)
        pairs.append((name, label))

    # related slugs without an edge — plain wikilink.
    for slug in related_slugs or []:
        slug = str(slug).strip()
        if not slug:
            continue
        # related entries may be slugs or display names.
        if slug in id_to_name:
            name = str(id_to_name[slug])
            key = slug
        else:
            name = slug
            key = slug.lower().replace(" ", "-")
        if key in seen or name.lower() in {n.lower() for n, _ in pairs}:
            continue
        seen.add(key)
        pairs.append((name, ""))

    unique = {name.lower() for name, _ in pairs}
    if len(unique) > RELATED_MAX:
        types = {str(id_to_name.get(i, i)).lower(): str(t) for i, t in (id_to_type or {}).items()}
        # A link whose every claim is closed (`ended` on its edge, `conflict_resolver.related_edges`) yields its line.
        ended = frozenset(str(id_to_name.get(t, t.replace("-", " ").title())).lower()
                          for t in (str(e.get("target", "")).strip() for e in edges or [] if e.get("ended")) if t)
        return _rolled_up(pairs, types, normalize, ended)
    return _related_bullets(pairs)


# Priority order for recall summaries: fact-bearing sections first. Summary +
# Key Facts always lead (they hold the answer); the rest fill the remaining
# budget in this order.
_RECALL_PRIORITY = ["Summary", "Key Facts", "Article", "History", "Links", "Related", "Open Questions", "Looks"]


def _clip_section(title: str, content: str, limit: int) -> str:
    """``## <title>`` and as many of ``content``'s whole lines as fit in ``limit`` characters (2026-10-22: a page
    with hundreds of key facts made one recall 200k+ characters, past the harness's cap, so the agent got nothing).
    A cut says so in words: bullets end with ``- … and N more on the full page``, prose with `` …``; a first line
    longer than the room is cut at a word boundary. Under the limit the block is returned whole, unchanged."""
    block = f"## {title}\n{content}"
    if len(block) <= limit:
        return block
    lines = content.splitlines()
    kept: list[str] = []
    size = len(title) + 4
    room = max(limit - 60, 80)   # the marker's room
    for line in lines:
        if size + len(line) + 1 > room:
            break
        kept.append(line)
        size += len(line) + 1
    left = [ln for ln in lines[len(kept):] if ln.strip()]
    if not kept:   # one long line: cut it at a word boundary
        first = lines[0] if lines else ""
        cut = first[: max(room - size, 40)].rsplit(" ", 1)[0]
        return f"## {title}\n{cut} …"
    bullets = [ln for ln in left if ln.lstrip().startswith(("- ", "* "))]
    if bullets and len(bullets) == len(left):
        kept.append(f"- … and {len(left):,} more on the full page")
    else:
        kept[-1] = kept[-1] + " …"
    return f"## {title}\n" + "\n".join(kept)


#: A bullet repeats what was already shown when this share of its subject words is already there (and every anchor).
REPEAT_SHARE = 0.8
_ANCHOR = re.compile(r"\[\[[^\]]+\]\]|https?://\S+|\b[\w-]+\.[a-z]{2,}\b|\d[\d.,:/-]*|\b[A-Z][\w'’-]+")


def _anchors(text: str) -> set[str]:
    """What makes a line a distinct fact even when its words repeat: numbers and dates, links and domains, wikilinks,
    and capitalised names past the line's first word."""
    from api.services import text_fold

    line = re.sub(r"^\s*[-*]\s+", "", text)
    return {text_fold.fold(m.group(0)).strip(".,:;") for m in _ANCHOR.finditer(line) if m.start() > 0
            or m.group(0)[:1].isdigit() or m.group(0).startswith(("[[", "http"))}


def _word(ch: str) -> bool:
    r"""``re``'s ``\w`` for one character: a Unicode letter or digit, or ``_`` (sre's own test)."""
    return ch.isalnum() or ch == "_"


def _shown_whole(anchor: str, folded: str) -> bool:
    r"""Is ``anchor`` in ``folded`` as a whole token — never inside a longer one (``40`` is not shown by ``400``, nor
    ``5`` by ``2025``; review of #488).

    Exactly ``re.search(r"(?<![\w.,:/-])" + re.escape(anchor) + r"(?![\w]|[.,:/-]\w)", folded)``, by ``str.find``
    over the occurrences only (speed 2026-10-29: the regex scanned the whole growing text once per anchor per bullet —
    2.0 s of 4.3 s across five recalls on the owner's bank; ``test_entity_body_shown_whole`` pins the equivalence)."""
    if not anchor:
        return re.search(r"(?<![\w.,:/-])(?![\w]|[.,:/-]\w)", folded) is not None
    n = len(anchor)
    i = folded.find(anchor)
    while i >= 0:
        before = folded[i - 1] if i > 0 else ""
        nxt = folded[i + n:i + n + 2]
        if not (before and (_word(before) or before in ".,:/-")):
            a = nxt[:1]
            if not (a and (_word(a) or (a in ".,:/-" and len(nxt) > 1 and _word(nxt[1])))):
                return True
        i = folded.find(anchor, i + 1)
    return False


class _Shown:
    r"""The text already shown, indexed so "is this anchor in it as a whole token?" costs a lookup, not a search of
    everything before it (lookup_speed, 2026-12-11: a page of 12,530 key facts took 5.0 s in :func:`collapse_repeats`,
    all of it under the interpreter lock, so every other answer waited with it).

    Same answer as :func:`_shown_whole` over the pieces joined by a space; ``test_entity_body_shown_whole`` pins it.
    :func:`_shown_whole` accepts a match only where no character of ``[\w.,:/-]`` stands before it, so a match starts
    where a maximal run of those characters starts (or at a character outside the class). Hence:

    - an anchor made of such characters alone is shown when it is a run of the text, or the start of one cut where
      :func:`_shown_whole` lets a token end (:meth:`_heads`);
    - any other anchor (a wikilink, an address with a query) holds a run closed on both sides, which the text must hold
      too: only the lines holding the rarest such run are searched."""

    def __init__(self, text: str) -> None:
        self._lines: list[str] = []
        self._heads: set[str] = set()
        self._odd: set[str] = set()              # runs with more places to end than are worth listing ("--------…")
        self._runs: dict[str, list[int]] = {}    # a run -> the lines holding it
        # An anchor comes from one line, so none spans a line break: line by line answers as the whole text would.
        for line in text.split("\n"):
            self.add(line)

    def add(self, line: str) -> None:
        at = len(self._lines)
        self._lines.append(line)
        for run in _RUN.findall(line):
            held = self._runs.get(run)
            if held is not None:
                if held[-1] != at:
                    held.append(at)
                continue
            self._runs[run] = [at]
            self._heads.add(run)
            cuts = [j for m in _RUN_MARKS.finditer(run) for j in range(m.start(), m.end())
                    if j + 1 == len(run) or not _word(run[j + 1])]
            if len(cuts) > 32:
                self._odd.add(run)
            else:
                self._heads.update(run[:j] for j in cuts if j)

    def holds(self, anchor: str) -> bool:
        if _RUN.fullmatch(anchor):
            return anchor in self._heads or any(_shown_whole(anchor, run) for run in self._odd)
        closed = [m.group(0) for m in _RUN.finditer(anchor) if m.end() < len(anchor)]
        if not closed or _SPANS_LINES.search(anchor):
            return _shown_whole(anchor, " ".join(self._lines))
        lines = min((self._runs.get(run, ()) for run in closed), key=len)
        return any(_shown_whole(anchor, self._lines[i]) for i in lines)


#: A maximal run of the characters :func:`_shown_whole` refuses before a match, and the marks inside one.
_RUN = re.compile(r"[\w.,:/-]+")
_RUN_MARKS = re.compile(r"[.,:/-]+")
#: A bullet's own start ("- ", "* ") after a space: only an anchor holding one could run from one shown line into the next.
_SPANS_LINES = re.compile(r"\s[-*]")


def collapse_repeats(lines: list[str], shown: str) -> tuple[list[str], int]:
    """``lines`` (a section's bullets) less those that only repeat ``shown`` or a bullet kept before them — render
    time only, the page is never edited (lean reads, 2026-10-27: one real page held 15 key facts saying about 4
    things, then said them again in its Article and History).

    Conservative on purpose: a bullet is folded only when every anchor it holds (a number, a date, a link, a name,
    :func:`_anchors`) is already shown AND at least :data:`REPEAT_SHARE` of its subject words are. A bullet carrying
    anything new — one date, one name — is kept, so a distinct fact is never dropped. Lines that are not bullets
    are always kept. Returns the kept lines and how many were folded."""
    from api.services import text_fold

    seen_terms = set(text_fold.subject_terms(shown))
    seen_anchors = _anchors(shown) | {text_fold.fold(w) for w in re.findall(r"\d[\d.,:/-]*", shown)}
    seen_text = _Shown(text_fold.fold(shown))
    kept: list[str] = []
    folded = 0
    for line in lines:
        if not line.lstrip().startswith(("- ", "* ")):
            kept.append(line)
            continue
        terms = text_fold.subject_terms(line)
        anchors = _anchors(line)
        new_anchor = any(a not in seen_anchors and not seen_text.holds(a) for a in anchors)
        share = (len(terms & seen_terms) / len(terms)) if terms else 1.0
        if not new_anchor and share >= REPEAT_SHARE:
            folded += 1
            continue
        kept.append(line)
        seen_terms |= terms
        seen_anchors |= anchors
        seen_text.add(text_fold.fold(line))
    return kept, folded


def _collapsed_section(title: str, content: str, shown: str) -> tuple[str, str]:
    """A section's content with repeated bullets folded (:func:`collapse_repeats`), the fold said in one line."""
    kept, folded = collapse_repeats(content.splitlines(), shown)
    if folded:
        kept.append(f"- ({folded:,} more line(s) here repeat the facts above; the full page has them)")
    return "\n".join(kept).strip(), shown + "\n" + content


def summarize_for_recall(body: str, *, max_chars: int = 3200, collapse: bool = False, facts_folded: bool = False) -> str:
    """Section-aware truncation that always leads with Summary + Key Facts.

    Byte-offset truncation can cut Key Facts (where specific figures live). This
    keeps Summary + Key Facts first — whole when they fit, and otherwise cut at
    whole lines with the cut said in words (``_clip_section``), Key Facts always
    keeping at least a third of the budget — then appends further canonical
    sections in priority order until the char budget is reached. The result is
    bounded by about ``max_chars`` whatever the page holds. ``collapse`` (recall, 2026-10-27) folds bullets that only
    repeat what is already shown (:func:`collapse_repeats`), saying how many in one line; the page is never edited.
    ``facts_folded``: the Key Facts were picked for a question and folded there, best first (``mcp_tools.pick_lines``);
    a second fold in page order would drop the picked fact for the weaker ones above it.
    """
    from api.services.claims import strip_claims_block
    sections = parse_sections(strip_claims_block(body))
    lead = sections.get("", "").strip()
    chosen: list[str] = []
    used = 0
    summary = sections.get("Summary", "").strip()
    facts = sections.get("Key Facts", "").strip()
    shown = summary
    if collapse and facts and facts_folded:
        shown = summary + "\n" + facts
    elif collapse and facts:
        # Lean reads (2026-10-27): a key fact that only repeats the Summary or an earlier fact is folded at render.
        facts, shown = _collapsed_section("Key Facts", facts, shown)
    floor = max_chars // 3
    facts_reserve = min(len(facts) + len("## Key Facts\n"), floor) if facts else 0
    # The leading tier, bounded:
    if summary:
        block = _clip_section("Summary", summary, max(max_chars - facts_reserve, floor))
        chosen.append(block)
        used += len(block)
    if facts:
        block = _clip_section("Key Facts", facts, max(max_chars - used, floor))
        chosen.append(block)
        used += len(block)
    # Fill remaining budget:
    for title in _RECALL_PRIORITY:
        if title in ("Summary", "Key Facts"):
            continue
        content = sections.get(title, "").strip()
        if collapse and content and title in ("History", "Open Questions"):
            content, shown = _collapsed_section(title, content, shown)
        if not content:
            continue
        block = f"## {title}\n{content}"
        if used + len(block) > max_chars and chosen:
            break
        if not chosen:
            block = _clip_section(title, content, max_chars)
        chosen.append(block)
        used += len(block)
    if not chosen:  # legacy flat body (no H2s)
        return (lead or body).strip()[:max_chars]
    return "\n\n".join(chosen)


_TERMINAL = (".", "!", "?", "…")


def summary_line(text: str, *, predicate: str = "") -> str:
    """One claim's text as a Summary sentence — deterministic, no LLM (F1 R-FX9).

    ``agentic_write`` used to open every page it created with ``<name> —
    created via agentic write.``; the owner's pages then showed nothing but that
    line and, under it, the claims fence as raw YAML. The claim being written is
    the only thing Cicada knows about a new page, so it becomes the first line:
    whitespace collapsed, a hyphenated predicate slug read as words when it
    appears as a whole token (``depends-on`` → ``depends on``; the mechanical
    fallback text is ``<subject> <predicate> <object>``), the first letter
    capitalised only when the first word is all lowercase (``iOS`` stays), and a
    period added when the text has no terminal punctuation."""
    line = " ".join((text or "").split())
    if not line:
        return ""
    if predicate and "-" in predicate:
        line = re.sub(rf"(?<![\w-]){re.escape(predicate)}(?![\w-])",
                      predicate.replace("-", " "), line, count=1)
    first = line.split(" ", 1)[0]
    if first[:1].islower() and first == first.lower():
        line = line[:1].upper() + line[1:]
    if not line.endswith(_TERMINAL):
        line += "."
    return line


def summary_from_claims(claims, *, limit: int = 3, max_chars: int = 240) -> str:
    """The first ``limit`` open claims as sentences, in page order, deduplicated,
    capped at ``max_chars`` on a word boundary (F1 R-FX10). Closed and superseded
    claims are not current beliefs, so they never write the Summary. Empty when
    nothing is open. Duck-typed on ``text`` / ``predicate`` / ``valid_to`` /
    ``superseded_by`` so this module keeps importing nothing from ``claims`` at
    module level."""
    sentences: list[str] = []
    seen: set[str] = set()
    for claim in claims or []:
        if getattr(claim, "valid_to", None) or getattr(claim, "superseded_by", None):
            continue
        if getattr(claim, "predicate", "") in ("happened", "milestone"):
            # G141: an open thread or plan is progress, not what the page IS —
            # a Summary never reads "Bob is connecting…".
            continue
        line = summary_line(getattr(claim, "text", ""), predicate=getattr(claim, "predicate", ""))
        if not line or line.lower() in seen:
            continue
        seen.add(line.lower())
        sentences.append(line)
        if len(sentences) == limit:
            break
    out = " ".join(sentences)
    if len(out) <= max_chars:
        return out
    return out[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def sections_to_fields(sections: dict) -> dict:
    """Convert a ``{title: markdown}`` sections dict into the STRUCTURED
    ``new_fields`` shape that :func:`merge_sections_fallback` /
    :func:`merge_sections_human_safe` consume (``summary`` str + ``key_facts`` /
    ``history_entries`` / ``links`` / ``open_questions`` bullet lists). Bullets
    are the ``- `` lines of each list section; non-canonical sections are ignored
    here (callers preserve those separately). Passing a raw sections dict to the
    merge helpers merges nothing — this adapter is the bridge.
    """
    def _bullets(s: str) -> list[str]:
        return [ln.strip()[2:].strip()
                for ln in (s or "").splitlines() if ln.strip().startswith("- ")]

    def _history_dicts(s: str) -> list[dict]:
        out = []
        for ln in (s or "").splitlines():
            ln = ln.strip()
            if not ln.startswith("- "):
                continue
            item = ln[2:].strip()
            if ": " in item:
                date, _, event = item.partition(": ")
                out.append({"date": date.strip(), "event": event.strip()})
            else:
                out.append({"date": "", "event": item})
        return out

    return {
        "summary": (sections.get("Summary", "") or "").strip(),
        "key_facts": _bullets(sections.get("Key Facts", "")),
        "history_entries": _history_dicts(sections.get("History", "")),
        "links": _bullets(sections.get("Links", "")),
        "open_questions": _bullets(sections.get("Open Questions", "")),
    }
