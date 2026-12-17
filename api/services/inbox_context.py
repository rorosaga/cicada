"""G115 Phase 1 / G97 — the cause behind an inbox item, resolved at read.

Every inbox item already points at the conversation that raised it: a
clarification carries ``source_episode``, a conflict's option claims carry
``source_episodes``, and the subject page carries ``source_episodes``. Until
this module that link stopped at the API boundary — ``_item_from_file`` mapped
eighteen keys and never read it — so the app could not show "you were talking
about X in <that conversation>", which is what the owner asked for (G97).

Three rules, all from the G115 ruling:

* **Engine-free and bounded.** Reads go through ``bank_index`` (frontmatter
  cached per file, bodies read lazily) and an entity's claims block is parsed
  at most once per :class:`InboxContext`. G97 measured 43/49 live items reaching
  an episode in ~100 ms with zero LLM, git or vector calls; the budget test in
  ``test_inbox_context.py`` keeps it there.
* **Spans, not copies.** The excerpt is computed from the episode body and the
  mention offsets with it — nothing is written back and nothing reaches the
  ledger. The process remembers an excerpt only while the episode's
  ``(mtime, size)`` and the span inputs are the ones it was cut from. A rewritten episode changes what the card
  shows instead of highlighting the wrong words (the G118 rail).
* **Served, never hidden.** When no tier resolves, the card carries the literal
  ``[ no source recorded ]`` so the person sees that provenance is missing
  rather than a card that quietly lost its context.
"""

from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from api.services import bank_index, evidence, evidence_window, inbox_questions
from api.services.id_utils import sanitize_id
from api.services import sensitive_titles

_log = logging.getLogger(__name__)

NO_SOURCE = "[ no source recorded ]"
EXCERPT_RADIUS = 240
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


@dataclass
class Excerpt:
    excerpt: str
    mention_offsets: list[list[int]] = field(default_factory=list)
    start: int | None = None
    end: int | None = None
    #: A conversation's window (`evidence_window.chat`): one entry per turn shown, as offsets into ``excerpt``.
    turns: list = field(default_factory=list)
    #: More words come before / after what is shown (a sentence-aligned cut, never a quote that just stops).
    cut_before: bool = False
    cut_after: bool = False
    #: What the Reader's rows read from the document to attribute a turn, for a conversation (`provenance._relay`,
    #: `meeting_transcripts.meeting_wire`): the relay record and the meeting's facts, as the Reader's wire has them.
    relay: dict | None = None
    meeting: dict | None = None


@dataclass
class Cause:
    tier: str = "none"
    episode_id: str | None = None
    timestamp: str | None = None
    conversation_id: str | None = None
    harness: str | None = None
    origin: str | None = None
    conversation_title: str | None = None
    excerpt: str = NO_SOURCE
    mention_offsets: list[list[int]] = field(default_factory=list)
    start: int | None = None
    end: int | None = None
    span_kind: str = "derived"
    #: What reads the excerpt as a conversation (owner 2026-11-24): the turns shown, who spoke each (``EpisodeTurn``'s
    #: shape plus the two cuts), and the episode's own ``source`` and ``correspondent`` so the app names the other side.
    turns: list = field(default_factory=list)
    cut_before: bool = False
    cut_after: bool = False
    source: str | None = None
    correspondent: str | None = None
    #: The episode's relay record and meeting facts, so the card's rows attribute a turn as the Reader does (a relayed
    #: person's turn is "relayed by <app>", never the agent's name; a meeting names every run). Null for any other.
    relay: dict | None = None
    meeting: dict | None = None
    #: Where the mention is in the episode's own text (absolute scalar offsets), whatever the excerpt was cut from —
    #: what "Show in conversation" lands on. ``start + mention_offsets[0]`` is the same place for a plain excerpt only.
    focus: list | None = None

    def to_wire(self) -> dict:
        return {
            "episode_id": self.episode_id, "timestamp": self.timestamp,
            "conversation_id": self.conversation_id, "harness": self.harness, "origin": self.origin,
            "conversation_title": self.conversation_title, "excerpt": self.excerpt,
            "mention_offsets": [list(p) for p in self.mention_offsets],
            "start": self.start, "end": self.end, "tier": self.tier, "span_kind": self.span_kind,
            "turns": [asdict(t) for t in self.turns], "cut_before": self.cut_before, "cut_after": self.cut_after,
            "source": self.source, "correspondent": self.correspondent, "focus": self.focus,
            "relay": self.relay, "meeting": self.meeting,
        }


def locate_mention(text: str, name: str, entity_id: str) -> tuple[int, int] | None:
    """First occurrence of the entity in ``text`` (case-insensitive).

    Tries the display name, then the id with hyphens as spaces and as-is, then
    any name token of ≥ 4 chars — a person is usually mentioned by surname, a
    project by one word of its name. ``None`` when nothing matches; the caller
    then excerpts the head of the body with no offsets rather than faking one.
    """
    low = (text or "").lower()
    candidates = [name or "", (entity_id or "").replace("-", " "), entity_id or ""]
    candidates += [t for t in _TOKEN_RE.findall(name or "") if len(t) >= 4]
    for cand in candidates:
        c = cand.strip().lower()
        if not c:
            continue
        i = low.find(c)
        if i >= 0:
            return (i, i + len(c))
    return None


def excerpt_around(text: str, span: tuple[int, int] | None, *, radius: int = EXCERPT_RADIUS) -> Excerpt:
    """±``radius`` chars around ``span``, cut on word boundaries, offsets rebased.

    The window never starts or ends mid-word: the start advances to the next
    whitespace when it would split one, the end retreats likewise. Offsets in
    the result index the EXCERPT; ``start``/``end`` are the window's absolute
    offsets so a viewer can hand them to ``GET /episodes/{id}/span`` — which is
    only true if they are kept in step with the trimming, so every return path
    slices ``text[start:end]`` rather than ``.strip()``-ing a copy.
    """
    text = text or ""
    if not text:
        return Excerpt(excerpt="")
    if span is None:
        end = min(len(text), 2 * radius)
        if end < len(text):
            cut = text.rfind(" ", 0, end)
            end = cut if cut > 0 else end
        start = 0
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        return Excerpt(excerpt=text[start:end], start=start, end=end)
    m_start, m_end = span
    start = max(0, m_start - radius)
    end = min(len(text), m_end + radius)
    if start > 0 and not text[start - 1].isspace():
        nxt = text.find(" ", start, m_start)
        if nxt >= 0:
            start = nxt + 1
    if end < len(text) and not text[end].isspace():
        prev = text.rfind(" ", m_end, end)
        if prev >= 0:
            end = prev
    window = text[start:end]
    lead = len(window) - len(window.lstrip())
    trail = len(window) - len(window.rstrip())
    start += lead
    end -= trail
    excerpt = text[start:end]
    return Excerpt(excerpt=excerpt, mention_offsets=[[m_start - start, m_end - start]], start=start, end=end)


class InboxContext:
    """Per-``load_inbox`` read cache: one scandir each of ``episodes/`` and
    ``entities/``, the frontmatter of only the pages a lookup lands on (via
    ``bank_index``'s cache, so a warm process parses nothing that did not
    move) and entity claim blocks parsed at most once per context."""

    def __init__(self, memory_path: Path, *, today: str):
        self.memory_path = Path(memory_path)
        self.today = today
        # stem -> filename (the listing), and the sanitized-stem aliases, built on the first miss.
        self._episodes: dict[str, str] | None = None
        self._entities: dict[str, str] | None = None
        self._aliases: dict[str, str] | None = None
        self._files: dict[tuple[str, str], bank_index.IndexedFile | None] = {}
        self._claims: dict[str, list] = {}
        self._bodies: dict[str, str] = {}
        self._check_vocab = None
        self._untimed: frozenset[str] | None = None
        self._owner: tuple[str | None] | None = None

    # ---------- indices ----------

    # Both indices are directory listings (one scandir, no parse); a page is parsed only when a lookup
    # lands on it (`bank_index.file`, sharing its cache). Listing AND parsing every page on the first
    # lookup cost a fresh process ~0.7 s (3,600 pages, 1,500 episodes) for the one or two pages a
    # recall's inbox block reads.

    def _read(self, subdir: str, filename: str | None):
        if filename is None:
            return None
        key = (subdir, filename)
        if key not in self._files:
            self._files[key] = bank_index.file(self.memory_path, subdir, filename)
        return self._files[key]

    def owner_id(self) -> str | None:
        """The person's own page id (``_state.md``), read once per context."""
        if self._owner is None:
            from api.services import everyday_names

            self._owner = (everyday_names.owner_id(self.memory_path),)
        return self._owner[0]

    def episode(self, ep_id: str | None):
        if not ep_id:
            return None
        if self._episodes is None:
            self._episodes = {n[: -len(".md")]: n for n in bank_index.stamps(self.memory_path, "episodes")}
        return self._read("episodes", self._episodes.get(str(ep_id)))

    def entity(self, entity_id: str | None):
        """The subject page, by stem then by ``sanitize_id`` of the stem.

        ``load_inbox``'s own ``_subject_gone`` gate resolves through
        ``id_utils.resolve_entity_file``, which is tolerant (exact slug →
        sanitized → case-insensitive stem scan). This index is an exact dict
        lookup, so without the sanitized fallback an item whose ``entity_id``
        is a display name would pass the gate and then silently lose its
        entity tier and its ``entity_type``. The case-insensitive scan is
        deliberately NOT mirrored: it is O(files) per miss, and a miss here
        degrades to ``[ no source recorded ]``, never to a wrong card.
        """
        if not entity_id:
            return None
        if self._entities is None:
            self._entities = {n[: -len(".md")]: n for n in bank_index.stamps(self.memory_path, "entities")}
        key = str(entity_id)
        if key in self._entities:  # an exact stem always wins over a sanitized alias
            page = self._read("entities", self._entities[key])
            if page is not None:
                return page
        if self._aliases is None:
            self._aliases = dict(self._entities)
            for stem, filename in sorted(self._entities.items()):
                self._aliases.setdefault(sanitize_id(stem), filename)
        for candidate in (key, sanitize_id(key)):
            page = self._read("entities", self._aliases.get(candidate))
            if page is not None:
                return page
        return None

    def entity_type(self, entity_id: str | None) -> str | None:
        page = self.entity(entity_id)
        if page is None:
            return None
        value = page.frontmatter.get("type")
        return str(value) if value else None

    def entity_last_referenced(self, entity_id: str | None) -> str | None:
        page = self.entity(entity_id)
        if page is None:
            return None
        value = page.frontmatter.get("last_referenced")
        return str(value) if value else None

    def claims(self, entity_id: str | None) -> list:
        """The subject's claims, parsed once. Unparseable → ``[]`` (a corrupt
        claims block must not hide the card; the resolve path is where it
        refuses loudly)."""
        if not entity_id:
            return []
        if entity_id not in self._claims:
            page = self.entity(entity_id)
            parsed: list = []
            if page is not None:
                try:
                    from api.services.claims import parse_claims

                    parsed = parse_claims(page.body())
                except Exception:
                    parsed = []
            self._claims[entity_id] = parsed
        return self._claims[entity_id]

    def untimed(self) -> frozenset[str]:
        """Episode ids that are no time signal (a memory export entry, a watched day), read once per context and only
        when a card asks how many conversations its page was said in (the quick review, 2026-10-19)."""
        if self._untimed is None:
            from api.services import episode_time

            self._untimed = episode_time.untimed_ids(self.memory_path)
        return self._untimed

    def check_vocab(self):
        """G61 phase 2 S2: the predicate vocabulary ``source_check`` reads, built
        once per read (the seed + the bank's ``_predicates.yaml``). Imported here
        so this module keeps no dependency on the claim layer."""
        if self._check_vocab is None:
            from api.services import source_check

            self._check_vocab = source_check.vocab_for(self.memory_path)
        return self._check_vocab

    def _body(self, ep) -> str:
        if ep.stem not in self._bodies:
            try:
                self._bodies[ep.stem] = ep.body()
            except Exception:
                self._bodies[ep.stem] = ""
        return self._bodies[ep.stem]

    def _cut(self, ep, ep_id: str, body: str, span: tuple[int, int] | None, names: tuple[str, ...]) -> "Excerpt":
        """The words shown for one mention (owner 2026-11-24): a conversation as its turns, anything else as whole
        sentences (`evidence_window`); a mention that cannot be shown whole falls back to sentences. A secret held
        (G235) is in neither: the window never reaches one, and the question loses its quote before it loses itself."""
        if not body:
            return Excerpt(excerpt="")
        fm: dict = {}
        held: tuple = ()
        override = None
        gaps: tuple = ()
        if evidence.is_episode_id(ep_id):
            from api.services import authorship, source_spans

            # The cached frontmatter never holds the `turns` sidecar (who spoke when); this read has it, cached by stamp.
            fm = bank_index.with_turns(ep) or {}
            override = authorship.of(fm)
            gaps = evidence.gap_ranges(fm, body)
            held = source_spans.held_ranges(ep_id, fm, body, override=override, gaps=gaps)
        if span is None:
            q = evidence_window.sentences(body, None, held=held)
            return Excerpt(excerpt=q.text, start=q.start, end=(q.start or 0) + len(q.text), cut_after=q.cut_after)
        if fm:
            try:
                found = self._conversation(fm, body, span, names, held, override, gaps)
            except Exception as exc:  # noqa: BLE001 — one odd episode loses its chat, never the question
                _log.warning("inbox: a conversation window failed (%s); the quote stands", type(exc).__name__)
                found = None
            if found is not None:
                return found
        q = evidence_window.sentences(body, span, names=list(names), held=held)
        return Excerpt(excerpt=q.text, mention_offsets=q.offsets, start=q.start, end=(q.start or 0) + len(q.text),
                       cut_before=q.cut_before, cut_after=q.cut_after)

    def _conversation(self, fm: dict, body: str, span: tuple[int, int], names: tuple[str, ...], held: tuple,
                      override, gaps: tuple) -> "Excerpt | None":
        """The turns around ``span`` when the episode reads as a chat, else ``None``. One parse of the markers the
        Reader's own turns come from (`provenance.episode_document`'s inputs), no model, nothing written. It also
        carries what the Reader's rows read from the document to say who spoke (``relay``, the meeting's facts), the
        same values the Reader computes, so a card never attributes a turn differently from the Reader."""
        from api.services import meeting_transcripts, provenance

        turns = evidence.turns(body, stamps=evidence.turn_stamps(fm), override=override, gaps=gaps)
        if not evidence_window.conversation(turns, fm):
            return None
        meeting = fm.get("meeting") if meeting_transcripts.is_meeting(fm) else None
        summary = None
        if meeting is not None:
            first = next(iter(turns), None)
            if first is not None and first.role == "assistant" \
                    and meeting_transcripts.is_summary_turn(body[first.content_start:first.end]):
                summary = first.index

        def display(turn):
            if meeting is not None and turn.role == "speaker":
                return meeting_transcripts.speaker_display(turn.marker, meeting)
            return turn.speaker, None

        quote = evidence_window.chat(body, turns, span, held=held, names=list(names), display=display, skip=summary)
        if quote is None:
            return None
        relay = provenance._relay(fm)
        return Excerpt(excerpt=quote.text, mention_offsets=quote.offsets, turns=quote.turns,
                       cut_before=quote.cut_before, cut_after=quote.cut_after,
                       relay=relay.model_dump() if relay is not None else None,
                       meeting=meeting_transcripts.meeting_wire(fm, summary_turn=summary))

    def _excerpt(self, ep, ep_id: str, claim, name: str, entity_id: str,
                 names: tuple[str, ...] = ()) -> tuple["Excerpt", str, tuple[int, int] | None]:
        """The cut for one candidate, remembered per episode state (speed 2026-10-29: reading 235 episode bodies and
        lower-casing each to find a name was ~30 % of a load). The key is everything the cut reads: the episode's
        path and ``(mtime, size)``, the claim's span rows into it, the name, the id and the other spellings to mark."""
        spans = None
        if claim is not None:
            spans = tuple((e.start, e.end, e.hash) for e in (getattr(claim, "evidence", None) or [])
                          if getattr(e, "is_span", lambda: False)() and e.episode == ep_id)
        key = (str(ep.path), ep.mtime_ns, ep.size, ep_id, spans, name, entity_id, names)
        with _EXCERPTS_LOCK:
            hit = _EXCERPTS.get(key)
            if hit is not None:
                _EXCERPTS.move_to_end(key)
                return hit
        body = self._body(ep)
        span, span_kind = None, "derived"
        if claim is not None:
            span = _asserted_span(claim, ep_id, body)
            if span is not None:
                span_kind = "asserted"
        if span is None:
            span = locate_mention(body, name, entity_id)
        out = (self._cut(ep, ep_id, body, span, names), span_kind, span)
        with _EXCERPTS_LOCK:
            _EXCERPTS[key] = out
            while len(_EXCERPTS) > _EXCERPTS_MAX:
                _EXCERPTS.popitem(last=False)
        return out

    # ---------- cause ----------

    #: Per side, how many of a page's own conversations (newest first) a person pair's card may read for its excerpt.
    PAIR_EPISODES = 6

    def _pair_episode(self, fm: dict, item_ep: str) -> str | None:
        """Owner 2026-11-04 (`pair_evidence`): the card of "Is A the same as B?" about PEOPLE shows a conversation that
        names both — the item's own when it does, else one of the two pages' own conversations that does, else one the
        lexical index holds with both (one query, no build; derived on read). ``None``: keep the usual tiers (the item's own conversation names both, or none
        of these does — Sleep retires a person question no conversation pairs)."""
        from api.services import pair_evidence

        if str(fm.get("kind") or "") != "merge_suggestion":
            return None
        a_id, b_id = str(fm.get("entity_id") or ""), str(fm.get("merge_target_hint") or "")
        person = str(fm.get("suggested_classification") or "").lower().startswith("person") or "person" in (
            str(self.entity_type(a_id) or "").lower(), str(self.entity_type(b_id) or "").lower())
        if not person or not b_id:
            return None
        a_names = pair_evidence.side_names(self.memory_path, a_id, str(fm.get("entity_name") or ""))
        b_names = pair_evidence.side_names(self.memory_path, b_id, "")

        def both(ep_id: str) -> bool:
            ep = self.episode(ep_id)
            if ep is None:
                return False
            body = self._body(ep)
            return pair_evidence.names_in(a_names, body) and pair_evidence.names_in(b_names, body)

        if item_ep and both(item_ep):
            return None
        for eid in (a_id, b_id):
            page = self.entity(eid)
            eps = [str(e) for e in ((page.frontmatter.get("source_episodes") or []) if page is not None else [])]
            for ep_id in eps[-self.PAIR_EPISODES:][::-1]:
                if ep_id != item_ep and both(ep_id):
                    return ep_id
        # Last, the lexical index as it is: rare — Sleep retires a person question that no conversation pairs, so this is
        # a card whose pairing conversation is older than its pages' recent ones. Every rebuild of the list runs it for
        # each such card (`inbox_service.load_inbox`): one query, never `search_service.search`, which cost 16 s a rebuild
        # with no index yet and 0.33 s with one at the owner's scale (G209, 2026-11-05).
        found = pair_evidence.pair_episode(self.memory_path, a_names, b_names, fresh=False)
        return found if found and found != item_ep else None

    def _pair_names(self, fm: dict) -> tuple[str, ...]:
        """Every spelling of the two sides of a "same one?" question, so the words that name either are marked in the
        quote (owner 2026-11-24: "the part where [the name] is mentioned … highlighted"). Empty for any other kind."""
        from api.services import pair_evidence

        a_id, b_id = str(fm.get("entity_id") or ""), str(fm.get("merge_target_hint") or "")
        if str(fm.get("kind") or "") != "merge_suggestion" or not b_id:
            return ()
        names = pair_evidence.side_names(self.memory_path, a_id, str(fm.get("entity_name") or ""))
        names += pair_evidence.side_names(self.memory_path, b_id, "")
        return tuple(dict.fromkeys(n for n in names if len(n) >= 3))

    def cause_for(self, fm: dict, options: list[dict]) -> Cause:
        """The three tiers of G97, first hit wins (R1)."""
        # G129 slice 2: a `removal` item was raised by a browser sync, not a
        # conversation — none of the three episode-anchored tiers below apply
        # (there is no episode to excerpt). The item carries its own real
        # provenance directly (`synced_at`, `browser`); serve THAT as tier
        # "item" instead of falling through to `[ no source recorded ]`, which
        # would be honest but would throw away provenance the item actually
        # has.
        if str(fm.get("kind", "") or "") == "removal":
            at = _opt(fm.get("synced_at"))
            if at is None:
                return Cause()
            browser = _opt(fm.get("browser")) or _opt(fm.get("channel")) or "a browser"
            url = _opt(fm.get("url"))
            excerpt = f"Removed from {browser}" + (f": {url}" if url else "")
            return Cause(tier="item", timestamp=at, origin=_opt(fm.get("channel")), excerpt=excerpt)
        entity_id = str(fm.get("entity_id", "") or "")
        name = str(fm.get("entity_name", "") or "")
        # Ordered + deduped: the item's own `claim_id` is normally ALSO one of
        # the options' (it is the claim Sleep proposed), and a duplicate would
        # push the same episode into `candidates` twice.
        claim_ids: list[str] = []
        for cid in [o.get("claim_id") for o in options] + [fm.get("claim_id")]:
            cid = str(cid or "").strip()
            if cid and cid not in claim_ids:
                claim_ids.append(cid)

        candidates: list[tuple[str, str | None, object]] = []
        item_ep = str(fm.get("source_episode", "") or "").strip()
        pair_ep = self._pair_episode(fm, item_ep)
        if pair_ep:
            candidates.append(("item", pair_ep, None))
        if item_ep:
            candidates.append(("item", item_ep, None))
        # A which-one question that took others in (ruling 83) came up in each of their conversations: the card may draw any.
        from api.services import which_one

        for more in which_one.episodes_of(fm):
            if more != item_ep:
                candidates.append(("item", more, None))
        by_id = {c.id: c for c in self.claims(entity_id)} if claim_ids else {}
        option_claims = [by_id[c] for c in claim_ids if c in by_id]
        option_claims.sort(key=lambda c: str(c.recorded_at or c.valid_from or ""), reverse=True)
        for claim in option_claims:
            eps = list(claim.source_episodes or [])
            if eps:
                candidates.append(("claim", eps[-1], claim))
        page = self.entity(entity_id)
        if page is not None:
            eps = list(page.frontmatter.get("source_episodes") or [])
            if eps:
                candidates.append(("entity", str(eps[-1]), None))

        names = self._pair_names(fm)
        for tier, ep_id, claim in candidates:
            ep = self.episode(ep_id)
            if ep is None:
                continue
            ex, span_kind, at = self._excerpt(ep, ep_id, claim, name, entity_id, names)
            efm = ep.frontmatter
            correspondent = efm.get("correspondent")
            return Cause(
                tier=tier, episode_id=ep.stem,
                timestamp=_opt(efm.get("timestamp")),
                conversation_id=_opt(efm.get("session_id")) or _opt(efm.get("source_id")),
                harness=_opt(efm.get("harness")), origin=_opt(efm.get("origin")) or _opt(efm.get("source")),
                conversation_title=_opt(sensitive_titles.title_shown(efm.get("title"), efm)),
                excerpt=ex.excerpt, mention_offsets=ex.mention_offsets, start=ex.start, end=ex.end,
                span_kind=span_kind, focus=list(at) if at is not None and ex.mention_offsets else None,
                turns=ex.turns, cut_before=ex.cut_before, cut_after=ex.cut_after,
                relay=ex.relay, meeting=ex.meeting,
                source=_opt(efm.get("source")),
                correspondent=_opt(correspondent.get("name")) if isinstance(correspondent, dict) else None,
            )
        return Cause()


#: Excerpts cut, keyed on what they were cut from (`InboxContext._excerpt`); bounded, process-local, disposable.
_EXCERPTS: "OrderedDict[tuple, tuple[Excerpt, str, tuple[int, int] | None]]" = OrderedDict()
_EXCERPTS_LOCK = threading.Lock()
_EXCERPTS_MAX = 4096


def _asserted_span(claim, ep_id: str, body: str) -> tuple[int, int] | None:
    """A G118 evidence span on the claim, into THIS episode, and not stale."""
    from api.services import evidence as ev

    for e in getattr(claim, "evidence", None) or []:
        if not getattr(e, "is_span", lambda: False)() or e.episode != ep_id:
            continue
        # G118 slice 2 (R-PB14): a conversation that continued after the
        # span was minted keeps its exact quote (`grown`); only `stale` falls
        # back to the derived name match.
        if ev.span_status(body, end=e.end, hash=e.hash) == ev.SPAN_STALE:
            continue
        if 0 <= e.start < e.end <= len(body):
            return (e.start, e.end)
    return None


def _opt(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def cause_line(cause: Cause | dict | None, today: str) -> str:
    """One line for a terminal/agent: ``“…excerpt…” — from "Title" · harness · age``.

    Shared by the MCP renderer and the docs so the two surfaces never phrase
    provenance differently. Tier ``none`` is the literal ``[ no source recorded ]``.

    An empty excerpt drops the quote and keeps ``from "Title" · harness · age``
    (G135 final review): a remote connector without the ``sources`` scope is
    handed a cause with its excerpt blanked (R-R22 — the person's words, word
    for word, are opt-in), and ``“” — from …`` would read as a quote of nothing.
    """
    if cause is None:
        return NO_SOURCE
    c = cause if isinstance(cause, dict) else cause.to_wire()
    if c.get("tier", "none") == "none":
        return NO_SOURCE
    raw = str(c.get("excerpt") or "")
    turns = c.get("turns") or []
    if raw and turns:
        # A conversation's excerpt carries no markers (the app draws each turn by its own side); an agent still reads who
        # said what, as it did when the excerpt was raw text.
        raw = " ".join(
            f"{t.get('marker') or t.get('role') or 'user'}: {raw[int(t.get('content_start', 0)):int(t.get('end', 0))]}"
            for t in turns if isinstance(t, dict))
    excerpt = re.sub(r"\s+", " ", raw).strip()
    if len(excerpt) > 200:
        excerpt = excerpt[:199].rstrip() + "…"
    where = [f'from "{c["conversation_title"]}"' if c.get("conversation_title") else f"from {c.get('episode_id')}"]
    if c.get("harness") or c.get("origin"):
        where.append(str(c.get("harness") or c.get("origin")))
    age = inbox_questions.humanize_age(c.get("timestamp"), today)
    if age != "unknown":
        where.append(age)
    return (f"“{excerpt}”: " if excerpt else "") + " · ".join(where)
