"""What became of what a model wrote: the outcome labels of the training record (G283, ruling 115, slice 2).

A record (`training_record`) says what a model was asked and what it answered. Whether the answer was any good is known
later, and Cicada already keeps it: in the claims ledger, in the questions Sleep settled, in the feedback rows of the
telemetry ledger (G113, ids and enums), in the person's "same" and "different" answers and in git. So a label is
**derived when it is asked for and stored nowhere**: it cannot go stale, a delete has nothing more to reach, and a change
of mind next month changes the label.

``Outcomes(memory_path).of(record)`` returns ``[{of, ref, outcome, by, at}]``:

* ``of``/``ref``: the ``fact`` (claim id), ``question`` (inbox id), ``pair`` (mention, page) or ``page`` (page id);
* ``outcome``: ``kept``, ``corrected``, ``undone``, ``retracted``, ``answered_differently``; and two that judge nothing:
  ``changed`` (a later statement replaced it, so it was right when it was said) and ``answered`` (the person answered a
  question and there is no choice to compare);
* ``by``: ``person``, ``sleep``, ``agent``, or ``None``: nobody said anything. ``kept`` by the person is a confirmation,
  ``kept`` by nobody only means no one has objected, and a reader must be able to tell the two apart.

A record nothing is known about gets no label. No model is called and nothing is written.
"""
from __future__ import annotations

import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from api.services import text_fold

KEPT, CORRECTED, UNDONE = "kept", "corrected", "undone"
RETRACTED, DIFFERENT = "retracted", "answered_differently"
CHANGED, ANSWERED = "changed", "answered"
OUTCOMES = (KEPT, CORRECTED, UNDONE, RETRACTED, DIFFERENT, CHANGED, ANSWERED)
PERSON, SLEEP, AGENT = "person", "sleep", "agent"
#: The steps whose answer is a page's own text: an edit of that text is a verdict on it.
PAGE_STAGES = frozenset({"merge", "in_short", "fact_fold"})


def _words(text) -> str:
    return " ".join(text_fold.words(str(text or "")))


def _time(value) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _reply(record: dict) -> dict:
    """The JSON object the model answered, ``{}`` for prose or a reply that does not parse."""
    from api.services import json_parse

    found = json_parse.parse_json_object_or(str((record.get("output") or {}).get("content") or ""), {})
    return found if isinstance(found, dict) else {}


def _rows(value) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


class Outcomes:
    """The bank's own record of what happened, read once. ``records`` (any iterable, read once) lets a page's text be
    judged only until the same step wrote that page again; without it every later edit counts."""

    def __init__(self, memory_path, records=()):
        self.memory_path = Path(memory_path)
        self._claims: dict[str, tuple[str, object]] = {}
        self._by_words: dict[str, list[str]] = defaultdict(list)
        self._withdrawn: dict[str, object] = {}
        self._read_claims()
        self._answers = self._read_answers()
        self._edits = self._read_edits()
        self._writes: dict[tuple[str, str], list[datetime]] = defaultdict(list)
        for record in records:
            at = _time(record.get("at"))
            if at and record.get("stage") in PAGE_STAGES and not record.get("error"):
                for page in (record.get("about") or {}).get("pages") or ():
                    self._writes[(record["stage"], page)].append(at)
        self._pairs()

    # ------------------------------------------------------------------ what the bank holds

    def _read_claims(self) -> None:
        from api.services import bank_index, markdown_parser
        from api.services.claims import MalformedClaimsBlockError, is_record, parse_claims

        for entry in bank_index.files(self.memory_path, "entities"):
            try:
                claims = parse_claims(markdown_parser.parse(entry.path).body)
            except (MalformedClaimsBlockError, OSError):
                continue
            for claim in claims:
                if is_record(claim):
                    self._withdrawn[claim.object] = claim
                    continue
                self._claims[claim.id] = (entry.path.stem, claim)
                self._by_words[_words(claim.text)].append(claim.id)

    def _read_answers(self) -> dict[str, list[dict]]:
        """Every answer to a question, oldest first, from the feedback rows: who, what was picked, was it taken back."""
        from api.services import telemetry

        out: dict[str, list[dict]] = defaultdict(list)
        for event in telemetry.read_events():
            refs = event.refs or {}
            if event.kind == "resolution" and event.bank == self.memory_path.name and refs.get("item_id"):
                out[str(refs["item_id"])].append({**refs, "at": event.ts})
        return out

    def _read_edits(self) -> dict[str, list[tuple[datetime, str, str]]]:
        """``{page id: [(when, outcome, by)]}``: the edits of a page's text (`page_edits`) and the undone writes of it."""
        from api.services import git_service, page_history

        got = subprocess.run(["git", "-C", str(self.memory_path), "log", "--reverse", "--format=%x1e%H%x1f%cI%x1f%B"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        out: dict[str, list[tuple[datetime, str, str]]] = defaultdict(list)
        pages_of: dict[str, set[str]] = {}
        for chunk in got.stdout.split("\x1e")[1:] if got.returncode == 0 else []:
            sha, when, body = chunk.split("\x1f", 2)
            at = _time(when)
            for line in body.splitlines():
                if line.startswith("Undoes: "):
                    for page in pages_of.get(line[8:].strip(), ()):
                        out[page].append((at, UNDONE, PERSON))
                if not line.startswith("entities/") or ".md: " not in line:
                    continue
                page, _, what = line[len("entities/"):].partition(".md: ")
                pages_of.setdefault(sha, set()).add(page)
                if not what.startswith("edited"):
                    continue
                trigger = git_service._parse_entity_trigger(line, page)
                who = {"you": PERSON, "agents": AGENT}.get(
                    page_history.bucket(trigger, git_service.history_via(trigger), None, None))
                if who and at:
                    out[page].append((at, CORRECTED, who))
        return out

    def _pairs(self) -> None:
        from api.services import merge_rejections, page_redirects

        self._apart = merge_rejections.kept_apart(self.memory_path)
        self._same = set(merge_rejections.same_rows(self.memory_path))
        self._now = lambda page: page_redirects.resolve(self.memory_path, page) or page

    # ------------------------------------------------------------------ one record

    def of(self, record: dict) -> list[dict]:
        """The labels of one record; ``[]`` when it failed or nothing is known."""
        if record.get("error"):
            return []
        about, reply = record.get("about") or {}, _reply(record)
        out = [self._fact(claim_id) for claim_id in self._facts(record, about, reply)]
        for item in about.get("questions") or ():
            out.append(self._question(item, record, reply))
        for mention in (about.get("mention") or ())[:1]:
            out += self._pair(mention, list(about.get("pages") or ()), reply)
        if record.get("stage") in PAGE_STAGES:
            out += [self._page(page, record) for page in about.get("pages") or ()]
        return [label for label in out if label]

    def _facts(self, record: dict, about: dict, reply: dict) -> list[str]:
        """The claims a record is about: those it names, and those an extraction's own sentences became."""
        found = [c for c in about.get("claims") or () if c in self._claims]
        episodes = set(about.get("episodes") or ())
        if record.get("stage") == "extraction" and episodes:
            said = [f"{v.get('entity')} {v.get('attribute')}: {v.get('value')}" for v in _rows(reply.get("values"))]
            said += [f"{r.get('source')} {r.get('label')} {r.get('target')}" for r in _rows(reply.get("relationships"))]
            for text in said:
                found += [c for c in self._by_words.get(_words(text), ())
                          if episodes & set(self._claims[c][1].source_episodes or ())]
        return list(dict.fromkeys(found))

    def _fact(self, claim_id: str) -> dict:
        claim = self._claims[claim_id][1]
        gone, later = self._withdrawn.get(claim_id), self._claims.get(claim.superseded_by or "")
        if gone is not None:
            by = PERSON if str(gone.authored_by or "") == "user" else AGENT
            return _label("fact", claim_id, RETRACTED, by, gone.recorded_at)
        if later is not None and (later[1].picked or later[1].source_trust == "user_stated"):
            return _label("fact", claim_id, CORRECTED, PERSON, later[1].picked or later[1].recorded_at)
        if claim.closed_by_revision:
            return _label("fact", claim_id, CORRECTED, PERSON, claim.valid_to)
        if claim.valid_to or claim.superseded_by:
            return _label("fact", claim_id, CHANGED, None, claim.valid_to)
        return _label("fact", claim_id, KEPT, PERSON if claim.picked else None, claim.picked)

    def _question(self, item: str, record: dict, reply: dict) -> dict | None:
        """The last thing that happened to the question since the model was asked about it."""
        if reply.get("answered") is False:
            return None                        # it said the record does not answer it: nothing was proposed
        since = _time(record.get("at"))
        rows = [r for r in self._answers.get(item, ()) if since and (_time(r["at"]) or since) >= since]
        if not rows:
            return None
        last = rows[-1]
        if last.get("action") == "undo":
            return _label("question", item, UNDONE, PERSON, last["at"])
        if last.get("by") == SLEEP:
            return _label("question", item, KEPT, None, last["at"])
        if last.get("action") in ("skip", "defer", "later"):
            return None
        mine, theirs = str(reply.get("option") or "").lower(), str(last.get("option_key") or "").lower()
        if mine and theirs:
            return _label("question", item, KEPT if mine == theirs else DIFFERENT, PERSON, last["at"])
        return _label("question", item, ANSWERED, PERSON, last["at"])

    def _pair(self, mention: str, pages: list[str], reply: dict) -> list[dict]:
        """The person's own word on "is this that page?" against the model's, wherever both spoke."""
        from api.services import json_parse

        rows = [reply] if len(pages) == 1 and "decision" in reply else \
            json_parse.numbered_rows(reply.get("decisions"), len(pages), "entry") or []
        out = []
        for page, row in zip(pages, rows):
            now, said = self._now(page), str(row.get("decision") or "").strip().lower()
            if tuple(sorted((mention, now))) in self._apart or tuple(sorted((mention, page))) in self._apart:
                person = "different"
            elif (mention, now) in self._same or (mention, page) in self._same:
                person = "same"
            else:
                continue
            if said in ("same", "different"):
                out.append(_label("pair", [mention, page], KEPT if said == person else DIFFERENT, PERSON, None))
        return out

    def _page(self, page: str, record: dict) -> dict | None:
        since = _time(record.get("at"))
        if since is None:
            return None
        until = min((t for t in self._writes.get((record["stage"], page), ()) if t > since), default=None)
        for at, outcome, by in self._edits.get(page, ()):
            if at and at >= since.replace(microsecond=0) and (until is None or at < until):
                return _label("page", page, outcome, by, at.isoformat())
        return _label("page", page, KEPT, None, None) if (self.memory_path / "entities" / f"{page}.md").is_file() else None


def _label(of: str, ref, outcome: str, by: str | None, at) -> dict:
    return {"of": of, "ref": ref, "outcome": outcome, "by": by, "at": str(at) if at else None}


def summary(labels: list[dict]) -> str | None:
    """One word for a whole record, the worst first: what an export filters on. ``None``: nothing is known."""
    found = {label["outcome"] for label in labels}
    return next((o for o in (UNDONE, RETRACTED, DIFFERENT, CORRECTED, KEPT, CHANGED, ANSWERED) if o in found), None)


