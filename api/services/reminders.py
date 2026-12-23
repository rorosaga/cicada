"""G272: a reminder the person asked for, one markdown file per item, and this module is the ONE reader and writer.

The person says "remind me ..." to any assistant. Before G272 the sentence became a remembered fact at best: nothing
held a time and nothing came back. A reminder is now an item of its own, ``reminders/R<n>.md``: frontmatter only,
what to bring back, the person's words that asked, when, who holds it, where it was asked, and its state. Owner's
scope (ruling 108): the backbone and its ways in; notifications come only from the phone app, which schedules them
from ``GET /reminders``; always-on assistants read today's list through ``cicada_reminders``.

Rails, each one enforced here rather than documented:

* **Not an entity, not a page** (ten entity types; Stage 1 never makes ``deadline``). Nothing here writes
  ``entities/``, and Sleep never reads ``reminders/``.
* **No model at capture or when it fires.** Every function is file I/O and string work. A reminder "fires" on the
  phone, from its own clock; nothing here runs at its time.
* **The person's words start it; an agent's never do.** Every item carries the words that asked (``quote``) and where
  they were said (harness, session, client, connector). :func:`provenance` reads them back as a span of the stored
  conversation when it can; an item the rule filed from a message another session's agent sent is held back from every
  list (:func:`held_back`, ``chat_marks``' sent marks). An app relaying the words keeps the item, labelled as relayed:
  provenance never blocks it.
* **One span, one reminder.** The prompt hook's item and the same conversation's tool call with the same words are one
  item (:func:`add` fills it).
* **Held elsewhere stays elsewhere** (decision 5): an item an assistant said it will deliver itself is recorded as held
  by that assistant; the phone never alerts on it, so the person is never nudged twice.
* **What "this" was, never as the person's words.** "Hop back into this" means nothing three hours on, so an item may
  say what it is about: ``about``, a few words the assistant in that conversation gave when it answered, kept beside
  the quote with who said it (``about_by``) and never written into it. With none, :func:`conversation_title` reads the
  stored conversation's own title at view time: nothing is copied, so a deleted conversation takes its title along.
* **Scrubbed** like every writer; ids are ``R<n>``, max+1, claimed by an exclusive create (the backlog's rule) so the
  backend, the recall process and every stdio server can mint at once.

Callers commit the memory-relative ``paths`` a write returns, under their own author and trigger. Nothing here commits
and nothing raises on a normal input: a refusal is ``{"action": "error" | "not_found", "error": sentence}``.
"""
from __future__ import annotations

import calendar
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from loguru import logger

from api.services import day_words, markdown_parser, oslock, private_store

REMINDERS_DIR = "reminders"
STATES = ("open", "done", "dropped")
OUTCOMES = ("done", "dropped")
REPEATS = ("daily", "weekly", "every", "monthly", "yearly")
#: Calendar repeats: the next one is the same day of the next month or year (a 31st is the month's last day).
CALENDAR = ("monthly", "yearly")
#: Who the next time follows: ``clock`` keeps the slot (a habit at 19:00); ``taken`` counts from when it was done (a
#: course of doses: one taken two hours late moves every later one).
ANCHORS = ("clock", "taken")
#: An interval (``repeat: every``): at least an hour, at most four weeks ("every 2 weeks").
EVERY_MIN, EVERY_MAX = 60, 28 * 24 * 60
#: A lead time before the thing itself ("a month before"): at most a year.
LEAD_MAX = 366 * 24 * 60
LEADS_MAX = 4
#: ``upcoming``: the next occurrences the phone may schedule ahead, so a course keeps alerting while the Mac sleeps.
UPCOMING_HOURS = 48
UPCOMING_MAX = 8
VIA = ("hook", "tool", "app", "capture")
#: A one-time item another assistant holds is its to deliver: this long past its time, it leaves the lists (the file
#: stays). Cicada never learns whether it came back, so it never lingers as overdue.
ELSEWHERE_GRACE = timedelta(hours=12)
CICADA = "cicada"
USER = "user"
WHAT_CHARS = 200
QUOTE_CHARS = 600
ABOUT_CHARS = 120
LOG_KEEP = 20
MINT_TRIES = 50
#: How long a hook's item waits for the same conversation's tool call to fill it (one span, one reminder).
FILL_WINDOW = timedelta(hours=6)
#: Bumped when the wire changes shape for the same files; folded into the route's ETag.
REMINDERS_SHAPE = "g272-6"
_ID_RE = re.compile(r"^R(\d{1,6})$")


@dataclass
class Reminder:
    id: str
    what: str
    quote: str
    due: str | None              # ISO 8601 with offset, or None: no time said, it waits and never alerts
    tz: str | None
    state: str = "open"
    repeat: str | None = None
    holder: str = CICADA         # "cicada" (the phone alerts) or the app that will deliver it itself
    via: str = "tool"            # hook | tool | app | capture (heard where no hook runs: ``reminder_heard``)
    made_by: str = USER          # who wrote the file: the harness, a remote app, "cicada" (the hook's rule), "user"
    harness: str | None = None   # where the words were said
    session: str | None = None
    client: str | None = None
    connector: str | None = None
    mark: str | None = None      # the message's chat mark (hook only): an agent's sent text is held back
    created_at: str = ""
    updated_at: str = ""
    closed_at: str | None = None
    closed_by: str | None = None
    done_count: int = 0
    log: list[dict] = field(default_factory=list)
    every_minutes: int | None = None  # repeat "every": the interval
    until: str | None = None     # the schedule's end, inclusive (ISO with offset)
    count: int | None = None     # or its number of occurrences
    anchor: str | None = None    # clock | taken; None = the default for its repeat (anchor_of)
    ends_on_done: bool = False   # "keep reminding me until I tell you I've done it": done closes it
    last_done_at: str | None = None
    heard: str | None = None     # capture only: the line it was heard in, so a re-sent line never files it twice
    on: str | None = None        # the thing's own time (a deadline, a renewal, an event); its first, for a repeat
    lead_minutes: list[int] = field(default_factory=list)   # alerts this long before ``on`` ("a month before")
    about: str | None = None     # what their words point at, named by the assistant they asked; never their words
    about_by: str | None = None  # the harness that named it

    @property
    def path(self) -> str:
        return f"{REMINDERS_DIR}/{self.id}.md"


def _error(message: str, **extra) -> dict:
    return {"action": "error", "error": message, **extra}


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def _iso(at: datetime) -> str:
    return at.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_when(value) -> datetime | None:
    """An aware datetime from a stored or given ISO string; a naive one is taken as UTC. ``None`` when unreadable."""
    if isinstance(value, datetime):
        at = value
    else:
        raw = str(value or "").strip()
        if not raw:
            return None
        try:
            at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _scrub(text: str | None, bank: str) -> str:
    from api.services import episode_scrub

    cleaned, n = episode_scrub.scrub(text or "")
    episode_scrub.record("cicada-reminder", n, bank=bank)
    return cleaned


def _line(text: str, cap: int) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:cap]


def fold(text: str) -> str:
    return re.sub(r"[^\w]+", " ", (text or "").lower()).strip()


# --------------------------------------------------------------------------- #
# reading
# --------------------------------------------------------------------------- #

_FIELDS = ("id", "what", "quote", "due", "tz", "state", "repeat", "holder", "via", "made_by", "harness", "session",
           "client", "connector", "mark", "created_at", "updated_at", "closed_at", "closed_by", "done_count", "log", "every_minutes", "until", "count", "anchor", "ends_on_done", "last_done_at",
           "heard", "on", "lead_minutes", "about", "about_by")


def _render(item: Reminder) -> str:
    fm = {k: getattr(item, k) for k in _FIELDS}
    fm = {k: v for k, v in fm.items() if v not in (None, [], "", False) or k in ("due", "state")}
    head = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=10_000).strip()
    return f"---\n{head}\n---\n"


def _from_fm(fm: dict, path: Path) -> Reminder | None:
    if not isinstance(fm, dict):
        return None
    iid = str(fm.get("id") or path.stem)
    if not _ID_RE.match(iid):
        return None
    state = str(fm.get("state") or "open")
    log = fm.get("log") if isinstance(fm.get("log"), list) else []
    return Reminder(
        id=iid, what=str(fm.get("what") or ""), quote=str(fm.get("quote") or ""),
        due=str(fm["due"]) if fm.get("due") else None, tz=fm.get("tz") or None,
        state=state if state in STATES else "open", repeat=fm.get("repeat") if fm.get("repeat") in REPEATS else None,
        holder=str(fm.get("holder") or CICADA), via=str(fm.get("via") or "tool"), made_by=str(fm.get("made_by") or USER),
        harness=fm.get("harness") or None, session=fm.get("session") or None, client=fm.get("client") or None,
        connector=fm.get("connector") or None, mark=fm.get("mark") or None,
        created_at=str(fm.get("created_at") or ""), updated_at=str(fm.get("updated_at") or ""),
        closed_at=fm.get("closed_at") or None, closed_by=fm.get("closed_by") or None,
        done_count=int(fm.get("done_count") or 0), log=[e for e in log if isinstance(e, dict)],
        every_minutes=_int(fm.get("every_minutes")), until=str(fm["until"]) if fm.get("until") else None,
        count=_int(fm.get("count")), anchor=fm.get("anchor") if fm.get("anchor") in ANCHORS else None,
        ends_on_done=bool(fm.get("ends_on_done")), last_done_at=str(fm["last_done_at"]) if fm.get("last_done_at") else None,
        heard=str(fm["heard"]) if fm.get("heard") else None, on=str(fm["on"]) if fm.get("on") else None,
        lead_minutes=_leads(fm.get("lead_minutes")), about=str(fm["about"]) if fm.get("about") else None,
        about_by=str(fm["about_by"]) if fm.get("about_by") else None)


def _leads(value) -> list[int]:
    """Lead times as stored: whole minutes, 0 (the moment itself) to :data:`LEAD_MAX`, largest first, no repeats."""
    if not isinstance(value, list):
        return []
    out = set()
    for v in value:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if 0 <= n <= LEAD_MAX:
            out.add(n)
    return sorted(out, reverse=True)[:LEADS_MAX]


def _int(value) -> int | None:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _read(path: Path) -> Reminder | None:
    try:
        parts = markdown_parser.split_frontmatter(path.read_text(encoding="utf-8"))
        fm = yaml.safe_load(parts[0]) if parts else None
    except (OSError, ValueError, yaml.YAMLError):
        return None
    return _from_fm(fm, path)


def list_items(memory_path: Path) -> list[Reminder]:
    folder = Path(memory_path) / REMINDERS_DIR
    if not folder.is_dir():
        return []
    out = [r for p in folder.glob("R*.md") if (r := _read(p)) is not None]
    return sorted(out, key=_order)


def get_item(memory_path: Path, item_id: str) -> Reminder | None:
    iid = normalize_id(item_id)
    if iid is None:
        return None
    path = Path(memory_path) / REMINDERS_DIR / f"{iid}.md"
    return _read(path) if path.is_file() else None


def normalize_id(raw) -> str | None:
    text = str(raw or "").strip().upper()
    return text if _ID_RE.match(text) else None


def _order(r: Reminder):
    due = parse_when(r.due)
    return (r.state != "open", due is None, due or datetime.max.replace(tzinfo=timezone.utc), int(r.id[1:]))


def stamp(memory_path: Path) -> str:
    """Names, sizes and nanosecond mtimes of every item: the route's ETag part, from a stat walk (no parse)."""
    from api.services.bank_index import fingerprint

    rows: list[tuple[str, int, int]] = []
    try:
        with os.scandir(Path(memory_path) / REMINDERS_DIR) as it:
            for e in it:
                if e.is_file() and e.name.endswith(".md"):
                    st = e.stat()
                    rows.append((e.name, st.st_mtime_ns, st.st_size))
    except OSError:
        pass
    return fingerprint(rows)


def held_back(memory_path: Path, item: Reminder, chats: dict | None = None) -> bool:
    """True when the rule filed this item from a message an agent wrote: the message's mark is one another captured
    session's agent sent (a terminal multiplexer types an agent's message like the person), or its conversation reads
    as an agent's (``chat_marks.role``). Only the hook's items: a tool call carries its own provenance."""
    if item.via != "hook" or not item.session:
        return False
    try:
        from api.services import chat_list, chat_marks

        index = chats if chats is not None else chat_list.index(Path(memory_path))
        sent = index.get("sent") or {}
        if item.mark and (sent.get(item.mark, set()) - {item.session}):
            return True
        chat = (index.get("chats") or {}).get(item.session)
        if chat:
            others = {m for m in chat["marks"] if sent.get(m, set()) - {item.session}}
            return chat_marks.role(chat["sources"], chat["marks"], others) == "agent"
    except Exception as exc:  # noqa: BLE001 — a failed read never hides a reminder the person asked for
        logger.debug(f"reminders.held_back: {type(exc).__name__}")
    return False


def lapsed_elsewhere(item: Reminder, now: datetime) -> bool:
    """An open one-time item another assistant holds, :data:`ELSEWHERE_GRACE` past its time: delivered or not, it was
    that assistant's to bring back, so the lists leave it out. Reads never write; the file stays as it was."""
    if item.state != "open" or item.holder == CICADA or item.repeat:
        return False
    due = parse_when(item.due)
    return due is not None and _now(now) - due > ELSEWHERE_GRACE


def zone(tz: str | None) -> ZoneInfo | timezone:
    """The named zone, or UTC when it is missing or unknown."""
    try:
        return ZoneInfo(tz) if tz else timezone.utc
    except Exception:  # noqa: BLE001
        return timezone.utc


def _zone(item: Reminder, tz: str | None) -> ZoneInfo | timezone:
    for name in (item.tz, tz):
        if name:
            try:
                return ZoneInfo(name)
            except Exception:  # noqa: BLE001
                continue
    return timezone.utc


def today(memory_path: Path, *, now: datetime | None = None, tz: str | None = None,
          items: list[Reminder] | None = None) -> list[Reminder]:
    """Due today or overdue, open, with a time, not held back: what an always-on assistant reads (``cicada_reminders``).
    "Today" is the person's local day."""
    at = _now(now)
    out = []
    pool = items if items is not None else list_items(memory_path)
    chats = None
    for r in pool:
        due = parse_when(r.due)
        if r.state != "open" or due is None:
            continue
        zone = _zone(r, tz)
        if due.astimezone(zone).date() > at.astimezone(zone).date() or lapsed_elsewhere(r, at):
            continue
        if r.via == "hook":
            if chats is None:
                from api.services import chat_list

                chats = chat_list.index(Path(memory_path)) if private_store.exists(private_store.folder(Path(memory_path))) else {}
            if held_back(memory_path, r, chats):
                continue
        out.append(r)
    return out


#: The quiet list's window: a noticed date this many days ahead (and yesterday's, still open).
NOTICED_DAYS = 14


def noticed(memory_path: Path, *, now: datetime | None = None, tz: str | None = None) -> list[dict]:
    """What Sleep noticed and nobody asked to be reminded of (decision 2: quiet, never an alert): each project's next
    planned milestone with a target in the window, read from ``_state.md``'s cursor (no walk, no model). The phone shows
    it in its list and never schedules it."""
    try:
        from api.services import state_dictionary

        state = state_dictionary.read_state(Path(memory_path)) or {}
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"reminders.noticed: {type(exc).__name__}")
        return []
    today_local = _now(now).astimezone(zone(tz)).date()
    out = []
    for p in state.get("projects") or []:
        nxt = p.get("next") if isinstance(p, dict) else None
        if not isinstance(nxt, dict) or not nxt.get("target"):
            continue
        try:
            target = date.fromisoformat(str(nxt["target"])[:10])
        except ValueError:
            continue
        if today_local - timedelta(days=1) <= target <= today_local + timedelta(days=NOTICED_DAYS):
            out.append({"project": str(p.get("id") or ""), "projectName": str(p.get("name") or p.get("id") or ""),
                        "what": str(nxt.get("name") or ""), "day": target.isoformat()})
    return sorted(out, key=lambda r: r["day"])


def provenance(memory_path: Path, item: Reminder) -> dict:
    """Where the words that asked were said, read back: ``{"kind": own | relayed | not_yet | app, ...}``.

    ``own``: the quote is a span of the person's turn in the stored conversation (``episode``, ``start``, ``end``).
    ``relayed``: the conversation is stored but the words are not the person's located turn (an app's relay, a
    paraphrase). ``not_yet``: the conversation is not captured yet (a hook item before the session's Stop). ``app``:
    the person's own click in Cicada's app. Never raises; never blocks the item."""
    if item.via == "app":
        return {"kind": "app"}
    if not item.session or not item.quote:
        return {"kind": "relayed"}
    try:
        from api.services import evidence
        from api.services.project_timeline import _Bank

        episodes = _Bank(Path(memory_path), None).session_episodes(item.session)
        if not episodes:
            return {"kind": "not_yet"}
        for ep in episodes:
            ev = evidence.verify(Path(memory_path), ep, item.quote)
            if ev.kind == "user" and ev.is_span():
                return {"kind": "own", "episode": ep, "start": ev.start, "end": ev.end}
        return {"kind": "relayed", "episode": episodes[0]}
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"reminders.provenance: {type(exc).__name__}")
        return {"kind": "relayed"}


def conversation_title(memory_path: Path, item: Reminder, chats: dict | None = None) -> str | None:
    """The title of the conversation the words were said in, as every list shows it (the person's own name for it first,
    a held-back value dotted out), read now and never stored. ``None`` when it would add nothing: not captured yet,
    deleted, a stand-in ("Claude Code session"), or the ask itself (a conversation is titled by its first message)."""
    if not item.session:
        return None
    try:
        from api.services import chat_list, chat_shelf, episode_title, sensitive_titles

        index = chats if chats is not None else chat_list.index(Path(memory_path))
        chat = (index.get("chats") or {}).get(item.session)
        if chat is None:
            return None
        own = (chat_shelf.load(Path(memory_path)).get(item.session) or {}).get("title")
        title = _line(str(own or chat["title"] or ""), WHAT_CHARS)
        stand_ins = {"Untitled", sensitive_titles.STAND_IN, *(f"{p} session" for p in episode_title.PRODUCT.values())}
        if not fold(title) or title in stand_ins or episode_title.is_wrapper_title(title):
            return None
        return None if fold(title) in fold(item.quote) else title
    except Exception as exc:  # noqa: BLE001 — context only: the reminder stands without it
        logger.debug(f"reminders.conversation_title: {type(exc).__name__}")
        return None


def context_words(item: Reminder, title: str | None = None) -> str:
    """What the reminder was about, for an assistant's line: whose words it is, always said. Empty when unknown."""
    if item.about:
        from api.services import agent_name

        return f" (about: {item.about}; named by {agent_name.label(item.about_by) or 'the assistant'}, not their words)"
    return f' (asked in the conversation titled "{title}")' if title else ""


# --------------------------------------------------------------------------- #
# writing
# --------------------------------------------------------------------------- #


def _claim(path: Path, text: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    return True


@contextmanager
def _locked(path: Path):
    fd = os.open(path, os.O_RDWR)
    try:
        oslock.flock(fd, oslock.LOCK_EX)
        yield fd
    finally:
        oslock.flock(fd, oslock.LOCK_UN)
        os.close(fd)


def _write_fd(fd: int, text: str) -> None:
    data = memoryview(text.encode("utf-8"))
    os.lseek(fd, 0, os.SEEK_SET)
    os.ftruncate(fd, 0)
    while data:
        data = data[os.write(fd, data):]


def _next_number(memory_path: Path) -> int:
    folder = Path(memory_path) / REMINDERS_DIR
    best = 0
    if folder.is_dir():
        for p in folder.glob("R*.md"):
            m = _ID_RE.match(p.stem)
            if m:
                best = max(best, int(m.group(1)))
    return best + 1


def _same_ask(item: Reminder, session: str | None, quote: str, at: datetime, *, harness: str | None = None,
              via: str = "tool") -> bool:
    """One span, one reminder: an open item from the same conversation whose words hold these (or the reverse). An item
    heard by capture (a window or a texted agent, ``reminder_heard``) and an agent's tool call in that same app carry
    different conversation ids, so there the app and the words decide."""
    if item.state != "open":
        return False
    same_place = bool(session) and item.session == session
    if not same_place and "capture" in (via, item.via):
        same_place = bool(harness) and item.harness == harness
    if not same_place:
        return False
    made = parse_when(item.created_at)
    if made is None or at - made > FILL_WINDOW:
        return False
    a, b = fold(item.quote), fold(quote)
    return bool(a and b and (a in b or b in a))


def _logged(item: Reminder, at: datetime, by: str, change: str) -> None:
    item.log.append({"at": _iso(at), "by": by, "change": change})
    item.log = item.log[-LOG_KEEP:]


def add(memory_path: Path, *, what: str, quote: str, due: datetime | None, tz: str | None, made_by: str,
        via: str = "tool", holder: str = CICADA, repeat: str | None = None, harness: str | None = None,
        session: str | None = None, client: str | None = None, connector: str | None = None,
        mark: str | None = None, now: datetime | None = None, schedule: "Schedule | None" = None,
        heard: str | None = None, about: str | None = None) -> dict:
    """File one reminder, or fill the same conversation's open item that holds the same words (one span, one reminder).

    Returns ``{"action": "added" | "filled" | "unchanged", "item", "paths"}`` or a refusal that wrote nothing."""
    try:
        memory_path = Path(memory_path)
        bank = memory_path.name
        if via not in VIA:
            return _error(f"via is one of {', '.join(VIA)}; nothing was written")
        sched = schedule or Schedule()
        if repeat is not None and sched.repeat is None and sched.every_minutes is None:
            sched = Schedule(**{**sched.__dict__, "repeat": repeat})
        if (problem := sched.problem()) is not None:
            return _error(f"{problem}; nothing was written")
        clean_quote = _line(_scrub(quote, bank), QUOTE_CHARS)
        if not clean_quote:
            return _error("give the person's own words that asked for it; nothing was written")
        clean_what = _line(_scrub(what, bank), WHAT_CHARS) or _line(clean_quote, WHAT_CHARS)
        at = _now(now)
        due_iso = _iso(due) if due is not None else None
        holder = _line(holder, 80) or CICADA
        clean_about = _line(_scrub(about, bank), ABOUT_CHARS) or None
        for existing in list_items(memory_path):
            if not _same_ask(existing, session, clean_quote, at, harness=harness, via=via):
                continue
            return _fill(memory_path, existing.id, what=clean_what if via != "hook" else None, due=due_iso,
                         holder=holder, by=made_by, at=at, schedule=sched, about=clean_about)
        item = Reminder(id="", what=clean_what, quote=clean_quote, due=due_iso, tz=tz, holder=holder,
                        via=via, made_by=made_by, harness=harness, session=(session or "").strip() or None,
                        client=client, connector=connector, mark=mark, created_at=_iso(at), updated_at=_iso(at),
                        heard=heard, about=clean_about, about_by=made_by if clean_about else None)
        sched.apply(item)
        _settle_due(item, at, keep=False)
        folder = memory_path / REMINDERS_DIR
        n = _next_number(memory_path)
        for _ in range(MINT_TRIES):
            item.id = f"R{n}"
            if _claim(folder / f"{item.id}.md", _render(item)):
                break
            n += 1
        else:
            return _error("couldn't take a new id; nothing was written")
        return {"action": "added", "item": item, "paths": [item.path]}
    except Exception as exc:  # noqa: BLE001 — never raise on a normal input
        logger.warning(f"reminders.add failed: {type(exc).__name__}")
        return _error(f"it didn't work ({type(exc).__name__}); nothing was written", failed=True)


def carry_in(memory_path: Path, item: Reminder) -> str | None:
    """Another home's reminder (a reviewed bring-in, ruling 109), as it was, under the next id here. ``None`` when the
    same conversation already left the same words here. The memory-relative path, for its commit."""
    memory_path = Path(memory_path)
    if item.session and any(have.session == item.session and fold(have.quote) == fold(item.quote)
                            for have in list_items(memory_path)):
        return None
    n = _next_number(memory_path)
    item.id = f"R{n}"
    while not _claim(memory_path / REMINDERS_DIR / f"{item.id}.md", _render(item)):
        n += 1
        item.id = f"R{n}"
    return f"{REMINDERS_DIR}/{item.id}.md"


def _update(memory_path: Path, item_id: str, change) -> dict:
    iid = normalize_id(item_id)
    path = Path(memory_path) / REMINDERS_DIR / f"{iid}.md" if iid else None
    if path is None or not path.is_file():
        return {"action": "not_found", "error": f"no reminder {item_id!r}; nothing was written"}
    with _locked(path) as fd:
        current = _read(path)
        if current is None:
            return _error(f"{iid} can't be read; nothing was written")
        verdict = change(current)
        if isinstance(verdict, dict):
            return verdict
        _write_fd(fd, _render(current))
    return {"action": "updated", "item": current, "paths": [current.path]}


@dataclass(frozen=True)
class Schedule:
    """How an item repeats and ends, as a caller gives it. ``None`` fields leave what the item holds."""
    repeat: str | None = None
    every_minutes: int | None = None
    until: datetime | None = None
    count: int | None = None
    anchor: str | None = None
    ends_on_done: bool | None = None
    #: The thing's own time and how long before it to alert (slice e): "a month and a week before 3 March".
    on: datetime | None = None
    leads: list[int] | None = None

    def problem(self) -> str | None:
        if self.leads is not None and (len(self.leads) > LEADS_MAX or any(not 0 <= n <= LEAD_MAX for n in self.leads)):
            return f"before is at most {LEADS_MAX} lead times, each up to a year"
        if self.repeat is not None and self.repeat not in REPEATS:
            return f"repeat is one of {', '.join(REPEATS)}"
        if self.every_minutes is not None and not EVERY_MIN <= self.every_minutes <= EVERY_MAX:
            return "every is between 1 hour and 7 days"
        if self.repeat == "every" and self.every_minutes is None:
            return "repeat every needs its interval (every_minutes)"
        if self.anchor is not None and self.anchor not in ANCHORS:
            return f"anchor is one of {', '.join(ANCHORS)}"
        if self.count is not None and not 1 <= self.count <= 1000:
            return "count is between 1 and 1000"
        return None

    def apply(self, it: Reminder) -> None:
        if self.every_minutes is not None:
            it.every_minutes, it.repeat = self.every_minutes, "every"
        if self.repeat is not None:
            it.repeat = self.repeat
            if self.repeat != "every":
                it.every_minutes = None
        if self.until is not None:
            it.until = _iso(self.until)
        if self.count is not None:
            it.count = self.count
        if self.anchor is not None:
            it.anchor = self.anchor
        if self.ends_on_done is not None:
            it.ends_on_done = self.ends_on_done
        if self.on is not None:
            it.on = _iso(self.on)
        if self.leads is not None:
            it.lead_minutes = _leads(self.leads)
        if it.repeat in CALENDAR and it.on is None and it.due:
            it.on = it.due    # a calendar repeat steps from the thing's own day

    def changes_time(self) -> bool:
        """Whether it moves the thing's time or its leads, so the next alert is worked out again."""
        return self.on is not None or self.leads is not None or self.repeat in CALENDAR


def step(item: Reminder) -> timedelta | None:
    """The gap between two occurrences, ``None`` for a one-time reminder."""
    if item.repeat == "daily":
        return timedelta(days=1)
    if item.repeat == "weekly":
        return timedelta(days=7)
    if item.repeat == "every" and item.every_minutes:
        return timedelta(minutes=item.every_minutes)
    if item.repeat == "monthly":
        return timedelta(days=30)    # nominal; ``_cycle`` steps by the calendar
    if item.repeat == "yearly":
        return timedelta(days=365)
    return None


# --------------------------------------------------------------------------- #
# long-term (slice e): the thing's own time, lead alerts before it, monthly and yearly cycles
# --------------------------------------------------------------------------- #

#: How many cycles a read walks at most (50 years of a monthly one).
CYCLES_MAX = 600


def dated(item: Reminder) -> bool:
    """Whether the item alerts by the thing's own time (``on``) rather than by stepping its due."""
    return item.on is not None and (bool(item.lead_minutes) or item.repeat in CALENDAR or item.repeat is None)


def _add_months(at: datetime, months: int, zone) -> datetime:
    local = at.astimezone(zone)
    y, m = divmod(local.month - 1 + months, 12)
    year, month = local.year + y, m + 1
    day = min(local.day, calendar.monthrange(year, month)[1])
    return local.replace(year=year, month=month, day=day).astimezone(timezone.utc)


def _cycle(item: Reminder, k: int) -> datetime | None:
    """The thing's own time in cycle ``k`` (0 is ``on``), stepping by the calendar in the item's zone, so the 31st
    stays the month's last day and the hour holds across a clock change."""
    on = parse_when(item.on)
    if on is None:
        return None
    if k == 0:
        return on
    if item.repeat == "monthly":
        return _add_months(on, k, _zone(item, None))
    if item.repeat == "yearly":
        return _add_months(on, 12 * k, _zone(item, None))
    return None


def _cycle_alerts(item: Reminder, event: datetime) -> list[datetime]:
    return sorted(event - timedelta(minutes=n) for n in (item.lead_minutes or [0]))


def _cycles(item: Reminder):
    """``(k, event, alerts)`` in order, inside the schedule (its end, its count of cycles)."""
    for k in range(CYCLES_MAX if item.repeat in CALENDAR else 1):
        event = _cycle(item, k)
        if event is None:
            return
        end = parse_when(item.until)
        if (end is not None and event > end) or (item.count is not None and k >= item.count):
            return
        yield k, event, _cycle_alerts(item, event)


def _cycle_of(item: Reminder, at: datetime):
    """The cycle a time belongs to: the first whose own time is at or after it (a lead alert comes before its thing)."""
    last = None
    for k, event, alerts in _cycles(item):
        last = (k, event, alerts)
        if event >= at:
            return last
    return last


def current_on(item: Reminder, now: datetime) -> str | None:
    """The thing's own time in the cycle the next alert belongs to (this year's renewal, not the first one)."""
    if item.on is None:
        return None
    nxt = parse_when(next_alert(item, now) if item.state == "open" else item.due)
    cyc = _cycle_of(item, nxt) if nxt is not None else None
    return _iso(cyc[1]) if cyc is not None else item.on


def first_alert(item: Reminder, now: datetime) -> datetime | None:
    """The first alert still ahead of ``now``; for a one-time thing whose alerts all passed, its last (overdue)."""
    last = None
    for _k, _event, alerts in _cycles(item):
        for a in alerts:
            if a > now:
                return a
            last = a
    return last if item.repeat not in CALENDAR else None


def _dated_next(item: Reminder, now: datetime) -> str | None:
    """A dated item's next alert: its stored due while that is ahead (a snooze stands), else the next alert of the
    cycle its due belongs to or a later one; a one-time thing whose alerts all passed stays overdue at its due."""
    due = parse_when(item.due)
    if due is not None and due > now:
        return item.due
    start = _cycle_of(item, due) if due is not None else None
    for k, _event, alerts in _cycles(item):
        if start is not None and k < start[0]:
            continue
        for a in alerts:
            if a > now:
                return _iso(a)
    return item.due if item.repeat not in CALENDAR else None


def _dated_upcoming(item: Reminder, now: datetime) -> list[str]:
    """Every alert from the next one on, up to :data:`UPCOMING_MAX`: the phone schedules a month-ahead lead and the
    week-ahead one together, so neither waits for a sync."""
    first = parse_when(_dated_next(item, now))
    if first is None:
        return []
    out = [first]
    for _k, _event, alerts in _cycles(item):
        out += [a for a in alerts if a > first]
        if len(out) >= UPCOMING_MAX:
            break
    return [_iso(a) for a in sorted(set(out))[:UPCOMING_MAX]]


def anchor_of(item: Reminder) -> str:
    """``taken`` for an interval (a course of doses), ``clock`` for a daily or weekly habit, unless one was set."""
    return item.anchor or ("taken" if item.repeat == "every" else "clock")


def _add_step(item: Reminder, at: datetime, gap: timedelta) -> datetime:
    """A day or a week in the item's zone keeps the wall-clock hour across a DST change; an interval of hours is
    elapsed time (a dose every 8 h stays 8 h apart)."""
    if item.repeat in ("daily", "weekly"):
        zone = _zone(item, None)
        return (at.astimezone(zone) + gap).astimezone(timezone.utc)
    return at + gap


def _within(item: Reminder, at: datetime, occurrences_done: int) -> bool:
    """Whether an occurrence at ``at`` is still inside the schedule (its end date, its count)."""
    end = parse_when(item.until)
    if end is not None and at > end:
        return False
    return item.count is None or occurrences_done < item.count


def _next_due(item: Reminder, after: datetime) -> str | None:
    """The first occurrence strictly after ``after``, stepping from the stored due; ``None`` past the schedule's end."""
    due, gap = parse_when(item.due), step(item)
    if due is None or gap is None:
        return None
    at, skipped = due, 0
    while at <= after:
        at, skipped = _add_step(item, at, gap), skipped + 1
    # An occurrence that passed unmarked still counts against the schedule's count (it was missed, not moved).
    return _iso(at) if _within(item, at, item.done_count + max(skipped - 1, 0)) else None


def next_alert(item: Reminder, now: datetime) -> str | None:
    """When the phone should next alert: the due time, or for a repeating one left untouched past it, its next
    occurrence after ``now`` (a daily reminder nobody ticked still comes back tomorrow); ``None`` once its schedule
    has ended."""
    if dated(item):
        return _dated_next(item, now)
    due = parse_when(item.due)
    if due is None or item.repeat is None or due > now:
        return item.due
    return _next_due(item, now)


def upcoming(item: Reminder, now: datetime) -> list[str]:
    """The next occurrences within :data:`UPCOMING_HOURS` (at most :data:`UPCOMING_MAX`), for the phone to schedule
    ahead. For a ``taken`` schedule they are provisional: a dose marked late moves them, and the phone resyncs."""
    if item.state != "open":
        return []
    if dated(item):
        return _dated_upcoming(item, now)
    first = parse_when(next_alert(item, now))
    if first is None:
        return []
    out, at, gap = [_iso(first)], first, step(item)
    horizon = now + timedelta(hours=UPCOMING_HOURS)
    done = item.done_count
    while gap is not None and len(out) < UPCOMING_MAX:
        at, done = _add_step(item, at, gap), done + 1
        if at > horizon or not _within(item, at, done):
            break
        out.append(_iso(at))
    return out


def progress(item: Reminder) -> str | None:
    """A course's progress as the person reads it: ``4 of 21 done``; ``4 done`` with no count."""
    if item.repeat is None:
        return None
    if item.count:
        return f"{item.done_count} of {item.count} done"
    return f"{item.done_count} done" if item.done_count else None


def open_ended(item: Reminder) -> bool:
    """A repeating reminder with no end, which an assistant should ask about at once (how long does it run?).
    A daily or weekly habit is allowed to run on; a nag-until-done ends on its own."""
    return item.repeat == "every" and item.until is None and item.count is None and not item.ends_on_done


def _fill(memory_path: Path, item_id: str, *, what: str | None, due: str | None, holder: str, by: str, at: datetime,
          schedule: Schedule, about: str | None = None) -> dict:
    def change(it: Reminder):
        before = _render(it)
        if what:
            it.what = what
        if due is not None:
            it.due = due
        schedule.apply(it)
        if schedule.changes_time():
            _settle_due(it, at, keep=False)
        if holder and holder != CICADA:
            it.holder = holder
        if about:
            it.about, it.about_by = about, by
        if _render(it) == before:
            return {"action": "unchanged", "item": it, "paths": []}
        it.updated_at = _iso(at)
        _logged(it, at, by, "filled")
        return None

    got = _update(memory_path, item_id, change)
    if got.get("action") == "updated":
        got["action"] = "filled"
    return got


def _settle_due(item: Reminder, now: datetime, *, keep: bool) -> None:
    """A dated item's due is its first alert still ahead (a month before a deadline, not the deadline). ``keep``: a
    time the caller gave explicitly stands (a snooze)."""
    if keep or not dated(item):
        return
    first = first_alert(item, now)
    if first is not None:
        item.due = _iso(first)


def _finish(it: Reminder, at: datetime, by: str, change: str) -> None:
    it.state = "done"
    it.closed_at, it.closed_by = _iso(at), by
    _logged(it, at, by, change)


def close(memory_path: Path, item_id: str, *, outcome: str, by: str, now: datetime | None = None,
          done_at: datetime | None = None) -> dict:
    """Done or dropped. A repeating reminder marked done moves to its next occurrence and stays open; dropped ends it.

    ``done_at`` is when it really happened ("took it 20 minutes ago"), never later than now. For a ``taken`` schedule
    the next time counts from it, so a dose taken two hours late moves every later one; for a ``clock`` schedule the
    occurrence it settled is skipped (done early, it does not come back the same day). Past the schedule's end, or for
    a nag-until-done, done closes it."""
    try:
        if outcome not in OUTCOMES:
            return _error(f"outcome is one of {', '.join(OUTCOMES)}; nothing was written")
        at = _now(now)
        when = min(_now(done_at), at) if done_at is not None else at

        def change(it: Reminder):
            if it.state != "open":
                return {"action": "unchanged", "item": it, "paths": []}
            it.updated_at = _iso(at)
            if outcome == "dropped":
                it.state, it.closed_at, it.closed_by = "dropped", _iso(at), by
                _logged(it, at, by, "dropped")
                return None
            it.done_count += 1
            it.last_done_at = _iso(when)
            if dated(it):
                # Done settles the thing for its cycle (renewed a month early: the week-before alert never comes).
                cyc = _cycle_of(it, parse_when(it.due) or when)
                nxt = next(((alerts[0]) for k, _e, alerts in _cycles(it) if cyc is not None and k > cyc[0]), None)
                if nxt is None:
                    _finish(it, at, by, "done")
                    return None
                it.due = _iso(nxt)
                _logged(it, at, by, "done, next time")
                return None
            gap = step(it)
            if gap is None or it.ends_on_done:
                _finish(it, at, by, "done")
                return None
            if anchor_of(it) == "taken":
                nxt = _add_step(it, when, gap)
                nxt_iso = _iso(nxt) if _within(it, nxt, it.done_count) else None
            else:
                due = parse_when(it.due) or when
                nxt_iso = _next_due(it, max(when, due))
            if nxt_iso is None:
                _finish(it, at, by, "done, schedule ended")
                return None
            it.due = nxt_iso
            _logged(it, at, by, "done, next occurrence")
            return None

        return _update(memory_path, item_id, change)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"reminders.close failed: {type(exc).__name__}")
        return _error(f"it didn't work ({type(exc).__name__}); nothing was written", failed=True)


def move(memory_path: Path, item_id: str, *, due: datetime | None, by: str, now: datetime | None = None,
         schedule: Schedule | None = None, about: str | None = None) -> dict:
    """Later, or a changed schedule: a new time and/or how it repeats and ends, for an open reminder (the person's
    click, or their words relayed: "it runs for 7 days", "make it every 6 hours"). ``about`` names what their words
    point at, from the assistant they asked; the words themselves never change."""
    try:
        at = _now(now)
        sched = schedule or Schedule()
        if (problem := sched.problem()) is not None:
            return _error(f"{problem}; nothing was written")
        clean_about = _line(_scrub(about, Path(memory_path).name), ABOUT_CHARS)

        def change(it: Reminder):
            if it.state != "open":
                return _error(f"{it.id} is {it.state}; nothing was written")
            before = _render(it)
            if due is not None:
                it.due = _iso(due)
            sched.apply(it)
            if sched.changes_time():
                _settle_due(it, at, keep=due is not None)
            timed = _render(it) != before
            if clean_about and clean_about != it.about:
                it.about, it.about_by = clean_about, by
            if _render(it) == before:
                return {"action": "unchanged", "item": it, "paths": []}
            it.updated_at = _iso(at)
            _logged(it, at, by, "moved" if due is not None and timed else "schedule changed" if timed else "named")
            return None

        return _update(memory_path, item_id, change)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"reminders.move failed: {type(exc).__name__}")
        return _error(f"it didn't work ({type(exc).__name__}); nothing was written", failed=True)


# --------------------------------------------------------------------------- #
# read/watch-later: the person's taps on the weekly pick (``later_pick``)
# --------------------------------------------------------------------------- #

LATER_FILE = "_later.md"
LATER_ACTIONS = ("done", "skip", "drop")
LATER_SKIP = timedelta(days=7)
LATER_KEEP = 2000
_SAVE_ID_RE = re.compile(r"^[\w.:-]{1,200}$")


def later_taps(memory_path: Path) -> dict[str, dict]:
    """``{save_id: {state: done | dropped | skipped, at, until?}}``: what the person did with a save the pick offered."""
    path = Path(memory_path) / REMINDERS_DIR / LATER_FILE
    if not path.is_file():
        return {}
    try:
        parts = markdown_parser.split_frontmatter(path.read_text(encoding="utf-8"))
        fm = yaml.safe_load(parts[0]) if parts else None
    except (OSError, ValueError, yaml.YAMLError):
        return {}
    taps = fm.get("taps") if isinstance(fm, dict) else None
    return {str(k): v for k, v in taps.items() if isinstance(v, dict)} if isinstance(taps, dict) else {}


def later_mark(memory_path: Path, save_id: str, action: str, *, now: datetime | None = None) -> dict:
    """The person's tap on a save the pick offered: ``done`` (read or watched it), ``skip`` (not this week) or ``drop``
    (stop offering it; the save itself stays). Never touches the save. Returns ``{"action", "paths"}`` or a refusal."""
    try:
        if action not in LATER_ACTIONS:
            return _error(f"action is one of {', '.join(LATER_ACTIONS)}; nothing was written")
        sid = str(save_id or "").strip()
        if not _SAVE_ID_RE.match(sid):
            return _error("that isn't a save's id; nothing was written")
        at = _now(now)
        path = Path(memory_path) / REMINDERS_DIR / LATER_FILE
        _claim(path, "---\ntaps: {}\n---\n")
        with _locked(path) as fd:
            taps = later_taps(memory_path)
            row = {"state": {"done": "done", "skip": "skipped", "drop": "dropped"}[action], "at": _iso(at)}
            if action == "skip":
                row["until"] = _iso(at + LATER_SKIP)
            taps.pop(sid, None)
            taps[sid] = row
            taps = dict(list(taps.items())[-LATER_KEEP:])
            head = yaml.safe_dump({"taps": taps}, sort_keys=False, allow_unicode=True, width=10_000).strip()
            _write_fd(fd, f"---\n{head}\n---\n")
        return {"action": "updated", "paths": [f"{REMINDERS_DIR}/{LATER_FILE}"]}
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"reminders.later_mark failed: {type(exc).__name__}")
        return _error(f"it didn't work ({type(exc).__name__}); nothing was written", failed=True)


def commit(memory_path: Path, paths: list[str], *, action: str, author: str, trigger: str,
           session: str | None) -> bool:
    """The house commit for a reminder write: one manifest line per file, the author trailer, the conversation."""
    from api.services import agent_commits

    return agent_commits.commit_write(
        Path(memory_path), subject="Reminder", lines=[f"{p}: {action} (source: n/a, trigger: {trigger})" for p in paths],
        paths=paths, author=author, session=session)


def local_when(item: Reminder, tz: str | None) -> str:
    """The due time as the person reads it: ``Fri, Dec 11th, 15:00``, with the year when it is not this one; ``no time
    yet`` when none was said."""
    due = parse_when(item.due)
    if due is None:
        return "no time yet"
    local = due.astimezone(_zone(item, tz))
    return day_and_time(local)


def day_said(local: datetime) -> str:
    """A local time's day in a reminder's lines: ``Fri, Dec 11th``."""
    return day_words.say(local.date(), today=_now(None).astimezone(local.tzinfo).date(), short=True, weekday=True)


def day_and_time(local: datetime) -> str:
    """``Fri, Dec 11th, 9:00``."""
    return f"{day_said(local)}, {local.hour}:{local:%M}"


def day_of(item: Reminder, tz: str | None) -> date | None:
    due = parse_when(item.due)
    return due.astimezone(_zone(item, tz)).date() if due else None
