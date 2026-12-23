"""One row per memory source — the Sources page's grid (G124).

Where ``origin_stats`` answers "which capture origin" and ``session_stats``
answers "which conversation", this module answers the question the person
asks first: *which of my sources fed this memory, how much, and when last?*
It joins three facts that already exist on disk — episode frontmatter
(``origin``, ``harness``, ``session_id``/``source_id``), entity
``source_episodes`` credits, and ``GET /sources/channels`` state — into one
list. Pure filesystem read; no git, no network, no LLM.

Identity (R1): a closed ``CATALOG`` names every known channel/origin and maps
it to the channel id the app already knows, plus two open families —
``harness:<name>`` for MCP harnesses and ``origin:<id>`` for an origin the
catalog has never heard of — so a new harness or importer appears the day it
ships instead of vanishing into "other". Entity credit is ``source_episodes``
only (R3): ``session_stats`` also credits claims stamped with a session, at
the cost of a body parse per entity; this list counts the way ``/origins``
does and the per-harness conversation rows keep the richer credit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date as _date, datetime, timedelta, timezone
from pathlib import Path

from api.services import bank_index, episode_ids, episode_time, folder_source, meeting_transcripts, saved_words

# G134: meetings and dictation are their own section, VOICE & MEETINGS (R-LS25).
# G39/G233: books — Apple Books, a Goodreads export, a scanned ISBN — are their own section, READING.
KIND_ORDER = ("harness", "browser", "social", "feed", "messaging", "voice", "reading", "import")

# R-A16: the Memory-sources sparkline's window. Bounded so the payload cannot
# grow with the age of the bank, and keyed by ABSOLUTE dates so a 304'd
# response renders a day short rather than a day shifted.
ACTIVITY_DAYS = 30


def _activity_day(raw: str) -> str | None:
    """The UTC calendar day an episode was captured, as ``YYYY-MM-DD``: the key of ``activity``, which apps from before
    ``activity_days`` look up by the UTC day. The person's own day is ``episode_ids.local_day``.

    Banks hold three timestamp shapes and they are deliberately never
    migrated: aware ``+00:00`` (G114), legacy naive-LOCAL, and ``Z``-suffixed
    imports. ``raw[:10]`` would call a naive-local stamp a UTC day — off by
    one, invisibly, for exactly the rows nobody checks. A naive stamp means
    what the writer that produced it meant, LOCAL time, so ``astimezone()``
    (no argument) attaches the system zone before the UTC conversion. Same
    rule, same reason, as ``sleep_debt._parse_episode_timestamp``'s M1 lesson
    — do not write a fourth parser.

    Measured in ``api/.venv`` (CPython 3.12.11): ``datetime.fromisoformat``
    accepts all three shapes, ``Z`` included (3.11+), so there is exactly one
    parse call here and no hand-rolled ``Z`` -> ``+00:00`` rewrite.
    """
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.astimezone(timezone.utc).date().isoformat()


@dataclass(frozen=True)
class SourceSpec:
    id: str
    label: str
    kind: str
    mark: str            # an OriginIconography key on the app side
    origins: tuple[str, ...]
    channel: str | None  # GET /sources/channels id, when the source is a channel


# Every origin below is one a real writer stamps today (see R1 in the G124
# plan for the file:line of each). `saved-link` and `rss` were the G124
# follow-up: the three writers that built a bare `RawItem` — `POST
# /sources/save`, `cicada_save_url`'s backend-down path, and `ingest_feed` —
# now stamp one, so both rows can attribute an episode and an entity instead
# of resting on a count alone. Pages written before that stamp carry no
# `origin:` and still count under Files & links; see `build_overview`.
CATALOG: tuple[SourceSpec, ...] = (
    SourceSpec("chat-export:claude", "Claude export", "harness", "claude-export", ("claude-export",), "chat-export:claude"),
    SourceSpec("chat-export:chatgpt", "ChatGPT export", "harness", "chatgpt-export", ("chatgpt-export",), "chat-export:chatgpt"),
    # conversations.py — the Gemini Takeout importer; its channel row counts
    # `gemini-export` (Track I).
    SourceSpec("chat-export:gemini", "Gemini export", "harness", "gemini-export", ("gemini-export",), "chat-export:gemini"),
    # memory_import (owner 2026-12-01): a memory another AI app gave when the person prompted it, pasted in.
    SourceSpec("ai-memory", "AI memory", "harness", "ai-memory", ("ai-memory",), None),
    SourceSpec("chrome-bookmarks", "Chrome bookmarks", "browser", "chrome-bookmark", ("chrome-bookmark",), "chrome-bookmarks"),
    SourceSpec("safari-bookmarks", "Safari bookmarks", "browser", "safari-bookmark", ("safari-bookmark",), "safari-bookmarks"),
    SourceSpec("safari-tabs", "Safari iCloud tabs", "browser", "safari-tab", ("safari-tab",), "safari-tabs"),
    # Round 4 (C9): the Chromium family beyond Chrome — Chrome's parser, their own origin.
    SourceSpec("brave-bookmarks", "Brave bookmarks", "browser", "brave-bookmark", ("brave-bookmark",), "brave-bookmarks"),
    SourceSpec("vivaldi-bookmarks", "Vivaldi bookmarks", "browser", "vivaldi-bookmark", ("vivaldi-bookmark",), "vivaldi-bookmarks"),
    SourceSpec("comet-bookmarks", "Comet bookmarks", "browser", "comet-bookmark", ("comet-bookmark",), "comet-bookmarks"),
    SourceSpec("dia-bookmarks", "Dia bookmarks", "browser", "dia-bookmark", ("dia-bookmark",), "dia-bookmarks"),
    # Round 4 (G160 first slice): Chrome's open tab groups — one snapshot episode per group.
    SourceSpec("chrome-tab-groups", "Chrome tab groups", "browser", "chrome-tab-group", ("chrome-tab-group",), "chrome-tab-groups"),
    # `pinterest-saved`: the person's own agent reading Saved Pins (G232) files under the export's origin, like Reddit's.
    SourceSpec("pinterest", "Pinterest", "social", "pinterest", ("pinterest", "pinterest-saved"), "pinterest"),
    SourceSpec("reddit", "Reddit", "social", "reddit-saved", ("reddit-saved",), "reddit"),
    # `x-likes`: the X archive's like.js (saved_exports); bookmarks come from the connector.
    SourceSpec("x", "X", "social", "x-bookmarks", ("x-bookmarks", "x-likes", "x-reposts"), "x"),
    SourceSpec("instagram", "Instagram", "social", "instagram-saved", ("instagram-saved",), None),
    SourceSpec("youtube", "YouTube", "social", "youtube-playlist", ("youtube-playlist",), None),
    # G71 (2026-10-16): `youtube-history` — the day episodes of what was watched (Takeout, Chrome, the agent). Its own
    # row since Sources v3 (review of #347): watch history is never a save, so it is captured, never counted as saved.
    SourceSpec("youtube-history", "YouTube history", "social", "youtube-history", ("youtube-history",), None),
    SourceSpec("linkedin", "LinkedIn", "social", "linkedin-saved", ("linkedin-saved",), None),
    SourceSpec("tiktok", "TikTok", "social", "tiktok-saved", ("tiktok-saved",), None),
    SourceSpec("tiktok-history", "TikTok history", "social", "tiktok-history", ("tiktok-history",), None),
    # G32: Spotify's own download — the library as saved items, the plays as listening days (index-only, ruling 30).
    SourceSpec("spotify", "Spotify", "social", "spotify", ("spotify-saved",), None),
    SourceSpec("spotify-listening", "Spotify listening", "social", "spotify", ("spotify-history",), None),
    # G89 (2026-11-04): the person's Substack, read by their own agent — Saved as saves, History as reading days.
    SourceSpec("substack", "Substack", "social", "substack-saved", ("substack-saved",), None),
    SourceSpec("substack-history", "Substack reading", "social", "substack-history", ("substack-history",), None),
    SourceSpec("rss", "RSS feeds", "feed", "rss", ("rss",), "rss"),
    # G89 (owner 2026-11-05): the publications followed. Their episodes carry `origin: rss`; `build_overview` moves them
    # here by the feed that brought them, so no origin of its own.
    SourceSpec("substack-feeds", "Publications", "feed", "substack-saved", (), "substack-feeds"),
    SourceSpec("calendar", "Calendars", "feed", "calendar", ("calendar",), "calendar"),
    # G142 (round 4): Apple Calendar through EventKit, so its episodes never read as a raw id.
    SourceSpec("calendar-local", "Apple Calendar", "feed", "calendar-local", ("calendar-local",), "calendar-local"),
    SourceSpec("telegram", "Telegram bot", "messaging", "telegram", ("telegram",), "telegram"),
    # G179: the Messages conversations the person ticked — one episode per sitting.
    SourceSpec("imessage", "Messages", "messaging", "imessage", ("imessage",), "imessage"),
    # G179 (2026-10-28): WhatsApp read live from its Mac store, the Messages way.
    SourceSpec("whatsapp", "WhatsApp", "messaging", "whatsapp", ("whatsapp",), "whatsapp"),
    # Ruling 47a: the person's own Telegram one-to-one chats, through their own account.
    SourceSpec("telegram-chats", "Telegram", "messaging", "telegram-chats", ("telegram-chats",),
               "telegram-chats"),
    SourceSpec("wispr-flow", "Wispr Flow", "voice", "wispr-flow", ("wispr-flow",), "wispr-flow"),
    # G39: Apple Books on this Mac (the app reads it); G233: a Goodreads export, and a book scanned on the phone.
    SourceSpec("apple-books", "Apple Books", "reading", "apple-books", ("apple-books",), "apple-books"),
    SourceSpec("goodreads", "Goodreads", "reading", "goodreads", ("goodreads",), None),
    SourceSpec("book-scan", "Book scans", "reading", "book-scan", ("book-scan",), None),
    SourceSpec("notes", "Apple Notes", "import", "apple-notes", ("apple-notes",), "notes"),
    # G219: Apple Reminders (the person's own lists, read by the app) and a Notion export — the person's own words,
    # so `import`, never a saving door (`inbox_tend.saved_origin` reads `browser`/`social`/`feed` as saved text).
    SourceSpec("reminders-local", "Apple Reminders", "import", "reminders-local", ("reminders-local",),
               "reminders-local"),
    # G155: the threads of the Mail accounts the person ticked (the app reads Mail through AppleScript).
    SourceSpec("apple-mail", "Mail", "messaging", "apple-mail", ("apple-mail",), "apple-mail"),
    SourceSpec("notion", "Notion", "import", "notion-export", ("notion-export",), "notion"),
    # Ruling 47 tier 2: the pages shared with the person's own Notion connection, live — its own row beside the
    # export's, so each says what came in its way.
    SourceSpec("notion-api", "Notion (live)", "import", "notion-export", ("notion-api",), "notion-api"),
    # ROR-115: the issues the person created or holds in Linear and their comments, live through a sign-in.
    SourceSpec("linear-api", "Linear", "import", "linear-api", ("linear-api",), "linear-api"),
    # 2026-12-01: the tasks assigned to the person in ClickUp and their comments, live through a sign-in.
    SourceSpec("clickup-api", "ClickUp", "import", "clickup-api", ("clickup-api",), "clickup-api"),
    # 2026-12-01: the person's Fireflies meetings, live through a sign-in.
    SourceSpec("fireflies-api", "Fireflies", "import", "fireflies-api", ("fireflies-api",), "fireflies-api"),
    SourceSpec("otter-api", "Otter", "import", "otter-api", ("otter-api",), "otter-api"),
    SourceSpec("read-ai-api", "Read AI", "import", "read-ai-api", ("read-ai-api",), "read-ai-api"),
    SourceSpec("wispr-flow-api", "Wispr Flow", "import", "wispr-flow-api", ("wispr-flow-api",), "wispr-flow-api"),
    SourceSpec("circleback-api", "Circleback", "import", "circleback-api", ("circleback-api",), "circleback-api"),
    SourceSpec("granola-api", "Granola", "import", "granola-api", ("granola-api",), "granola-api"),
    # G155: the mail he sent, the threads he answered and the received mail that looked important, through a sign-in.
    SourceSpec("gmail-api", "Gmail", "import", "gmail-api", ("gmail-api",), "gmail-api"),
    # G155: the events on the person's Google calendars, through the same Google sign-in as Gmail.
    SourceSpec("google-calendar", "Google Calendar", "import", "google-calendar", ("google-calendar",), "google-calendar"),
    # G155: the Google Docs the person owns or edited lately, through the same Google sign-in.
    SourceSpec("google-drive", "Google Docs", "import", "google-drive", ("google-drive",), "google-drive"),
    # G230: the person's GitHub — the repositories they starred (saves, each a page) and the ones they own (offered).
    SourceSpec("github", "GitHub", "social", "github", ("github-starred", "github-owned", "github-added"), "github"),
    SourceSpec("files", "Files & links", "import", "bookmark", ("saved-link",), "files"),
    # 2026-10-23: a note typed on a paired phone (`/capture/note`, `origin: phone`) or another device (`note`), so
    # neither reads as its raw id ("phone").
    SourceSpec("phone", "Phone", "import", "phone", ("phone",), None),
    SourceSpec("device-notes", "Notes from your devices", "import", "note", ("note",), None),
    # G91 (ruling 38): a photo or file sent to `/capture/file` by a device that is not a capture-only phone (`phone`).
    SourceSpec("device-files", "Files from your devices", "import", "note", ("device-file",), None),
    # 2026-12-01: a screenshot or photo saved from the phone's share sheet with a reason (`saved_images`).
    SourceSpec("saved-images", "Saved pictures", "import", "phone", ("saved-image",), None),
)
#: Sources v3 (owner 2026-10-19): "where did my stuff come from" — the sources whose items the person saved on purpose
#: (a bookmark, a saved post, a pin, a Watch later, a link they pasted) are `saved`; everything Cicada captures on its
#: own (agent conversations, chat exports, watch history days, messages, calendars, feeds, notes, folders, open tabs)
#: is `captured`. A fact of the catalog, served on every row as `intent`, so every client groups the same way.
SAVED_SOURCES = frozenset({
    "chrome-bookmarks", "safari-bookmarks", "brave-bookmarks", "vivaldi-bookmarks", "comet-bookmarks", "dia-bookmarks",
    "pinterest", "reddit", "x", "instagram", "youtube", "linkedin", "tiktok", "files", "spotify", "github",
    "substack", "goodreads", "saved-images",
})
INTENTS = ("saved", "captured")
#: Folded into `/sources/overview`'s ETag: bump it when the body changes for the same bank files (v3: `intent`;
#: v4: `waiting`, `faces`/`faces_more`, and check records left out; v5: a nil-origin save on Files & links, the Phone
#: and device-notes rows; v6: the device-files row; v7: Apple Reminders and Notion, G219;
#: v8: Readwise and Notion live, ruling 47 tier 2; v9: WhatsApp, G179; v10: Telegram chats, ruling 47a;
#: v11: Spotify's library and listening, G32; v12: Readwise removed by owner direction, 2026-11-03; v13: GitHub, G230;
#: v14: Substack's saves and reading days, G89; v15: Telegram chats labelled "Telegram", the bot feed
#: "Telegram bot", 2026-11-04; v16: Apple Books, Goodreads and book scans, the Reading kind, G39/G233; v17: `kept`,
#: ruling 62; v18: the publications followed, on their own row out of RSS's, G89; v19: a recorder's meeting folder
#: carries the recorder's mark, 2026-11-23). A new catalog row whose items are new files needs no new shape (Saved pictures, 2026-12-01).
#: Ruling 80 added `keptPerNight` and changed `kept` to the pile of older saves not read yet with no new shape: the name
#: is another client's to read.
SHAPE = "overview-v20"

#: Sources v4 (owner 2026-10-19: "I don't understand how Sleep is also a source on the page"). A check record is the
#: episode Cicada writes as the citation for a question a check settled — `web_settle` (a web lookup Sleep or an agent
#: ran, `source: web-check`; Sleep's has `origin: sleep` and read as a source called "sleep") and `check_record` (an
#: agent's check of a tracked source, `source: source-check`). Nothing came in through it: its home is the Inbox's
#: "Settled by a check" list and the claim it cites, so no source row counts it. Pinned to the writers' constants by
#: `test_source_overview`.
CHECK_RECORD_SOURCES = frozenset({"web-check", "source-check"})
#: Sources v4 (owner 2026-10-19: "the first three and then a fourth circle in the back that says '+N more'") — how many
#: faces a row carries: the chats that fed Messages, the sites a saved source's things came from.
MAX_FACES = 3
FACE_CHAT_SOURCES = frozenset({"imessage", "whatsapp", "telegram-chats"})


def is_check_record(fm: dict) -> bool:
    """True for the citation episode a settled check writes — never something that came in (``CHECK_RECORD_SOURCES``)."""
    return str((fm or {}).get("source") or "").strip() in CHECK_RECORD_SOURCES


def intent_of(key: str) -> str:
    """``saved`` for a source of things the person saved on purpose, else ``captured`` (harnesses, folders and an
    origin the catalog does not know are captured: nothing says the person picked each item)."""
    return "saved" if key in SAVED_SOURCES else "captured"


_BY_ID = {spec.id: spec for spec in CATALOG}
_ORIGIN_TO_ID = {origin: spec.id for spec in CATALOG for origin in spec.origins}
_FILES_ORIGINS = frozenset(_BY_ID["files"].origins)
#: The saved rows with no channel: their `items` is their saved media pages, counted here (the list's own set).
_SAVED_LIST_ROWS = frozenset(spec.id for spec in CATALOG if spec.channel is None and spec.id in SAVED_SOURCES)

# Final review F6 — the ONE predicate for "this media page is hidden from
# every read path". `GET /sources/{id}` filters its item list on it (a
# `remove` resolution from G129 slice 2 archives the page; `dropped` is
# never resurfaced; `junk` is a consent wall or login page that was retired
# without a byte fetched), and the `files` card's headline count is computed
# HERE, on a different walk — so the two must share the rule or the card
# reads "400 items" over a page listing 3. That count-vs-list mismatch is
# exactly what the "Final review M1" comment below already exists to
# prevent; `api/routers/sources.py` imports these rather than re-typing them.
HIDDEN_STATUSES = frozenset({"archived", "dropped"})
HIDDEN_ENRICHMENT = "junk"


def is_hidden(fm: dict) -> bool:
    """True when a media page must not be counted or listed anywhere."""
    return (
        str(fm.get("status", "active")) in HIDDEN_STATUSES
        or str(fm.get("enrichment_status") or "") == HIDDEN_ENRICHMENT
    )

# Display names for harness ids an MCP client stamps (mcp/server.py SESSION).
# Generic on purpose — portability means no owner-specific client here; an
# unlisted harness reads as its id.
HARNESS_LABELS = {
    "claude-code": "Claude Code",
    "claude-desktop": "Claude Desktop",
    "cursor": "Cursor",
    "codex": "Codex",
    # G135 R-R26 — a remote connector's app, as its episodes stamp it.
    "claude-web": "Claude",
    "chatgpt": "ChatGPT",
    "perplexity": "Perplexity",
    "grok": "Grok",                     # round 4 R-AG7
    "gemini-web": "Gemini",             # owner 2026-12-02
    "muse": "Muse",                     # owner 2026-12-09
    "claude-code-remote": "Claude Code (remote)",
    "codex-remote": "Codex (remote)",
    "vscode": "GitHub Copilot",
    "gemini-cli": "Gemini CLI",
    "antigravity": "Antigravity",
    "remote-app": "Other remote app",
    "agent-api": "Agents over HTTP",   # G213: an agent token's episodes (`catalog.API_HARNESS`)
    "unknown": "Other agents",
}
UNKNOWN = "unknown"


def source_key(fm: dict) -> str:
    """Which source row an episode belongs to.

    A ``session_id`` or ``origin: mcp`` means an agent conversation, so the
    row is the harness (R4: legacy ``mcp`` episodes with no session still
    belong to ``harness:unknown`` — they ARE conversations, just uncounted
    ones). Otherwise the origin looks itself up in the catalog and falls back
    to the open ``origin:`` family.
    """
    origin = str(fm.get("origin") or "").strip()
    if fm.get("session_id") or origin == "mcp":
        # G228 (amended 2026-11-05): a session a host app launched (T3 Code driving Claude Code) counts and lists under
        # the harness that ran it; the episode keeps its `host` for provenance, and the host is no source (the Agents
        # page says whether Cicada is set up there).
        return "harness:" + (str(fm.get("harness") or "").strip() or UNKNOWN)
    # G133: one card per watched folder, not one "folder" card for all of them.
    if origin == folder_source.ORIGIN and fm.get("folder_id"):
        return folder_source.channel_id(str(fm["folder_id"]), fm.get("folder_kind"))
    if not origin:
        # A save's episode written before origins were stamped, or from a bookmarks file imported through Files and
        # links (2026-10-23: it read as a row called "unknown"): the Files & links card, where its nil-origin page is
        # already counted (`_FILES_ORIGINS`).
        if fm.get("media_entity_id"):
            return "files"
        return f"origin:{UNKNOWN}"
    return _ORIGIN_TO_ID.get(origin, f"origin:{origin}")


def row_key(fm: dict) -> str | None:
    """The row an episode counts under, or ``None`` when it counts nowhere — what the overview's numbers and a source's
    own conversation list (`session_stats`) both read, so a card and the list under it are one partition (ROR-109)."""
    from api.services import history_index

    if is_check_record(fm):
        return None   # Sources v4: a settled check's citation, not an intake (`CHECK_RECORD_SOURCES`)
    if history_index.kind(fm) == "locked":
        return None   # G234: a retired locked note counts nowhere
    return source_key(fm)


def _new_state(key: str, labels: dict[str, str] | None = None, marks: dict[str, str] | None = None) -> dict:
    if key.startswith("harness:"):
        harness = key.split(":", 1)[1]
        label, kind, mark, origins, channel = (
            HARNESS_LABELS.get(harness, harness), "harness", harness, [], None)
    elif key in _BY_ID:
        spec = _BY_ID[key]
        label, kind, mark, origins, channel = spec.label, spec.kind, spec.mark, list(spec.origins), spec.channel
        harness = None
    elif folder_source.folder_id_of(key) is not None:
        known = (labels or {})
        label, kind, mark, origins, channel = (
            known.get(key, "Folder (removed)"), "import", (marks or {}).get(key, "folder"), [folder_source.ORIGIN],
            key if key in known else None)
        harness = None
    else:
        origin = key.split(":", 1)[1]
        label, kind, mark, origins, channel, harness = origin, "import", origin, [origin], None, None
    return {
        "id": key, "label": label, "kind": kind, "mark": mark, "intent": intent_of(key),
        "conversations": set(), "episodes": 0, "entities": set(),
        # Sources v4 — this source's episodes still waiting for Sleep's read (`history_index.waits_for_model`, the
        # rule Sleep's own queue count uses), so the detail's "Consolidate now · N waiting" is the server's number.
        "waiting": 0,
        # Ruling 80: this source's older saves Sleep has not read yet (the pile); ``kept_per_night`` is how many Sleep
        # reads a night (``saved_words.per_night``, set where the row is made), 0 until it has any.
        "kept": 0, "kept_per_night": 0,
        "faces": [], "faces_more": 0,
        # Sparse ISO-UTC-day -> captures that day (R-A16); a silent day has no
        # key, so a gap can never be read as a zero the backend asserted.
        "activity": {}, "activity_days": {},
        "items": 0, "last_activity_at": "", "connected": False,
        "last_error": None, "actions": [], "channel_id": channel,
        "origins": origins, "harness": harness,
    }


def is_files_media(fm: dict) -> bool:
    """A media page the person saved as a link or file: nil-origin (saved before writers stamped one) or `saved-link`.
    A saved-list post, a bookmark, a pin or a feed item is another source's, so it never makes Files & links read
    Connected (sources-truth)."""
    origin = str(fm.get("origin") or "").strip()
    return fm.get("type") == "media" and (not origin or origin in _FILES_ORIGINS) and not is_hidden(fm)


def files_media_count(memory_path: Path) -> int:
    """How many saved links and files the Files & links page lists (the one set the card, the page and the channel share)."""
    return sum(1 for f in bank_index.files(Path(memory_path), "entities") if is_files_media(f.frontmatter))


def build_overview(memory_path: Path, *, channels: list[dict], today: _date | None = None,
                   now: datetime | None = None) -> list[dict]:
    """Every source with evidence (R2), ordered by kind then newest activity.

    ``channels`` is ``channel_registry.build_channels(...)``'s output — passed
    in, not recomputed, so the router computes it once for both the ETag's
    connector tag and this payload.

    ``today`` is injected so the ``activity`` window is testable without
    freezing the clock (``now`` does the same with a moment); it defaults to the
    real day: the UTC one for ``activity``, the person's own for
    ``activity_days``. Known and accepted (R-A16): the window moves at
    midnight while no ETag component does, so
    a client holding a 304 keeps yesterday's window until the next real bank
    write — a day SHORT, never a day SHIFTED, which is exactly why the keys
    are absolute dates rather than a rolling array.
    """
    memory_path = Path(memory_path)
    states: dict[str, dict] = {}
    episode_key: dict[str, str] = {}
    labels = {folder_source.channel_for(f): str(f.get("label") or "Folder")
              for f in folder_source.list_folders(memory_path)}
    # A meeting folder set up for a known recorder wears that recorder's mark (the app draws its icon from the Mac and
    # falls back to the folder's glyph where it is not installed), never a generic folder's.
    marks = {folder_source.channel_for(f): str(f["recorder"]) for f in folder_source.list_folders(memory_path)
             if folder_source.is_meetings(f) and f.get("recorder") in meeting_transcripts.RECORDERS}
    now = now or datetime.now(timezone.utc)
    windows = {key: ((day - timedelta(days=ACTIVITY_DAYS - 1)).isoformat(), day.isoformat()) for key, day in (
        ("activity", today or now.astimezone(timezone.utc).date()), ("activity_days", today or episode_ids.own_today(now)))}

    from api.services import history_index

    from api.services import channel_items   # lazy: channel_items imports this module

    chats: dict[str, dict[str, tuple[float, str]]] = {}
    substack_pages = channel_items.substack_feed_pages(memory_path)
    pageless_feed = channel_items.pageless_feed_episodes(memory_path)
    for f in bank_index.files(memory_path, "episodes"):
        fm = f.frontmatter
        key = row_key(fm)
        if key is None:
            continue
        if key == "rss" and (str(fm.get("media_entity_id") or "") in substack_pages
                             or pageless_feed.get(str(fm.get("id") or f.stem)) == channel_items.SUBSTACK_FEEDS):
            key = channel_items.SUBSTACK_FEEDS
        episode_key[str(fm.get("id") or f.stem)] = key
        state = states.setdefault(key, _new_state(key, labels, marks))
        state["episodes"] += 1
        if history_index.waits_for_model(fm):
            state["waiting"] += 1
        elif history_index.save_state(fm) == "pile" and not fm.get("source_deleted_at"):
            state["kept"] += 1
            state["kept_per_night"] = saved_words.per_night()
        if key in FACE_CHAT_SOURCES and fm.get("conversation") and not fm.get("source_deleted_at"):
            _note_chat(chats.setdefault(key, {}), fm)
        conversation = str(fm.get("session_id") or fm.get("source_id") or "").strip()
        if conversation:
            state["conversations"].add(conversation)
        ts = str(fm.get("timestamp") or "")
        # Bucketed in the loop that already reads this field for
        # `last_activity_at` — zero extra file reads, no body parse (R-A16).
        own = episode_ids.local_day(ts)
        for field, day in (("activity", _activity_day(ts)), ("activity_days", own.isoformat() if own else None)):
            if day is not None and windows[field][0] <= day <= windows[field][1]:
                state[field][day] = state[field].get(day, 0) + 1
        # The row's last activity is when Cicada last GOT something from it, never the conversation's own date
        # (2026-10-23: Claude Code read "1 day ago" right after a capture; CIC8 2026-10-29, ruling 39: a chat export
        # read "1 yr. ago" right after its import). `episode_time.delivered_at` is the one rule; the activity
        # buckets above stay on `timestamp`, which is when things were said.
        latest = episode_time.delivered_at(fm)
        if episode_time.is_later(latest, state["last_activity_at"]):
            state["last_activity_at"] = latest

    # Final review M1: the `files` card must count what its page renders. The
    # page (ChannelSourceView.items) lists the Feed items whose page carries
    # no `origin:`, but `channel_registry`'s `files.count` is `len(url_index)`
    # — every item `ingest_batch` ever wrote, bookmarks/pins/iCloud tabs
    # included — so a bank with 400 imported bookmarks and 3 pasted links read
    # "400 items" on a card whose page showed 3. Counted here, on the same
    # entity walk as the credits, from the pages themselves.
    files_media = 0
    # Sources v3 (review of #347): a saved source with no channel counts what its list lists — its live saved media
    # pages (`channel_items` lists them by these origins) — never its episodes, so a history day can never read "saved".
    saved_media: dict[str, int] = {}
    owner_of: dict[str, str] = {}     # the page ids those counts hold, so a post is counted once (Track 3, below)
    for f in bank_index.files(memory_path, "entities"):
        fm = f.frontmatter
        entity_id = str(fm.get("id") or f.stem)
        origin = str(fm.get("origin") or "").strip()
        owner = _ORIGIN_TO_ID.get(origin)
        if (fm.get("type") == "media" and owner in _SAVED_LIST_ROWS and not is_hidden(fm)):
            saved_media[owner] = saved_media.get(owner, 0) + 1
            owner_of[entity_id] = owner
        # Nil-origin OR `saved-link`: the writers stamp an origin now, but every
        # link saved before they did carries none, and both are the same card.
        # F6: skipping the hidden ones is what keeps this count equal to the
        # list `GET /sources/{id}` renders — the same predicate, one module.
        if is_files_media(fm):
            files_media += 1
        for ep_id in fm.get("source_episodes", []) or []:
            key = episode_key.get(str(ep_id))
            if key:
                states[key]["entities"].add(entity_id)

    for channel in channels:
        cid = channel["id"]
        spec = _BY_ID.get(cid)
        if spec is None and cid not in labels:
            continue
        state = states.setdefault(cid, _new_state(cid, labels, marks))
        if spec is not None and spec.id == "files":
            # Items AND connected follow the set the page renders: a bank
            # holding only imported bookmarks has no Files & links evidence
            # (R2), so it gets no card rather than a connected one reading
            # "0 items". `channel_registry`'s `files.count` cannot serve here —
            # it is `len(url_index)`, every item `ingest_batch` ever wrote,
            # bookmarks and pins included. `rss` keeps its channel count on
            # purpose: that is the subscription count its page's state card
            # shows, and its origin now supplies the episode and entity credit
            # that count never could.
            state["items"] = files_media
            state["connected"] = files_media > 0
        else:
            state["items"] = int(channel.get("count") or 0)
            state["connected"] = bool(channel.get("connected"))
        state["last_error"] = channel.get("last_error")
        state["actions"] = list(channel.get("actions") or [])
        last_sync = str(channel.get("last_sync") or "")
        # By instant, not lexically: a `Z` sync stamp and a `+00:00` episode
        # stamp differ in shape and would otherwise compare by string length.
        if _sortable(last_sync) > _sortable(state["last_activity_at"]):
            state["last_activity_at"] = last_sync

    for key, count in saved_media.items():
        state = states.setdefault(key, _new_state(key, labels, marks))
        state["items"] = count

    # G246 (ruling 81, Track 3): a saved source with no channel also holds the site's posts saved another way, which its
    # origin does not own: its card counts what its page lists, each post once (a post its origin owns is counted above).
    # A source with a channel keeps its connector's own count. Nothing is added while the posts-as-rows switch is off.
    from api.services import saved_posts, source_streams

    if saved_posts.HIDE_POSTS:
        for key, ids in source_streams.another_way(memory_path).items():
            if key not in _SAVED_LIST_ROWS:
                continue
            added = sum(1 for page in ids if owner_of.get(page) != key)
            if added:
                states.setdefault(key, _new_state(key, labels, marks))["items"] += added

    # Sources v4 — the faces a row shows: the newest first, at most `MAX_FACES`, and how many more there are.
    photos = _chat_photos(memory_path) if chats else {}
    for key, by_chat in chats.items():
        if key in states:
            ordered = sorted(by_chat.items(), key=lambda kv: (kv[1][0], kv[0]), reverse=True)
            states[key]["faces"] = [{"kind": "chat", "id": cid, "label": label, "photo": photos.get(cid)}
                                    for cid, (_, label) in ordered[:MAX_FACES]]
            states[key]["faces_more"] = max(0, len(ordered) - MAX_FACES)
    # A saved row's faces come from the set its list lists, and only while its count says it holds something (review
    # of #358: "Nothing saved yet" beside three faces read as a contradiction) — never a bookmark that left the browser.
    for key, state in states.items():
        if state["intent"] == "saved" and state["items"] > 0:
            faces, more = channel_items.saved_faces(memory_path, state["channel_id"] or key, limit=MAX_FACES)
            state["faces"] = [{"kind": "site", **face} for face in faces]
            state["faces_more"] = more

    rows = []
    for state in states.values():
        conversations = len(state["conversations"])
        if state["channel_id"] is None:
            # No channel to be "connected" to: a harness or import-only source
            # is connected exactly when it has fed memory.
            state["connected"] = state["episodes"] > 0
        if not (state["connected"] or state["episodes"] or conversations or state["items"]):
            continue  # R2
        rows.append({
            **state,
            "conversations": conversations,
            "entities": len(state["entities"]),
            "last_activity_at": state["last_activity_at"] or None,
        })
    rows.sort(key=lambda r: (KIND_ORDER.index(r["kind"]), -_sortable(r["last_activity_at"]), r["id"]))
    return rows


def _note_chat(by_chat: dict[str, tuple[float, str]], fm: dict) -> None:
    """Keep each chat's newest sitting: its instant and the name its correspondent record carries (G179)."""
    cid = str(fm.get("conversation") or "")
    when = _sortable(str(fm.get("sitting_last_at") or fm.get("timestamp") or ""))
    record = fm.get("correspondent") if isinstance(fm.get("correspondent"), dict) else {}
    label = " ".join(str(record.get("name") or "").split())[:80] or "Messages"
    held = by_chat.get(cid)
    if held is None or when >= held[0]:
        by_chat[cid] = (when, label)


def _chat_photos(memory_path: Path) -> dict[str, str]:
    """Each ticked chat's stored photo hash (`messages_photos`, outside every bank) — the face's `?v=`."""
    from api.services import logo_service, messages_photos

    try:
        meta = messages_photos.read_meta(logo_service.bank_name(memory_path))
        ticked = messages_photos.ticked_chats(memory_path) if meta else set()
    except Exception:  # noqa: BLE001 — a face without a photo draws its monogram
        return {}
    return {cid: str(e["sha"]) for cid, e in meta.items()
            if cid in ticked and isinstance(e, dict) and isinstance(e.get("sha"), str)}


def _sortable(ts: str | None) -> float:
    """ISO timestamps compare lexically only within one shape; normalise
    ``Z``/``+00:00`` and bare dates to a float so a sync stamp and an episode
    stamp order by instant, never by string length."""
    if not ts:
        return 0.0
    try:
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()
