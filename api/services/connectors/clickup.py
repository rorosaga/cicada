"""ClickUp — the tasks assigned to the person, and the discussion on them, read through a sign-in (2026-12-01).

Built like Linear (``linear.py``): ``tier2`` is the capture path (``episode_staging``, scrub, one writer, no model at
capture) and ``clickup_mcp`` the browser sign-in and read-only session on ClickUp's own hosted MCP server. Nothing is
asked for or pasted, and nothing is ever written to ClickUp: the session calls only the read tools in
``clickup_mcp.ALLOWED_TOOLS``.

**What is read.** The tasks assigned to the person (``clickup_filter_tasks`` with ``assignees: ["me"]``, closed ones
included), newest edit first, each with its description (``clickup_get_task``) and its comments and their replies
(``clickup_get_task_comments``, ``clickup_get_threaded_comments``): one episode per task, keyed ``clickup:<task id>``.
ClickUp's listing has no "edited since" filter, so a sync walks the newest-first pages and stops at the first task
older than its lower bound (the last complete sync's newest edit, or :data:`REREAD_DAYS` ago when that is earlier, so a
new comment on a recently quiet task is seen); an unchanged thread is a hash skip in the stager. The first walk is
capped per sync and carries on from its page. A task deleted in ClickUp is not detected: it is kept as it was. Only the
default workspace is read.

**Whose words** follow Linear's rule exactly, for the same reason: an agent working through the person's own sign-in
posts under the person's own ClickUp user, so text under their account is ``assistant`` (written under their account,
never ``user``); another member's is ``speaker:<label>``; text whose author cannot be read is ``assistant``. Only ids
are compared to find the signed-in account. No ClickUp text is ever a ``user:`` turn.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from api.services import episode_ids, episode_staging, evidence
from api.services.connectors import base, clickup_mcp, scope, tier2
from api.services.id_utils import sanitize_id

CHANNEL_ID = "clickup-api"
LABEL = "ClickUp"
LOGIN_MODE = "credentials"
CHANNEL_NOUN = "task"
TIER = tier2.TIER
ORIGIN = "clickup-api"
SOURCE_PREFIX = "clickup:"
SCRUB_WRITER = "clickup"
TOKEN_ENV = clickup_mcp.TOKEN_ENV
#: No field: ClickUp is connected by signing in, never by a pasted key (owner 2026-11-05).
FIELDS: tuple[dict, ...] = ()
SECRET_NAMES: tuple[str, ...] = clickup_mcp.SECRET_NAMES
#: Only the MCP endpoint is ever a request's target (`tier2.Client` refuses any other URL).
API_BASE = clickup_mcp.MCP_URL
TOKEN_HELP = None
READS = "Read-only. Signs in as you: the tasks assigned to you, and their comments."
REFUSED_WORDS = "ClickUp signed Cicada out. Connect ClickUp again in Sources → ClickUp."
ACCOUNT_WORDS = ("ClickUp does not say who typed a comment under your account, so those are kept as written under it, "
                 "not as your own words.")

TASK_FIELDS = ["status", "date_updated", "date_closed", "list"]
MAX_TASKS_PER_SYNC = 50
MAX_PAGES_PER_SYNC = 6
MAX_COMMENT_PAGES = 4
MAX_THREADS_PER_TASK = 10
COMMENT_PAGE = 25
REREAD_DAYS = 7
TITLE_CAP = 200
TURN_CAP = 12000
LIST_LIMIT = 100

CHOOSE_NOUN = "spaces, folders and lists"
CHOOSE_EVERYTHING = "Every task assigned to me"
CHOOSE_CHOSEN = "Only in the spaces, folders and lists I pick"
#: A chosen item's kind -> the ``clickup_filter_tasks`` argument it narrows (values OR inside one, AND across).
_SCOPE_ARG = {"space": "space_ids", "folder": "folder_ids", "list": "list_ids"}
_MINE = {"assignees": ["me"], "include_closed": True}
#: What an agent leaves in text it writes. Used only to demote: a match never makes anything the person's.
_AGENT_MARK = re.compile(r"(?im)^\s*\+\+\+\s*agent notes\b|generated with \[?claude|co-authored-by:|claude-session:"
                         r"|^\s*🤖")

app_available = clickup_mcp.app_available
authorize_url = clickup_mcp.authorize_url
exchange_code = clickup_mcp.exchange_code
how = clickup_mcp.how
needs_reconnect = clickup_mcp.needs_reconnect
revoke = clickup_mcp.revoke
prepare = clickup_mcp.prepare


def _self():
    return sys.modules[__name__]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


def is_connected() -> bool:
    return tier2.is_connected(_self()) and not clickup_mcp.needs_reconnect()


def credential_fields() -> list[dict]:
    return []


def forget() -> None:
    tier2.forget(_self())


async def check(client: tier2.Client) -> None:
    raise tier2.Refused("ClickUp connects by signing in; there is no token to paste.", kind="sign-in")


async def sync(memory_path: Path, *, http_fn=None, allow_fetch=None, scheduled: bool = False) -> dict:
    return await tier2.run(_self(), memory_path, http_fn=http_fn, allow_fetch=allow_fetch, scheduled=scheduled)


def can_choose() -> bool:
    return clickup_mcp.is_app_token()


def filters_for(sel: dict) -> list[dict]:
    """The ``clickup_filter_tasks`` filters for a choice: one "assigned to me" filter for everything, else one per kind
    of chosen container (a space, a folder and a list chosen together must each count, never be AND-ed)."""
    if sel.get("mode") != scope.CHOSEN:
        return [dict(_MINE)]
    by_arg: dict[str, list[str]] = {}
    for item in sel.get("items") or []:
        arg = _SCOPE_ARG.get(item.get("kind"))
        if arg and item.get("id"):
            by_arg.setdefault(arg, []).append(str(item["id"]))
    return [{**_MINE, arg: ids} for arg, ids in sorted(by_arg.items())] or [dict(_MINE)]


async def containers(client: tier2.Client, query: str = "") -> dict:
    """What the picker lists: the spaces, folders and lists the person can see, narrowed by what they type. Reads only.
    ``{"items": [{id, title, kind}], "more": bool}``."""
    session = clickup_mcp.Session(client)
    needle = " ".join(str(query or "").split()).lower()[:100]
    items: list[dict] = []
    cursor = None
    for _ in range(5):
        args: dict = {"max_depth": "2", "limit": 50}
        if cursor:
            args["cursor"] = cursor
        data = await session.call("clickup_get_workspace_hierarchy", args)
        root = (data.get("hierarchy") or {}).get("root") if isinstance(data.get("hierarchy"), dict) else None
        _walk(root.get("children") if isinstance(root, dict) else [], [], items)
        nxt = data.get("next_cursor") if data.get("has_more") else None
        cursor = str(nxt) if nxt not in (None, "") else None
        if not cursor:
            break
    if needle:
        items = [i for i in items if needle in i["title"].lower()]
    return {"items": items[:LIST_LIMIT], "more": len(items) > LIST_LIMIT}


def _walk(children, path: list[str], out: list[dict]) -> None:
    for node in children if isinstance(children, list) else []:
        if not isinstance(node, dict):
            continue
        kind = str(node.get("type") or "").lower()
        nid = str(node.get("id") or "").strip()
        name = " ".join(str(node.get("name") or "").split())[:120]
        if kind not in _SCOPE_ARG or not nid or not name:
            continue
        here = [*path, name]
        out.append({"id": nid, "title": " / ".join(here)[:200], "kind": kind})
        _walk(node.get("children"), here, out)


# --- whose words ---------------------------------------------------------------------------------------------------


def _actor(value) -> dict:
    if not isinstance(value, dict):
        return {"id": "", "name": ""}
    return {"id": str(value.get("id") or "").strip(),
            "name": " ".join(str(value.get("username") or value.get("name") or "").split())}


def me_of(data: dict) -> dict:
    """The signed-in account from ``clickup_get_user`` (an id and a name; either may be absent)."""
    return _actor(data.get("user") if isinstance(data.get("user"), dict) else data)


def label_of(name: str) -> str:
    slug = sanitize_id(name or "") if name else ""
    return slug[:64] if slug and slug != "unnamed" else "clickup-user"


def attribute(author, *, me: dict, text: str = "") -> tuple[str, str]:
    """(turn marker, why) for one piece of ClickUp text. Never ``user`` (the module docstring says why)."""
    who = _actor(author)
    if _AGENT_MARK.search(text or ""):
        return "assistant", "agent-mark"
    if not who["id"] and not who["name"]:
        return "assistant", "unknown"
    if who["id"] and me.get("id"):
        mine = who["id"] == me["id"]
    else:
        mine = bool(who["name"] and me.get("name") and who["name"].casefold() == me["name"].casefold())
    if mine:
        return "assistant", "account"
    return f"speaker:{label_of(who['name'])}", "other"


# --- reading -------------------------------------------------------------------------------------------------------


def _ms(value) -> datetime | None:
    """ClickUp's times are epoch milliseconds, as a number or its text."""
    try:
        n = int(str(value or "").strip())
    except ValueError:
        return None
    if n <= 0:
        return None
    try:
        return datetime.fromtimestamp(n / 1000, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _iso(value) -> str:
    at = _ms(value)
    return at.isoformat() if at else ""


def _when(value) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else None


def _clip(text, cap: int) -> str:
    value = str(text or "").strip()
    return value if len(value) <= cap else value[: cap - 1].rstrip() + "…"


def _since(high_water, reread: str) -> str | None:
    if not high_water:
        return None
    a, b = _when(high_water), _when(reread)
    return high_water if a is not None and b is not None and a < b else reread


def _rows(data: dict, *keys: str) -> list[dict]:
    for key in (*keys, "results", "items"):
        if isinstance(data.get(key), list):
            return [r for r in data[key] if isinstance(r, dict)]
    return []


async def _thread(session, comment_id: str) -> list[dict]:
    data = await session.call("clickup_get_threaded_comments", {"comment_id": comment_id})
    return _rows(data, "comments", "replies")


def _order(row: dict) -> int:
    at = _ms(row.get("date"))
    return int(at.timestamp() * 1000) if at else 0


async def _comments(session, task_id: str) -> list[dict]:
    """Every comment on a task, oldest first, each followed by its replies (newest-first pages, walked back)."""
    out: list[dict] = []
    start = start_id = None
    for _ in range(MAX_COMMENT_PAGES):
        args: dict = {"task_id": task_id}
        if start and start_id:
            args["start"], args["start_id"] = start, start_id
        page = _rows(await session.call("clickup_get_task_comments", args), "comments")
        fresh = [c for c in page if str(c.get("id") or "") not in {str(o.get("id")) for o in out}]
        out.extend(fresh)
        if len(page) < COMMENT_PAGE or not fresh:
            break
        start, start_id = fresh[-1].get("date"), str(fresh[-1].get("id") or "")
    threads = 0
    flat: list[dict] = []
    for c in sorted(out, key=_order):
        flat.append(c)
        try:
            replies = int(c.get("reply_count") or 0)
        except (TypeError, ValueError):
            replies = 0
        if replies and threads < MAX_THREADS_PER_TASK and c.get("id"):
            threads += 1
            rows = await _thread(session, str(c["id"]))
            flat.extend(sorted(rows, key=_order))
    return flat


def draft_for(task: dict, comments: list[dict], me: dict) -> tuple[episode_staging.EpisodeDraft | None, bool]:
    """One task's thread as an episode, and whether any turn was written under the person's own account."""
    raw_id = str(task.get("id") or "").strip()
    key = sanitize_id(raw_id) if raw_id else ""
    created = _iso(task.get("date_created"))
    turns: list[episode_staging.Turn] = []
    account = False

    def add(text: str, marker: str, why: str, ts: str | None) -> None:
        nonlocal account
        account = account or why == "account"
        # A pasted "User: …" must never open a turn of the person's (the attachment rule).
        turns.append(episode_staging.Turn(text=evidence.quote_markers(_clip(text, TURN_CAP)), speaker=marker,
                                          ts=ts or None))

    desc = str(task.get("markdown_description") or task.get("description") or task.get("text_content") or "").strip()
    if desc:
        marker, why = attribute(task.get("creator"), me=me, text=desc)
        add(desc, marker, why, created)
    for c in comments:
        body = str(c.get("comment_text") or c.get("text") or "").strip()
        if not body:
            continue
        marker, why = attribute(c.get("user"), me=me, text=body)
        add(body, marker, why, _iso(c.get("date")) or None)
    name = " ".join(str(task.get("name") or "").split())
    if not turns and name:
        # Most tasks are a title alone; it is still something on the person's plate, in its creator's words.
        marker, why = attribute(task.get("creator"), me=me, text=name)
        add(name, marker, why, created)
    if not key or not turns:
        return None, False
    when = _ms(task.get("date_created")) or _ms(task.get("date_updated"))
    draft = episode_staging.EpisodeDraft(
        title=_clip(name or "Untitled", TITLE_CAP),
        source_id=SOURCE_PREFIX + key, source_updated_at=_iso(task.get("date_updated")) or None,
        timestamp=episode_staging.normalise_timestamp(when.isoformat()) if when else None,
        original_date=episode_ids.id_day(when) if when else None,
        source=ORIGIN, origin=ORIGIN, turns=turns, writer=SCRUB_WRITER,
        extra={"source": ORIGIN, "clickup_task": key})
    draft.redate = False
    return draft, account


async def fetch(client: tier2.Client, cursor: dict, memory_path: Path) -> tier2.Batch:
    """Each filter's newest-first pages down to the lower bound, each task's thread read as its page comes. A sync that
    reaches its budget stops before the next task and keeps its page, so nothing is skipped (a repeated task is a hash
    skip downstream). A task whose thread could not be read is never staged without it; the mark holds instead."""
    session = clickup_mcp.Session(client)
    me = me_of(await session.call("clickup_get_user", {}))
    reread = (datetime.now(timezone.utc) - timedelta(days=REREAD_DAYS)).isoformat()
    sel = scope.read(CHANNEL_ID)
    sig = scope.signature(sel)
    filters = filters_for(sel)
    high_water = cursor.get("high_water")
    walk = dict(cursor.get("walk") or {})       # {"since", "pages", "offsets", "done", "failed"}: one entry per filter
    if (cursor.get("sig") or scope.EVERYTHING) != sig or len(walk.get("pages") or filters) != len(filters):
        high_water, walk = None, {}
    since = walk["since"] if walk else _since(high_water, reread)
    bound = _when(since) if since else None
    pages = list(walk.get("pages") or [0] * len(filters))
    #: How far into its current page each filter got: ClickUp's pages (~100) outnumber one sync's tasks.
    offsets = list(walk.get("offsets") or [0] * len(filters))
    done = list(walk.get("done") or [False] * len(filters))
    newest = high_water or ""
    batch = tier2.Batch()
    seen_ids: set[str] = set()
    unreadable = 0
    read = 0
    listed_pages = 0
    stopped = False
    account = False
    for which, flt in enumerate(filters):
        while not done[which] and not stopped:
            if listed_pages >= MAX_PAGES_PER_SYNC or read >= MAX_TASKS_PER_SYNC:
                stopped = True
                break
            try:
                data = await session.call("clickup_filter_tasks", {**flt, "order_by": "updated", "page": pages[which],
                                                                   "fields": TASK_FIELDS})
            except clickup_mcp.RequestLimit:
                stopped = True
                break
            listed_pages += 1
            rows = _rows(data, "tasks")
            reached_bound = False
            for i, row in enumerate(rows):
                if i < offsets[which]:
                    continue
                offsets[which] = i              # where the next sync starts if this one stops on this row
                updated = _ms(row.get("date_updated"))
                if bound is not None and updated is not None and updated < bound:
                    reached_bound = True
                    break
                tid = str(row.get("id") or "").strip()
                if not tid:
                    continue
                if updated:
                    newest = max(newest, updated.isoformat())
                if tid in seen_ids:
                    continue
                if read >= MAX_TASKS_PER_SYNC:
                    stopped = True
                    break
                try:
                    task = await session.call("clickup_get_task", {"task_id": tid, "include": ["description"]})
                    comments = await _comments(session, tid)
                except (tier2.Refused, clickup_mcp.WriteToolRefused):
                    raise
                except clickup_mcp.RequestLimit:
                    stopped = True
                    break
                except base.ConnectorError:
                    unreadable += 1
                    continue
                read += 1
                seen_ids.add(tid)
                draft, own = draft_for({**row, **task}, comments, me)
                if draft is None:
                    continue
                account = account or own
                batch.drafts.append(draft)
                batch.replaced.append(draft.source_id)
                batch.seen += 1
            if stopped:
                break                           # this page again next sync; what it already read is a hash skip
            offsets[which] = 0
            if reached_bound or not data.get("has_more"):
                done[which] = True
            else:
                nxt = data.get("next_page")
                pages[which] = int(nxt) if isinstance(nxt, (int, float)) or str(nxt).isdigit() else pages[which] + 1
    finished = all(done)
    failed = bool(walk.get("failed")) or unreadable > 0
    batch.cursor = {"high_water": (newest or high_water) if finished and not failed else high_water, "sig": sig}
    if not finished:
        batch.cursor["walk"] = {"since": since, "pages": pages, "offsets": offsets, "done": done, "failed": failed}
    words = []
    if not finished:
        words.append(f"Reading your ClickUp tasks: {batch.seen} this time; the next sync carries on.")
    elif not batch.seen and not high_water:
        words.append("ClickUp listed no tasks assigned to you" + (" in what you chose." if sel["mode"] == scope.CHOSEN
                                                                   else "."))
    if account:
        words.append(ACCOUNT_WORDS)
    if unreadable:
        words.append(f"{unreadable} task(s) could not be read; the next sync tries again.")
    batch.words = " ".join(words) or None
    return batch


__all__ = ["CHANNEL_ID", "LABEL", "ORIGIN", "attribute", "draft_for", "fetch", "sync"]
