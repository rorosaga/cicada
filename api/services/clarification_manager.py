"""Clarification queue — holds entities Cicada couldn't confidently extract.

A clarification is created when Stage 1 says only the person can tell who or what
a name is and something rests on it (``ask_person``, G239); a low confidence alone
asks nothing, the name waits in the index. Three resolution paths exist:

1. **Organic** — a later sleep cycle extracts the same entity with confidence
   >= 0.6 and the pending clarification is auto-resolved, unless it was asked on
   purpose (``why_asked``): that one stays with the person.
2. **Agent-initiated** — Bookworm surfaces the clarification when the current
   query touches it, letting the agent ask in conversation flow.
3. **Manual** — the user answers via the companion app.

Clarifications are stored as markdown files under the unified
``memory/inbox/`` directory (``inbox-NNN.md`` with ``kind: clarification`` or
``kind: merge_suggestion``) so they share one read path with decay/conflict
items and show up in the companion app's single Inbox view.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from loguru import logger
from thefuzz import fuzz

from api.services import markdown_parser
from api.services.id_utils import resolve_entity_file, sanitize_id

ORGANIC_RESOLUTION_THRESHOLD = 0.6

_CLARIFICATION_KINDS = ("clarification", "merge_suggestion")
_DUPLICATE_PREFIX = "possible duplicate"


class ClarificationManager:
    def __init__(self, memory_path: Path):
        self.memory_path = Path(memory_path)
        self.dir = self.memory_path / "inbox"
        self.dir.mkdir(parents=True, exist_ok=True)

    # ---------- Creation ----------

    def create(
        self,
        entity_name: str,
        source_episode: str,
        uncertainty_type: str,
        suggested_classification: str,
        suggested_confidence: float,
        source_context: str,
        source_episode_timestamp: str | None = None,
        heard_in: dict | None = None,
        same_title: list[str] | None = None,
        target_id: str | None = None,
        why_asked: str | None = None,
    ) -> str | None:
        """Create a clarification file. Returns its id, or None if duplicate.

        ``why_asked`` (G239): the model's clause on why only the person can answer this, said on the card. Its presence
        also marks a question asked on purpose, which no lookup answers and no "said in passing" rule closes.

        ``same_title`` / ``target_id`` (G227): a mention titled exactly as one or more pages — the candidate's own id
        is the merge target (a name two pages share never resolves to one), and every page sharing the title is kept
        (``same_title``) so the question names each one (`inbox_wording`).

        ``source_episode_timestamp`` is the ISO timestamp of the conversation
        that originally triggered the clarification. Persisting it lets the
        resolution paths (answer, merge) stamp entities with the real source
        conversation date instead of today's date — keeping chronology
        consistent with the resolver/conflict pipeline, which uses the source
        episode timestamps to set ``created`` and ``last_referenced``.
        """
        from api.services.inbox_generator import find_open

        is_duplicate = (uncertainty_type or "").strip().lower().startswith(
            _DUPLICATE_PREFIX
        )
        kind = "merge_suggestion" if is_duplicate else "clarification"
        if is_duplicate and same_title:
            # 2026-12-21: Stage 2 finds a title's pages whatever their status (a name said again may bring one back), but a
            # question never offers one nobody sees any more.
            from api.services import which_one

            same_title, target_id = which_one.offerable(self.memory_path, same_title, target_id)
        # §2.2 dedup key: (entity_id, uncertainty_type) for a clarification,
        # the sorted entity pair for a merge suggestion. A collision is a
        # RE-ASK of the same question — bump `updated_date` and write nothing.
        second = (
            (target_id or self._merge_target_hint(uncertainty_type) or "")
            if is_duplicate
            else (uncertainty_type or "")
        )
        # G113 slice 3b (R5) — a pair the user already rejected ("these are NOT
        # the same entity") is never re-proposed. Checked only for a duplicate
        # suggestion: a plain clarification's `second` is the uncertainty type,
        # not an entity, so it is never a pair `merge_rejections` would hold.
        if is_duplicate and second:
            from api.services import merge_rejections

            if merge_rejections.is_rejected(self.memory_path, sanitize_id(entity_name), second):
                logger.info(
                    "clarification: merge pair (%s, %s) was rejected by the user, not re-proposing",
                    entity_name, second,
                )
                return None
            from api.services import silence_close

            if silence_close.asked_and_quiet(self.memory_path, sanitize_id(entity_name), second, source_episode):
                logger.info("clarification: merge pair went unanswered and nothing new was said, not proposing")
                return None
            own = self.memory_path / "entities" / f"{sanitize_id(entity_name)}.md"
            if not own.is_file() and merge_rejections.said_same(self.memory_path, entity_name) == second:
                # 2026-12-10 (G274): the person already said they are one; the "yes" holds as the "no" above does. A name
                # that has a page of its own again is still asked about: two pages are there to join.
                logger.info("clarification: the person already said this pair is one, not proposing")
                return None
            from api.services import pending_store

            if second in pending_store.apart_of(self.memory_path, entity_name):
                # G227: the person already said the mention held under this name is another one — never asked again.
                return None
            # 2026-10-29: the record already says the two are two things (a part and its whole, a product and its
            # maker…, `entity_relations.known`) — never a person pair, whose identity takes the person's words.
            from api.services import entity_relations

            if (not str(suggested_classification or "").lower().startswith("person")
                    and entity_relations.known(self.memory_path, sanitize_id(entity_name), second)):
                logger.info("clarification: merge pair already related on the record, not proposing")
                return None
            # Owner 2026-11-04 (`pair_evidence`): the owner's page is never paired with another person without the
            # person's own words naming themselves so; two people are asked about only on a conversation that names
            # both, which becomes the question's evidence; "Cicada's guess" is a guess about the pair, bounded.
            from api.services import pair_evidence

            person = (str(suggested_classification or "").lower().startswith("person")
                      or pair_evidence._is_person_page(self.memory_path, second))
            if person and pair_evidence.answered_by_check(self.memory_path, sanitize_id(entity_name), second):
                logger.info("clarification: a check already answered who this handle is, not proposing")
                return None
            verdict = pair_evidence.judge(
                self.memory_path, a_id=sanitize_id(entity_name), a_name=entity_name, b_id=second,
                b_name=self._duplicate_candidate(uncertainty_type) or "", person=person,
                source_episode=str(source_episode or ""), base=suggested_confidence, fresh=False,
                two_places=bool(isinstance(heard_in, dict) and heard_in.get("mention") and heard_in.get("page")))
            if not verdict.ask:
                logger.info("clarification: duplicate question not asked ({})", verdict.reason)
                return None
            if verdict.episode and verdict.episode != source_episode:
                source_episode = verdict.episode
                source_episode_timestamp = pair_evidence.episode_timestamp(self.memory_path, verdict.episode)
            suggested_confidence = verdict.guess
        if not is_duplicate:
            from api.services import inbox_tend

            if inbox_tend.known_already(self.memory_path, {"entity_id": sanitize_id(entity_name), "entity_name": entity_name}):
                logger.info("clarification: the record already says who this is, not asking")
                return None
        open_path = find_open(self.memory_path, kind, sanitize_id(entity_name), second)
        if open_path is None and is_duplicate and same_title and len(same_title) >= 2:
            # G227 (owner 2026-10-29): one question per mention, never one per pair — a mention already asked about
            # through another of the pages that share its name is the same question.
            open_path = next((p for p in (find_open(self.memory_path, kind, sanitize_id(entity_name), str(pid))
                                          for pid in same_title if str(pid) != second) if p is not None), None)
        which: list[str] = []
        if (is_duplicate and not (same_title and len(same_title) >= 2)
                and not (isinstance(heard_in, dict) and heard_in.get("mention") and heard_in.get("page"))
                and resolve_entity_file(self.memory_path, sanitize_id(entity_name)) is None):
            # Ruling 83 (2026-11-26): a mention that could be two or more known pages is asked once, as "were you talking about
            # A or B?" — born so, never as one pairwise question the nightly rewrite (`which_one.tend`) has to convert. Only for a
            # held mention with no page of its own (as `which_one_reader.case_for` takes it): a question about two PAGES (a
            # nickname's page against a full name's, `role_people.ask_same`) is the pairwise question it always was.
            from api.services import which_one

            which = which_one.candidates_for(self.memory_path, entity_name, [second] if second else [])
            if second and second not in which:
                which = []   # the page the question is about is not one it may offer (faded, not on disk yet): it keeps its form
            if which and open_path is None:
                open_path = which_one.open_question(self.memory_path, entity_name)   # the one open is the question
        if open_path is None and why_asked and not is_duplicate:
            # G239: one question a name, whatever the mention's own wording made of its type.
            open_path = self._open_question(sanitize_id(entity_name))
        if open_path is not None:
            parsed = markdown_parser.parse(open_path)
            parsed.frontmatter["updated_date"] = str(date.today())
            if why_asked and not is_duplicate and not parsed.frontmatter.get("why_asked"):
                # G239: the model now says something rests on a question already open, raised before it had a stake.
                parsed.frontmatter["why_asked"] = str(why_asked)
            markdown_parser.write(open_path, parsed.frontmatter, parsed.body)
            return None

        clar_id = self._next_id()
        confidence = round(float(suggested_confidence), 2)
        required_input = "merge" if is_duplicate else "freetext"
        frontmatter: dict = {
            "kind": kind,
            "required_input": required_input,
            "status": "pending",
            "priority": confidence,
            "entity_id": sanitize_id(entity_name),
            "entity_name": entity_name,
            # G97: for every non-conflict kind the card renders `entity_name`
            # on line 1 and `title` on line 2 (`InboxCardView.swift:64,69`) —
            # an identical string twice ("<name> / <name>") was the duplicated
            # subtitle. The title is now the question (G115 §1). The merge form
            # names the CANDIDATE as the person wrote it, never
            # `_merge_target_hint`'s slug — that helper returns a file stem
            # (`bob-example`), which is a page id, not copy.
            "title": (
                f"Is {entity_name} the same as {self._duplicate_candidate(uncertainty_type) or 'an existing entity'}?"
                if is_duplicate else f"Who or what is {entity_name}?"
            ),
            "uncertainty_type": uncertainty_type,
            "suggested_classification": suggested_classification,
            "suggested_confidence": confidence,
            "created_date": str(date.today()),
            "source_episode": source_episode,
        }
        # For a possible-duplicate suggestion, pre-fill the merge target slug so
        # the companion app can offer a one-tap merge. The candidate is carried
        # as a display name in ``uncertainty_type`` ("Possible duplicate of X").
        if is_duplicate:
            target_hint = target_id or self._merge_target_hint(uncertainty_type)
            if target_hint:
                frontmatter["merge_target_hint"] = target_hint
            if same_title:
                frontmatter["same_title"] = [str(i) for i in same_title][:6]
                if len(frontmatter["same_title"]) >= 2:
                    # G227 (owner 2026-10-29, pick the page): one question for the mention, answered by picking one
                    # of the pages (`same_name_pick` serves them as options at read) or "none of these".
                    frontmatter["title"] = f"Which {entity_name} is this?"
                elif target_id:
                    # G227: the stored title names the one page its answers act on, by its qualifier — every reader
                    # without the wording layer (an old client, a plain listing) asks the same yes/no question.
                    from api.services import same_name

                    frontmatter["title"] = f"Is this {same_name.label(self.memory_path, target_id, entity_name)}?"
        if which:
            from api.services import which_one

            frontmatter.update(which_one.fields(self.memory_path, entity_name, which))
        if source_episode_timestamp:
            frontmatter["source_episode_timestamp"] = str(source_episode_timestamp)
        if why_asked and not is_duplicate:
            frontmatter["why_asked"] = str(why_asked)
        if is_duplicate and isinstance(heard_in, dict) and heard_in.get("mention") and heard_in.get("page"):
            # Where each side was heard (`entity_resolver._held_alias_questions`): words for the question, never ids.
            frontmatter["heard_in"] = {"mention": str(heard_in["mention"])[:40], "page": str(heard_in["page"])[:40]}
        filepath = self.dir / f"{clar_id}.md"
        markdown_parser.write(filepath, frontmatter, source_context.strip())
        logger.info(f"Clarification created: {clar_id} ({entity_name})")
        return clar_id

    def _duplicate_candidate(self, uncertainty_type: str) -> str | None:
        """The candidate name in "Possible duplicate of X", verbatim.

        The twin of :meth:`_merge_target_hint`, which resolves the same text to
        a page SLUG for `merge_target_hint`. G115 Phase 1 needs the display form
        for the item title — a slug in a question reads as a bug to the person
        answering it.
        """
        text = (uncertainty_type or "").strip()
        if not text.lower().startswith(_DUPLICATE_PREFIX):
            return None
        candidate = text[len(_DUPLICATE_PREFIX):].strip()
        if candidate.lower().startswith("of "):
            candidate = candidate[3:].strip()
        return candidate or None

    def _merge_target_hint(self, uncertainty_type: str) -> str | None:
        """Resolve the candidate name in 'Possible duplicate of X' to a slug."""
        text = (uncertainty_type or "").strip()
        lowered = text.lower()
        if not lowered.startswith(_DUPLICATE_PREFIX):
            return None
        candidate = text[len(_DUPLICATE_PREFIX):].strip()
        if candidate.lower().startswith("of "):
            candidate = candidate[3:].strip()
        if not candidate:
            return None
        target_path = resolve_entity_file(self.memory_path, candidate)
        if target_path is not None:
            return target_path.stem
        return sanitize_id(candidate)

    # ---------- Organic resolution ----------

    def check_organic_resolution(self, entity_name: str, confidence: float, merged_into: str | None = None) -> bool:
        """Remove a pending clarification for ``entity_name`` if confidence is high enough.

        ``merged_into``: the page Stage 2 just matched the name to. A "Possible duplicate" question is answered by that
        only when it is the page the question proposed (G209): a name that matched its own page leaves the question
        "is it the same as that other page?" open, as it was.

        A question asked on purpose (``why_asked``, G239) is never closed here: it was raised on a stake, whatever the
        confidence, and a confident mention says nothing about the stake. Only the person's own words settle it
        (their answer, or `inbox_tend`'s located words, ruling 29)."""
        if confidence < ORGANIC_RESOLUTION_THRESHOLD:
            return False
        existing = self._existing_for(entity_name)
        if not existing:
            return False
        try:
            fm = markdown_parser.parse(existing).frontmatter
        except Exception:
            fm = {}
        if fm.get("why_asked"):
            return False
        if (merged_into is not None and fm.get("kind") == "merge_suggestion"
                and str(fm.get("merge_target_hint") or "") != merged_into):
            return False
        try:
            existing.unlink()
            logger.info(
                f"Clarification resolved organically: {existing.stem} ({entity_name})"
            )
            return True
        except OSError as e:
            logger.debug(f"Failed to remove clarification {existing}: {e}")
            return False

    # ---------- Internals ----------

    def _existing_for(self, entity_name: str) -> Path | None:
        target = entity_name.strip().lower()
        for filepath in self.dir.glob("inbox-*.md"):
            try:
                parsed = markdown_parser.parse(filepath)
            except Exception:
                continue
            # Only clarification/merge_suggestion items are dedup candidates; a
            # decay item about the same entity is not a duplicate clarification.
            if parsed.frontmatter.get("kind") not in _CLARIFICATION_KINDS:
                continue
            mention = str(
                parsed.frontmatter.get("entity_name", "")
                or parsed.frontmatter.get("entity_mention", "")
            ).strip().lower()
            if _same_mention(mention, target):
                return filepath
        return None

    def _open_question(self, entity_id: str) -> Path | None:
        for filepath in sorted(self.dir.glob("inbox-*.md")):
            try:
                fm = markdown_parser.parse(filepath).frontmatter
            except Exception:  # noqa: BLE001
                continue
            if fm.get("kind") == "clarification" and fm.get("status") == "pending" and fm.get("entity_id") == entity_id:
                return filepath
        return None

    def _next_id(self) -> str:
        from api.services.inbox_generator import _next_inbox_num   # the one allocator (settled and decided numbers kept)

        return f"inbox-{_next_inbox_num(self.dir):03d}"


def _same_mention(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    # 2026-10-29: the one fuzzy rule (`entity_resolver.fuzzy_same`): two names a ratio joins that differ by a word, a
    # letter-prefix ("<x>stack" / "stack"), an acronym ("GDPR" / "DPR") or a model number ("G1" / "Go2") are two
    # things, and their questions are two questions — never folded into one the person answers for both.
    from api.services.entity_resolver import distinct_names

    if fuzz.ratio(left, right) > 85:
        return not distinct_names(left, right)
    left_tokens = _mention_tokens(left)
    right_tokens = _mention_tokens(right)
    if not left_tokens or not right_tokens:
        return False
    return left_tokens <= right_tokens or right_tokens <= left_tokens


def _mention_tokens(text: str) -> set[str]:
    import re

    stopwords = {"the", "a", "an", "of", "and", "or", "for", "to", "in", "on", "at", "de", "del", "la", "el"}
    tokens = re.findall(r"[\w'-]+", text.lower())
    return {token for token in tokens if token not in stopwords and len(token) >= 2}
