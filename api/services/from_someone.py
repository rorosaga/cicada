"""Pages somebody else sent (G279, stage 4): reading their file, and turning it into something the bring-in can carry.

**The file is data, written by somebody we don't know.** It is one list of pages, each a list of lines. Every value is
read by name, held to its type and its size, and written again from here: nothing of the file is ever kept as it came.
A line becomes one line of plain words (:func:`plain`): no line break, so it can't open a turn, a heading or a block of
facts of its own; no link, picture, comment or number token, so nothing is fetched and nothing of the person's shows
through it. An id in the file names a page of the file and nothing here.

**Whose words they are, for good.** All of it arrives as one conversation in which only the sender speaks
(``speaker:<name>:``), and every fact and paragraph points into it. So each rule that asks whose words something is
already answers "theirs": a fact of theirs never settles, closes or outranks one of the person's (`inbox_tend.may_close`,
the claim's own ``external:`` slot), and it is left out when pages are given on to a third person (`for_someone`).
Forgetting that one conversation removes everything it brought.

**How it comes in.** :func:`as_memory` makes a small memory of its own out of it, and the bring-in (`bring_in`) carries
that across: the same window, journal and 30-day undo. Its plan is told the memory is somebody else's
(``plan(…, received=True)``): no page is ever joined by itself, the person's own page is never offered, and two pages
the person left apart are kept apart. No model, no network."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import zipfile
from datetime import date
from functools import lru_cache
from pathlib import Path

from api.services import private_store

SOURCE = "received"
#: What a fact of theirs with no tie is kept under: no rule reads it. (``noted`` would make it the person's own mark.)
PREDICATE = "states"
MOST_INNER = 32 * 1024 ** 2
MOST_LINES = 40_000
MOST_TEXT = 20_000
MOST_TOTAL = 6_000_000
MOST_NAME = 120
_KINDS = ("text", "fact")
#: The page types a page can come as; any other is a concept. A saved link or a deadline is made only by its own writer.
_TYPES = ("person", "project", "company", "concept", "tool", "skill", "location")
_SHARE = re.compile(r"[0-9a-f]{32}")
# Each looks only so far and never past another bracket: a line of nothing but brackets must cost no more than any other.
_WIKILINK = re.compile(r"\[\[([^\[\]|]{0,500})(?:\|([^\[\]]{0,500}))?\]\]")
_LINK = re.compile(r"!?\[([^\[\]]{0,2000})\]\([^()]{0,2000}\)")
_TAG = re.compile(r"<(?=[A-Za-z/!?])")
_SCHEME = re.compile(r"(?i)[a-z][a-z0-9+.-]{0,20}://|javascript:|\b(?:data|mailto|tel|file):(?=\S)|://")
_TOKEN = re.compile(r"(?i)\[ ?number ?:[^\[\]]{0,200}\]?")
#: How many times a line is cleaned before it is taken for one made to hide something: one inside another, each round
#: takes the innermost.
_ROUNDS = 8


class NotReadable(ValueError):
    """The file isn't what it says it is."""


def plain(raw, most: int = MOST_TEXT) -> str:
    """One line of plain words, whatever was written: see the module's first rule."""
    if not isinstance(raw, str) or len(raw) > most:
        raise NotReadable("text")
    text = unicodedata.normalize("NFC", raw)
    # Control, format and unassigned characters: line breaks of every kind, and what turns text around on screen.
    text = "".join(c if unicodedata.category(c)[0] != "C" and unicodedata.category(c) not in ("Zl", "Zp") else " "
                   for c in text)
    text = " ".join(text.split())
    for _ in range(_ROUNDS):
        was = text
        text = _TOKEN.sub("a number", text)
        text = _WIKILINK.sub(lambda m: m.group(2) or m.group(1), text)
        text = _LINK.sub(r"\1", text).replace("](", "] (")          # what is left of a link that isn't a plain one
        text = _SCHEME.sub("", text)
        text = text.replace("<!--", " ").replace("-->", " ").replace("```", "'").replace("~~~", "-")
        text = " ".join(_TAG.sub("< ", text.replace("[[", "(").replace("]]", ")")).split())
        if text == was:
            return text
    raise NotReadable("text")


def _name(raw) -> str:
    return re.sub(r"[\[\]:|#<>`]+", " ", plain(raw, MOST_NAME * 4)).strip()[:MOST_NAME].strip()


def _day(raw, last: date) -> str | None:
    try:
        day = date.fromisoformat(str(raw or "")[:10])
    except ValueError:
        return None
    return min(day, last).isoformat() if day.year >= 1900 else None


def read(inner: Path, *, today: date | None = None) -> dict:
    """What an opened file says, held to its shape: ``{title, from, made, share, pages: [{id, name, type, lines}]}``.
    :class:`NotReadable` (or what `zipfile` and `json` raise) when it isn't one."""
    from api.services import for_someone
    from api.services.memory_file import CONTENTS

    today = today or date.today()
    with zipfile.ZipFile(inner) as zf:
        members = {i.filename: i for i in zf.infolist()}
        if len(members) != len(zf.infolist()) or len(members) > 50:
            raise NotReadable("members")

        def part(name: str) -> bytes:
            with zf.open(members[name]) as fh:
                raw = fh.read(MOST_INNER + 1)
            if len(raw) > MOST_INNER:
                raise NotReadable("size")
            return raw

        contents = json.loads(part(CONTENTS))
        body = part(for_someone.PAGES)
        said = contents["parts"][for_someone.PAGES]
        if (said["size"], said["sha256"]) != (len(body), hashlib.sha256(body).hexdigest()):
            raise NotReadable("sum")
        rows = json.loads(body)["pages"]
        unknown = sorted(plain(n[:80]) for n in members if n not in (CONTENTS, for_someone.PAGES))
    if not isinstance(rows, list) or not 0 < len(rows) <= for_someone.MOST_PAGES:
        raise NotReadable("pages")
    pages, ids, total, count = [], {}, 0, 0
    for n, row in enumerate(rows):
        name = _name(row["name"])
        if not name or not isinstance(row["id"], str) or row["id"] in ids or not isinstance(row["lines"], list):
            raise NotReadable("page")
        ids[row["id"]] = f"p{n}"
        lines = []
        for line in row["lines"]:
            text = plain(line["text"])
            if not text:
                continue
            quote = plain(line["quote"]) if line.get("quote") else None
            total, count = total + len(text) + len(quote or ""), count + 1
            if line.get("kind") not in _KINDS or total > MOST_TOTAL or count > MOST_LINES:
                raise NotReadable("lines")
            link = line.get("link") if isinstance(line.get("link"), dict) else {}
            lines.append({"kind": line["kind"], "text": text, "quote": quote, "date": _day(line.get("date"), today),
                          "link": {"predicate": str(link.get("predicate"))[:60], "page": str(link.get("page"))}
                          if link else None})
        pages.append({"id": ids[row["id"]], "name": name, "lines": lines,
                      "type": row.get("type") if row.get("type") in _TYPES else "concept"})
    for page in pages:                                    # a tie only ever names a page of this file
        for line in page["lines"]:
            if line["link"]:
                line["link"]["page"] = ids.get(line["link"]["page"])
                if line["link"]["page"] in (None, page["id"]):
                    line["link"] = None
    if not any(p["lines"] for p in pages):
        raise NotReadable("empty")
    who = contents.get("from") if isinstance(contents.get("from"), dict) else {}
    share = str(contents.get("share") or "")
    return {"title": _name(contents.get("title") or pages[0]["name"]) or pages[0]["name"],
            "from": _name(who.get("name") or ""), "made": _day(contents.get("made"), today) or today.isoformat(),
            "share": share if _SHARE.fullmatch(share) else hashlib.sha256(body).hexdigest()[:32],
            "pages": pages, "unknown": unknown[:20]}


@lru_cache(maxsize=1)
def _ties() -> frozenset[str]:
    from api.services import predicates

    return frozenset(str(p) for p in predicates._load_seed_map().get("canonical") or [])   # noqa: SLF001


def _tie(raw: str) -> str:
    slug = re.sub(r"[\s_]+", "-", raw.strip().casefold())
    return slug if slug in _ties() else "relates-to"


@private_store.raw("writes somebody's file as a small memory of its own, for the bring-in to carry")
def as_memory(got: dict, target: Path, *, name: str, page: str | None = None, today: date | None = None) -> str:
    """``got`` (:func:`read`) as a memory at ``target``, all of it said by ``name`` (``page``: their page here, when
    the person picked one). Returns the id its bring-in goes by."""
    from api.services import evidence, markdown_parser, memory_file, section_provenance
    from api.services.claims import Claim, Evidence, write_claims
    from api.services.id_utils import sanitize_id

    today = today or date.today()
    name = _name(name)
    slug = page or sanitize_id(name)
    if not name or not slug:
        raise NotReadable("name")
    observer = f"external:{slug}"
    memory_file._new_repo(target)   # noqa: SLF001
    for folder in (target / "entities", private_store.folder(target)):
        folder.mkdir()

    marker = f"speaker:{name[:60].strip()}: "
    eid = f"ep_{got['made']}_001"
    turns: list[str] = []
    at, places = 0, {}
    for p in got["pages"]:
        for i, line in enumerate(p["lines"]):
            rows = []
            for words in filter(None, (line["text"], line["quote"])):
                turns.append(f"{marker}{words}")
                rows.append((at + len(marker), at + len(marker) + len(words)))
                at += len(turns[-1]) + 1
            places[(p["id"], i)] = rows
    source = private_store.path(target, eid)
    received = {"from": name, "page": page, "share": got["share"], "made": got["made"]}
    markdown_parser.write(source, {
        "id": eid, "timestamp": f"{got['made']}T12:00:00+00:00", "received_at": f"{today.isoformat()}T12:00:00+00:00",
        "source": SOURCE, "origin": SOURCE, "title": f"{got['title']}, from {name}", "processed": True,
        "correspondent": {"name": name, "kind": "person", "decided_by": "person"}, "received": received},
        "\n".join(turns) + "\n")
    text = markdown_parser.parse(source).body
    code = evidence.body_hash(text)

    taken: set[str] = set()
    ids = {}
    for p in got["pages"]:
        base = sanitize_id(p["name"]) or "page"
        ids[p["id"]] = next(s for s in (base, *(f"{base}-{n}" for n in range(2, 1000))) if s not in taken)
        taken.add(ids[p["id"]])
    for p in got["pages"]:
        pid, claims, paragraphs, days = ids[p["id"]], [], [], []
        for i, line in enumerate(p["lines"]):
            rows = [Evidence(episode=eid, start=s, end=e, kind="speaker", hash=code) for s, e in places[(p["id"], i)]]
            if any(text[r.start:r.end] not in (line["text"], line["quote"]) for r in rows):
                raise NotReadable("places")
            days.append(line["date"] or got["made"])
            if line["kind"] == "text":
                paragraphs.append((f"{name} wrote: {line['text']}", rows))
                continue
            link = line["link"]
            key = hashlib.blake2b(f"{got['share']}/{pid}/{i}/{line['text']}".encode(), digest_size=5).hexdigest()
            claims.append(Claim(
                id=f"clm_{today.isoformat()}_{key}", text=line["text"], subject=pid,
                predicate=_tie(link["predicate"]) if link else PREDICATE, object=ids[link["page"]] if link else line["text"],
                object_kind="node" if link else "literal", observer=observer, source_trust="external", origin=SOURCE,
                valid_from=line["date"] or got["made"], recorded_at=today.isoformat(), source_episodes=[eid],
                evidence=rows))
        body = f"## Summary\n{name} sent this on {got['made']}. What it says is {name}'s.\n"
        if paragraphs:
            body += "\n## Article\n" + "\n\n".join(t for t, _ in paragraphs) + "\n"
        fm = {"id": pid, "name": p["name"], "type": p["type"], "created": today.isoformat(),
              "last_referenced": max(days, default=got["made"]), "source_episodes": [eid], "received": received}
        said = dict(paragraphs)
        rows = {i.key: (i.text_hash, said[i.text]) for i in section_provenance.scan(body).get("article", ()) if i.text in said}
        if rows:
            fm[section_provenance.FIELD] = section_provenance.encode({"article": rows})
        markdown_parser.write(target / "entities" / f"{pid}.md", fm, write_claims(body, claims) if claims else body)
    memory_file._git(target, "add", "-A")   # noqa: SLF001
    memory_file._git(target, "commit", "-q", "-m", "Pages somebody sent")   # noqa: SLF001
    return f"{SOURCE}-{got['share']}"
