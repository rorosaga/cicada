from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_serializer, model_validator
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
    )


# --- Enums ---


class EntityType(str, Enum):
    person = "person"
    project = "project"
    company = "company"
    concept = "concept"
    tool = "tool"
    deadline = "deadline"
    skill = "skill"
    location = "location"
    media = "media"
    # G18 — a filesystem folder/path, split out from `location` (a physical
    # place). Stage-1 classifies a PATH (`/Users/...`, `~/...`) as `directory`.
    directory = "directory"


# Types Stage-1 extraction may PRODUCE. This is intentionally a SUBSET of the
# full ``EntityType`` enum: the enum still ACCEPTS every legacy value so the old
# graph parses/renders unchanged, but the producible set is what the extraction
# prompt offers the model.
#
# Excluded from producible (G17): ``deadline`` — due-dates are now attached as a
# ``due`` claim/relationship on the relevant project/task instead of spawning a
# standalone deadline entity. Legacy ``deadline`` pages stay valid (still in the
# enum) and are never rewritten.
# Excluded: ``media`` is produced by the media-ingestion path, not by Stage-1
# conversation extraction.
PRODUCIBLE_ENTITY_TYPES = frozenset(
    {
        EntityType.person,
        EntityType.project,
        EntityType.company,
        EntityType.concept,
        EntityType.tool,
        EntityType.skill,
        EntityType.location,
        EntityType.directory,
    }
)


class EntityStatus(str, Enum):
    active = "active"
    decaying = "decaying"
    archived = "archived"
    dropped = "dropped"


class DecayClass(str, Enum):
    """How fast a belief about a life should fade when it stops being mentioned (G66).

    Decay models "absence of mention is a signal" for *beliefs*. A bookmark is an
    *artifact*, not a belief — it does not become less true by going unmentioned,
    so it is ``evergreen`` and never decays at all.
    """

    evergreen = "evergreen"   # never fades — artifacts (media/bookmarks) + user pins
    durable = "durable"       # fades slowly — stable preferences, skills, long-lived concepts
    active = "active"         # the default for a belief about the user's life
    volatile = "volatile"     # a short-lived thing (event, trip, errand); never a person, company or project


# Per-week confidence drop used by the ENTITY decay engine
# (``conflict_resolver.resolve_and_prune``).
DECAY_CLASS_RATES: dict[DecayClass, float] = {
    DecayClass.evergreen: 0.0,
    DecayClass.durable: 0.02,
    DecayClass.active: 0.05,
    DecayClass.volatile: 0.15,
}

# Multiplier applied to the CLAIM decay engine's per-epistemic x source_trust
# rate (``claim_reconciler._decay_claims``), keyed by the SUBJECT entity's class.
# An evergreen subject's claims never decay (0.0).
CLAIM_DECAY_MULTIPLIERS: dict[DecayClass, float] = {
    DecayClass.evergreen: 0.0,
    DecayClass.durable: 0.5,
    DecayClass.active: 1.0,
    DecayClass.volatile: 2.0,
}

# ANTI-POLLUTION RAIL, mirroring ``PRODUCIBLE_ENTITY_TYPES`` above: Stage-1
# extraction may PROPOSE only these three. ``evergreen`` is reserved for the
# ingest writers and for the user, so an over-eager extractor can never stop the
# graph from archiving.
AGENT_PRODUCIBLE_DECAY_CLASSES: frozenset[DecayClass] = frozenset(
    {DecayClass.durable, DecayClass.active, DecayClass.volatile}
)


class NudgeType(str, Enum):
    decay = "decay"
    conflict = "conflict"
    clarification = "clarification"


# --- Entity ---


class DiffLine(CamelModel):
    """One row of a unified diff for an entity file (G69).

    ``kind`` is one of ``context`` / ``add`` / ``remove`` / ``hunk``. Line
    numbers are 1-based and follow git's own accounting: a ``context`` row
    carries both, an ``add`` row only ``new_line``, a ``remove`` row only
    ``old_line``, and a ``hunk`` row (whose ``text`` is the raw ``@@ … @@``
    header) carries neither. Serialized camelCase (``oldLine`` / ``newLine``).
    """

    kind: str
    old_line: Optional[int] = None
    new_line: Optional[int] = None
    text: str = ""


class EntityDiff(CamelModel):
    # G69: ``lines`` is the real, ordered unified diff — additions, removals AND
    # the unchanged context around them, each with its old/new line number, so
    # the app can render a GitHub-style interleaved view instead of two blocks.
    # Capped at DIFF_MAX_CONTEXT_LINES.
    #
    # ``added`` / ``removed`` are the pre-G69 newline-joined blocks, KEPT for
    # back-compat: an older app build (and any client decoding a cached payload)
    # still renders from them. git_service caps each side at DIFF_MAX_LINES so
    # the response can't explode on a huge rewrite; when either cap is hit a
    # truncation marker is appended to the affected side and ``truncated`` is set
    # so the client can show "diff clipped".
    added: str = ""
    removed: str = ""
    # ``truncated`` is the UNION flag — true when ANY of the three sinks was
    # clipped — and keeps its exact pre-G69 meaning for the two flat blocks.
    # ``lines_truncated`` is specifically "the ORDERED list was cut", which is
    # what a client rendering ``lines`` must show its "diff clipped" banner on:
    # a 500-addition commit clips the 400-cap flat side while ``lines`` is
    # whole, and a banner driven by ``truncated`` would sit above a complete
    # diff claiming it was shortened.
    truncated: bool = False
    lines: list[DiffLine] = Field(default_factory=list)
    lines_truncated: bool = False


class TraceModel(CamelModel):
    """G118 slice 3 — which turn made an agent write (`write_trace`). ``status``: ``asked`` (the person began the turn;
    ``episode``/``start``/``end`` span their words when the capture keeps them), ``agent`` (a script or another agent
    began it), ``unasked`` (nothing asked: a background task's notice), ``pending`` (the session's capture has not
    landed the call yet). ``call`` is the harness's id for the tool call; ``tool`` the Cicada tool; ``by`` who began
    the turn (``typed|command|headless|peer|none``). Ids, enums and offsets; never the person's words. ``asker``
    (ruling 106), on ``agent`` only: who began the turn by name, from the harness table ("another Claude Code
    session", "a script", "an unknown agent")."""

    status: str
    call: str
    tool: Optional[str] = None
    by: Optional[str] = None
    episode: Optional[str] = None
    start: Optional[int] = None
    asker: Optional[str] = None
    end: Optional[int] = None


class EntityHistoryEntry(CamelModel):
    date: str
    change_type: str
    description: str
    # G227 follow-up (owner 2026-10-29): ``merge`` / ``split`` / ``undo`` for a page join's commit (``page_join``),
    # else None; ``undoable`` — a merge or split the History tab offers to take back (none later in the rows read).
    join: Optional[str] = None
    undoable: bool = False
    # G245 (arrival join): for a join of ``arrival`` kind, the full name Sleep joined to the page — read from the page's own alias and
    # record, never from the commit (which names no one). The History row says "Joined to <name>"; ``Not them`` takes it back.
    joined_as: Optional[str] = None
    # Commit-level provenance (M3 / backlog A2). ``author`` is the model id that
    # wrote this commit (e.g. "gpt-5.4-mini") or "user" for manual/companion-app
    # writes, parsed from the commit's ``Cicada-Author:`` trailer; "unknown" for
    # legacy untrailered commits. ``commit_hash`` enables an on-demand per-commit
    # diff fetch. ``diff`` is populated only when history is requested with
    # ``include_diff=true`` (kept opt-in so the default response stays small).
    author: str = "unknown"
    # G118 slice 2 (R-PB13): the author's bucket and provider, from the one
    # `git_service.author_identity` rule, so the History tab renders a
    # contributor without re-deriving it. Additive; an older app ignores them.
    author_kind: str = "unknown"
    author_provider: Optional[str] = None
    commit_hash: str = ""
    diff: Optional[EntityDiff] = None
    # G48: the conversation(s) that produced THIS ENTITY's change at this
    # commit. PR #20 review fix: precise when derivable — parsed from the
    # entity's own manifest line (`git_service._parse_entity_sessions`), which
    # a batched Sleep cycle (multiple conversations in one commit) stamps per
    # entity from only the episode(s) that touched it — falling back to the
    # commit-wide ``Cicada-Session:`` trailers only when no precise per-entity
    # data exists (a decay/archive change with no episode, or a pre-fix
    # commit). Empty for every pre-G48 commit and for user-action writes, so
    # the app's "from conversation" affordance simply doesn't render there.
    sessions: list[str] = []
    # Vision item 5 (2026-10-28): this page's own manifest-line trigger (`sleep/extraction`, `user/companion_app`,
    # `mcp/claude-code`…; "" when the commit has none) and the door it names (`git_service.history_via`: sleep | app |
    # agent | remote | inbox | sync | cicada | unknown) — so Sleep reads as a tag beside the contributor, whose picture
    # `author_kind`/`author_provider` already identify. Derived on read. Additive: an older client ignores both.
    trigger: str = ""
    via: str = "unknown"
    # Ruling 48 part 14 / DR-77 (2026-10-29): the History tab's filter (you | agents | sleep | upkeep,
    # `page_history.bucket`), the commit's time (ISO 8601) and what it changed (`page_history.summarize`). Filled by
    # `GET /entities/{id}/history?summary=true` only; additive, so an older app ignores them.
    at: str = ""
    bucket: str = ""
    summary: Optional["HistorySummary"] = None
    # G118 slice 3 — additive: the turn that asked for an agent's write, from its commit's `Cicada-Call:` (null without).
    trace: Optional[TraceModel] = None


class HistorySummaryLine(CamelModel):
    sign: str           # "+" added, "-" removed
    text: str           # the changed prose line, as words, clipped


class HistorySummary(CamelModel):
    """What one commit changed in one page (DR-77's "+N beliefs" and up to four changed lines)."""
    plus_claims: int = 0
    ended_claims: int = 0
    removed_claims: int = 0
    changed_claims: int = 0
    fields: list[str] = []
    prose_added: int = 0
    prose_removed: int = 0
    lines: list[HistorySummaryLine] = []


EntityHistoryEntry.model_rebuild()


# --- Contributors (git-trailer attribution, backlog A2) ---


class Contributor(CamelModel):
    # An authoring agent: a model id (e.g. "gpt-5.4-mini"), "user", or "unknown".
    author: str
    commit_count: int = 0
    file_count: int = 0
    entity_count: int = 0
    files: list[str] = []
    last_active: str = ""  # ISO date (YYYY-MM-DD) of the author's most recent commit
    # G15 — visual identity (all additive + defaulted, so the wire stays
    # backward-compatible with older clients that don't decode them).
    # ``kind``: "user" for the literal `user` author, "system" for the literal
    # `cicada` author (maintenance with no model and no user in the loop —
    # R-L6), "harness" for an agent write's label (`claude-code`, `agent`, …;
    # F2-back R-B9), "unknown" for legacy untrailered commits, "model" for
    # every model id. ``provider`` is who billed for the model, derived from the id: a
    # router when the id names one before its first slash (openrouter/ollama —
    # R9), else the model's company, else "other"; None for
    # user/system/harness/unknown. ``avatar_url`` is the user's GitHub profile picture
    # (https://github.com/<handle>.png) for the `user` author when a handle is
    # known; None for model/system/harness/unknown (rendered client-side).
    #
    # Both stay plain strings: R-L6 added VALUES, never a shape, so an older
    # client decodes a `system` row unchanged and renders it through its
    # `default:` branch (today's behaviour) rather than failing to decode.
    kind: str = "unknown"  # "user" | "system" | "harness" | "model" | "unknown"
    # "openai" | "anthropic" | "google" | "meta" | "mistral" | "deepseek"
    # | "qwen" | "openrouter" | "ollama" | "other" | None
    provider: Optional[str] = None
    avatar_url: Optional[str] = None


class ContributorCommit(CamelModel):
    """One commit attributed to a contributor (G67 §2.2).

    ``entities`` are the entity ids (file STEMS) this commit touched, so the app
    can render a chip per entity and fetch that entity's diff at this commit
    from ``GET /entities/{id}/history/{commit}/diff``. ``files_changed`` is a
    COUNT of every changed path (entities and everything else) — the ids
    themselves are already in ``entities``.

    ``entities`` is CAPPED (``git_service.MAX_COMMIT_ENTITIES``): a real Sleep
    cycle touches hundreds of pages (895 in one live commit) and the app lays
    out one tappable chip per id, so an uncapped list is a payload and a
    render-time blow-up. ``entities_total`` is the true count, so the app can
    render "+N more" honestly instead of silently under-reporting.
    """

    commit_hash: str
    date: str  # ISO date (YYYY-MM-DD)
    subject: str
    entities: list[str] = []
    entities_total: int = 0
    files_changed: int = 0
    # G48: same trailer, same contract as EntityHistoryEntry.sessions.
    sessions: list[str] = []


class ContributorCommitsResponse(CamelModel):
    author: str
    commits: list[ContributorCommit] = []


class ContributorsResponse(CamelModel):
    contributors: list[Contributor] = []


class TopEntityWrite(CamelModel):
    entity_id: str
    commits: int = 0
    last_written: str = ""  # ISO date


class TopEntityRead(CamelModel):
    entity_id: str
    reads: int = 0
    last_read: str = ""  # ISO timestamp


class TopEntities(CamelModel):
    """Most-written (git, bounded by ``git_service.TOP_ENTITIES_LOG_WINDOW`` —
    ``commits_scanned`` says how far back) and most-read (the ids-only ``read``
    ledger kind) entity pages — G124's read/write stats, all engine-free."""

    written: list[TopEntityWrite] = []
    read: list[TopEntityRead] = []
    commits_scanned: int = 0
    range: str = "all"


class EntityReadRequest(CamelModel):
    # G124 R11: the app's card open. ``mcp``/``mcp-recall`` reads are recorded
    # by the MCP server itself, never posted through this route.
    surface: Literal["app", "mcp"] = "app"


class EntityReadResponse(CamelModel):
    recorded: bool


# --- Origins (capture-provenance aggregation) ---


class OriginStat(CamelModel):
    # Capture origin stamped in episode frontmatter (e.g. "mcp", "telegram",
    # "chrome-bookmark", "safari-bookmark", "claude-export"), or "unknown"
    # when an episode predates the origin field / never got one stamped.
    origin: str
    episode_count: int = 0
    entity_count: int = 0
    last_seen: str = ""  # ISO timestamp of the most recent episode for this origin


class OriginsResponse(CamelModel):
    origins: list[OriginStat] = []


# --- Sources overview (G124 — one card per memory source) ---


class SourceFace(CamelModel):
    """Sources v4 — one face on a source's row: a chat that fed Messages, or a site a saved thing came from."""

    kind: str                    # chat | site
    id: str                      # chat: the app's conversation hash; site: the saved page its mark is asked by
    label: str                   # chat: who it is with; site: the bare host
    site: Optional[str] = None   # site: `reading_hosts.site_of`'s key
    photo: Optional[str] = None  # chat: the stored photo's hash (`GET /sources/messages/chats/{id}/photo?v=`)


class SourceOverview(CamelModel):
    """One memory source as the Sources page shows it.

    ``id`` equals the ``GET /sources/channels`` id where the source is a
    channel (so the app joins channel state by equality), ``harness:<name>``
    for an MCP harness, ``origin:<id>`` for an origin the catalog does not
    know (see ``source_overview.CATALOG``). ``kind`` is one of
    ``source_overview.KIND_ORDER``. ``mark`` is an ``OriginIconography`` key.
    Counts are engine-free: episodes/entities from frontmatter (entities via
    ``source_episodes`` only — R3), conversations = distinct ``session_id`` /
    ``source_id``, items = the channel's own count. ``origins`` and
    ``harness`` are the filter values the app sends back (``GET /sources``
    items by origin; ``GET /conversations/recent?harness=``).
    """

    id: str
    label: str
    kind: str
    mark: str
    conversations: int = 0
    episodes: int = 0
    entities: int = 0
    items: int = 0
    last_activity_at: Optional[str] = None
    connected: bool = False
    last_error: Optional[str] = None
    actions: list[str] = []
    channel_id: Optional[str] = None
    origins: list[str] = []
    harness: Optional[str] = None
    # R-A16 — captures per UTC calendar day for the last
    # ``source_overview.ACTIVITY_DAYS`` days, SPARSE (a silent day has no
    # key). Absolute date keys rather than a rolling array so a 304'd payload
    # renders a day short instead of a day shifted. Rides the existing
    # `episodes` ETag component; no `VersionVector` change is owed.
    activity: dict[str, int] = Field(default_factory=dict)
    # The same captures by the person's own day (ruling 34's zone): what Home's "captured today" reads. ``activity`` keeps
    # its UTC days for an app from before this field.
    activity_days: dict[str, int] = Field(default_factory=dict)
    # Sources v3 (2026-10-19) — ``saved`` (the person saved each item on purpose) or ``captured`` (Cicada captures it
    # on its own); ``source_overview.intent_of``. The page's two groups.
    intent: str = "captured"
    # Sources v4 (2026-10-19) — this source's episodes still waiting for Sleep's read (the detail's "Consolidate now ·
    # N waiting"); and up to three faces, newest first — a Messages chat (`kind: chat`, its photo's hash when one is
    # stored) or the site a saved thing came from (`kind: site`, `id` = the saved page the site's mark is asked by) —
    # with how many more there are.
    waiting: int = 0
    # Ruling 80 (meaning changed from ruling 62's "kept for lookup"): this source's older saves Sleep has not read yet
    # (the pile) — Sleep reads ``kept_per_night`` of them a night, newest first, and one first when the person talks
    # about it (the detail's one line, ``saved_words.pile_line``). 0 when none; the name is unchanged for older clients.
    kept: int = 0
    kept_per_night: int = 0
    faces: list[SourceFace] = Field(default_factory=list)
    faces_more: int = 0


class SourceOverviewResponse(CamelModel):
    sources: list[SourceOverview] = []


# --- Conversations (G48 conversation-level provenance) ---------------------


class ConversationSummary(CamelModel):
    """One conversation that wrote to memory — a live MCP session or an
    imported chat thread.

    ``conversation_id`` is the stamped ``session_id`` (kind ``"mcp"``) or G20's
    ``source_id`` (kind ``"import"``). ``entity_ids`` is CAPPED
    (``session_stats.MAX_CONVERSATION_ENTITIES``) with the honest total in
    ``entity_count``, so the app can say "+N more". ``project_dir`` is
    deliberately absent — it is returned only by the resume endpoint, which
    needs a cwd to launch. ``resumable`` is computed per request and never
    persisted.

    ``model`` is RESERVED and always ``None`` in this slice: nothing that
    writes memory records a model against a conversation id yet, so it would be
    a structurally-null join (see ``session_stats.project_conversation``). It
    stays on the wire — the app already decodes it — for when engine calls
    carry session refs (G49).
    """

    conversation_id: str
    kind: str = "mcp"  # "mcp" | "import"
    harness: str = ""
    origin: str = ""
    title: str = ""
    first_seen: str = ""
    last_seen: str = ""
    episode_count: int = 0
    entity_ids: list[str] = []
    entity_count: int = 0
    model: Optional[str] = None
    resumable: bool = False


class ResumeDescriptor(CamelModel):
    """How to reopen a conversation. The BACKEND validates; the APP launches.

    ``argv`` is a fixed list — never a shell string — whose head is the literal
    binary name ``claude`` (never API-configurable). ``cwd`` is present only
    when the stamped ``project_dir`` passed a conservative charset gate AND
    still exists; the app falls back to ``$HOME`` when it is null.
    """

    mode: str = "terminal"
    argv: list[str] = []
    cwd: Optional[str] = None
    display_command: str = ""


class VideoChapter(CamelModel):
    """One chapter of a saved video (G140 Q-R12): seconds from the start and a
    title — parsed from the provider's own description or recorded by an
    agent's watch, never inferred."""

    t: int
    title: str


class EntityMedia(CamelModel):
    """Structured media metadata for a ``type: media`` entity (G11).

    Mirrors the nested ``media:`` frontmatter block written by
    ``media_ingestor.write_media_entity`` so the companion app's media-preview UI
    (EntityDetailCard / Feed) can render an image / video player / OG link card
    without re-parsing ``raw_markdown`` client-side. ``description`` is lifted
    from the entity body's ``## Summary`` section (not stored in frontmatter).
    Everything except ``url``/``mediaType`` is optional — a bare bookmark may
    carry no OG metadata. This block is ``None`` for every non-media entity, so
    the wire stays backward-compatible (additive + defaulted).
    """

    url: str
    media_type: str
    site: Optional[str] = None
    channel: Optional[str] = None
    thumbnail: Optional[str] = None
    # The page's own picture as Cicada stores it (`media_preview.preview_path`: `/entities/{id}/preview?v=<key>`, loaded
    # with the bearer) — what a card draws instead of fetching `thumbnail` from the provider. Derived from the page
    # alone, so it moves only with the `entities` component. Additive: an older client ignores it.
    preview: Optional[str] = None
    description: Optional[str] = None
    # Track V (R-V2) — the two video keys from the page's `media:` block, both
    # additive + defaulted so an older page (which carries neither) decodes
    # unchanged and no ETag INPUT moves: these only ever appear on a page
    # written after Track V, and writing that page already moves the
    # `entities` component every media ETag is computed from. `provider` is
    # redundant with what the app derives from the URL at read time (R-V1) and
    # is never trusted over it; `duration_s` is the one thing a URL cannot
    # tell you, and is absent — never estimated — when no provider stated it
    # (R17).
    provider: Optional[str] = None
    duration_s: Optional[int] = None
    # G140 Q-R12 — additive + defaulted, the same argument as Track V's two
    # keys: present only on a page written after G140 (the description held a
    # real chapter list), so an older page decodes unchanged and no ETag
    # input moves beyond the page write itself.
    chapters: Optional[list[VideoChapter]] = None
    # G133 — `paper` for a paper page (`papers.KIND`); absent for every other
    # media page.
    kind: Optional[str] = None
    # ROR-117 — an added recording, video or photo (`kind: file`, `media_pages`): the store's id for it (the app plays it
    # and draws its words by this) and the item's own date. It has no link, so `url` is empty.
    file_id: Optional[str] = None
    recorded_at: Optional[str] = None
    # G245 (2026-12-21) — the site's own folders the save is in (a collection, a bookmark folder), the post's own day, and
    # the day it was saved when that is known (`save_dates`), never the day a list was read.
    folders: list[str] = Field(default_factory=list)
    posted: Optional[str] = None
    saved_day: Optional[str] = None
    # G291: which of the person's own accounts it was saved from, only where they have several there.
    saved_from: list[str] = Field(default_factory=list)


class EntityDecay(CamelModel):
    """G147 — the pace Sleep charges this page, derived at read by
    ``decay_policy.effective`` (the pass's own function) and never stored.
    ``class`` by explicit alias (a Python keyword as a field name is not an
    option); ``decayRate`` beside it keeps meaning the base (plan R-FD9)."""

    decay_class: DecayClass = Field(alias="class")
    effective_rate_per_week: float
    mention_weeks: int


class EntityRelevance(CamelModel):
    """Owner ruling 44 (G121) — why the page matters to the person, derived at read from the record
    (`page_relevance`): ``tense`` self|is|will_be|was|none, ``line`` the sentence, the claims it rests on."""

    tense: str
    line: str
    conversations: int = 0
    last_mentioned: str = ""
    basis: list[dict] = []


# --- Page blocks (vision item 5, 2026-10-28): what a page holds, for a layout and an agent alike ---


class PageBlockMark(CamelModel):
    """One passage the person highlighted in a book, with their note under it, or a note of its own (``book_marks``,
    ruling 64). Both words are null for a caller without ``sources``."""

    claim_id: str
    day: str = ""
    text: Optional[str] = None
    note: Optional[str] = None
    # ROR-16: where the mark stands in its record, so a mark can open on its own words. Offsets, never the words.
    evidence: Optional[dict] = None


class PageBlockMarks(CamelModel):
    items: list[PageBlockMark] = []
    total: int = 0


class PageBlockOngoing(CamelModel):
    """An open event on the page (G141): a happening still ``ongoing`` or a milestone still ``planned``, its head only.
    ``verbatim`` — its words are the person's own sentence (``claims.is_persons_words``)."""

    claim_id: str
    kind: str                 # happening | milestone
    status: str               # ongoing | planned
    text: str
    since: str = ""
    target: str = ""
    verbatim: bool = False


class PageBlockCoordinates(CamelModel):
    """Coordinates the page itself stores (top-level ``lat``/``lon`` or ``latitude``/``longitude``). Never geocoded.
    ``label``: the pin's caption, the page's name."""

    lat: float
    lon: float
    label: str = ""
    source: str = "page"
    # Part B (2026-10-29): who placed it — `geocoder` (the Mac's own, on the person's open) or `person`; None when
    # written by hand. Additive.
    by: Optional[str] = None


class PageBlockSummary(CamelModel):
    """"In short" (ruling 48 part 5): the 2–3 sentences Sleep wrote for a long page the person talks about often
    (`in_short`). Derived and regenerated, never hand-edited, never part of the prose. ``by`` is always ``sleep``;
    ``model`` the model that wrote it; ``writtenAt`` its day; ``conversations`` the 30-day count that qualified it."""

    text: str
    written_at: str = ""
    by: str = "sleep"
    model: Optional[str] = None
    conversations: int = 0


class PlaceNearby(CamelModel):
    id: str
    name: str
    lat: float
    lon: float
    km: float


class PlaceGeocode(CamelModel):
    """Whether the app may resolve the place without asking (`place_coordinates.geocode_verdict`), why, and what it
    would ask the Mac's geocoder."""

    allowed: bool
    reason: str
    query: str


class PlaceState(CamelModel):
    """``GET /entities/{id}/place``: read when the map draws, never when the card opens."""

    entity_id: str
    type: str = ""
    coordinates: Optional[PageBlockCoordinates] = None
    by: Optional[str] = None
    at: Optional[str] = None
    nearby: list[PlaceNearby] = []
    geocode: Optional[PlaceGeocode] = None


class PlaceCoordinatesUpdate(CamelModel):
    """``PUT /entities/{id}/coordinates`` — what the app's geocoder (or the person's own click) found. ``by``:
    ``geocoder`` (automatic, public places only), ``person`` (their click), ``unfound`` (no match: stop resolving
    automatically). ``none`` (the person took the pin back) is written by ``DELETE`` only."""

    lat: Optional[float] = None
    lon: Optional[float] = None
    by: str = "geocoder"


class UnplacedPlace(CamelModel):
    entity_id: str
    name: str
    query: str


class PageBlockLook(CamelModel):
    """A look attached to the page (`design_refs`): its colours and type, and the route its screenshot is served on."""

    id: str
    title: str = ""
    site: Optional[str] = None
    day: str = ""
    palette: list[str] = []
    fonts: list[str] = []
    image: Optional[str] = None


class PageBlockSource(CamelModel):
    """One "where to check" entry in one word of state: proposed | dead | due | checked | trusted | unconfirmed."""

    ref: str
    kind: str = "note"
    label: Optional[str] = None
    link_kind: Optional[str] = None
    state: str
    site: Optional[str] = None
    checked_at: Optional[str] = None
    added_by: str = "user"
    icon_site: Optional[str] = None


class PageBlockSources(CamelModel):
    total: int
    proposed: int = 0
    tracked: int = 0
    items: list[PageBlockSource] = []


class PageBlockContributor(CamelModel):
    """Who changed the page (a model id or ``user``), bucketed by ``git_service.author_identity`` for a picture."""

    author: str
    kind: str = "unknown"
    provider: Optional[str] = None
    changes: int = 0
    last: str = ""


class PageBlockHistory(CamelModel):
    changes: int
    truncated: bool = False
    by_sleep: int = 0
    last_change: str = ""
    contributors: list[PageBlockContributor] = []


class PageBlockListRow(CamelModel):
    """One of a list's newest saves (``list_pages.block``): the words as the list's own row has them."""

    title: str = ""
    author: Optional[str] = None
    posted: Optional[str] = None
    saved: Optional[str] = None
    host: Optional[str] = None


class PageBlockListWhy(CamelModel):
    """The person's own reason for a whole folder, read now from ``save_folders`` (never stored on the page)."""

    text: str
    at: Optional[str] = None


class PageBlockList(CamelModel):
    """G246 (ruling 81): what a list of saved posts holds, read from the saves each time the page is served — its count,
    its newest day, when this Mac last read it, a folder's reason and its newest rows. ``stream``, ``folder`` and
    ``channel`` are the items route's own address for the same rows; ``source`` the origin whose mark the page wears."""

    site: str = ""
    stream: str
    folder: Optional[str] = None
    channel: str = ""
    label: str = ""
    source: str = ""
    count: int = 0
    newest: Optional[str] = None
    last_read_at: Optional[str] = None
    why: Optional[PageBlockListWhy] = None
    recent: list[PageBlockListRow] = []
    recent_withheld: bool = False


class PageBlocks(CamelModel):
    """``page_blocks.build``: ``order`` names the blocks this page has, in the order a page reads them; each present
    block's data rides its own key (an absent block is null or empty). Derived on read, never stored, never fetched.
    Pinned on both sides by ``api/tests/fixtures/page_blocks.json``."""

    shape: str
    order: list[str] = []
    relevance: Optional[EntityRelevance] = None
    summary: Optional[PageBlockSummary] = None
    ongoing: list[PageBlockOngoing] = []
    ongoing_total: int = 0
    marks: Optional[PageBlockMarks] = None
    coordinates: Optional[PageBlockCoordinates] = None
    looks: list[PageBlockLook] = []
    sources: Optional[PageBlockSources] = None
    citations: Optional["PageBlockCitations"] = None
    history: Optional[PageBlockHistory] = None
    # G246: last in the class on purpose — a field named ``list`` would shadow the builtin for every annotation after it.
    list: Optional[PageBlockList] = None


class SourceCorrection(CamelModel):
    """G244 (ruling 76): an agent edited the source file these words are in — who, and when. Trust, ``evidence_kind`` and the
    speaker are unchanged: the words stay their speaker's, marked as corrected by this harness (and its model, when known)."""

    harness: str
    model: Optional[str] = None
    at: Optional[str] = None


class PageCitationRef(CamelModel):
    """One numbered source of a page's article (``page_citations``): a conversation (a session's or an import's
    episodes together), a looked-up page (``web``) or another page of the bank (``page``); who and when, in fields."""

    n: int
    kind: str
    title: str = ""
    origin: Optional[str] = None
    harness: Optional[str] = None
    correspondent: Optional[str] = None
    first: Optional[str] = None
    last: Optional[str] = None
    episode_id: Optional[str] = None
    conversation_id: Optional[str] = None
    #: ROR-16: what the source is (`source_spans.kind_of`), so a citation says what it opens.
    source_kind: str = "conversation"
    #: G104 slice 3: every conversation this reference holds was removed from its source (kept as evidence).
    source_removed: bool = False
    #: G244: an agent edited a source file this reference holds — the newest such edit (``source_spans.edited_by``).
    edited_by: Optional[SourceCorrection] = None


class PageCitationBelief(CamelModel):
    """A current or ended belief drawn as a sentence on a page whose prose cites nothing yet (DR-80): ``until`` is the
    day it ended, ``inferred`` an agent's inference — both worded in the sentence by the client."""

    claim_id: str
    text: str
    refs: list[int] = []
    until: Optional[str] = None
    inferred: bool = False
    verbatim: bool = False
    #: ROR-129: the fact has faded; the page draws it dimmed in its older part. It is never closed or hidden.
    faded: bool = False
    #: Ruling 105 amended (2026-12-21): silence kept this value over another; the sentence says "not confirmed".
    unsure: bool = False


class PageBlockCitations(CamelModel):
    """Ruling 48 (16): the article's citation markers (``[offset in the served prose, n, …]``, one per cited line),
    the first six References, the counts behind References' closing line, and belief sentences. A marker's popover is
    read lazily (``GET /entities/{id}/citations/{n}``)."""

    markers: list[list[int]] = []
    markers_total: int = 0
    refs: list[PageCitationRef] = []
    #: `blocks-7`: the mark every reference wears where it is cited — the distinct keys, and per reference (by number
    #: order) its index into them. References past the first six have a mark here and no line in ``refs``.
    mark_keys: list[str] = []
    ref_marks: list[int] = []
    total: int = 0
    conversations: int = 0
    web: int = 0
    pages: int = 0
    beliefs: list[PageCitationBelief] = []
    #: None: the page keeps part of its beliefs in its claims ledger, which the card never reads — "more" without a count.
    beliefs_total: Optional[int] = 0
    #: ROR-129: on a page whose prose cites, the facts that have faded (at most five), drawn as quiet text at the end;
    #: ``older_total`` counts them (None: part of them is in the claims ledger).
    older: list[PageCitationBelief] = []
    older_total: Optional[int] = 0


PageBlocks.model_rebuild()


class EntityBands(CamelModel):
    """G180 parity — the card's classifications, computed behind the API (`entity_bands`) so no client re-derives
    them: ``confidence`` very|fairly|unsure|doubtful, ``fade_pace`` never|very_slowly|slowly|usual|quickly (from the
    charged rate), ``last_mentioned`` the page's day when it is old (G194), else null. Words stay in each client."""

    confidence: str
    fade_pace: str
    last_mentioned: Optional[str] = None


class PictureInputsModel(CamelModel):
    """C11 — the rung inputs `entity_picture.resolve` read (plan R-PE5), so the app's twin can paint a removal before
    the server answers (R-PE10). `choice` is the person's (`upload` | `initials`); `logo` is already the logo rung's
    eligibility AND availability, decided server-side. On the entity and the write answers only — never on `/graph`."""

    type: str
    choice: Optional[str] = None
    upload_sha: Optional[str] = None
    contacts_sha: Optional[str] = None
    logo: bool = False
    thumbnail: Optional[str] = None
    #: G159 (2026-10-09) — the public-profile rung: offered (server-decided, like `logo`) and the stored copy's hash.
    profile: bool = False
    profile_sha: Optional[str] = None
    profile_key: Optional[str] = None
    #: 2026-10-16 — the photo the page's ticked Messages chat shares (`messages_photos`), rung 2a.
    messages_sha: Optional[str] = None


class EntityPictureResponse(CamelModel):
    """What every picture write answers (C11): the page's picture after the write, and its inputs."""

    entity_id: str
    picture: Optional[str] = None
    picture_source: Optional[str] = None
    picture_inputs: PictureInputsModel


class EntityResponse(CamelModel):
    id: str
    name: str
    type: EntityType
    status: EntityStatus
    confidence: float
    created: str
    last_referenced: str
    decay_rate: float
    # G66 — the semantic decay class beside the numeric rate. Additive +
    # defaulted so an older client that doesn't decode it is unaffected, and a
    # legacy page with no `decay_class:` still gets a resolved value.
    decay_class: DecayClass = DecayClass.active
    source_episodes: list[str]
    tags: list[str]
    related: list[str]
    version: int
    markdown_content: str
    # Verbatim file content (frontmatter + body) for the Source view in the
    # companion app — transparency over reconstruction. F4: when the page is
    # larger than the inline bound, ``raw_omitted`` is set and this is the file
    # verbatim up to its first claims fence (frontmatter and prose) — for a page
    # whose older claims live in its ledger, its frontmatter alone; the app
    # reads ``GET /entities/{id}/raw`` for the whole file. ``markdown_content``
    # is the prose without the claims fence (the claims are ``/claims``).
    raw_markdown: str = ""
    raw_omitted: bool = False
    #: Facts kept beside the page (``facts_ledger``), read with ``GET /entities/{id}/facts/older``.
    older_facts: int = 0
    history: list[EntityHistoryEntry]
    # Review round 1: more touching commits than `MAX_PROVENANCE_COMMITS` — `history` is the newest ones plus every
    # commit whose lines survive; the rest via `GET /entities/{id}/history?skip=N`. Additive (an older client ignores it).
    history_truncated: bool = False
    # Structured media metadata for ``type: media`` entities (G11); ``None`` for
    # every other entity. Populated from the nested ``media:`` frontmatter block.
    media: Optional[EntityMedia] = None
    # G117 — mirrors GraphNode.is_owner (same `owner:` frontmatter key), so
    # the detail card can render "Name (you)" without a second lookup.
    is_owner: bool = False
    # G147 — derived at read (never stored); None only for a caller that
    # builds an EntityResponse without a page. Additive: an older client
    # ignores it and keeps showing the class.
    decay: Optional[EntityDecay] = None
    # G180 parity: additive. `GET /entities/{id}` is not a Store domain (no VersionVector change); since 2026-10-28 it
    # carries an ETag (`page_blocks.card_etag`) the app's `EntityCardCache` revalidates with.
    bands: Optional[EntityBands] = None
    # C11 (G146) — the page's picture (`entity_picture.resolve`): a path on this API the app loads with the bearer
    # (`/entities/{id}/picture?v=…`, `/entities/{id}/logo`, `/entities/{id}/preview?v=…` — a media page's stored
    # preview; no provider URL any more); which rung won; and the inputs the app's twin re-resolves from. Additive: an older client ignores
    # all three.
    picture: Optional[str] = None
    picture_source: Optional[str] = None
    picture_inputs: Optional[PictureInputsModel] = None
    # Owner ruling 2026-10-20 — `GraphNode.quiet`'s twin from the same rule (`quiet_pages`), derived at read.
    quiet: bool = False
    # Owner ruling 44 (G121) — "why it matters to you", derived at read (`page_relevance`), never stored. Additive.
    relevance: Optional[EntityRelevance] = None
    # G227 (owner 2026-10-29): when another page shares this title, a short qualifier and the name to show —
    # "<name> (<qualifier>)" (`same_name`); derived on read, the stored title stays clean. Additive: None, and the
    # bare name, for a title of its own.
    qualifier: Optional[str] = None
    display_name: Optional[str] = None
    # Vision item 5 (2026-10-28) — which blocks the page has and their data (`page_blocks`), derived at read. Additive.
    blocks: Optional[PageBlocks] = None


class PaperSummary(CamelModel):
    """G133 — what a Feed row needs to show a paper's byline and to search by
    author, arXiv id or DOI (R7 §5.2). Read from the page's `paper:` block."""

    authors: list[str] = []
    arxiv_id: Optional[str] = None
    doi: Optional[str] = None
    published: Optional[str] = None
    venue: Optional[str] = None


class PaperWhyItem(CamelModel):
    """One personal-tier reason, as a span into the person's own file (G118/G121)."""

    predicate: str
    text: Optional[str] = None
    target: Optional[str] = None
    snippet: str
    highlight_start: int
    highlight_end: int
    file: Optional[str] = None
    heading: Optional[str] = None
    edited: Optional[str] = None
    kind: str
    episode: str
    start: int
    end: int
    stale: bool = False


class PaperDetailResponse(CamelModel):
    entity_id: str
    title: str
    authors: list[str] = []
    venue: Optional[str] = None
    published: Optional[str] = None
    arxiv_id: Optional[str] = None
    doi: Optional[str] = None
    abs_url: Optional[str] = None
    doi_url: Optional[str] = None
    sections: list[str] = []
    why: list[PaperWhyItem] = []
    agent_only: bool = False
    context: Optional[str] = None
    context_source: Optional[str] = None
    context_as_of: Optional[str] = None
    #: ``not_found`` / ``unreadable`` once a details lookup failed, else None.
    metadata_status: Optional[str] = None


class CorrectionRestoreResponse(CamelModel):
    """``POST /entities/{id}/restore-correction`` (G104 slice 3): the page a correction archived, put back."""

    entity_id: str
    status: str
    confidence: float | None = None


class EntityDecayUpdate(CamelModel):
    """Body of ``PUT /entities/{id}/decay`` — the user's decay override (G66).

    The field is named ``decay_class`` (``class`` is a Python keyword); the
    camelCase alias ``decayClass`` is what the app sends, and
    ``populate_by_name`` means a snake_case body works too. Pydantic rejects
    anything outside the ``DecayClass`` enum with a 422.
    """

    decay_class: DecayClass


class DecaySuggestion(CamelModel):
    """G147 — one per-type pace suggestion. A type and counts only — never a
    page id or name (the payload of a Settings page, not of the graph)."""

    type: str
    direction: Literal["slower", "faster"]
    multiplier: float
    kept: int
    archived: int
    answers: int


class DecayTuningResponse(CamelModel):
    """``GET /memory/decay-suggestions`` and ``PUT /memory/decay-tuning`` (G147).
    Not a Store domain — fetched when Settings → Privacy & data opens — so no ETag."""

    bank: str
    window_days: int
    tuning: dict[str, float] = {}
    suggestions: list[DecaySuggestion] = []


# --- Location listing (#7 — show a location entity's directory contents) ---


class LocationEntry(CamelModel):
    """One immediate child of a location entity's declared directory.

    ``size`` is ``st_size`` in bytes for files, ``0`` for directories. File
    contents are NEVER read — only stat metadata.
    """

    name: str
    is_dir: bool = False
    size: int = 0


class LocationListing(CamelModel):
    """The folder a ``directory``/``location`` entity declares.

    The ``path`` is read from the entity itself (frontmatter ``path:`` if present,
    else a path detected in the body) — never from the request. The backend fills
    ``path`` only and never touches the folder; the app lists it
    (``LocationLister``) into this same shape: a missing path → ``exists=False``;
    a permission error → ``accessible=False``; ``truncated`` when the child count
    exceeds the bound and the list was clipped.
    """

    path: Optional[str] = None
    exists: bool = False
    accessible: bool = True
    truncated: bool = False
    entries: list[LocationEntry] = []


# --- Fact sources (G61 — "where to look this up") ---


class EntitySource(CamelModel):
    """One declared refresh source on an entity page's ``sources:`` key.

    G61 phase 2 S1 (plan R-AC27): ``access`` is the STORED statement — null when
    nobody said, because the effective value is derived at read
    (``fact_sources.effective_access``) and travels on ``InboxItem.check``
    targets; ``accepted`` marks an agent-found source the person took;
    ``only_me`` is the person's "Only I know" note. All additive: the app's
    ``EntitySource`` decoder ignores keys it does not name.
    """

    ref: str
    kind: str = "note"          # url | path | note | app | repo
    predicate: Optional[str] = None
    access: Optional[str] = None  # public | signed_in | local | unknown, as stated; else null
    added_by: str = "user"      # user | harness label | cicada | model id
    added_at: str = ""
    accepted: bool = False
    only_me: bool = False
    # G61 S3-a: a connection's own entry (`remote:<id>`), and the page that knows more about this source. The link is
    # served as stored; a stale id reads as no link app-side (the card resolves it against the graph's pages).
    origin: Optional[str] = None
    entity: Optional[str] = None
    # G61 S3-b: Cicada's own read confirmed the entry (`{at, how}`), the access it needs as it is READ (stated, else
    # inferred — `fact_sources.effective_access`), whether the card may lean on it (`fact_sources.trusted`: the person's,
    # one they took, or a verified one) and — for a proposed site that was read and judged thin — that it is "not
    # confirmed yet" (`checked`).
    verified: Optional[dict] = None
    effective_access: Optional[str] = None
    trusted: bool = True
    checked: Optional[dict] = None
    # G61, ruling 26: a tracked source's re-check state as stored (`refresh`: `at`, `outcome`, `good`, `dead`…), the
    # person's cadence (`recheckDays`, null = the default), and — derived at read — whether it is re-checked at all,
    # who re-checks it (`cicada` | `agent`) and why it is due now (null when it is not).
    refresh: Optional[dict] = None
    recheck_days: Optional[int] = None
    tracked: Optional[bool] = None
    refresh_checker: Optional[str] = None
    refresh_due: Optional[str] = None
    # G61 "Where to check" (ruling 36 D5, 2026-10-22): an entry inferred from the record that waits for the person
    # (`proposed`) and where it was found (`evidence`: `{episode, start, end}` or `{page: true}`, offsets never a
    # copy); and, derived at read for the card's chip row, what the link is (`linkKind`: github | x | instagram |
    # linkedin | scholar | orcid | repo | contacts | website | app | path | note), its words (`label`) and the site
    # key `GET /entities/{id}/sources/icon/{site}` serves for it (`iconSite`, null when that route would 404 —
    # always on a person's page, G159).
    proposed: bool = False
    evidence: Optional[dict] = None
    # Ruling 90 (2026-12-01): Cicada took it itself because the record backs it — the reason in one word
    # (`named_account` | `your_words` | `your_github` | `repo_name` | `saved_about` | `agent_found`), null otherwise.
    adopted: Optional[str] = None
    link_kind: Optional[str] = None
    label: Optional[str] = None
    icon_site: Optional[str] = None


class SourceRefreshRequest(CamelModel):
    """``POST /entities/{id}/sources/refresh`` (G61, ruling 26): re-check ONE source now, keyed ``(ref, predicate)``.
    ``everyDays`` instead sets the person's cadence for it (``clear`` puts it back to the default)."""

    ref: str
    predicate: Optional[str] = None
    every_days: Optional[int] = None
    clear: bool = False


class EntitySourceCreate(CamelModel):
    """``POST /entities/{id}/sources`` body. ``kind`` is inferred when omitted.

    G61 phase 2 S1: ``access``/``accepted``/``only_me`` are the person's to say;
    on an existing ``(ref, predicate)`` they are applied to it (plan R-AC21)."""

    ref: str
    kind: Optional[str] = None
    predicate: Optional[str] = None
    access: Optional[str] = None
    accepted: Optional[bool] = None
    only_me: Optional[bool] = None
    entity: Optional[str] = None   # G61 S3-a: link the source to a page that knows more about it


class EntitySourceChange(CamelModel):
    """``POST /entities/{id}/sources/change`` (G61 S3-a): one source, keyed ``(ref, predicate)`` — not by index.
    ``update`` changes ``access``/``entity`` in place (an explicit ``entity: null`` clears the link) and a
    ``newRef``/``newPredicate`` replaces the entry; ``remove`` drops it and leaves a tombstone."""

    ref: str
    predicate: Optional[str] = None
    action: str = "update"        # update | remove
    reason: Optional[str] = None
    new_ref: Optional[str] = None
    new_predicate: Optional[str] = None
    access: Optional[str] = None
    entity: Optional[str] = None
    accepted: Optional[bool] = None
    only_me: Optional[bool] = None


class EntitySourceList(CamelModel):
    entity_id: str
    sources: list[EntitySource] = []


# --- Repo links (backlog G-repo) ---
#
# Deliberately plain BaseModel (NOT CamelModel) — the G-repo shared contract
# fixes this wire shape as snake_case JSON so the MCP tool, the router, and
# any other in-flight agent's work all match byte-for-byte. Don't swap in
# CamelModel here even though the rest of this file uses it.


class RepoWorktree(BaseModel):
    """One entry from ``git worktree list`` for a repo, declared-flag merged in.

    ``is_main`` is derived from ``--git-common-dir`` (git.py's source of
    truth), not from frontmatter. ``declared`` is True when this worktree's
    path also appears in the entity's declared ``repos[].worktrees`` list.
    """

    path: str
    branch: Optional[str] = None
    is_main: bool = False
    is_dirty: Optional[bool] = None
    declared: bool = False


class RepoLastCommit(BaseModel):
    hash: str
    author: str
    date: str
    subject: str


class RepoContext(BaseModel):
    """Git snapshot for one declared ``repos:`` entry on an entity, parsed by
    ``repo_context.parse_snapshot`` from outputs the app (or the MCP tool) ran.

    ``status`` is one of ``ok`` | ``other_device`` | ``missing`` |
    ``not_a_repo`` | ``denied`` | ``git_unavailable`` | ``timeout`` — only ``ok`` carries
    live data; every other status degrades the rest of the fields to
    ``None``/``[]`` rather than raising. ``stale_hint`` is populated only when
    a declared value contradicts what git actually observes (e.g. a declared
    ``default_branch`` that doesn't match the observed one).
    """

    path: str
    device: Optional[str] = None
    status: str
    exists: bool = False
    is_git_repo: bool = False
    remote: Optional[str] = None
    current_branch: Optional[str] = None
    default_branch_declared: Optional[str] = None
    default_branch_observed: Optional[str] = None
    ahead: Optional[int] = None
    behind: Optional[int] = None
    dirty_files: Optional[int] = None
    worktrees: list[RepoWorktree] = []
    last_commit: Optional[RepoLastCommit] = None
    stale_hint: Optional[str] = None


class RepoContextList(BaseModel):
    """``POST /entities/{id}/repos/observed`` response — one context per posted repo."""

    entity_id: str
    repos: list[RepoContext] = []


class RepoWorktreeInput(BaseModel):
    path: str
    branch: Optional[str] = None
    primary: bool = False


class RepoInput(BaseModel):
    """One ``repos:`` entry as submitted to ``PATCH /entities/{id}/repos``."""

    path: str = Field(..., min_length=1)
    device: Optional[str] = None
    remote: Optional[str] = None
    default_branch: Optional[str] = None
    worktrees: Optional[list[RepoWorktreeInput]] = None


class RepoUpdateRequest(BaseModel):
    """``repos: []`` removes the frontmatter key entirely (not written as an empty list)."""

    repos: list[RepoInput] = []


class RepoDeclaration(BaseModel):
    """One ``repos:`` entry as the page declares it — ``path`` exactly as written.

    ``GET /entities/{id}/repos`` serves only these: the backend never looks at
    the folder. The app runs git there and posts the outputs back.
    """

    path: str
    device: Optional[str] = None
    remote: Optional[str] = None
    default_branch: Optional[str] = None
    worktrees: list[RepoWorktreeInput] = []
    #: Whether ``device`` is this Mac (``local_refs.is_this_device`` — the one rule,
    #: so the app never compares names itself): no device, a word like ``Mac``, or
    #: any of this Mac's host, local host or computer names.
    on_this_device: bool = True


class RepoDeclarationList(BaseModel):
    """``GET``/``PATCH /entities/{id}/repos`` — declarations plus which device this Mac is."""

    entity_id: str
    this_device: str
    repos: list[RepoDeclaration] = []


#: One command's stdout cap — ~1,500 porcelain lines; past it a dirty count is a floor.
REPO_OUTPUT_MAX = 64 * 1024
#: Only the first command's refusal is read, so its stderr is short.
REPO_STDERR_MAX = 4 * 1024
#: The most repos one ``POST /entities/{id}/repos/observed`` may carry.
REPO_OBSERVED_MAX = 50


class RepoCommandOutput(BaseModel):
    """What one command of ``repo_context.REPO_COMMANDS`` printed, as the app ran it."""

    rc: int
    stdout: str = Field("", max_length=REPO_OUTPUT_MAX)
    stderr: str = Field("", max_length=REPO_STDERR_MAX)


class RepoObservation(BaseModel):
    """One declared repo as the app observed it: ``path`` exactly as the page declares it.

    ``outputs`` is keyed by ``repo_context.REPO_COMMANDS``; ``error`` says why
    there is nothing to parse (no git on this Mac, the first command timed out,
    or a path that names no folder here).
    """

    path: str = Field(..., min_length=1, max_length=4096)
    device: Optional[str] = Field(None, max_length=255)
    outputs: dict[str, RepoCommandOutput] = Field(default_factory=dict)
    error: Optional[Literal["git_unavailable", "timeout", "missing"]] = None


class RepoObservedRequest(BaseModel):
    """``POST /entities/{id}/repos/observed``."""

    repos: list[RepoObservation] = Field(default_factory=list, max_length=REPO_OBSERVED_MAX)


# --- Claims (M5b — the CPCG belief atom on the wire) ---


class EvidenceModel(CamelModel):
    """One evidence span on a claim (G118 slice 1) — offsets into a stored
    document, never a copy. ``episode`` is a source-document id: ``ep_*`` is an
    episode, anything else an entity page (a ``page`` span cites the media
    entity). ``kind`` is one of the six ``claims.EVIDENCE_KINDS`` — ``user`` |
    ``assistant`` | ``page`` | ``reasoning`` | ``speaker`` (G134) | ``media``
    (G140); a ``reasoning`` entry has ``start == end == -1``. Resolve a span with
    ``GET /episodes/{episode}/span?start=&end=&hash=``.
    """

    episode: str = ""
    start: int = -1
    end: int = -1
    kind: str = "reasoning"
    hash: str = ""
    # Round 4 C3 — derived at read, never stored: for a span of kind `assistant`,
    # the model and reasoning effort of the agent turn its offset falls in
    # (`turn_authorship.TurnAuthorship.for_span`); null everywhere else.
    model: Optional[str] = None
    effort: Optional[str] = None
    # Derived at read: the day these words were said, as the person counts days (ruling 34), as ``EpisodeSpan.day``.
    # Never the day in the id. Null for a page span, and from a caller with no bank to read.
    day: Optional[str] = None


class ParticipantModel(CamelModel):
    """One event participant (G141 §4.1): a closed `role`, the exact words the
    sentence used (`surface`), the linked page (`entity`) and, for a
    document, its `url`."""

    role: str
    surface: Optional[str] = None
    entity: Optional[str] = None
    url: Optional[str] = None


class ClaimModel(CamelModel):
    """One perspectival, bi-temporal claim, camelCase on the wire.

    Mirrors :class:`api.services.claims.Claim` (the in-page YAML dataclass) and
    the Swift ``Claim`` model in ``d2-companion-showcase.md`` §0 exactly — every
    field that doc's ``Claim`` decodes is emitted here so the macOS app decodes
    one shape across the claims / timeline / transclude surfaces. ``observer`` is
    a plain wire string (``agent`` | ``rodrigo`` | ``external:<name>``); the app
    parses it into its closed-core-plus-open-tail ``Observer`` enum.
    """

    id: str
    text: str
    subject: str = ""
    predicate: str = ""
    object: str = ""
    object_kind: str = "node"
    observer: str = "agent"
    context: str = "general"
    epistemic: str = "explicit"
    source_trust: str = "agent_extracted"
    confidence: float = 0.0
    valid_from: str = ""
    valid_to: Optional[str] = None
    superseded_by: Optional[str] = None
    supersedes: Optional[str] = None
    source_episodes: list[str] = []
    premises: list[str] = []
    authored_by: str = "unknown"
    origin: Optional[str] = None
    # G118 slice 1 — additive; an older app build ignores the key (R10).
    evidence: list[EvidenceModel] = []
    # G118 slice 2 (R-PB13) — additive. `session_ids` is every conversation
    # that wrote or reinforced the claim (`Claim.all_session_ids`);
    # `author_kind`/`author_provider` come from `git_service.author_identity`
    # over `authored_by`, so the chip never duplicates the provider rule.
    session_ids: list[str] = []
    recorded_at: Optional[str] = None
    author_kind: str = "unknown"
    author_provider: Optional[str] = None
    # G141 §4.1 — additive; `expectedEnd` finally on the wire (G140 left it
    # off). The four event fields are set only on `happened`/`milestone`.
    status: Optional[str] = None
    target: Optional[str] = None
    participants: list[ParticipantModel] = []
    date_basis: Optional[str] = None
    expected_end: Optional[str] = None
    # Round 4 C2/C3 — additive. `recorded_ts` is stored on MCP writes only;
    # `author_model`/`author_effort` are joined at read for a harness write
    # (`turn_authorship.TurnAuthorship.for_claim`) and null when no captured
    # turn answers — the app then says the model wasn't shared.
    # The day each conversation in ``source_episodes`` was said (ruling 34), by id: only for a claim with no evidence,
    # whose "Mentioned here" chips have no span to carry it. Additive.
    episode_days: dict[str, str] = Field(default_factory=dict)
    recorded_ts: Optional[str] = None
    author_model: Optional[str] = None
    author_effort: Optional[str] = None
    # ROR-129 — additive. The fact's own class (`evergreen|durable|active|volatile`, null: its page's), who decided it
    # (`model|user`), and whether it has faded to where its page folds it into "older" (never closed or hidden).
    decay_class: Optional[str] = None
    class_by: Optional[str] = None
    faded: bool = False
    # Ruling 105 amended (2026-12-21) — additive: the day silence kept this value over another (`claims.unsure_note`).
    unsure: Optional[str] = None
    # G118 slice 3 — additive: the turn that made an agent write this claim (`write_trace`); null when the write named
    # no tool call (Sleep's, the person's, or an agent's from before the trace existed).
    trace: Optional[TraceModel] = None


class FactKeepRequest(CamelModel):
    """``POST /claims/{subject}/{claim_id}/keep``: ``keep`` true marks the fact evergreen as the person's word, false
    lets it fade again by its page's class (ROR-129)."""

    keep: bool = True


class ClaimListResponse(CamelModel):
    claims: list[ClaimModel] = []


class ClaimTimeline(CamelModel):
    """One ``(subject, predicate, context)`` key's claims, newest first.

    Includes superseded claims (this is the historical/contradiction view), so
    the companion ``BeliefTimelineView`` can draw the ``superseded_by`` chain and
    the validity-bar strip.
    """

    subject: str
    predicate: str
    context: str
    claims: list[ClaimModel] = []


class EpisodeSpan(CamelModel):
    """``GET /episodes/{id}/span`` — a slice of a stored document's evidence
    text with context on either side (G118 slice 1). ``stale`` is true when
    the caller's ``hash`` no longer matches the document, i.e. the offsets
    were minted against an earlier body and may not mean the same words.
    ``kind`` is derived at read time (speaker marker for an episode, ``page``
    for an entity document), never stored here.

    ``grown`` (G118 slice 2, amendment A7) is true when the document was
    APPENDED to after the span was minted and a turn-boundary prefix still
    hashes to ``hash``: the offsets are exact and the span highlights.
    ``stale`` and ``grown`` are never both true.
    """

    episode: str
    text: str
    before: str
    after: str
    start: int
    end: int
    length: int
    stale: bool = False
    grown: bool = False
    kind: str = "user"
    # G140 Q-R9: for a span on a video line, seconds into the video — derived, never stored.
    t: Optional[int] = None
    # R-LS2 — which turn the span starts in (`evidence.turn_at`), with its time
    # from the episode's `turns: [{offset, ts, speaker}]` sidecar (R-PB4); all
    # four absent for an episode that stores no sidecar.
    turn_number: Optional[int] = None
    turn_count: Optional[int] = None
    turn_ts: Optional[str] = None
    turn_speaker: Optional[str] = None
    # The day these words were said, as the person counts days (ruling 34): the turn's own time, else the conversation's.
    # Never the day in the id: a capture from before the ruling, or from another zone, carries another. Null for a page.
    day: Optional[str] = None
    held: bool = False   # ROR-16 (G235): the words are held back; `text`, `before` and `after` are empty
    # 2026-12-21: what names the speaker beside a quote, as `EpisodeText` has it, so a feed item is never "You said" and
    # nobody fetches the whole document to learn it. ``typed_by_agent``: the turn stands on the person's side but another
    # agent typed it (`who_typed`), so ``harness`` is the receiving app, not the speaker.
    harness: Optional[str] = None
    origin: Optional[str] = None
    source: Optional[str] = None
    correspondent: Optional[str] = None
    typed_by_agent: bool = False


class EpisodeTurn(CamelModel):
    """One turn of a document (G118 slice 2, design §4.8.1) — offsets into the
    evidence text, never a copy of it. See ``evidence.TurnSpan``: ``role`` is
    ``user`` | ``assistant`` | ``speaker`` (a note-taker's ``speaker:<label>:``
    line, R-LS7) | ``media`` (a timed ``video [m:ss]:`` line, G140) | ``page``
    | ``gap`` (G110 gate B2: Cicada's dropped-middle line in a long captured
    session — nobody's words);
    ``marker`` is the word as written (``None`` for a marker-less block);
    ``ts``/``speaker`` exist only where the episode stores a ``turns`` sidecar
    entry for this turn; ``t`` = seconds into the video for a media turn
    (G140)."""

    index: int
    start: int
    content_start: int
    end: int
    role: str = "user"
    marker: Optional[str] = None
    speaker: Optional[str] = None
    ts: Optional[str] = None
    t: Optional[int] = None
    # G253: a `user:` line another agent typed (`who_typed`). `role` is then `assistant` though this conversation's own
    # agent did not write it; `sender` is the harness that sent it, when its record names one.
    typed_by_agent: bool = False
    sender: Optional[str] = None
    # Round 4 C4: an agent turn's model and reasoning effort, from the episode's
    # `turns` sidecar entry at exactly this turn's start; null otherwise.
    model: Optional[str] = None
    effort: Optional[str] = None
    # G162: how faithful a video turn's words are — `verbatim` (captions) or
    # `approximate` (a model's reading of the link, or a record that never said);
    # only on a `media` turn.
    fidelity: Optional[str] = None
    #: 2026-10-20 (`turn_extras`): what made this turn part of a conversation beside its words; null when nothing.
    extras: Optional["EpisodeTurnExtras"] = None
    #: A meeting speaker's line (`meeting_transcripts.speaker_display`): ``speaker`` is then the name to show
    #: (``Speaker 1``, a name) and null for a group track or an unknown voice; ``speaker_kind`` is ``named`` |
    #: ``numbered`` | ``group`` | ``unknown`` so the app says "Others on the call" / "Someone else" in its own words.
    #: Null on every other turn.
    speaker_kind: Optional[str] = None


class EpisodeMeeting(CamelModel):
    """What a meeting episode's reader header says, from its own record (`meeting_transcripts.meeting_wire`): the recorder's
    summary is the turn at ``summary_turn`` (drawn as the header's card, never a bubble); the rest are the meeting's
    facts. ``voices_split_by``/``voices``: a tool that told the remote voices apart did it — ``Speaker 1``/``2`` are its
    guess."""

    recorder: Optional[str] = None
    summary_turn: Optional[int] = None
    summary_writer: Optional[str] = None
    duration_s: Optional[int] = None
    app: Optional[str] = None
    attendees: Optional[int] = None
    voices_split_by: Optional[str] = None
    voices: Optional[int] = None


class EpisodeReaction(CamelModel):
    """One reaction on a turn: ``by`` is a turn marker (``user`` = the person, ``assistant``, ``speaker:<label>``),
    ``kind`` one of ``turn_extras.REACTION_KINDS``, ``emoji`` what it shows as."""

    by: str
    kind: str
    emoji: Optional[str] = None


class EpisodeAttachment(CamelModel):
    """A file a turn carried — its kind (``image`` | ``video`` | ``audio`` | ``file`` | ``sticker``), name, size and
    type. Never a path, never the file."""

    kind: str = "file"
    name: str = ""
    size: Optional[int] = None
    mime: Optional[str] = None
    generated: bool = False


class EpisodeTurnExtras(CamelModel):
    """A turn's extras (`turn_extras`): ``reply_to`` is the target turn's ``index`` in this document;
    ``reply_elsewhere`` a reply to a message this document does not hold."""

    reactions: list[EpisodeReaction] = []
    reply_to: Optional[int] = None
    reply_elsewhere: bool = False
    attachments: list[EpisodeAttachment] = []
    edited: bool = False
    forwarded_from: Optional[str] = None
    code_runs: Optional[int] = None


class EpisodeUnsent(CamelModel):
    """A message its sender unsent: ``before`` is the ``index`` of the turn it preceded (one past the last turn's when
    it came last); ``speaker`` a turn marker. Never its words."""

    before: int
    speaker: str
    ts: Optional[str] = None


class SpanAt(CamelModel):
    """Where in a source (ROR-16). ``type: text``: code points into ``/episodes/{id}/text``'s ``text``. A later medium is a
    new ``type`` (a recording's time range, a PDF's page) with its own fields; a client that does not know a type draws no
    highlight and still opens the source."""

    type: str = "text"
    start: int
    end: int


class SourceSpan(CamelModel):
    """The one shape of "this part of this source" (ROR-16, ``source_spans``). ``status`` is ``current`` | ``grown`` |
    ``derived`` (each with ``at``) or ``stale`` | ``held`` | ``unlocated`` (never with ``at``: the citation opens the
    source and draws nothing). ``kind`` is the evidence kind. ``current`` is the claim's: whether it is still believed."""

    source: str
    status: str = "current"
    kind: str = "user"
    hash: str = ""
    at: Optional[SpanAt] = None
    claim_id: Optional[str] = None
    current: bool = True
    #: G104 slice 3: the source was removed from where it came from. Beside ``status``, never one of its values: the
    #: stored words are kept, so the span still reads what its offsets say. Derived on read, never written.
    source_removed: bool = False
    #: G244: the words of this span were changed by an agent's edit of the source file (``source_spans.corrected_by``):
    #: derived on read while the episode's body is the one that edit made, ``None`` otherwise.
    corrected_by: Optional[SourceCorrection] = None


class SourceSpanGroup(CamelModel):
    """One page's spans into one source."""

    page: str
    name: str = ""
    type: str = ""
    spans: list[SourceSpan] = []


class SourceSpans(CamelModel):
    """``GET /episodes/{id}/spans``: every span pointing into this source, grouped by page (ROR-16)."""

    source: str
    source_kind: str = "conversation"
    hash: str = ""
    length: int = 0
    groups: list[SourceSpanGroup] = []


class EpisodeFocus(CamelModel):
    """The span the Reader lands on (G118 slice 2). Asserted
    (``?start&end&hash``): ``kind`` is the speaker at ``start`` and
    ``stale``/``grown`` come from ``evidence.span_status``; a stale focus
    carries NO offsets (R-PB2 — stale never highlights). Derived
    (``?focus=<entity>``): ``kind == "derived"``, a name match found at read
    and never written (G100's class, R-PB9)."""

    start: Optional[int] = None
    end: Optional[int] = None
    kind: str = "user"
    derived: bool = False
    stale: bool = False
    grown: bool = False
    #: ROR-16: the one shape. An asked span the source cannot show (stale, held, a gap line) has no ``at``.
    span: Optional[SourceSpan] = None


class EpisodeAgent(CamelModel):
    """Round 4 C4: the most recent agent turn's model and effort (R4B-15). The
    field is null when that turn names neither; an older turn never stands in."""

    model: Optional[str] = None
    effort: Optional[str] = None


class EpisodeWatch(CamelModel):
    """G162: how a video-watch episode says it was read. ``basis`` and ``engine`` are
    the agent's own word (R-VU2), absent for a record made before Cicada asked;
    ``fidelity`` is derived (``approximate`` unless the engine is a verbatim one);
    ``author_model`` / ``author_effort`` are the turn join for the ``describes``
    claim this episode backs (round 4 D1) — null when no captured turn maps."""

    basis: Optional[str] = None
    engine: Optional[str] = None
    fidelity: str = "approximate"
    author_model: Optional[str] = None
    author_effort: Optional[str] = None


class EpisodeRelay(CamelModel):
    """Ruling 32: a conversation a hookless app's model relayed through the remote connector, until an export of it
    upgrades the episode. ``app`` is the connector catalog's id (``chatgpt``), ``label`` its name ("ChatGPT") — the
    person's own app, so the Reader may name it ("Relayed by ChatGPT"); both null when the connector named no app."""

    app: Optional[str] = None
    label: Optional[str] = None


class EpisodePost(CamelModel):
    """G249 (owner 2026-11-30) — a saved link's episode read as the post it is (`post_card.of`), so the Reader draws a post
    card, not the stored markdown. Every field is read from the save's own record; nothing is fetched or guessed.
    ``url`` is None while the save holds a placeholder address (``placeholder``, ruling 77e). ``author`` is only a
    recorded field (the list's author, the page's channel), never a line of a feed block; ``context`` is what a feed
    block showed above the post, as shown. ``preview`` is the API path of the picture Cicada already stores
    (``/entities/<id>/preview?v=``), None when there is none (a walled site's post never has one)."""

    platform: Optional[str] = None
    url: Optional[str] = None
    placeholder: bool = False
    author: Optional[str] = None
    context: list[str] = []
    posted: Optional[str] = None
    title: Optional[str] = None
    text: str = ""
    reason: Optional[str] = None
    reason_at: Optional[str] = None
    reason_inherited: bool = False
    note: Optional[str] = None
    folder: Optional[str] = None
    saved: Optional[str] = None
    site: Optional[str] = None
    preview: Optional[str] = None
    media_entity_id: Optional[str] = None


class EpisodePostBrief(CamelModel):
    """G249 — a saved post's compact card on a queue row (`post_card.brief`)."""

    author: Optional[str] = None
    excerpt: Optional[str] = None
    preview: Optional[str] = None
    placeholder: bool = False


class EpisodeChanges(CamelModel):
    """What changed in a WAITING episode since Sleep last read it (owner 2026-11-23, `episode_revision.since_read`):
    ``state`` is ``new`` | ``updated`` | ``removed``; ``changed`` are ``[start, end]`` offsets into the document's
    ``text``; ``removed`` the words an edit took out; ``at`` when it was last edited."""
    state: str
    changed: list[list[int]] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    at: Optional[str] = None


class EpisodeText(CamelModel):
    """``GET /episodes/{id}/text`` — a whole stored document for the Reader
    (G118 slice 2, design §4.8.1). ``text`` is capped at 400,000 characters
    (``truncated``); ``length`` and ``hash`` always describe the WHOLE
    evidence text, so ``hash`` can be handed back to ``/span``. ``kind`` is
    ``episode`` or ``page``. ``conversation_id`` is the stamped ``session_id``
    or G20's ``source_id``; ``project_dir`` and ``resumable`` are deliberately
    absent — ``GET /conversations/{id}`` is the one place a transcript is
    ``isfile()``-d (R-PB5). Fetched on demand, not a Store domain."""

    episode: str
    kind: str = "episode"
    source_kind: str = "conversation"   # ROR-16: conversation | note | meeting | book | save | page | web | video | item
    text: str = ""
    length: int = 0
    hash: str = ""
    truncated: bool = False
    title: str = ""
    timestamp: Optional[str] = None
    #: Ruling 39 (owner 2026-10-24): when Cicada received the episode (its ``received_at``), sent only when that is
    #: days after ``timestamp``, the item's own date (`episode_time.received_shown`) — a feed's back catalogue, an old
    #: save, an imported conversation. Null when the two are the same day or two, and for an episode from before the
    #: ruling (unknown) and a page.
    received_at: Optional[str] = None
    #: Ruling 87: since when a save is off the list it was saved on (ISO instant); null while kept, and for no save.
    unsaved_at: Optional[str] = None
    harness: Optional[str] = None
    origin: Optional[str] = None
    #: The episode's ``source`` (G166: ``page-read`` is what an agent reported from a page — the
    #: app labels its quotes "From the page, as <agent> read it").
    source: Optional[str] = None
    conversation_id: Optional[str] = None
    capture_kind: Optional[str] = None
    #: G179: a message conversation's other side — its name (what its `assistant`/`speaker` turns are labelled) and
    #: kind (`agent` | `person` | `unknown`). Null for every other episode.
    correspondent: Optional[str] = None
    correspondent_kind: Optional[str] = None
    #: G181 phase 3: the id of the person's device whose token posted this episode; null for a page and for what the
    #: server's own machine wrote.
    device: Optional[str] = None
    #: Owner 2026-10-20: a saved link's site key (``channel_items.saved_episode_url`` → ``reading_hosts.mark_key``), so
    #: the Reader's header wears the link's own site mark; null for every other episode and for a page.
    site: Optional[str] = None
    #: ROR-15: Notes' own id for an Apple Note, so the app can ask Notes for the note on screen as Notes draws it. Null
    #: for every other episode and for a page.
    note_id: Optional[str] = None
    turns: list[EpisodeTurn] = []
    focus: Optional[EpisodeFocus] = None
    agent: Optional[EpisodeAgent] = None
    watch: Optional[EpisodeWatch] = None
    #: Ruling 32: set while the episode is a relay not yet upgraded by an export; null for everything else.
    relay: Optional[EpisodeRelay] = None
    #: 2026-10-20: messages their senders unsent, by position (`turn_extras`).
    unsent: list[EpisodeUnsent] = []
    #: A meeting transcript's facts and where its summary is; null for every other episode and for a page.
    meeting: Optional[EpisodeMeeting] = None
    #: Owner 2026-11-23 (`chg1`): a waiting episode's state and, for one read before and edited since, what changed.
    changes: Optional[EpisodeChanges] = None
    #: G249 (owner 2026-11-30): a saved link's episode as a post card (`post_card.of`); null for every other document.
    post: Optional[EpisodePost] = None


EpisodeTurn.model_rebuild()


class ProvenanceSpan(CamelModel):
    """The one quote a provenance row shows (G118 slice 2, design §4.5).
    ``kind`` is the evidence kind (``user`` | ``assistant`` | ``page``) or
    ``derived`` — a name match found at read, never written (R-PB9).
    ``start``/``end`` are absolute offsets to wash, ``None`` when ``stale``
    (R-PB2). ``excerpt`` is ±240 chars cut on word boundaries,
    ``excerpt_start`` its absolute offset, ``mention_offsets`` relative to it
    — the inbox cause's shape (G115)."""

    episode: str
    start: Optional[int] = None
    end: Optional[int] = None
    hash: str = ""
    kind: str = "derived"
    excerpt: str = ""
    excerpt_start: int = 0
    mention_offsets: list[list[int]] = []
    stale: bool = False
    grown: bool = False
    derived: bool = False
    #: ROR-16 (G235): the words are held back; no offsets and no excerpt travel.
    held: bool = False
    #: G104 slice 3: the conversation was removed from its source (``source_spans.removed_at``); the words are kept.
    source_removed: bool = False
    #: G244: an agent's edit of the source file changed these words (``source_spans.corrected_by``), while the body is the
    #: one that edit made.
    corrected_by: Optional[SourceCorrection] = None


class PageCitationDetail(PageCitationRef):
    """A citation marker's popover (DR-80): the reference, the best evidence row's kind (``user`` | ``assistant`` |
    ``page`` | ``reasoning`` …), its located words with the cited span (``span``, DR-18) and the span's ``status``;
    ``lines`` is how many lines of the page cite it."""

    evidence_kind: Optional[str] = None
    status: Optional[str] = None
    span: Optional[ProvenanceSpan] = None
    conversations: int = 0
    lines: int = 0


class ProvenanceModel(CamelModel):
    """Round 4 C4: one model (and effort) a harness contributor wrote with, and
    how many of the page's current beliefs it wrote that way."""

    model: str
    effort: Optional[str] = None
    beliefs: int = 0


class ProvenanceContributor(CamelModel):
    """One author of an entity (R-PB6): ``claims`` = current claims with that
    ``authored_by``; ``commits`` = commits that touched the page with that
    ``Cicada-Author``. ``kind``/``provider`` as on ``Contributor``."""

    author: str
    kind: str = "unknown"
    provider: Optional[str] = None
    claims: int = 0
    commits: int = 0
    # Round 4 C4: a `harness` contributor's joined turn models; empty when the
    # app did not share them (no capture hook, or a Codex MCP session).
    models: list[ProvenanceModel] = []
    # ROR-117: why a contributor with no beliefs and no edits is listed — "transcribed", the model that made the
    # words of the recording the page is about. Absent for every other contributor.
    role: Optional[str] = None


class ProvenanceConversation(CamelModel):
    """A conversation that fed the entity (R-PB7): episodes grouped by
    ``session_id``, then ``source_id``, else the episode alone
    (``conversation_id`` null). ``episode_id`` is its newest episode;
    ``claim_count`` counts current claims citing any of its episodes;
    ``available`` is false when no episode file is left in the bank."""

    conversation_id: Optional[str] = None
    episode_id: str
    episode_ids: list[str] = []
    title: str = ""
    harness: Optional[str] = None
    origin: Optional[str] = None
    source: Optional[str] = None
    #: G179: a message conversation's other side (its agent's or person's name), so a chip reads "Instinct replied".
    correspondent: Optional[str] = None
    #: G181 phase 3: the id of the person's device whose token posted it (its episode's ``device``); null for what the
    #: server's own machine wrote. Ids only — the app names it from ``GET /devices``.
    device: Optional[str] = None
    timestamp: Optional[str] = None
    claim_count: int = 0
    available: bool = True
    best: Optional[ProvenanceSpan] = None


class ProvenancePage(CamelModel):
    entity_id: str
    name: str = ""
    claim_count: int = 0


class ProvenanceTotals(CamelModel):
    """Coverage stated honestly (design §4.5 item 5): of ``claims`` current
    beliefs, ``with_span`` carry at least one exact quote and ``legacy`` carry
    no evidence at all (written before slice 1; there is no backfill)."""

    claims: int = 0
    with_span: int = 0
    legacy: int = 0
    conversations: int = 0
    #: When the earliest and the newest of ALL ``conversations`` were said — an episode's ``timestamp``, else the
    #: day in its id (G194's basis) — so the person card's "Known since" / "Last mentioned" never read the page's
    #: write dates or the 50 rows shown.
    first_said: Optional[str] = None
    last_said: Optional[str] = None


class SectionEvidence(CamelModel):
    """Recorded input; raw coordinates are metadata, `span` alone may wash."""

    evidence: EvidenceModel
    source_title: str = ""
    conversation_id: Optional[str] = None
    source_available: bool = False
    status: str = "not_checked"
    span: Optional[ProvenanceSpan] = None
    #: G104 slice 3: the cited conversation was removed from its source; the claim stays open.
    source_removed: bool = False


class SectionProvenanceItem(CamelModel):
    identity: str
    text: str
    body_ranges: list[list[int]] = []
    ambiguous: bool = False
    evidence: list[SectionEvidence] = []


class SectionProvenance(CamelModel):
    key: str
    title: str
    status: str = "not_tracked"
    item_count: int = 0
    recorded_items: int = 0
    span_count: int = 0
    reasoning_count: int = 0
    unmatched_records: int = 0
    items: list[SectionProvenanceItem] = []
    partial: bool = False


class EntityProvenance(CamelModel):
    """``GET /entities/{id}/provenance`` — "Where this came from" in one call
    (G118 slice 2, design §4.8.4). ``conversations`` is capped at 50
    (``totals.conversations`` is the honest total); ``inferred_count`` counts
    current claims whose only evidence is the contributor's own reasoning.
    Fetched on demand, not a Store domain (R-PB11)."""

    entity_id: str
    entity_name: str = ""
    entity_type: str = ""
    contributors: list[ProvenanceContributor] = []
    conversations: list[ProvenanceConversation] = []
    pages: list[ProvenancePage] = []
    inferred_count: int = 0
    totals: ProvenanceTotals = Field(default_factory=ProvenanceTotals)
    commits_truncated: bool = False
    page_body_hash: str = ""
    section_schema: int = 1
    sections: list[SectionProvenance] = []
    sections_partial: bool = False
    #: The conversations ``totals.first_said`` / ``last_said`` come from (their app leads the card's line), whether or
    #: not they are among the 50 shown; ``best`` is never filled on these.
    first_conversation: Optional[ProvenanceConversation] = None
    last_conversation: Optional[ProvenanceConversation] = None


class SourceFact(CamelModel):
    """One current belief a source backs (owner 2026-10-14): the page's own claim of the source's predicate — the
    sentence, and the key the card's Timeline opens (``predicate`` + ``context``)."""

    claim_id: str
    text: str
    predicate: str = ""
    context: str = "general"


class OverviewSource(EntitySource):
    """A ``sources:`` entry as ``GET /entities/{id}/sources`` serves it, plus what the card says about it: its
    ``site`` key (``reading_hosts.site_of``, a url only), a ``title`` — the page's own ``## Links`` title for that URL,
    else the name of the saved page it is linked to (``entity``), never fetched —
    its ``scope`` (``fact``: it backs one predicate; ``site``: the official-site role; ``page``: no predicate) and
    the current beliefs it backs (at most ``page_sources.MAX_FACTS``, newest first; ``fact_count`` is all of them)."""

    site: Optional[str] = None
    title: Optional[str] = None
    scope: str = "page"
    facts: list[SourceFact] = []
    fact_count: int = 0


class OverviewLinkOrigin(CamelModel):
    """The conversation a ``## Links`` line came from, by its section-provenance record: what the Reader opens."""

    episode: str
    title: str = ""
    harness: Optional[str] = None
    origin: Optional[str] = None
    said: Optional[str] = None
    available: bool = True
    evidence: Optional[EvidenceModel] = None


class OverviewLink(CamelModel):
    """A URL from the page's ``## Links`` that is not one of its sources: its title, site and note as the line says
    them, and the conversation that named it when the page recorded one."""

    url: str
    title: str = ""
    site: Optional[str] = None
    note: Optional[str] = None
    came_from: Optional[OverviewLinkOrigin] = None


class OverviewApp(CamelModel):
    """The conversations that fed a page from one app (a harness, else an origin): how many, the beliefs and the
    page's passages they back, and when the newest was said."""

    harness: Optional[str] = None
    origin: Optional[str] = None
    source: Optional[str] = None
    conversations: int = 0
    facts: int = 0
    passages: int = 0
    last_said: Optional[str] = None


class OverviewConversations(CamelModel):
    total: int = 0
    first_said: Optional[str] = None
    last_said: Optional[str] = None
    apps: list[OverviewApp] = []


class SourceUpdate(CamelModel):
    """G61, ruling 26 — one fact a tracked source's re-check wrote: what it says now (``value``), what it replaced
    (``was``, null when nothing did), the capture day (``at``), the site it was read on, whether it is still current,
    and whether the reading said the value ENDED (``ended``)."""

    claim_id: str
    predicate: str = ""
    value: str = ""
    was: Optional[str] = None
    at: Optional[str] = None
    site: Optional[str] = None
    current: bool = True
    ended: bool = False


class DecisionWhy(CamelModel):
    """G118 slice 4: one thing Sleep decided on its own about a page, and why (``decision_why``). ``what``:
    ``close`` (a belief closed — ``claim``/``text`` name it), ``archive``, ``merge``, ``fold`` (``ref`` the line or name).
    ``why`` is the deciding model's own line (or the rule's sentence): never the person's words. ``by`` the model id,
    or ``cicada`` for a rule; ``by_kind`` ``model`` | ``rule``."""

    what: str
    why: str
    by: str
    by_kind: str = "rule"
    at: str = ""
    rule: Optional[str] = None
    engine: Optional[str] = None
    ref: Optional[str] = None
    claim: Optional[str] = None
    text: Optional[str] = None


class SourcesOverview(CamelModel):
    """``GET /entities/{id}/sources/overview`` (owner 2026-10-14) — where a page's knowledge comes from and how fresh
    it is, in one read the card asks for: its sources with the beliefs each backs, the links its conversations named,
    and those conversations by app. Engine-free, never fetches, writes nothing; bounded by the ``MAX_*`` caps in
    ``page_sources`` so an owner-sized page answers in kilobytes. On demand, ETagged, not a Store domain."""

    entity_id: str
    entity_type: str = ""
    sources: list[OverviewSource] = []
    links: list[OverviewLink] = []
    links_total: int = 0
    conversations: OverviewConversations = OverviewConversations()
    facts_total: int = 0
    facts_with_source: int = 0
    last_checked: Optional[str] = None
    # G61, ruling 26: what tracked sources changed on this page, newest first (at most `page_sources.MAX_UPDATES`).
    updates: list[SourceUpdate] = []
    # G118 slice 4: what Sleep decided on this page on its own, and why, newest first (`decision_why.MAX_LISTED`).
    decisions: list[DecisionWhy] = []


class EpisodeCitation(CamelModel):
    """One belief a document contributed (G118 slice 2, design §4.8.3).
    ``evidence`` is the stored entry for a span or reasoning row, ``None`` for
    a derived one. ``start``/``end`` are what to wash — the asserted offsets,
    a derived name match, or ``None`` (reasoning, no match, or ``stale``:
    R-PB2). ``current`` is false for a superseded or closed belief; dated events
    stay visible unless superseded (G141)."""

    claim_id: str
    subject_id: str
    subject_name: str = ""
    subject_type: str = ""
    text: str = ""
    current: bool = True
    authored_by: str = "unknown"
    observer: str = "agent"
    evidence: Optional[EvidenceModel] = None
    kind: str = "reasoning"
    start: Optional[int] = None
    end: Optional[int] = None
    stale: bool = False
    grown: bool = False
    derived: bool = False
    # G141 — born-closed events remain visible unless superseded.
    event_status: Optional[str] = None
    event_day: Optional[str] = None
    # G162: on a `media` row only — how faithful the video's words are.
    fidelity: Optional[str] = None
    span: Optional[SourceSpan] = None   # ROR-16: the one shape; `start`/`end` above stay for an older client


class EpisodeCitationEntity(CamelModel):
    entity_id: str
    name: str = ""
    type: str = ""


class EpisodeCitations(CamelModel):
    """``GET /episodes/{id}/citations`` — spans first in document order (the
    Reader's navigator steps through them), then rows without offsets.
    ``entities`` are the pages whose frontmatter ``source_episodes`` lists the
    document. ``partial`` is true when more pages named it than one call
    parses (R-PB10). Fetched on demand, not a Store domain."""

    episode: str
    citations: list[EpisodeCitation] = []
    entities: list[EpisodeCitationEntity] = []
    partial: bool = False


# --- G141 project timelines (PJ-1) — absolute days and instants only (R-PJ7) ---


class TimelineParticipant(CamelModel):
    """A page (or an unlinked name) in a moment or happening. ``derived`` is a
    read-time relink by name (R-PJ9) — never written."""
    id: Optional[str] = None
    name: str = ""
    type: Optional[str] = None
    role: Optional[str] = None
    surface: Optional[str] = None
    url: Optional[str] = None
    is_owner: bool = False
    derived: bool = False


class TimelineFact(CamelModel):
    claim_id: str
    subject: str
    predicate: str
    object: str
    phrase: str
    state: str = "said"          # said | changed | ended (R-PJ14)
    was: Optional[str] = None
    now: Optional[str] = None


class TimelineQuote(CamelModel):
    episode: str
    start: Optional[int] = None  # None when stale or not found (R-PB2)
    end: Optional[int] = None
    kind: str = "derived"        # an evidence kind, or `derived`
    status: str = "current"      # current | grown | stale | derived


class TimelineConversation(CamelModel):
    id: Optional[str] = None     # session_id / source_id; None for a lone episode
    episode_id: str
    title: str = ""
    origin: Optional[str] = None
    harness: Optional[str] = None
    resumable: bool = False      # per request, isfile only; a 304 may carry a stale true (§7)


class TimelineItem(CamelModel):
    kind: str                    # moment | happening | history | created
    id: str
    day: Optional[str] = None    # local day in `tzName`; None = an undated history bullet
    at: Optional[str] = None     # UTC instant when known
    date_basis: Optional[str] = None   # stated|turn|episode|person|written, or `day` (wire only)
    state: Optional[str] = None
    via: Optional[str] = None
    project: Optional[str] = None
    text: str = ""
    facts: list[TimelineFact] = []
    more_facts: int = 0
    participants: list[TimelineParticipant] = []
    # Round 4 D6: `participants` is the first `PARTICIPANTS_SHOWN` in the claim's
    # own order; the whole count rides here, always present (0 for a history row),
    # so the app's "+N more" never guesses and a 622-paper happening stays small.
    participants_total: int = 0
    quote: Optional[TimelineQuote] = None
    conversation: Optional[TimelineConversation] = None
    claim: Optional[ClaimModel] = None
    verbatim: bool = False       # the person's own Log words (R-PJ23)


class MilestoneRow(CamelModel):
    slug: str
    name: str
    status: str                  # planned | done | missed | dropped | passed-no-word
    target: Optional[str] = None
    done_on: Optional[str] = None
    moved: bool = False
    source: str = "milestone"    # milestone | due | expectedEnd
    on: Optional[str] = None     # the sub-project it lives on, when not the project itself
    claim_id: Optional[str] = None
    chain: list[ClaimModel] = [] # newest first; the detail only (R-PJ4)


class OpenThread(CamelModel):
    claim_id: str
    text: str = ""
    since: str
    last_heard: str
    on: Optional[str] = None
    verbatim: bool = False
    # g141-8 (decision 9): who the thread waits on — its `from` participant's name, a structural fact on the claim
    # (`progress` writes the roles), never read from its words. The pulse's "Waiting on".
    waiting_on: Optional[str] = None


class ActivityDay(CamelModel):
    day: str
    n: int


class ClusterMember(CamelModel):
    id: Optional[str] = None
    type: Optional[str] = None
    name: str = ""
    role_phrase: str = ""
    fact: str = ""
    last_seen: Optional[str] = None
    count: int = 0
    pending: bool = False        # "mentioned once, not a page yet" (§6.4)


class ClusterGroup(CamelModel):
    label: str
    members: list[ClusterMember] = []
    more: int = 0


class ProjectCluster(CamelModel):
    groups: list[ClusterGroup] = []
    also_uses: list[ClusterMember] = []   # the commons (R-PJ20)


class ProjectProgress(CamelModel):
    done: int = 0
    total: int = 0


class ProjectDescriptionBy(CamelModel):
    by: str = "user"             # `user`, or the harness that set it on the person's ask
    day: Optional[str] = None
    session: Optional[str] = None


class ProjectRef(CamelModel):
    id: str
    name: str
    one_liner: str = ""          # the person's description when set (ruling 45, Q5), else Sleep's first line
    parent: Optional[str] = None
    children: list[str] = []
    status: str = "active"
    created: Optional[str] = None
    # g141-7 (ruling 45): whose list it is in, and the person's own header line.
    mine: bool = False
    mine_via: Optional[str] = None   # app | cli | agent | accepted | folder | import | progress
    description: Optional[str] = None
    description_by: Optional[ProjectDescriptionBy] = None
    finished_on: Optional[str] = None  # g141-12 (ruling 119): the day the person called it finished


class ProjectNow(CamelModel):
    threads: list[OpenThread] = []
    next: Optional[MilestoneRow] = None
    last: Optional[TimelineItem] = None


class PendingConversations(CamelModel):
    unconsolidated: int = 0
    newest_day: Optional[str] = None


class TimelineWindow(CamelModel):
    start: Optional[str] = None
    end: Optional[str] = None


class ProjectOrigin(CamelModel):
    """Where a project page came from (ruling 36 D4, `project_birth`): ``kind`` is ``repo`` | ``words`` | None
    (neither — consolidation alone made it, or nothing on the record shows which). ``stored`` = the page carries its
    birth record; else it is derived on read. ``quote`` is the person's own sentence for ``words`` while the
    conversation still holds it; ``via`` is ``folder`` (a watched folder they named) or ``declared`` (a repository
    they declared on the page)."""
    kind: Optional[str] = None
    stored: bool = False
    why: str = ""
    day: Optional[str] = None
    episode: Optional[str] = None
    quote: Optional[str] = None
    repo_name: Optional[str] = None
    via: Optional[str] = None


class ProjectSectionEntry(CamelModel):
    kind: str                    # item | milestone | backlog | person | look
    ref: str                     # an item id, a milestone slug, a backlog item id, a page id, a look record id
    text: str = ""
    day: Optional[str] = None
    status: Optional[str] = None


class ProjectSection(CamelModel):
    """One of the standard sections every project shares (`project_sections.SECTIONS`), in their order. ``written_by``
    names the writers of what it shows; ``markdown`` is the page's own prose for overview and design."""
    key: str                     # overview | timeline | done | expected | design | people
    title: str
    written_by: list[str] = []
    entries: list[ProjectSectionEntry] = []
    markdown: Optional[str] = None
    more: int = 0


class ProjectPerson(CamelModel):
    id: str
    name: str
    role: str = ""
    count: int = 0
    last_seen: Optional[str] = None


class ProjectRow(ProjectRef):
    origin: Optional[str] = None  # repo | words, from the birth record or a declaration; None = not on record
    planned: bool = False
    last_moment_day: Optional[str] = None
    last_repo_day: Optional[str] = None  # newest day an agent session ran in its repository (g141-6)
    median_gap_days: Optional[float] = None
    open_threads: list[OpenThread] = []
    milestones: list[MilestoneRow] = []
    progress: ProjectProgress = Field(default_factory=ProjectProgress)
    activity: list[ActivityDay] = []
    followups: int = 0
    # Ruling 119: the newest row of its Work, the same one its page opens with. Only on `GET /projects`.
    last: Optional["ProjectWorkRow"] = None


class SuggestedProject(CamelModel):
    """Deprecated by ruling 56: nothing is suggested any more, and ``ProjectsResponse.suggested`` is always empty. Kept
    one release so a client built against g141-7..9 still reads the shape (remove after 0.9)."""
    id: str
    kind: str = "page"
    name: str = ""
    page_type: Optional[str] = None      # project | concept (a fallback page)
    why_kind: str = "none"               # repo | words | agent | provider | export | none | fallback
    why: str = ""
    quote: Optional[str] = None          # the person's located sentence, for a words birth
    episode: Optional[str] = None
    day: Optional[str] = None
    repo_name: Optional[str] = None
    sessions: int = 0
    by: Optional[str] = None
    provider: Optional[str] = None
    dismissed: bool = False


class ProjectsResponse(CamelModel):
    projects: list[ProjectRow] = []
    tz_name: str = "UTC"
    partial: bool = False
    # Ruling 56 (g141-10): the route sends the person's own rows; every other page stays reachable as a page. The two
    # fields below are always empty, kept one release for a client built against g141-7..9 (remove after 0.9).
    suggested: list[SuggestedProject] = []
    dismissed: int = 0


class ProjectTimeline(CamelModel):
    project: ProjectRef
    tz_name: str = "UTC"
    window: TimelineWindow = Field(default_factory=TimelineWindow)
    now: ProjectNow = Field(default_factory=ProjectNow)
    pending: PendingConversations = Field(default_factory=PendingConversations)
    milestones: list[MilestoneRow] = []
    items: list[TimelineItem] = []
    activity: list[ActivityDay] = []
    moment_days: list[str] = []
    last_moment_day: Optional[str] = None
    last_repo_day: Optional[str] = None  # newest day an agent session ran in its repository (g141-6)
    median_gap_days: Optional[float] = None
    cluster: ProjectCluster = Field(default_factory=ProjectCluster)
    conversations: list[TimelineConversation] = []
    partial: bool = False
    origin: ProjectOrigin = Field(default_factory=ProjectOrigin)
    sections: list[ProjectSection] = []
    people: list[ProjectPerson] = []
    # g141-7 (ruling 45): the side panel — sources and influences, how many conversations are tied, and what a provider
    # project carried (its instructions, quoted by span, and its documents by name).
    influences: list["ProjectInfluence"] = []
    conversation_count: int = 0
    knowledge: list["ProjectKnowledge"] = []
    # g141-8 (decisions 9 and 10, owner 2026-10-28): the tied conversations per local day, each counted once on its
    # newest day (the pulse's weekly bars; absolute days, read at the viewer's today), and "Pages in this project" —
    # the pages around it plus the ones tied by hand, less the ones the person said are not part of it.
    conversation_days: list[ActivityDay] = []
    pages: list["ProjectPageRow"] = []
    pages_total: int = 0
    page_counts: dict[str, int] = {}
    # Ruling 119 (3): the calendars the person ticked for it and their events from yesterday on, soonest first.
    calendars: list["ProjectCalendar"] = []
    events: list["ProjectEvent"] = []


class ProjectCalendar(CamelModel):
    """A calendar of this Mac a project may show. ``missing``: ticked, and no longer there to follow."""
    id: str
    title: str = ""
    account: Optional[str] = None
    provider: Optional[str] = None
    ticked: bool = False
    missing: bool = False


class ProjectEvent(CamelModel):
    """An event of a ticked calendar: not work, not a mention. ``at`` is None for an all-day one."""
    id: str                     # its episode
    title: str = ""
    day: str
    end_day: str
    at: Optional[str] = None
    calendar: str               # the ticked calendar's id
    series: Optional[str] = None     # one value for every time a repeating event comes round


class ProjectCalendars(CamelModel):
    """What the picker lists. ``synced``: Cicada has read this Mac's calendars at least once into this memory."""
    project: str
    synced: bool = False
    calendars: list[ProjectCalendar] = []


class CalendarsPut(CamelModel):
    """The whole list as it should be: the ids of the ticked calendars."""
    ids: list[str]


class ProjectPageRow(CamelModel):
    """One page in "Pages in this project". ``tie`` says why it is listed: ``said`` (a claim or an event ties it — the
    automatic layer), ``user`` (the person tied it by hand), ``agent`` (a trusted agent tied it, ``by`` its name) or
    ``proposed`` (an agent not on the trust list proposed it: shown for the person to take, never as part of the
    project until they do)."""
    id: str
    name: str = ""
    type: Optional[str] = None
    role_phrase: str = ""
    fact: str = ""
    count: int = 0
    last_seen: Optional[str] = None
    tie: str = "said"
    by: Optional[str] = None
    # G227 (g141-9): when another page shares this title, the qualifier and the name to show. Additive.
    qualifier: Optional[str] = None
    display_name: Optional[str] = None
    reason: Optional[str] = None    # ruling 56 (g141-10): an agent's one sentence on why it tied or proposed it
    # g141-13 (ruling 119): the group it is listed in (people | pages | files | saves), the app a save or a file came
    # from, and for a file of a watched folder its episode and the folder's name; ``by`` is then who last wrote it.
    group: str = "pages"
    origin: Optional[str] = None
    episode_id: Optional[str] = None
    folder: Optional[str] = None


class ProjectInfluence(CamelModel):
    id: str                      # `s:<index>` for a source, `c:<claim id>` for a claim
    source: str = "claim"        # link | note | path | claim
    label: str = ""
    url: Optional[str] = None
    entity: Optional[str] = None
    entity_type: Optional[str] = None
    tag: str = "Thing"           # Film, Book, Paper, Video, Link, Person, Tool, … (the side panel's group)
    how: Optional[str] = None    # inspired | reference | uses | person
    by: str = "user"             # user | a harness label | sleep
    day: Optional[str] = None
    claim_id: Optional[str] = None
    predicate: Optional[str] = None
    ref: Optional[str] = None
    page: Optional[str] = None   # the page the claim or source is on (a person's, for works-on)
    reversed: bool = False


class ProjectKnowledge(CamelModel):
    """A provider project's own knowledge (the addendum): Claude's instructions as a span into the imported episode,
    and its documents by name — never their contents."""
    provider: str
    project_id: str
    name: str = ""
    episode: Optional[str] = None
    instructions: Optional[str] = None
    start: Optional[int] = None
    end: Optional[int] = None
    docs: list[str] = []


class ProjectConversationRow(TimelineConversation):
    day: Optional[str] = None
    why: list[str] = []          # repo | named | claims | added | provider | relay
    relayed: bool = False
    provider_label: Optional[str] = None
    manual: bool = False
    by: Optional[str] = None        # ruling 56 (g141-10): the agent that tied or proposed it, and its one sentence why
    reason: Optional[str] = None


class ProjectConversations(CamelModel):
    project: str
    total: int = 0
    counts: dict[str, int] = {}
    conversations: list[ProjectConversationRow] = []
    offset: int = 0
    partial: bool = False
    proposed: list[ProjectConversationRow] = []   # ruling 56: an agent's proposals, never counted until the person takes one


class ProjectWorkGoal(CamelModel):
    """A goal set, moved or settled in a conversation: what the app words the row from."""
    name: str
    status: str = "planned"
    target: Optional[str] = None
    was: Optional[str] = None    # the day it had before, when this change moved it


class ProjectWorkRow(CamelModel):
    """One row of a project's Work (ruling 119, `project_work`): conversations of one app on one day, one of the
    person's own lines, or something that happened on another day than it was told."""
    id: str
    kind: str = "conversation"   # conversation | line | happening
    day: str
    at: Optional[str] = None     # the last turn's instant that day; None when only the day is known
    kept: Optional[str] = None   # when Cicada got it: what "new since you looked" compares
    text: str = ""
    said: str = "title"          # sleep (on record from the conversation) | person (their own words) | title
    app: Optional[str] = None    # harness, else origin
    chat: Optional[str] = None   # which chat, when the line is not its name already
    conversations: int = 0       # more than one: a folded row, which its day opens
    lines: int = 1               # happenings on record behind the row
    minutes: int = 0             # time between turns no more than half an hour apart
    conversation: Optional[TimelineConversation] = None
    claim_id: Optional[str] = None   # the happening the line shows, for "That didn't happen"
    goal: Optional[ProjectWorkGoal] = None
    settled: Optional[str] = None    # done | dropped: the person's answer about something under way, whose words `text` is
    why: list[str] = []          # repo | named | claims | added | provider | relay
    manual: bool = False
    by: Optional[str] = None
    reason: Optional[str] = None


class ProjectWorking(CamelModel):
    """A session at work now: a prompt came in and no end of its turn has. Its time and its app, never the prompt."""
    app: str
    since: str                       # when the last prompt came in
    conversation: Optional[TimelineConversation] = None    # None until its first reply is kept


class ProjectWork(CamelModel):
    project: str
    total: int = 0               # conversations and lines, each once
    conversations: int = 0
    days: list[ActivityDay] = []     # every day with a row, counted from the same rows
    rows: list[ProjectWorkRow] = []
    next_before: Optional[str] = None    # pass as `before` for the next page; None at the end
    working: list[ProjectWorking] = []     # newest prompt first; Claude Code and Codex only, first page only
    resume: Optional[ProjectWorkRow] = None      # the newest conversation that can be reopened on this computer
    proposed: list[ProjectConversationRow] = []
    partial: bool = False


class ProjectCreate(CamelModel):
    name: str
    description: str = ""
    via: Optional[str] = None    # `cli` from the person's own shell (`cicada projects new`); the app sends none
    # New project's attached pages (owner 2026-11-04): ids or names of pages already in memory, of any kind — a
    # repository becomes one of the project's repositories (ruling 53), every other page a hand tie. All or nothing.
    pages: list[str] = []


class ProjectAccept(CamelModel):
    name: Optional[str] = None   # a provider grouping is named on accept


class ProjectPatch(CamelModel):
    name: Optional[str] = None
    description: Optional[str] = None
    finished: Optional[bool] = None


class ConversationTie(CamelModel):
    episode: str
    remove: bool = False
    undo: bool = False    # g141-13: take the person's own untie back, as it was before


class PageTie(CamelModel):
    """"Add" (a page id) or "Not part of it" (``remove``) on "Pages in this project"."""
    entity: str
    remove: bool = False
    undo: bool = False    # g141-13: take the person's own "Take out" back, as it was before


class InfluenceCreate(CamelModel):
    url: Optional[str] = None
    what: Optional[str] = None
    entity: Optional[str] = None
    how: Optional[str] = None
    note: Optional[str] = None


class InfluenceWithdraw(CamelModel):
    claim_id: Optional[str] = None
    page: Optional[str] = None
    ref: Optional[str] = None
    predicate: Optional[str] = None


class ProjectOwnershipResponse(CamelModel):
    id: str
    action: str
    mine: bool = False
    claim_id: Optional[str] = None
    page: Optional[str] = None
    episode_id: Optional[str] = None
    retyped: bool = False   # ruling 56: Remove gave the page back as what it was, so it has no project view now


ProjectTimeline.model_rebuild()


# G141 PJ-3b (§5.3) — the person's writes from the Projects page. Every day on
# the wire is `YYYY-MM-DD` (R-PJ6: nothing relative is stored or sent).


class MilestoneCreate(CamelModel):
    name: str
    target: Optional[str] = None


class MilestonePatch(CamelModel):
    target: Optional[str] = None
    status: Optional[str] = None
    on: Optional[str] = None
    name: Optional[str] = None


class HappeningCreate(CamelModel):
    text: str
    status: str = "done"          # done | ongoing
    when: Optional[str] = None    # the date chip, YYYY-MM-DD


class ThreadSettle(CamelModel):
    status: str                   # done | ongoing | dropped
    on: Optional[str] = None


class WithdrawRequest(CamelModel):
    claim_id: str


class ProjectWriteResponse(CamelModel):
    action: str
    claim_id: Optional[str] = None
    day: Optional[str] = None
    date_basis: Optional[str] = None
    episode_id: Optional[str] = None
    claims: list[ClaimModel] = []


# --- G150: a project's backlog (routers/backlog.py) ----------------------------


class BacklogLink(CamelModel):
    kind: str                      # pr | commit | url | doc | entity
    ref: str


class BacklogNoteModel(CamelModel):
    """One signed note (R-B4). `by` is the author id, `byLabel` the heading's
    words. `authorModel`/`authorEffort` are the turn's model and effort for a
    harness note once round 4's C3 join is called in `routers/backlog._note`
    (R-B6) — null until then, never self-reported."""
    day: str
    text: str
    by: str
    by_kind: str
    by_provider: Optional[str] = None
    by_label: str
    at: Optional[str] = None
    session: Optional[str] = None
    author_model: Optional[str] = None
    author_effort: Optional[str] = None


class BacklogItemSummary(CamelModel):
    id: str
    project: str
    title: str
    status: str                    # open | doing | done | dropped
    triage: Optional[str] = None   # apply | research | decide
    paid: bool = False
    created: str
    updated: str
    added_by: str
    added_by_kind: str
    added_by_label: str
    note_count: int = 0
    last_note_day: Optional[str] = None   # the machine zone's day (tzName) — never a relative word
    last_note_by: Optional[str] = None
    order: Optional[int] = None


class BacklogItemModel(BacklogItemSummary):
    description: str = ""
    notes: list[BacklogNoteModel] = []
    links: list[BacklogLink] = []
    session: Optional[str] = None
    path: str = ""


class BacklogListResponse(CamelModel):
    project: str
    project_name: str
    prefix: str
    counts: dict[str, int]
    items: list[BacklogItemSummary]
    tz_name: str


class BacklogItemCreate(CamelModel):
    title: str
    description: str = ""
    triage: Optional[str] = None
    paid: bool = False


class BacklogNoteCreate(CamelModel):
    note: str = ""
    status: Optional[str] = None


class BacklogItemPatch(CamelModel):
    title: Optional[str] = None
    status: Optional[str] = None
    triage: Optional[str] = None   # "" clears it
    paid: Optional[bool] = None
    links: Optional[list[BacklogLink]] = None


class BacklogImportRequest(CamelModel):
    markdown: str
    prefix: str = "G"


class BacklogImportResponse(CamelModel):
    created: list[str]
    skipped: list[str]
    failed: list[str] = []


class TransclusionPayload(CamelModel):
    """Resolved ``![[…]]`` embed. ``resolved=False`` → render a soft "not found".

    ``kind`` is ``entity`` | ``facet`` | ``claim``. For an entity/facet, ``summary``
    is the generated one-liner; ``claims`` carries the facet/claim slice (``[]``
    for a bare entity).
    """

    kind: str = "entity"
    ref: str = ""
    title: str = ""
    summary: str = ""
    claims: list[ClaimModel] = []
    resolved: bool = False


# --- Graph ---


class GraphNode(CamelModel):
    id: str
    name: str
    # Plain str (not EntityType) so later waves can emit node types beyond the
    # closed entity set (e.g. hub markers) without a schema break.
    type: str
    status: EntityStatus
    confidence: float
    tags: list[str] = []
    # Server-computed render flags (camelCase on the wire via to_camel). All
    # additive + defaulted so old clients ignore them.
    degree: int = 0
    is_hub: bool = False
    has_pending: bool = False
    member_count: int = 0
    hub_kind: Optional[str] = None  # "type" | "tag" | None
    hub_id: Optional[str] = None    # member node -> its hub id, enables hub gravity
    # M5b claim-layer overlay fields (all additive/optional — old graph
    # consumers ignore them; the d3 graph lights up only when present). See
    # d2-companion-showcase.md §2: observer badges, context-colored facet
    # sub-nodes (isFacet/parentId/context). ``observers``/``contexts`` are the
    # distinct wire-strings asserting claims about this subject.
    observers: list[str] = []
    contexts: list[str] = []
    is_facet: bool = False
    parent_id: Optional[str] = None
    context: Optional[str] = None
    # Sync-engine fields (additive): a short body-derived preview and a
    # content fingerprint so the companion app can detect per-node changes
    # without diffing full entity bodies.
    summary: Optional[str] = None
    content_hash: str = ""
    # G59: does this entity have a *cached* logo right now? Filled from the
    # on-disk logo index only — `GET /graph` never fetches. Folded into
    # `content_hash` below so the app's delta repaints the node when a logo
    # lands (e.g. after a Sleep warm-up).
    has_logo: bool = False
    # G66: the entity's decay class, resolved server-side from frontmatter
    # (explicit key, else legacy type inference). Additive + defaulted, and
    # folded into `content_hash` below — the `has_logo` precedent — so the
    # companion app's delta repaints the node when the class changes.
    decay_class: DecayClass = DecayClass.active
    # G117 — set from the entity's own `owner: true` frontmatter
    # (`owner_identity.ensure_owner_entity`). Additive/optional: an older
    # client ignores it; the app renders "Name (you)" when true.
    is_owner: bool = False
    # G136 S6 — the page's `aliases:` (≤ 8, `graph_builder.node_aliases`), for the
    # app's instant search tier. Shipped after measuring the payload (plan
    # R-SU23; the number is on the G136 row). Additive/defaulted.
    aliases: list[str] = []
    # C11 (G146) — the page's resolved picture and its rung, and the day it was last mentioned (F-12's ages and
    # Clusters' recency order, plan R-PE13). Additive. `picture`/`pictureSource` are OMITTED when there is none: this is
    # the app's largest snapshot and most pages have no picture, so an absent one costs nothing (R-PE5).
    picture: Optional[str] = None
    picture_source: Optional[str] = None
    last_referenced: Optional[str] = None
    # Owner ruling 2026-10-20 — a page only an import made (a saved link, video or playlist item) that the person has
    # not mentioned yet (`quiet_pages`): drawn dimmed, never asked about. Derived on every read, never stored; OMITTED
    # when false, like an absent picture, so the largest snapshot pays only for the quiet few.
    quiet: bool = False
    # G227 (owner 2026-10-29) — when another page shares this page's title, a short qualifier and the name to show,
    # "<name> (<qualifier>)" (`same_name`): derived on every read, never stored; OMITTED when the title is its own, so
    # the largest snapshot pays only for the few that collide.
    qualifier: Optional[str] = None
    display_name: Optional[str] = None
    # ROR-135 (owner 2026-11-06) — the graph's hover card names a book's author beside its cover and title. Only a
    # book page (``media.kind: book``) has one: its ``book.authors`` joined, capped. Derived on every read, never
    # stored; OMITTED when there is none, so the largest snapshot pays only for the books.
    byline: Optional[str] = None
    # ROR-138 (`media_kinds`) — a media page's kind (book, article, video, picture, … feed) and the origin that brought
    # it in, for Clusters' split of Media and its small provenance mark. Derived on every read; OMITTED on every other
    # page (and when absent), like an absent picture, so the largest snapshot pays only for its media pages.
    media_kind: Optional[str] = None
    origin: Optional[str] = None
    media_channel: Optional[str] = None

    @model_serializer(mode="wrap")
    def _omit_absent_picture(self, handler) -> dict[str, Any]:
        data = handler(self)
        if isinstance(data, dict):
            for key in ("picture", "pictureSource", "picture_source", "qualifier", "displayName", "display_name",
                        "byline", "mediaKind", "media_kind", "origin", "mediaChannel", "media_channel"):
                if key in data and data[key] is None:
                    del data[key]
            if data.get("quiet") is False:
                del data["quiet"]
        return data


class GraphLink(CamelModel):
    source: str
    target: str
    label: str
    # M5b: context-colored edges + click-through to a claim (additive/optional).
    context: Optional[str] = None
    claim_id: Optional[str] = None
    # G61 S3-a: "source" marks a read-time edge from a source's `entity:` link — a source is where to look a fact up,
    # not a relationship, so a client that lists a page's relationships skips it. Omitted (null) for every other edge.
    kind: Optional[str] = None


class GraphBubbleFolder(CamelModel):
    """A folder of a list (a playlist, a bookmark folder): a ring inside its list's bubble, never a bubble of its own."""
    key: str
    name: str
    members: list[str] = []


class GraphBubble(CamelModel):
    """One list of saved things drawn as one bubble (owner 2026-11-25, ``graph_bubbles``). ``members`` are the pages
    folded inside it, newest first; they stay nodes of the graph (every other reader sees them), and only the graph's
    canvas folds them. ``outside`` are its pages that earned a place in the person's record: drawn as before, joined to
    the bubble. ``pageId`` is the list's own page when it has one."""
    id: str
    key: str
    name: str
    site: Optional[str] = None
    mark: Optional[str] = None
    kind_noun: str = "pages"
    count: int = 0
    page_id: Optional[str] = None
    members: list[str] = []
    folders: list[GraphBubbleFolder] = []
    outside: list[str] = []


class GraphResponse(CamelModel):
    nodes: list[GraphNode]
    links: list[GraphLink]
    # M5b: distinct observer roster across the graph, so the observer filter bar
    # can populate its segments without a second call. Additive/optional.
    observers: list[str] = []
    # G246 (ruling 81): how many saved posts are drawn as a row under their list instead of as a node. 0 until the
    # posts-as-rows switch is on (and with ``include_posts``), so the app shows nothing; Home says the number in one line.
    hidden_posts: int = 0
    # Owner 2026-11-25: one bubble per list of saved things (``graph_bubbles``). Additive: an older client ignores it.
    bubbles: list[GraphBubble] = []


# --- Search ---


class SearchHit(CamelModel):
    """One ``GET /search`` row (G136, round-3 design §3.9).

    The first seven fields are the pre-G136 shape and stay required-compatible
    (``GraphSearchHit`` decodes them). Everything after is additive and
    optional. Per ``kind``:

    - ``entity`` / ``media``: ``id`` is the entity id; ``type``/``status``/
      ``confidence`` are the page's; ``subtitle`` is the alias that matched
      (entity), or the authors / site (media).
    - ``claim``: ``id`` is the claim id and ``name`` its text; ``subject_id``
      is the page it lives on, and ``type``/``status`` are that page's;
      ``valid_to``/``superseded_by`` set means history ("was X until …").
    - ``episode``: ``id`` is the episode (evidence doc) id and ``name`` its
      title; ``start``/``end``/``hash`` are a span into the evidence text
      (G118) around the best passage, and ``evidence_kind`` is its speaker;
      ``site`` is a saved link's site key (``reading_hosts.mark_key``, review
      of #372), so its row wears the site's own mark, never the browser's.
    - ``inbox``: ``id`` is the inbox item id, ``name`` the question it is
      served as, ``type`` the item's kind, ``subject_id`` its entity.

    ``matched_field`` is ``name | alias | keyword | body | claim | semantic``
    — why this row is here. ``snippet_offsets`` are ``[start, end]`` code-point
    (Unicode scalar) ranges into ``snippet`` to bold. ``score`` orders rows
    within one response and is not comparable across modes.
    """

    id: str
    name: str
    type: str
    status: str
    confidence: float
    score: float = 0.0
    snippet: str = ""
    kind: str = "entity"
    subtitle: str | None = None
    snippet_offsets: list[list[int]] = Field(default_factory=list)
    matched_field: str | None = None
    subject_id: str | None = None
    episode_id: str | None = None
    conversation_id: str | None = None
    harness: str | None = None
    origin: str | None = None
    site: str | None = None
    timestamp: str | None = None
    start: int | None = None
    end: int | None = None
    hash: str | None = None
    evidence_kind: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    superseded_by: str | None = None
    # Ruling 105 amended (2026-12-21) — a current claim silence kept (`claims.unsure_note`): the day it did.
    unsure: str | None = None
    # G141 — an event claim hit keeps its status, day and closure metadata.
    event_status: str | None = None
    event_day: str | None = None
    # Vision item 3 (2026-10-28) — an ``image`` hit (asked for with ``kinds=image``, hybrid only): ``id`` is the
    # picture's key, ``name`` its title, ``type`` ``image``; ``thumbnail`` is the API path that serves the picture and
    # ``image_source`` where it came from (``look | capture | preview | still | frame | photo``); ``subject_id`` is its page and
    # ``episode_id`` the watched day it came from, when it has one; ``score`` is its lift over the query's mean
    # cosine across every picture (``image_index``), comparable between image hits only.
    thumbnail: str | None = None
    image_source: str | None = None
    # Meaning index 2 (2026-10-28) — a ``file`` hit (``kinds=file``: the words of a recording or video the person
    # added) and an ``image`` hit of ``image_source: frame`` (or ``photo``, with no time) carry the added file's id and where in it: ``at_seconds``
    # (and, for words, ``end_seconds``). A ``file`` hit's ``snippet`` is the recording's words, never the person's.
    file_id: str | None = None
    at_seconds: float | None = None
    end_seconds: float | None = None
    # G227 (owner 2026-10-29) — an ``entity`` / ``media`` hit whose title another page shares: the short qualifier and
    # the name to show, "<name> (<qualifier>)" (`same_name`). Additive; None for a title of its own.
    qualifier: str | None = None
    display_name: str | None = None


class SearchResponse(CamelModel):
    """``totals`` is the exact number of documents per kind that match the
    query LEXICALLY (every token a word-start prefix) — the one countable set,
    so "Show all N" is never a guess. A hybrid response may also carry
    semantic-only neighbours (``matched_field: semantic``), which are ranked,
    not counted. ``mode`` is what actually ran: ``lexical`` when hybrid was
    asked for but no vector index answered. ``index_state`` is
    ``ready | stale | building | unavailable`` (``search_index.ensure_fresh``);
    while it is not ready/stale, only entities and media are served, from the
    frontmatter cache."""

    results: list[SearchHit]
    totals: dict[str, int] = Field(default_factory=dict)
    mode: str = "hybrid"
    index_state: str = "ready"
    #: G259: the one hit that answers the query, when the server can say: a saved thing the person asked for ("a post
    #: I saved about …"). ``{kind, id}`` of a hit in ``results``; absent otherwise (the palette's own top hit stands).
    top: dict[str, str] | None = None


# --- Ask (auditable NL synthesis over memory) ---


class AskRequest(CamelModel):
    query: str
    top_k: int = Field(default=6, ge=1, le=50)
    # The conversations' own words behind the claims shown (`ask_sources`); False for a caller that may not see the
    # person's verbatim words — a remote connector without `sources` (G135 R-R22).
    source_words: bool = True
    # 2026-12-22 (ruling 120) — the caller shows an open question under the answer (`AskResponse.question`); off, so an
    # agent's reply is what it was. `skip_questions`: the ids this conversation has shown already.
    with_question: bool = False
    skip_questions: list[str] = Field(default_factory=list, max_length=200)


class AskCitation(CamelModel):
    entity_id: str
    entity_name: str
    # G227 — when another page shares the title: the qualifier and the name to show. Additive; None otherwise.
    qualifier: Optional[str] = None
    display_name: Optional[str] = None
    file_path: str
    snippet: str
    # The conversations this answer was grounded in (at most `ask_service.MAX_CITED_EPISODES`), and how many more
    # the page has (2026-10-18: a hub page's citation listed every conversation that ever touched it).
    source_episodes: list[str] = []
    source_episodes_more: int = 0
    # G118 slice 2 (R-PB12) — set when the retrieval hit was a claim: the
    # claim and the spans behind it, read from the page (the source of truth),
    # raw as stored; freshness is `/episodes/{id}/span`'s job. Additive.
    claim_id: Optional[str] = None
    evidence: list[EvidenceModel] = []
    # 2026-12-21 (ruling 116) — the spans whose own words support THIS answer, best first (`ask_support`); empty when
    # none does. `evidence` is the claim nearest the question, so only these may be quoted under an answer. Additive.
    support: list[EvidenceModel] = []
    # The day each conversation above was said, by its id (ruling 34, `ask_sources.said_day`), for the days a client shows
    # beside the page: the id carries another day for a capture from before the ruling or another zone. Additive.
    episode_days: dict[str, str] = Field(default_factory=dict)


class AskConversation(CamelModel):
    """A conversation no page cites whose words the answer used (Ask's search leg, 2026-10-19)."""

    episode_id: str
    title: str = ""
    day: str = ""
    # 2026-12-21 (ruling 116) — its own sentences that support this answer, best first; as `AskCitation.support`. Additive.
    support: list[EvidenceModel] = []


class AskQuestion(CamelModel):
    """The open question that belongs under an answer (ruling 120, `ask_question`): its inbox id and the `gaps` lines
    that say the same thing, left out while it shows."""

    id: str
    gaps: list[str] = []


class AskResponse(CamelModel):
    answer: str
    confidence: float
    citations: list[AskCitation] = []
    # The flagship gap-analysis field: explicit "what I could not answer".
    gaps: list[str] = []
    used_entities: list[str] = []
    # Additive (2026-10-19): the OTHER CONVERSATIONS the answer used — found by the question's words, cited by no page.
    conversations: list[AskConversation] = []
    # Additive (2026-11-06, G148): why the engine did not write this answer, one of ``ask_failure.CODES`` (the sentence
    # is in ``answer``), and the vendor's own reset time when it gave one (unix seconds). Both absent on an answer.
    failure: Optional[str] = None
    resets_at: Optional[int] = None
    # Additive (2026-12-22, ruling 120): only for a request `with_question`; None when no open question is about this.
    question: Optional[AskQuestion] = None


# --- Entity context (progressive disclosure) ---


class ContextNeighbor(CamelModel):
    id: str
    name: str
    type: str
    confidence: float
    summary: str
    via: str  # "leann" | "related" | "wikilink"
    score: Optional[float] = None


class ContextEpisodeExcerpt(CamelModel):
    episode_id: str
    timestamp: str
    excerpt: str


class EntityRawResponse(CamelModel):
    """F4 — ``GET /entities/{id}/raw``: the page file verbatim."""

    id: str
    raw_markdown: str


class OlderFactsResponse(CamelModel):
    """``GET /entities/{id}/facts/older``: a part of the facts kept beside a very long page, newest first."""

    id: str
    total: int
    facts: list[str] = []


class EntityContextResponse(CamelModel):
    id: str
    name: str
    type: str
    status: str
    confidence: float
    markdown_content: str
    hubs: list[str] = []
    neighbors: list[ContextNeighbor] = []
    episodes: list[ContextEpisodeExcerpt] = []
    next_hops: list[str] = []


# --- Nudge ---


class NudgeResponse(CamelModel):
    id: str
    entity_name: str
    entity_id: str
    type: NudgeType
    short_description: str
    full_context: str
    options: Optional[list[str]] = None
    created_date: str


class NudgeResolveRequest(CamelModel):
    action: str
    answer: Optional[str] = None


# --- Clarification ---


class ClarificationResponse(CamelModel):
    id: str
    entity_mention: str
    uncertainty_type: str
    source_context: str
    suggested_classification: Optional[str] = None
    suggested_confidence: Optional[float] = None
    created_date: str


class ClarificationResolveRequest(CamelModel):
    action: str
    answer: Optional[str] = None
    merge_target: Optional[str] = None


# --- Unified Inbox ---


class InboxKind(str, Enum):
    decay = "decay"
    conflict = "conflict"
    clarification = "clarification"
    merge_suggestion = "merge_suggestion"
    # G113 slice 3: Sleep has written these two kinds for months
    # (`inbox_generator.py`'s `divergence_nudge`/`normalization_audit`
    # branches) but `InboxKind` lacked them, so `_item_from_file` raised and
    # `load_inbox` silently dropped every such item — the user never saw the
    # question and could never answer it.
    divergence = "divergence"
    normalization = "normalization"
    # G129 slice 2: a bookmark that left the browser — keep it, or archive
    # the media entity it named. The proposal comes from the browser's own
    # diff, never from the extractor, so it carries no recommendation and its
    # verdict is always `neutral` (see `inbox_service._verdict`).
    removal = "removal"
    # G141 PJ-6: "how did it go?" on a quiet thread or an overdue milestone —
    # engine-free, question synthesised at read (like decay).
    followup = "followup"
    # G198: an agent's edit of a page's words or aliases, waiting for the person (the agent is not on their list of
    # agents that edit pages directly). `apply` writes it under the agent and the person; `dismiss` leaves the page.
    page_edit = "page_edit"
    # G205: an agent asks the person for something only they can do (today: sign in to a site in their own browser
    # so it can read a page). Machine-wide outside the bank (`agent_requests`), served here above the questions,
    # resolved only by the person's tap (`done` | `dismiss`), never in a conversation.
    agent_request = "agent_request"
    # G260 S6: Sleep suggests groups for his saves (`group_suggest`, outside the bank); one card above the questions, the
    # person's alone: `look` opens the sheet, `dismiss` closes it. Making the groups is `POST /saved/groups/suggestion/accept`.
    group_suggestion = "group_suggestion"
    group_question = "group_question"
    # G235: the one review of what may be sensitive, one row per conversation. The person's alone (`sensitive_flags`).
    sensitive = "sensitive"
    # G251: read the person's chat with someone while it's relevant? One per (source, page), the person's alone, in the
    # app (`chat_follow`): `yes` | `not_now` | `never`.
    chat_follow = "chat_follow"
    # Owner 2026-12-01: an agent's question to the person with options, a recommendation and an expiry (`decisions`),
    # served above every other question; answered in the app or relayed by any connected agent.
    decision = "decision"


class RequiredInput(str, Enum):
    none = "none"
    choice = "choice"
    freetext = "freetext"
    merge = "merge"


class InboxOption(CamelModel):
    """One answerable option on an inbox question (AskUserQuestion shape).

    ``age_days`` is derived at read time from ``last_referenced`` (falling back
    to ``observed_at``) — it is never persisted into the item file. G115 Phase 1:
    ``recommended`` marks the ONE option Sleep proposed (the key the G113
    ``_verdict`` scores ``agreed``); ``verdict`` is what picking this option
    would be graded as (``agreed``/``overruled``/``neutral``) — on the wire for
    agents and tests, never rendered as copy. Both are derived at read.
    """

    key: str
    label: str
    description: Optional[str] = None
    claim_id: Optional[str] = None
    # G227 (additive): a same-title question's option names one page — its id, its plain name and its qualifier, so
    # the app draws the name with the qualifier as a tag; ``label`` keeps "<name> (<qualifier>)" for every other reader.
    page_id: Optional[str] = None
    page_name: Optional[str] = None
    qualifier: Optional[str] = None
    observed_at: Optional[str] = None
    last_referenced: Optional[str] = None
    age_days: Optional[int] = None
    recommended: bool = False
    verdict: Optional[str] = None


class InboxCause(CamelModel):
    """Why this item exists — the conversation and sentence that raised it (G97).

    Resolved at read by ``inbox_context`` through three tiers (``tier``: the
    item's own ``source_episode`` → the freshest option claim's episode → the
    subject page's last ``source_episodes`` entry → ``none``). ``excerpt`` is a
    ±240-char window of the episode body around the mention, ``mention_offsets``
    are ``[start, end]`` pairs INTO THE EXCERPT, ``start``/``end`` are the
    mention's absolute offsets into the episode body (what
    ``GET /episodes/{id}/span`` takes). Nothing here is stored: a rewritten
    episode changes the excerpt on the next read instead of mis-highlighting.
    ``span_kind`` is ``derived`` (found by name at read) or ``asserted`` (a G118
    evidence span on the claim). Tier ``none`` serves the literal
    ``[ no source recorded ]`` — a card is never hidden for lacking a cause.
    """

    episode_id: Optional[str] = None
    timestamp: Optional[str] = None
    conversation_id: Optional[str] = None
    harness: Optional[str] = None
    origin: Optional[str] = None
    conversation_title: Optional[str] = None
    excerpt: str = ""
    mention_offsets: list[list[int]] = []
    start: Optional[int] = None
    end: Optional[int] = None
    tier: str = "none"
    span_kind: str = "derived"
    #: Owner 2026-11-24 — a conversation as its turns. ``turns`` is non-empty only when the excerpt is one: the
    #: excerpt is then whole turns (a long one cut at a sentence, ``cut_before`` / ``cut_after`` on the turn), and
    #: ``mention_offsets`` / each turn's offsets index it. ``source`` and ``correspondent`` are the episode's own, for
    #: naming the other side the way the Reader does. Empty / null from a backend before this, and for a note.
    turns: list["InboxCauseTurn"] = []
    #: More words come before / after the excerpt in the source (a plain excerpt is cut at a sentence, never mid-word).
    cut_before: bool = False
    cut_after: bool = False
    source: Optional[str] = None
    correspondent: Optional[str] = None
    #: What the Reader's rows read from the document to say who spoke (``EpisodeText.relay`` / ``.meeting``): a relayed
    #: person's turn is "relayed by <app>", a meeting names every run. Null for any other conversation and for a note.
    relay: Optional["EpisodeRelay"] = None
    meeting: Optional["EpisodeMeeting"] = None
    #: The mention's own place in the episode's text, ``[start, end]`` in code points — what "Show in conversation"
    #: lands on. Null with no mention. (``start`` is the excerpt's own origin and is null for a conversation.)
    focus: Optional[list[int]] = None


class InboxCauseTurn(CamelModel):
    """One turn of a conversation excerpt (`evidence_window.Turn`): ``EpisodeTurn``'s shape, with offsets into the
    cause's ``excerpt`` and the two cuts."""

    index: int
    start: int
    content_start: int
    end: int
    role: str = "user"
    marker: Optional[str] = None
    speaker: Optional[str] = None
    ts: Optional[str] = None
    speaker_kind: Optional[str] = None
    cut_before: bool = False
    cut_after: bool = False


InboxCause.model_rebuild()


class InboxCheckTarget(CamelModel):
    """One place an inbox item's fact could be checked (G61 phase 2 S2). ``access``
    is the EFFECTIVE value (stated, else inferred — ``fact_sources.effective_access``);
    ``own_session_only`` marks a host Cicada never reads itself, which an agent may
    only open in the person's already-open session (D-AC2)."""

    ref: str
    kind: str
    access: str
    added_by: str
    predicate_matched: bool = False
    accepted: bool = False
    rungs: list[str] = []
    own_session_only: bool = False
    verified: bool = False
    entity: Optional[str] = None   # G61 S3: the page that knows more about this source (raw `entity:`)


class InboxCheckFinding(CamelModel):
    """What an agent reported after looking at a source for this item (G61 S3, shadow: a finding settles nothing, holds
    nothing and reorders nothing). ``quote`` is the page's words as the agent reported them — served where the item's
    Cause is, never to a remote connection without ``sources``. ``checker`` is the harness label, never a model."""

    at: str
    checker: str
    checker_kind: str = "agent"     # agent | remote
    host: str = ""
    ref: Optional[str] = None       # the source that was looked at, as listed
    outcome: str                    # supports | proposes | unclear | contradicts_all
    option_key: Optional[str] = None
    proposed_value: Optional[str] = None
    quote: Optional[str] = None


class InboxCheck(CamelModel):
    """Which rung could answer an item — derived at read by ``source_check``,
    never stored (G61 phase 2 S2, plan R-AC34/R-AC40). Nothing acts on it yet."""

    state: str                  # checkable | needs_source | inform_only | never
    reason: str
    locus: str = "unknown"      # world | artifact | person | unknown
    targets: list[InboxCheckTarget] = []
    rungs: list[str] = []       # fetch | agent | agent_local
    settle_eligible: bool = False


class InboxSubject(CamelModel):
    """The quick review's context for a decay or fold card (owner 2026-10-19): what the page is and how often it was
    said, so the person decides without opening it. Derived at read from the subject page, engine-free, never stored."""

    summary: Optional[str] = None      # the page's lead sentence, clipped
    conversations: int = 0             # distinct dated conversations in its ``source_episodes`` (decay_policy's count)
    last_said: Optional[str] = None    # the latest day among them (``decay_policy.latest_said``)


class InboxFold(CamelModel):
    """A predicate fold in words: the label as said, the predicate it was folded onto, and what the fold covers."""

    raw: str
    canonical: str
    claims: int = 0                    # claims the question covers (the opener + ``covered_claims``)
    pages: int = 0                     # distinct pages among them
    example: Optional[str] = None      # the anchor claim's sentence, clipped


class WhereToCheckRow(CamelModel):
    """One waiting link of a where-to-check item (G61, owner 2026-10-22)."""

    id: str
    page: str
    page_name: str = ""
    page_type: str = ""
    ref: str
    predicate: str = ""
    link_kind: str = "website"
    label: str = ""
    added_by: str = ""
    # `{episode, start, end, kind?}` (a span into the person's or an agent's words) or `{page: true}`.
    evidence: Optional[dict] = None


class SensitiveRow(CamelModel):
    """One conversation of the sensitive review (G235): where and what kind. Never the words."""

    id: str
    episode: str
    title: str = ""
    day: str = ""
    kinds: list[str] = Field(default_factory=list)
    # The engines that read something here, in the person's words; which kinds were held back, and from whom (ruling 60);
    # read before this check existed.
    read_by: list[str] = Field(default_factory=list)
    held_kinds: list[str] = Field(default_factory=list)
    held_from: list[str] = Field(default_factory=list)
    earlier: bool = False


class AgentRequestNotification(CamelModel):
    """G205: what the app posts as a Mac notification — ids and the agent's own words, never episode text."""

    id: str
    title: str
    body: str
    open_url: Optional[str] = None


class AgentRequestInfo(CamelModel):
    """G205: who is asking (a catalog way id, its name, its umbrella and logo slug for the tile) and for what."""

    kind: str
    agent: str
    agent_name: str
    umbrella: Optional[str] = None
    logo: Optional[str] = None
    site: Optional[str] = None
    reason: Optional[str] = None
    created_at: Optional[str] = None
    notification: AgentRequestNotification


class InboxItem(CamelModel):
    # G61 S3 (shadow): what agents reported from a source for this item, newest first. Additive; nothing reads it to act.
    checks: list[InboxCheckFinding] = []
    last_checked_at: Optional[str] = None
    id: str
    kind: InboxKind
    required_input: RequiredInput
    status: str = "pending"
    priority: float = 0.0
    entity_id: str = ""
    entity_name: str = ""
    # G227 (owner 2026-10-29) — when the item's page, or a merge question's other page, shares its title with another
    # page: the name to show, "<name> (<qualifier>)" (`same_name`); and, for a question about a name several pages
    # share, every one of those pages' ids. Additive: None when the title is its own.
    entity_display_name: Optional[str] = None
    merge_target_display_name: Optional[str] = None
    same_title: Optional[list[str]] = None
    title: str
    body: str
    options: list[InboxOption] = []
    created_date: str = ""
    # G60 question object
    question: Optional[str] = None
    allow_other: bool = False
    allow_defer: bool = False
    predicate: Optional[str] = None
    hint: Optional[str] = None
    # G129 slice 2 — which sync_state channel (`chrome-bookmarks`/
    # `safari-bookmarks`) proposed this item, so the app's Deletions
    # subsection can filter `GET /inbox`'s result without a new endpoint.
    # Null for every other kind.
    channel: Optional[str] = None
    # G251 — a `chat_follow` question: which chat service it is about (`whatsapp` | `imessage` | `telegram`, the app
    # draws that service's logo) and the sentence behind its "?". Null for every other kind.
    chat_source: Optional[str] = None
    details: Optional[str] = None
    # The Yes button's own title: "Follow", or "Follow, they agreed" for Telegram, whose consent stays explicit in it.
    yes_label: Optional[str] = None
    remind_after: Optional[str] = None
    updated_date: Optional[str] = None
    # clarification/merge extras (only populated for those kinds)
    uncertainty_type: Optional[str] = None
    suggested_classification: Optional[str] = None
    suggested_confidence: Optional[float] = None
    merge_target_hint: Optional[str] = None
    # A clarification that asks for a person's name (``"name"``, `role_people`): the app draws a name field and
    # "I'd rather not say"; an older build sees its option and Other… and still answers it. Null otherwise.
    asks: Optional[str] = None
    # G61 "Where to check" (`asks: "sources"`, owner 2026-10-22): the links waiting, one row each — `{id, page,
    # pageName, pageType, ref, predicate, linkKind, label, addedBy, evidence?}` — answered one by one with
    # `row: <id>` on resolve, or all at once without it; `review` marks the ONE grouped review (a one-row item without
    # it is one Sleep may settle on the person's own words). Additive: an older build draws the yes/no options.
    rows: Optional[list[WhereToCheckRow]] = None
    review: bool = False
    # G235: a `sensitive` item's rows, and how many conversations hold something replaced before it was stored.
    sensitive_rows: Optional[list[SensitiveRow]] = None
    replaced: Optional[int] = None
    # G115 Phase 1 — all additive so an older app build still decodes.
    entity_type: Optional[str] = None
    source_episode: Optional[str] = None
    source_episode_timestamp: Optional[str] = None
    claim_id: Optional[str] = None
    cause: Optional[InboxCause] = None
    extractor_confidence: Optional[float] = None
    extractor_model: Optional[str] = None
    recommended_key: Optional[str] = None
    # G98: a conflict on a multi-valued predicate is shown, never asked.
    informational: bool = False
    # G61 phase 2 S2 (plan R-AC40): derived at read, never stored; additive —
    # the app's InboxItem decodes through explicit CodingKeys that do not list
    # it, so no VersionVector or decoder change is needed until a screen reads it.
    check: Optional[InboxCheck] = None
    # The quick review (owner 2026-10-19): decay and normalization only, derived at read; additive (an older app
    # build ignores both).
    subject: Optional[InboxSubject] = None
    # A merge question's other page, so the catch-up chat can say both pages side by side (derived at read, never stored).
    other_subject: Optional[InboxSubject] = None
    fold: Optional[InboxFold] = None
    # G205: set on an ``agent_request`` item only.
    request: Optional[AgentRequestInfo] = None
    # Vision item 10 / ruling 48 (1): the question as a person would ask it and its reason (`inbox_wording`), derived
    # at read and never stored — Home's rows, a page's questions strip and the catch-up chat say these. Additive: an
    # older app draws `question`/`title` as before.
    spoken_question: Optional[str] = None
    spoken_reason: Optional[str] = None
    # #501's same-person chains, at read (`inbox_catchup.groups`): when this duplicate question about people chains
    # with others (A~B, B~C) into one person, every member carries the chain's item ids in served order, its one
    # question ("Are A, B and C the same person?") and reason, and each pair's spoken names (`{id, a, b}`) so the app
    # asks it once and answers it pair by pair — never joined by the question itself (ruling 41). Additive.
    chain: Optional[list[str]] = None
    chain_question: Optional[str] = None
    chain_reason: Optional[str] = None
    chain_pairs: Optional[list[dict]] = None
    # Ruling 70 (2026-11-06): this question's place in the served list, 0 first, set by `GET /inbox` after the agent
    # requests are placed above the questions. The order is derived at read (`question_order`) and carries no magnitude;
    # a client that has it for EVERY item sorts by it, else by `priority` then newest (an older server). Additive.
    order_index: Optional[int] = None
    # 2026-11-24 (owner): who asked, for the one quiet line on the card ("Asked 13 days ago by Sleep's duplicate check"),
    # derived at read from what the question itself stamped (`question_origin`), never stored. `{step, how, by, agent}`;
    # the day is `created_date`. Null when the record says nothing: the card then says only when. Additive.
    asked_by: Optional[dict] = None
    # Owner 2026-12-01: a `decision` item's own record (`decisions.wire`): the asker, why, when it ends, its state.
    decision: Optional[dict] = None
    # Ruling 83 (2026-11-26): a which-one question about one conversation of a held name names it — the conversations a pick files
    # (`which_one_file.scope_episodes`); the card shows that conversation's turn. Additive: null on every other question.
    scope_episodes: Optional[list[str]] = None


class CatchupTurnRequest(CamelModel):
    """``POST /inbox/catchup/turn`` — one turn of the in-app catch-up chat (ruling 48 (8)). ``message`` is what the
    person just typed about ``item_id``; ``history`` the chat so far (``who``: ``you`` | ``cicada``); ``upcoming`` the
    ids the app would ask next, so a reply may move to a related one. Nothing is written by this call."""

    item_id: str
    message: str
    history: list[dict] = []
    upcoming: list[str] = []


class CatchupRecordRequest(CamelModel):
    """``POST /inbox/catchup/record`` — the chat so far, kept as ONE episode per catch-up session (source-keyed, so a
    later post updates it in place): the person's turns as their own words, Cicada's as its own."""

    session_id: str
    turns: list[dict] = []


class InboxResolveRequest(CamelModel):
    action: str
    answer: Optional[str] = None
    # G60: the stable key of the chosen option ("a", "b", "both", "neither").
    # ``answer`` stays the free-text channel; both may be sent together when the
    # user picks "neither" AND types what is actually true.
    option_key: Optional[str] = None
    # G60 defer: how far out to push `remind_after` (default: settings).
    remind_days: Optional[int] = None
    merge_target: Optional[str] = None
    # #1 merge direction: the id/name the user wants to KEEP as the canonical
    # survivor. When absent (or equal to ``merge_target``), the legacy behavior
    # holds — the clarified mention is absorbed INTO the existing ``merge_target``.
    # When it names the cleaner mention instead, the surviving file is renamed to
    # the survivor's slug so a merge can go either direction.
    merge_survivor: Optional[str] = None
    # Owner, 2026-10-14: what the person said in conversation that answered the question (asked or not), as the
    # AGENT relays it — never verified as their verbatim words. Kept as a small episode marked relayed (the agent's
    # text, `relayed_by` + `session_id`) and cited as the answer's evidence; never sent by a remote connection
    # (R-R22); dropped in a demo bank.
    quote: Optional[str] = None
    # Who relayed ``quote``: the harness (its ``Cicada-Author`` name) and the conversation it came from.
    relayed_by: Optional[str] = None
    session_id: Optional[str] = None
    # G198 review B1: "agent" when an agent's tool posted the answer (`cicada_resolve_inbox`, an edit's `resolves`).
    # The backend refuses such a caller an answer only the person gives (a proposed page edit). Defense in depth: the
    # tool refuses first; a process that skips the tool can write the bank's files anyway.
    via: Optional[str] = None
    # Phone parity slice 4: the paired phone that answered. Set by the route from the token that signed the request,
    # never read from a client (the route overwrites it on every call).
    device_id: Optional[str] = None
    # G61 "Where to check" (owner 2026-10-22): the one row of a where-to-check review this answer is about (its `id`);
    # absent, `yes`/`no` answers every row of the item.
    row: Optional[str] = None


class UnreadableQuestion(CamelModel):
    id: str
    reason: str


class UnreadableQuestions(CamelModel):
    """``GET /inbox/unreadable`` — the open questions whose file the inbox cannot show (`inbox_service.unreadable`)."""

    count: int
    items: list[UnreadableQuestion]


class SettledCheck(CamelModel):
    """``GET /inbox/settled`` — one question a web lookup or the person's own agent settled (owner ruling
    2026-10-16): the answer, the citation it rests on (``ref`` + ``quote``, on that claim only — never a tracked
    source) and who settled it. ``hasPage``: the subject has a page, so the citation can be promoted to a tracked
    source with the person's own add-source route."""

    id: str
    kind: str
    question: str = ""
    entity_id: str = ""
    entity_name: str = ""
    answer: str = ""
    predicate: str = ""
    ref: str = ""
    host: str = ""
    quote: str = ""
    settled_at: str = ""
    settled_by: str = ""
    settled_by_kind: str = ""
    scope: str = "public"
    claim_id: str = ""
    episode: str = ""
    held: bool = False
    has_page: bool = False
    #: Ruling 29: ``check`` (a web lookup or the person's agent) or ``sleep`` (Sleep answered it from the person's
    #: own words, or assumed it). ``rule`` is the enum that settled it, ``reason`` its words for the Inbox.
    group: str = "check"
    rule: str = ""
    reason: str = ""


class CheckCensus(CamelModel):
    """``GET /inbox/check-census`` — counts only (G61 phase 2 S2, plan R-AC41).
    Dict keys are enum values (``checkable``, ``checkable/settle_eligible``), not
    aliased."""

    total: int = 0
    deferred: int = 0
    by_state: dict[str, int] = {}
    by_reason: dict[str, int] = {}
    by_kind: dict[str, dict[str, int]] = {}
    by_locus: dict[str, int] = {}
    by_rung: dict[str, int] = {}
    targets_by_access: dict[str, int] = {}
    settle_eligible: int = 0
    checkable_share: float = 0.0


# --- Status aggregate (menu-bar / tamagotchi) ---


class SleepNotice(CamelModel):
    """A thing the Sleep page should say calmly that is not a failure (2026-11-26): today only a scheduled run the write
    window refused before it read anything (`sleep_catch_up.refusal`). Nothing was read, used or broken, so it is never
    in `error`. `text` is the one line the page shows; `detail` is the full sentence (its help and VoiceOver hint)."""
    kind: str
    text: str
    detail: str
    # When the next try is (an aware local ISO time), `None` once every try was spent.
    retry_at: Optional[str] = None
    tries: int = 0
    max_tries: int = 0
    gave_up: bool = False


class StatusSleep(CamelModel):
    status: str
    stage: int = 0
    total_stages: int = 5
    cycle_id: Optional[str] = None
    error: Optional[str] = None
    # A calm notice that is not an error (2026-11-26); absent while a run is live and when `error` is set.
    notice: Optional[SleepNotice] = None
    # G177 — Sleep holds the bank's pages right now (`sleep_cycle.is_writing`). The app's write controls key off
    # this, not `status`: a person-started drain is `running` for hours but accepts writes between its batches.
    writing: bool = False


class StatusInbox(CamelModel):
    total: int = 0
    by_kind: dict[str, int] = {}


class StatusEpisodes(CamelModel):
    unprocessed: int = 0
    last_ingested_at: Optional[str] = None
    #: What Sleep itself would read now (`sleep_debt.readable_count`: waiting, not parked, not index-only history per
    #: ruling 30) — the menu-bar badge's count (owner 2026-10-19). ``None`` from an older backend.
    readable: Optional[int] = None


class StatusGates(CamelModel):
    """G139 — the three outbound gates, booleans only (R-O21)."""
    connector_fetch: bool = True
    feed_fetch: bool = False
    logo_fetch: bool = True


class StatusSettingsEffective(CamelModel):
    """The four values Sleep's pace and page writing turn on — never a path, a key or a token."""
    agent_max_concurrency: int
    sleep_resolve_concurrency: int
    summary_synthesis_enabled: bool
    page_articles_enabled: bool


class StatusSettings(CamelModel):
    """Where each `CICADA_` setting came from, by NAME only (`api/settings_file.py`): the developer checkout's
    settings file (`file`, null when none was read) or the environment, and which names the file set but the
    environment replaced with a different value — so a value that is set but not in effect is visible. A name the
    environment carries with the file's own value (the plist's memory path, the app-spawned developer backend's copy
    of the whole file) counts as from the file."""
    file: Optional[str] = None
    from_file: list[str] = []
    from_environment: list[str] = []
    replaced_by_environment: list[str] = []
    effective: Optional[StatusSettingsEffective] = None


class StatusResponse(CamelModel):
    sleep: StatusSleep
    inbox: StatusInbox
    episodes: StatusEpisodes
    last_sleep_at: Optional[str] = None
    next_sleep_at: Optional[str] = None
    connections: Optional["StatusConnections"] = None
    # G139 — facts about this backend that name nothing: whether the usage
    # ledger records, the outbound gates, and which env switches are set (names).
    telemetry: Optional[str] = None
    gates: Optional[StatusGates] = None
    env_overrides: list[str] = []
    settings: Optional[StatusSettings] = None


# --- Health (liveness probe for installer / doctor) ---


class HealthResponse(CamelModel):
    """``GET /healthz``. Without a token (owner decision 3, 2026-10-16) only ``status``, ``version``, ``bankId`` and
    ``bankIds`` are filled — liveness and identity, never the memory's path or name; every other field is ``null``
    and needs the master or a device token (``auth.bearer_admits``)."""
    status: str = "ok"
    version: str
    entity_count: Optional[int] = None
    episode_count: Optional[int] = None
    # The *resolved* embedding mode after openai->local auto-degrade, so the
    # installer/doctor can confirm the offline path is actually active.
    embedding_mode: Optional[str] = None
    memory_path: Optional[str] = None
    # The raw *configured* root (Settings.memory_root / CICADA_MEMORY_PATH) —
    # the container of banks.yaml + banks/<name>/, distinct from memory_path
    # above (the *resolved active bank*). This is the single source of truth
    # a client should copy into a fresh `CICADA_MEMORY_PATH=...` MCP
    # registration: the app and any agent registered from this value are
    # guaranteed to resolve the same bank, because both apply
    # resolve_active_bank_path to the identical root (G88 follow-up — see
    # ConnectView.swift, which fetches this instead of re-deriving a root
    # from local heuristics that could disagree with whatever the backend
    # was actually started with).
    memory_root: Optional[str] = None
    # G181 phase 2 — the active bank's id and every bank's id in this root (banks.yaml), so a `cicada` command on
    # this machine or another compares identities, never filesystem paths (ruling 21a, amended 2026-10-16).
    # Ids only: no bank name is said to an unauthenticated caller.
    bank_id: Optional[str] = None
    bank_ids: list[str] = []
    # True when a vector index has been built (sqlite-vec, or a legacy LEANN sidecar); the name is kept for API readers.
    leann_present: Optional[bool] = None
    # The model the active bank's index records (else the one a build would use), and the
    # kind of its last unresolved embedding failure (``embedding_health.KINDS``) — enums
    # only, never a message, so doctor can say why search fell back to words.
    embedding_model: Optional[str] = None
    embedding_problem: Optional[str] = None


# --- Sleep ---


class SleepTriggerResponse(CamelModel):
    status: str
    message: str
    cycle_id: Optional[str] = None


class SleepCancelResponse(CamelModel):
    """``POST /sleep/cancel`` — cooperative-cancel request for whatever cycle
    is currently running.

    Mirrors ``SleepTriggerResponse``'s own "no 404/409, just an honest 200
    body" convention (see ``/sleep/trigger``'s ``already_running`` status):
    ``status`` is ``"cancelling"`` when a cycle was found running (idempotent
    — a second call while a cancel is already pending returns the same
    shape), or ``"not_running"`` when there was nothing to cancel. ``message``
    always states the cooperative contract plainly: this stops the cycle at
    its next safe point, not instantly, and nothing already captured is lost.
    """
    status: str
    message: str
    cycle_id: Optional[str] = None


class SleepDebtResponse(CamelModel):
    """How far behind Sleep is, right now — independent of whether a cycle
    is currently running (that's `stage`/`progress` on `SleepStatusResponse`).
    See `api/services/sleep_debt.py::SleepDebt` for the formula.
    """
    unprocessed_count: int
    oldest_unprocessed_age_hours: Optional[float] = None
    hours_since_last_cycle: Optional[float] = None
    has_run_before: bool
    volume_pct: int
    age_pct: int
    # None ONLY when the queue is empty AND Sleep has never run in this bank
    # — no baseline to call "rested". Every other state gets an honest
    # number (see `sleep_debt.rested_pct_from_components`).
    rested_pct: Optional[int] = None
    # Conversations parked after failing twice for their own reasons (Sleep page v5):
    # still waiting (they are in ``unprocessed_count``) but a run's freeze skips them.
    # ``readable_count`` is what a run would read now — every "reads all N" string uses it.
    parked_count: int = 0
    readable_count: Optional[int] = None


class SleepDrainStop(CamelModel):
    """Why a person-started run stopped before it read everything it froze.
    ``reason``: ``cancelled | plan_limit | engine | bank_switched | error | reserve | busy``.
    ``sentence`` is a plain sentence (the vendor's own for a plan limit) and
    ``resets_at`` the vendor's unix reset time when one was measured — never
    estimated (G107)."""
    reason: str
    sentence: Optional[str] = None
    resets_at: Optional[int] = None
    # Which limit a plan stop was (Sleep page v5): ``five_hour | seven_day | overage | unknown``.
    limit: Optional[str] = None


class SleepDrainStage(CamelModel):
    """One stage of the running batch. A stage carries a fill only when it counts
    something that finished (Read, Sort, Decide); Notice and File carry no number.
    A stage starts over each batch — ``batch_state.index`` says which one."""
    id: str
    unit: Optional[str] = None
    done: int = 0
    total: Optional[int] = None
    failed: int = 0
    state: str = "pending"


class SleepDrainBatchState(CamelModel):
    index: int
    of: int
    total: int
    read: int = 0
    reading: int = 0
    failed: int = 0


class SleepDrainOrigin(CamelModel):
    """Per source: ``frozen = filed + read + waiting + could_not_be_read + parked + skipped``
    at every step. ``read`` is read in the running batch and not yet filed."""
    frozen: int = 0
    filed: int = 0
    read: int = 0
    waiting: int = 0
    could_not_be_read: int = 0
    parked: int = 0
    skipped: int = 0
    new_since: int = 0


class SleepDrainOwnerPage(CamelModel):
    beliefs: int
    at_start: Optional[int] = None
    after_first_batch: Optional[int] = None


class SleepReserveWindow(CamelModel):
    window: str
    enforced: Optional[bool] = None
    reason: Optional[str] = None


class SleepReserve(CamelModel):
    """The reserve line ("Leave room in my plan") and which windows it can enforce.
    ``enforced`` is true only for a window the engine reported, false for one that
    should have been reported and was not, null before anything could tell."""
    pct: Optional[int] = None
    windows: list[SleepReserveWindow] = Field(default_factory=list)


class SleepDrain(CamelModel):
    """A person-started run ("Consolidate reads everything", 2026-09-29): the
    queue that was waiting when it began, read in batches of ``batch_size`` (the
    ``sleep_max_episodes_per_cycle`` setting, now "how often progress is saved"),
    each filed and committed before the next. Measured counts only, never an
    estimate. ``batches`` is what the run has done plus what is still to do, so
    an episode read elsewhere shrinks it. ``skipped`` are frozen episodes
    something else marked processed first; ``requeued`` failed extraction and
    wait for the next run; ``arrived_since`` (set when the run ends) counts
    episodes captured after it began, which also wait."""
    id: str
    frozen: int
    batch_size: int
    batch: int
    batches: int
    filed: int
    requeued: int = 0
    skipped: int = 0
    active: bool = True
    finished: bool = False
    stop: Optional[SleepDrainStop] = None
    arrived_since: Optional[int] = None
    # --- Sleep page v5. Every key is optional so an older client reads no news. ---
    started_by: Optional[str] = None            # user | schedule
    first_run: Optional[bool] = None            # no earlier Sleep commit in this bank
    committed_batches: Optional[int] = None
    calls: Optional[int] = None                 # engine calls made in this run; never decreases
    elapsed_ms: Optional[int] = None            # measured, never a prediction (G107)
    paused_ms: Optional[int] = None
    batch_state: Optional[SleepDrainBatchState] = None
    stages: Optional[list[SleepDrainStage]] = None
    by_origin: Optional[dict[str, SleepDrainOrigin]] = None
    parked: Optional[int] = None                # conversations parked in this run
    owner_page: Optional[SleepDrainOwnerPage] = None
    reserve: Optional[SleepReserve] = None
    resumed: Optional[bool] = None
    # The network left mid-run (2026-11-03): while the run waits for it, why — ``asleep | no_network | connection``.
    waiting: Optional[Literal["asleep", "no_network", "connection"]] = None


class SleepPausedAutoContinue(CamelModel):
    armed: bool = False
    at: Optional[int] = None
    left: Optional[int] = None
    blocked: Optional[str] = None


class SleepUpdateAsk(BaseModel):
    version: str = Field("", max_length=200)


class SleepUpdateAnswer(CamelModel):
    """``go | soon | wait`` to an ask (``why``: ``ending | tried | used | too_soon | off``), ``going_on | none`` to a done."""
    state: str
    why: Optional[str] = None


class SleepPausedForUpdate(CamelModel):
    """A run stopped for an update: it goes on by itself, or why it could not (``sleep_update._why_not``)."""
    goes_on: bool = False
    blocked: Optional[str] = None


class SleepPaused(CamelModel):
    """A run that stopped with conversations still waiting and can be continued. Paused
    is a fact about a run, not a state of Sleep: ``status`` stays ``idle`` and nothing is
    held. ``reason``: ``user | plan_window | plan_weekly | reserve | overage | engine |
    restart``; ``engine_kind`` distinguishes transient interruptions from fixes, and
    ``offline`` a network that left and did not come back (2026-11-03) from both;
    ``sentence`` is the plan's own diagnosis or the engine's fix; ``resets_at`` is the
    vendor's, ``null`` when none was given — never guessed."""
    run_id: str
    started_by: str = "user"
    reason: str
    engine_kind: Optional[Literal["transient", "needs_fix", "offline"]] = None
    # For an ``offline`` pause, why: the machine slept, had no network, or the connection kept dropping.
    offline_cause: Optional[Literal["asleep", "no_network", "connection"]] = None
    sentence: Optional[str] = None
    resets_at: Optional[int] = None
    limit: Optional[str] = None
    filed: int = 0
    frozen: int = 0
    calls: int = 0
    committed_batches: int = 0
    paused_at: Optional[str] = None
    can_continue: bool = True
    engine_label: Optional[str] = None
    auto_continue: Optional[SleepPausedAutoContinue] = None
    # An offline pause (2026-11-30): whether the network is back now, and whether a scheduled run goes on by itself
    # within minutes (Caffeinate on, on power). ``None`` for every other pause.
    network_back: Optional[bool] = None
    resumes_by_itself: Optional[bool] = None
    # Reason ``update`` only (`sleep_update`).
    update: Optional[SleepPausedForUpdate] = None


class SleepStatusResponse(CamelModel):
    status: str
    cycle_id: Optional[str] = None
    started_at: Optional[str] = None
    progress: Optional[str] = None
    error: Optional[str] = None
    # A calm notice that is not an error (2026-11-26): a scheduled run the write window refused before it read.
    # Absent while a run is live and whenever `error` is set (a real error wins).
    notice: Optional[SleepNotice] = None
    # Non-fatal warnings raised during the cycle (e.g. vector episode index
    # rebuild failed). The cycle still committed the main entity writes —
    # this is for "completed with warnings" state the Sleep page can surface
    # so stale indexes don't masquerade as success.
    index_warning: Optional[str] = None
    stage: int = 0
    total_stages: int = 5
    episodes_total: int = 0
    entities_created: int = 0
    entities_updated: int = 0
    relationships_created: int = 0
    skills_detected: int = 0
    # Resumable queue: episodes this cycle consolidated vs. left queued because
    # their Stage-1 extraction failed (e.g. a credit cap hit mid-run).
    # ``episodes_requeued`` > 0 means "completed, but re-run Sleep to finish".
    episodes_processed: int = 0
    episodes_requeued: int = 0
    # G60 — open-question re-scoring outcomes for the Sleep dashboard.
    questions_refreshed: int = 0
    organic_resolutions: int = 0
    # Ruling 29: inbox questions Sleep settled (answered in conversation, or assumed), "Settled by Sleep".
    inbox_settled: int = 0
    # G74(a) — which engine this cycle ran on, and one sentence about its
    # state ("Claude Code is signed out — run `claude auth login`").
    last_engine: Optional[str] = None
    engine_detail: Optional[str] = None
    # Sleep control — episode cap (settings-driven; see
    # ``Settings.sleep_max_episodes_per_cycle``). ``episodes_queued`` is the
    # FULL unprocessed count found at the top of this cycle, BEFORE capping;
    # ``episode_cap`` is the cap applied. ``episodes_total`` above is the
    # (possibly capped) count this cycle actually attempted, so
    # ``episodes_queued > episodes_total`` means the cap truncated this
    # cycle and the rest stayed queued for the next one.
    episode_cap: int = 0
    episodes_queued: int = 0
    # The configured batch size (``Settings.sleep_max_episodes_per_cycle``), served whether
    # or not a run has set ``episode_cap`` — a fresh process and an empty-queue run reset the
    # latter to 0, and the lamp's "a scheduled run reads one batch of N" line needs N always.
    batch_size: int = 0
    # Sleep control — cooperative cancellation. ``cancel_requested`` is true
    # from the moment ``POST /sleep/cancel`` is accepted for the currently
    # running cycle until it reaches its next safe point (as opposed to a
    # cancel requested too late — after writes began — which the cycle
    # still finishes and commits normally). ``cancelled`` is true when a
    # cycle stopped early because of one, for a bounded time window after
    # (``sleep_cycle.CANCELLED_DISPLAY_WINDOW_SECONDS``, currently 5
    # minutes) rather than a fragile one-shot "first read only" — see
    # ``sleep_cycle.cancelled_is_visible``'s docstring for why: a true
    # read-and-clear would race across every concurrent reader of the
    # backend's shared state, each "using up" the single display for every
    # OTHER reader. A time window means every reader agrees, there is no
    # mutation-on-read, and the flag still genuinely clears rather than
    # sticking forever the way it originally did (Devin PR #27 round 1,
    # finding 3 — the field used to document one-read semantics no code
    # ever implemented).
    cancel_requested: bool = False
    cancelled: bool = False
    # G177 — Sleep is holding the bank's pages right now (`sleep_cycle.is_writing`):
    # the whole of a plain cycle, but only a drain batch's write window. The
    # app's writes and an agent's claim are refused / left uncommitted only while
    # this is true; `status == "running"` alone no longer means it.
    writing: bool = False
    # Ruling 29 — a real inbox tidy is settling questions in this process (`inbox_tend.tidy_running`). Not a write
    # window (the person's writes interleave with it), but an updater that restarts the backend waits for it as it
    # waits for Sleep (`scripts/dev/auto-update.sh`, the release app's `SleepProbe` and its install helper).
    inbox_tidy: bool = False
    # An updater asked for room and the run stops at its next step (`sleep_update`).
    update_waiting: bool = False
    # Sleep debt (G106) — always present, computed fresh from the current
    # queue + git log on every response. See `api/services/sleep_debt.py`
    # for the formula and full field contract.
    debt: SleepDebtResponse
    # Sleep debt (G106) — live "episodes processed / episodes in this cycle"
    # DURING a cycle. `None` — never a fabricated 0 — whenever there's no
    # honest live number: idle, or Stage 1 has already finished and stages
    # 2-5 have no per-episode unit to report (see
    # `sleep_cycle.progress_pct`'s docstring for the full contract).
    progress_pct: Optional[int] = None
    # G125 — this cycle's selected episodes by source, and how many of each
    # Stage 1 has finished (R3). Empty when idle.
    queue_by_origin: dict[str, int] = Field(default_factory=dict)
    read_by_origin: dict[str, int] = Field(default_factory=dict)
    # A person-started run's progress (``None`` for a plain or scheduled cycle).
    # During one, the fields above mean: ``episodes_queued`` the frozen total,
    # ``episode_cap`` the batch size, ``episodes_total`` what the run has
    # attempted so far (so ``queued > total`` only after an early stop),
    # ``queue_by_origin`` the frozen list by source, ``read_by_origin`` the
    # cumulative read, ``stage`` / ``progress`` the current batch's, and the
    # counters (entities_created … organic_resolutions) the run's running sums.
    drain: Optional[SleepDrain] = None
    # A run that stopped with conversations still waiting (Sleep page v5), read from its
    # machine-local sidecar for the active bank; ``None`` while a run is reading.
    paused: Optional[SleepPaused] = None
    # 2026-10-16 — the newest FINISHED cycle's figures for Details › Last cycle (`last_cycle.latest`): a drain is one
    # cycle (its run's time, engine and whole cost); a run still reading or paused is skipped. Always sent — ``None``
    # means no finished cycle in the newest 200 consolidation commits; an older backend omits the key.
    last_finished_cycle: Optional["LastFinishedCycle"] = None


class CycleUsageModel(CamelModel):
    """One ``(engine, model)`` a cycle called (2026-09-28 ruling: the Sleep
    page shows cost). ``basis`` says what the money figure IS: ``charged`` (the
    provider's own bill — API key/OpenRouter), ``list`` (a list-price estimate,
    never a charge — the Claude plan's metering or the price table), ``plan``
    (a plan call with no tokens or cost to show — the ChatGPT plan) or
    ``free`` (a local model). Null figures are unknown, never zero."""
    model: Optional[str] = None
    engine: Optional[str] = None
    calls: int = 0
    failed_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Optional[float] = None
    equiv_cost_usd: Optional[float] = None
    basis: Optional[str] = None
    # The ledger's own stage names this model was called for (``extraction``, ``disambiguation``…):
    # data from the ledger, never a claim written into copy that a smaller model "reads".
    stages: list[str] = Field(default_factory=list)


class CycleUsagePlanWindow(CamelModel):
    """One plan window's share used across the cycle — fractions 0.0-1.0.
    ``before_is_first_seen``: Claude only reports a window after a call, so its
    ``before`` is the value after the cycle's first call."""
    window: str
    before: float
    after: float
    resets_at: Optional[int] = None
    before_is_first_seen: bool = False


class CycleUsagePlan(CamelModel):
    connection: Optional[str] = None
    windows: list[CycleUsagePlanWindow] = Field(default_factory=list)


class CycleUsagePlanShare(CamelModel):
    """How much of one plan window a run used (owner 2026-10-16: on a plan, the share leads, not dollars).
    ``basis`` says what the figure IS:

    * ``measured`` — the window's own reading moved: ``share`` = after − before (the whole plan's change, so
      it can include other use meanwhile);
    * ``under`` — the reading did not move at the probe's resolution: the share is below ``under`` (0.01), and
      ``share`` is ``null`` — never 0;
    * ``estimated`` — this run's list-price size times the window's observed rate from earlier cycles that
      moved it (``samples`` of them). When the reading itself did not move, ``under`` is set too.

    A window with neither a reading nor a rate is left out: unknown, never zero."""
    window: str
    basis: str
    share: Optional[float] = None
    under: Optional[float] = None
    samples: Optional[int] = None


class CycleUsageRole(CamelModel):
    """What one role of a Sleep cost (``engine_roles``: reader, writer, judge, researcher), summed over the ledger's
    ``llm_call`` rows whose stage plays that role. Same figures and the same ``basis`` words as a model's row; a role
    nothing called is absent, never a zero."""
    role: str
    calls: int = 0
    failed_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Optional[float] = None
    equiv_cost_usd: Optional[float] = None
    basis: Optional[str] = None
    models: list[str] = Field(default_factory=list)   # the models this role's calls ran on, most calls first
    stages: list[str] = Field(default_factory=list)


class CycleUsage(CamelModel):
    """``GET /sleep/history/{commit}`` ``usage`` — derived at read from the
    ledger; ``null`` on the wire means "not recorded" (a cycle from before
    this shipped, no ``sleep_run``, or an inbox/decay commit)."""
    recorded: bool = True
    engine: Optional[str] = None
    connection: Optional[str] = None
    models: list[CycleUsageModel] = Field(default_factory=list)
    total_cost_usd: Optional[float] = None
    total_equiv_usd: Optional[float] = None
    # charged | list | plan | free | mixed; null when no model was called.
    basis: Optional[str] = None
    plan: Optional[CycleUsagePlan] = None
    # A plan run's share of each window (``CycleUsagePlanShare``); empty for a metered run or when unknown.
    plan_share: list[CycleUsagePlanShare] = Field(default_factory=list)
    # The same calls by role (``engine_roles``), in the selector's order; empty when no call had a role.
    roles: list[CycleUsageRole] = Field(default_factory=list)


class CycleUsageSummaryPlan(CamelModel):
    window: str
    before: float
    after: float


class CycleUsageSummary(CamelModel):
    """``SleepHistoryEntry.usageSummary`` — flat and small on purpose (the M1
    lesson); the app words it, the server never sends a sentence."""
    basis: Optional[str] = None
    cost_usd: Optional[float] = None
    equiv_cost_usd: Optional[float] = None
    engine: Optional[str] = None
    connection: Optional[str] = None
    plan: Optional[CycleUsageSummaryPlan] = None
    plan_share: list[CycleUsagePlanShare] = Field(default_factory=list)


class LastFinishedCycle(CamelModel):
    """``SleepStatusResponse.lastFinishedCycle`` — ids, numbers and enums only. ``drain_id`` names the run when the
    cycle was one (then ``duration_ms`` is the run's reading time and ``usage_summary`` the whole run's cost); a plain
    cycle has neither ``drain_id`` nor ``state``. Unknown is ``None``, never zero."""
    commit_hash: str
    date: str
    drain_id: Optional[str] = None
    batches: Optional[int] = None
    duration_ms: Optional[int] = None
    engine: Optional[str] = None
    usage_summary: Optional[CycleUsageSummary] = None
    state: Optional[str] = None            # finished | failed | ended, for a run


SleepStatusResponse.model_rebuild()


class SleepHistoryEntry(CamelModel):
    """One consolidation, as the Sleep page's history lists it (G125 R4).

    Counts are parsed server-side from the commit's manifest lines — the body
    itself never crosses the wire (the M1 lesson: 787 B → 378 KB for eight
    commits when it did). ``duration_ms`` is joined from the ``sleep_run``
    ledger row by ``refs.commit`` and is ``None`` — never estimated — when no
    row exists (R5; G107 keeps estimates deferred).
    """
    commit_hash: str
    date: str
    message: str
    files_changed: list[str]
    # G74(a) Task 6 — which engine drove this cycle's commit, parsed from the
    # commit's optional ``Cicada-Engine:`` trailer. ``None`` for every commit
    # made before this trailer existed, and for the `cicada`-authored
    # decay-only commit (G85 split): no LLM engine ran for pure decay
    # arithmetic, so the honest answer is "no engine", never a guess.
    engine: Optional[str] = None
    # "sleep" | "decay" (the G85 split's `(decay)` commit) | "inbox"
    kind: str = "sleep"
    entities_created: int = 0
    entities_updated: int = 0
    #: Owner 2026-11-24 (items-6): a cycle's pages counted as the opened card lists them — `entities_updated` is pages
    #: changed in substance (never a decay stamp or a faded fact), and these three are the other lists' sizes
    #: (`sleep_consolidated.figures`). Additive.
    entities_archived: int = 0
    entities_removed: int = 0
    entities_faded: int = 0
    episodes: int = 0
    sessions: int = 0
    authors: list[str] = Field(default_factory=list)
    duration_ms: Optional[int] = None
    # 2026-09-28 ruling: what the cycle cost, joined from the ledger at read
    # (never cached with the git-derived entry). None = not recorded.
    usage_summary: Optional[CycleUsageSummary] = None
    # Sleep page v5 — the run this commit was a batch of (from the ledger row's refs) and the
    # run's own numbers (from its machine-local summary, never summed from the visible page of
    # history: a long run alone can fill it). ``None`` for a plain cycle, an older commit, or
    # when telemetry is off (batches then read ungrouped).
    drain_id: Optional[str] = None
    batch: Optional[int] = None
    batches: Optional[int] = None
    run: Optional["SleepRunRef"] = None


class SleepRunSensitive(CamelModel):
    """G235: how many conversations a run read holding something likely sensitive, and which kinds. Never a word."""
    conversations: int = 0
    kinds: list[str] = Field(default_factory=list)


class SleepRunRef(CamelModel):
    id: str
    batches: int = 0
    filed: int = 0
    parked: int = 0
    frozen: int = 0
    pauses: int = 0
    read_ms: int = 0
    paused_ms: int = 0
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    state: Optional[str] = None            # running | paused | finished | failed | ended
    started_by: str = "user"
    sensitive: Optional[SleepRunSensitive] = None
    #: A scheduled run that stood in for a time the Mac slept or was off through: that time (aware ISO). Owner 2026-10-19.
    catch_up_for: Optional[str] = None
    #: G243: how long the machine slept while this run read (0 on a run that never stalled), and what Caffeinate's hold
    #: did: ``{held: bool, blocked: state?, released: reason?}`` (enums; ``keep_awake``). None when the switch was off.
    slept_ms: int = 0
    awake: Optional[dict] = None
    # Owner 2026-10-26 (the run card): the run's whole figures, joined at read from its batches' `sleep_run` ledger
    # rows (pages made and changed), its summary (questions) and every call tagged with its run (usage, models).
    # `None` when not recorded (telemetry off), never zero.
    created: Optional[int] = None
    updated: Optional[int] = None
    #: Owner 2026-11-24 (items-6): the opened card's own counts (`sleep_consolidated.figures`) — the closed card and the
    #: opened one never disagree. `updated` is pages changed in substance; `faded` pages whose only change was silence.
    archived: Optional[int] = None
    removed: Optional[int] = None
    faded: Optional[int] = None
    questions_raised: Optional[int] = None
    usage_summary: Optional["CycleUsageSummary"] = None
    models: list[str] = Field(default_factory=list)


class SleepRunPause(CamelModel):
    started_at: str
    ended_at: Optional[str] = None
    reason: str
    resets_at: Optional[int] = None


class SleepRunBatch(CamelModel):
    index: int
    commit: Optional[str] = None
    ts: Optional[str] = None
    filed: int = 0
    not_filed: int = 0             # read but not filed, or not started: failed, or stopped by the reserve line
    took_ms: Optional[int] = None
    calls: int = 0
    windows: list["CycleUsagePlanWindow"] = Field(default_factory=list)
    # Ruling 80 (G246): the model that wrote this batch (the ledger row's own), and whether it read old bulk saves on the
    # engine's lighter model instead of the one the person chose. ``null`` model: not recorded.
    model: Optional[str] = None
    lighter: bool = False


class SleepRunPages(CamelModel):
    created: int = 0
    owner_touched: Optional[bool] = None
    first: list[str] = Field(default_factory=list)   # page ids (at most 8) the run created first


class SleepRunCorrectedPage(CamelModel):
    """A page a correction archived: its id, the conversation whose correction did it, and whether the restore route
    still applies (the page is archived by a correction right now)."""
    page: str
    episode: str
    restorable: bool = False


class SleepRunKeptPage(CamelModel):
    """A page a correction could have archived and kept, with the ``revision_cascade.SUPPORTS`` enum that held it."""
    page: str
    episode: str
    support: str


class SleepRunCorrections(CamelModel):
    """G104 slice 3 (T4): what the run's corrections reached — ids, counts and enums only; ``None`` on the run when no
    conversation was revised, never zeros."""
    conversations_revised: int
    revised: list[str] = Field(default_factory=list)
    claims_withdrawn: int = 0
    claims_superseded: int = 0
    passages_rewritten: int = 0
    pages_archived: list[SleepRunCorrectedPage] = Field(default_factory=list)
    pages_kept: list[SleepRunKeptPage] = Field(default_factory=list)
    aliases_dropped: int = 0
    held_dropped: int = 0
    questions_withdrawn: int = 0
    #: G244 (ruling 76): ``{episode id: harness}`` for a revised conversation whose source file an agent edited — the
    #: harness label only, never a word. Absent for a run no agent edit reached.
    by: dict[str, str] = Field(default_factory=dict)


class SleepRunWriter(CamelModel):
    """Ruling 85a: how the run's pages were written — ``light`` kept from the engine's light model, ``main`` by the main
    model from the start, ``redone`` tried light and written again by the main model (``redone_why``: ``invalid``,
    ``check``, ``error``, counted). ``None`` on the run when no page was written with the tier on."""
    light: int = 0
    main: int = 0
    redone: int = 0
    redone_why: dict[str, int] = Field(default_factory=dict)


class SleepRunDetail(CamelModel):
    """``GET /sleep/runs/{id}`` — one whole run, engine-free (ids, counts and enums; never a
    title or a line of text). Unknown is ``null``, never zero. Plan windows are per batch:
    a reset between two batches is visible there and never averaged away."""
    id: str
    started_by: str = "user"
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    state: Optional[str] = None
    filed: int = 0
    frozen: int = 0
    parked: int = 0
    skipped: int = 0
    calls: Optional[int] = None
    read_ms: Optional[int] = None
    paused_ms: Optional[int] = None
    pauses: list[SleepRunPause] = Field(default_factory=list)
    questions_raised: Optional[int] = None
    owner: Optional[SleepDrainOwnerPage] = None
    # G235: conversations in this run holding something `episode_scrub` replaced before it was stored. None: not recorded.
    replaced: Optional[int] = None
    batches: list[SleepRunBatch] = Field(default_factory=list)
    models: list["CycleUsageModel"] = Field(default_factory=list)
    usage: Optional["CycleUsage"] = None
    pages: Optional[SleepRunPages] = None
    writer: Optional[SleepRunWriter] = None
    corrections: Optional[SleepRunCorrections] = None


class SleepCycleEntity(CamelModel):
    id: str
    action: str
    trigger: str
    source_episode: Optional[str] = None


class SleepCycleDetail(SleepHistoryEntry):
    """``GET /sleep/history/{commit}`` — what one cycle consolidated (G125)."""
    entities: list[SleepCycleEntity] = Field(default_factory=list)
    truncated: bool = False
    episodes_by_origin: dict[str, int] = Field(default_factory=dict)
    inbox_changes: int = 0
    usage: Optional[CycleUsage] = None


class SleepConsolidatedConversation(CamelModel):
    id: str
    title: Optional[str] = None
    origin: str = "unknown"
    timestamp: Optional[str] = None
    #: items-5 (owner 2026-11-24, "the pages affected per source"): the same facts the Waiting list's row carries
    #: (`episode_copy.row_facets`) — the device that posted it (`None` is the home itself), a saved link's own site
    #: key (the icon it draws), a meeting's call app / length / invitees — and the ids of THIS run's pages this
    #: conversation fed (each one is in a list below). Additive.
    device: Optional[str] = None
    site: Optional[str] = None
    meeting: Optional["EpisodeMeetingBrief"] = None
    pages: list[str] = Field(default_factory=list)


class SleepConsolidatedPage(CamelModel):
    id: str
    name: Optional[str] = None
    type: Optional[str] = None
    #: The page is no longer in the bank (merged or removed since): the row shows its id and opens nothing.
    gone: bool = False
    #: G227 (items-2): when another page shares this title, the qualifier and the name to show. Additive.
    qualifier: Optional[str] = None
    display_name: Optional[str] = None
    #: items-3 (owner 2026-11-23, "see what page or chunk of page was modified"): the consolidation's commits that
    #: changed this page, oldest first — the app diffs the first one's parent to the last (`?since=` on the page's
    #: commit diff route) to show what the night did to it. Additive.
    commits: list[str] = Field(default_factory=list)
    #: items-5: what the consolidation did to this page — `created`, `updated`, `archived` or `removed` — and the
    #: ids of THIS run's conversations that fed it (never another run's). Additive.
    change: str = "updated"
    episodes: list[str] = Field(default_factory=list)
    #: items-6 (owner 2026-11-24, "what influenced this change?"): which step of the run changed this page, from a closed
    #: set (`page_change.STEPS`: reading, decay, conflict, settled, join, source_check, link_enrichment, summary, web,
    #: expiry, import, other), oldest first, one value each — the commits of the run that changed it, named by what
    #: wrote them. The app shows the conversations (`episodes`) first and these only when none of the run's fed it.
    #: `other` is a step Cicada cannot name honestly; the list is empty only for a page no run commit names. Additive.
    steps: list[str] = Field(default_factory=list)


class SleepConsolidatedQuestion(CamelModel):
    id: str
    title: Optional[str] = None
    kind: Optional[str] = None
    entity_id: Optional[str] = None
    status: Optional[str] = None


class SleepDaySource(CamelModel):
    origin: str
    count: int


class SleepDaySquare(CamelModel):
    """One day of the Sleep page's year: how much came in, from where, and how many times Sleep ran."""
    day: str
    count: int = 0
    runs: int = 0
    sources: dict[str, int] = Field(default_factory=dict)


class SleepDays(CamelModel):
    """``GET /sleep/days`` (``sleep_days``). Days with nothing on them are left out. ``began`` is the day this memory's
    history starts: before it, whether Sleep ran is not known. ``first`` is the earliest day anything is from."""
    start: str
    end: str
    began: Optional[str] = None
    first: Optional[str] = None
    sources: list[SleepDaySource] = Field(default_factory=list)
    days: list[SleepDaySquare] = Field(default_factory=list)


class SleepDayCost(CamelModel):
    """What the day's Sleep calls cost, from the ledger's rows alone: the money charged, whether a plan covered some
    (a plan has no price per call, so none is sent) and whether some ran on this Mac. ``unpriced`` calls were billed by
    use with no price on record: the figure is then partial."""
    charged_usd: Optional[float] = None
    on_plan: bool = False
    on_this_mac: bool = False
    unpriced: int = 0


class SleepDay(CamelModel):
    """``GET /sleep/days/{day}``. ``known`` is false for a day before this memory began."""
    day: str
    count: int = 0
    sources: list[SleepDaySource] = Field(default_factory=list)
    known: bool = False
    began: Optional[str] = None
    history: list[SleepHistoryEntry] = Field(default_factory=list)
    cost: Optional[SleepDayCost] = None


class SleepConsolidated(CamelModel):
    """``GET /sleep/runs/{id}/items`` and ``GET /sleep/history/{commit}/items`` — what one consolidation read and
    wrote, item by item, from its commits' own file lists (``sleep_consolidated``). Each list is capped; ``counts``
    are whole."""
    commits: list[str] = Field(default_factory=list)
    conversations: list[SleepConsolidatedConversation] = Field(default_factory=list)
    created: list[SleepConsolidatedPage] = Field(default_factory=list)
    updated: list[SleepConsolidatedPage] = Field(default_factory=list)
    #: items-5: a page is in exactly one of the four lists (removed > archived > created > updated). Additive.
    archived: list[SleepConsolidatedPage] = Field(default_factory=list)
    removed: list[SleepConsolidatedPage] = Field(default_factory=list)
    #: items-6 (owner 2026-11-24): pages whose only change was confidence lost (or regained) to silence — quiet, never
    #: "updated", never in the default list. A page with only bookkeeping (a decay stamp, a date, a counter) is in no
    #: list and counted in `counts.bookkeeping`. Additive.
    faded: list[SleepConsolidatedPage] = Field(default_factory=list)
    questions_raised: list[SleepConsolidatedQuestion] = Field(default_factory=list)
    questions_settled: list[SleepConsolidatedQuestion] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False


class SleepChangeFieldChange(CamelModel):
    """One meaningful field of one fact that changed, words-ready: `field` is one of `text, subject, predicate, object,
    valid_from, valid_to, expected_end, superseded_by, supersedes, status, target, context, source_trust, observer,
    epistemic, confidence, sources, details` (`details` names nothing: a field with no sentence). `before`/`after` are
    the values as strings (`None` when it had or has none); `sources` carries conversation ids in `added`/`removed`."""
    field: str
    before: Optional[str] = None
    after: Optional[str] = None
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)


class SleepChangeFact(CamelModel):
    """A fact the run added or withdrew (`claim` is the one claim wire, `transclusion_resolver.claim_to_model`), or
    changed (`claim` is its new state and `changes` what moved). `conversation` is the conversation its own evidence
    names — one that exists in the bank, preferring one of this run's — and `in_run` whether the run read it."""
    claim: "ClaimModel"
    changes: list[SleepChangeFieldChange] = Field(default_factory=list)
    conversation: Optional[str] = None
    in_run: bool = False


class SleepChangeFacts(CamelModel):
    added: list[SleepChangeFact] = Field(default_factory=list)
    withdrawn: list[SleepChangeFact] = Field(default_factory=list)
    changed: list[SleepChangeFact] = Field(default_factory=list)
    #: How many facts only lost (or regained) confidence to silence — not listed, never a change.
    faded: int = 0
    #: The whole counts when a list was cut (`MAX_FACTS` each).
    counts: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False


class SleepChangeSegment(CamelModel):
    op: str   # equal | added | removed
    text: str


class SleepChangeBlock(CamelModel):
    """One block of the page's own markdown. `op`: `context` (unchanged, one either side of a change), `added`,
    `removed`, or `edited` (`before`/`after` the paragraph, `segments` its words that changed, a link kept whole).
    `markdown` is the block as the page writes it (for `edited` the new one); `heading` the heading text it sits
    under (inline markdown), `level` > 0 only on a heading block itself."""
    op: str
    markdown: str
    heading: Optional[str] = None
    level: int = 0
    before: Optional[str] = None
    after: Optional[str] = None
    segments: list[SleepChangeSegment] = Field(default_factory=list)


class SleepChangeProse(CamelModel):
    blocks: list[SleepChangeBlock] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False


class SleepChangeOther(CamelModel):
    """A change other than facts and prose, in words: `field` is `status`, `name`, `type`, `decay_class` (before ->
    after), or `aliases`, `tags`, `sources` (added / removed)."""
    field: str
    before: Optional[str] = None
    after: Optional[str] = None
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)


class SleepConversation(SleepConsolidatedConversation):
    """A conversation named by a page's change: the run's own, or one a fact's evidence names (`in_run` false)."""
    in_run: bool = False


class SleepPageChange(CamelModel):
    """``GET /sleep/runs/{id}/pages/{page}/change`` and ``GET /sleep/history/{commit}/pages/{page}/change`` — what one
    run did to one page, ready to render (``page_change.change``): why first (`page.episodes` the run's conversations
    that fed it, else `page.steps`), then the facts, the prose as the page's own blocks, and the other changes. No
    bookkeeping key, claim id outside the claim wire, or frontmatter. `change`: created | updated | archived | removed
    | faded | bookkeeping (the last two are only reachable by id: nothing lists them as a change). `empty`: nothing in
    substance changed. Bounded (`truncated`)."""
    page: SleepConsolidatedPage
    change: str
    conversations: list[SleepConversation] = Field(default_factory=list)
    facts: SleepChangeFacts = Field(default_factory=SleepChangeFacts)
    prose: SleepChangeProse = Field(default_factory=SleepChangeProse)
    other: list[SleepChangeOther] = Field(default_factory=list)
    #: Further frontmatter keys that changed and have no sentence (counted, never named).
    other_details: int = 0
    empty: bool = False
    truncated: bool = False


class EpisodeChat(CamelModel):
    """The chat a waiting sitting belongs to (`episode_copy.chat_of`): its hash, its name when it has one, this
    sitting's message count, and whether it is a group or the person's notes to themselves."""
    id: str
    name: Optional[str] = None
    messages: int = 0
    group: bool = False
    self_chat: bool = False


class EpisodeMeetingBrief(CamelModel):
    """A meeting's facts for its list row (`meeting_transcripts.queue_brief`): the call app (the app draws its mark),
    the length and how many were invited."""
    app: Optional[str] = None
    duration_s: Optional[int] = None
    attendees: Optional[int] = None


SleepConsolidatedConversation.model_rebuild()
SleepConversation.model_rebuild()
SleepPageChange.model_rebuild()


class EpisodeQueueItem(CamelModel):
    id: str
    timestamp: str
    source: str
    # G9 origin — the harness-normalized id (`claude-code`, `chatgpt-export`,
    # `telegram`, `pinterest`, ...), derived the same way Stage 1 extraction
    # already does (`sleep_cycle._derive_origin`) so the Sleep debt
    # breakdown groups by the SAME identity the rest of the app's origin
    # iconography already keys on, not the legacy `source` string.
    origin: str = "unknown"
    title: Optional[str] = None
    preview: str
    # G125 R9 — body length in characters, for the Sleep page's book pile
    # (a log-scale spine height, R9). 0 on an older backend that predates
    # this field, and for an episode whose body genuinely is empty.
    chars: int = 0
    processed: bool
    #: 2026-12-02: a waiting episode's age is from its oldest unread part (`episode_waiting.waiting_since`); null for a
    #: read one. The Sleep page's "oldest" reads it before `timestamp`.
    waiting_since: Optional[str] = None
    # G114 R6: who flipped `processed` — "sleep" for a Sleep-cycle
    # consolidation, "agent" (or the harness name) for an agent's
    # `cicada_mark_processed`. Optional so an older app build keeps decoding,
    # and null for every episode processed before the stamp existed.
    processed_by: Optional[str] = None
    # Owner 2026-10-05 — a click on the row copies `copy_value` (`episode_copy`: a page's link, a conversation's
    # session id, a tab group's links, a folder file's path, else the episode id), named by `copy_kind`; the row
    # ends with `changed_at`'s day (a conversation's last capture, else when it was added). Optional for older apps.
    copy_kind: Optional[str] = None
    copy_value: Optional[str] = None
    changed_at: Optional[str] = None
    # Owner 2026-10-20 — a saved link's site key (`reading_hosts.mark_key` over the url of a live saved-source episode,
    # `channel_items.saved_episode_url`), the name its row's site mark is drawn under; None for every other episode. The icon itself is asked by the episode's id
    # (`GET /sources/saved/episodes/{id}/site-icon`), never by this name.
    site: Optional[str] = None
    # G212 — the device id that posted it (`device` frontmatter, G181 phase 3; None = this server), so the Sleep page's
    # machines strip opens each machine's own queue. An id, never a name (`GET /devices/status` names it).
    device: Optional[str] = None
    # Owner 2026-11-23 (episodes-6) — where the original can be opened (`episode_copy.open_target`): "web" (a link),
    # "session" (a Claude Code session id), "note" (Notes' own id), "file" (a full path); None when nothing names it
    # (a chat: the app opens the chat's app). The app checks the value again before it opens anything.
    open_kind: Optional[str] = None
    open_value: Optional[str] = None
    # Owner 2026-11-23 (episodes-7) — how a waiting episode differs from what Sleep knows
    # (`episode_revision.waiting_state`): "new", "updated" (read before, edited since) or "removed" (deleted at its
    # source); None once read. The Reader shows what changed (`EpisodeText.changes`).
    change: Optional[str] = None
    # Owner 2026-11-23 (episodes-8) — the chat a Messages, WhatsApp or Telegram sitting belongs to, so the Sleep page
    # draws one card per chat with its messages counted once; None for every other episode.
    chat: Optional[EpisodeChat] = None
    # Owner 2026-11-23 (episodes-9) — a meeting's call app, length and invitees, so its row wears the app's mark; its
    # `preview` is then the recorder's summary as plain words. None for every other episode.
    meeting: Optional[EpisodeMeetingBrief] = None
    # G249 (episodes-11, owner 2026-11-30) — a saved post's compact card: who posted it, a few of its words, the picture
    # Cicada already holds and whether its link is real yet (`post_card.brief`); None for every other episode.
    post: Optional["EpisodePostBrief"] = None
    # episodes-12 (notch_posts, ruling 87) — when the person took the save off its list or out of every browser after
    # saving it (`history_index.unsaved_wire`, an ISO instant in UTC); None while it is still saved.
    unsaved_at: Optional[str] = None


SCHEDULE_MODES = ("manual", "daily", "interval", "after_import")


class ScheduleConfig(CamelModel):
    """When Sleep runs on its own (G125 (4)). ``mode`` is the truth; ``enabled``
    is derived (``mode != "manual"``) and always written so an older reader of
    ``/status.nextSleepAt`` keeps working (R6). An older client that PUTs only
    ``{enabled, hour, minute}`` gets ``daily``/``manual`` derived for it.
    ``after_import`` is a settle probe, not a hook (R7).
    """
    mode: Optional[str] = None
    enabled: bool = False
    # 24-hour clock, local time. Constrained so garbage input (e.g. hour=99)
    # is rejected at the API boundary instead of persisting to
    # memory/sleep_schedule.yaml or blowing up CronTrigger downstream.
    hour: int = Field(3, ge=0, le=23)
    minute: int = Field(0, ge=0, le=59)
    # "interval" mode's period, hours. 1..168 (a week) — below 1 is a
    # de-facto polling loop, above a week is indistinguishable from manual.
    interval_hours: int = Field(6, ge=1, le=168)

    @model_validator(mode="after")
    def _derive(self):
        if self.mode is None:
            self.mode = "daily" if self.enabled else "manual"
        if self.mode not in SCHEDULE_MODES:
            raise ValueError(f"mode must be one of {SCHEDULE_MODES}")
        self.enabled = self.mode != "manual"
        return self


class ScheduleResponse(ScheduleConfig):
    """``GET``/``PUT /sleep/schedule``'s answer: the schedule, and — while it runs on its own — why a scheduled run
    would have no engine it may use (owner decision 2, 2026-10-16; ``engine_readiness``). ``warning`` is the sentence,
    ``warningCode`` what each client words its own fix from (``no_engine``, ``plan_signed_out``, ``local_down``)."""
    warning: Optional[str] = None
    warning_code: Optional[str] = None


# --------------------------------------------------------------------------- #
# G122 — GET/PUT /sleep/engine: the Settings → Sleep engine & model picker.
# --------------------------------------------------------------------------- #


class SleepEngineCandidate(CamelModel):
    """One row of the picker's segmented control. Deliberately NOT a reuse of
    ``ConnectionStatus`` (that schema carries login/billing/price fields no
    candidate needs) — a candidate needs enough to render a segment and, once
    selected, a model list. Since the 2026-09-28 ruling it may carry one
    ``usage`` caption source (a plan window, or a model's list price) and the
    picker's per-model list prices; the ruling covers the Sleep page only."""
    id: str
    label: str
    available: bool = False
    connected: bool = False
    models: list[str] = Field(default_factory=list)
    detail: Optional[str] = None
    # R-AG12: what a tap writes, when it is not the card's own id — the
    # OpenRouter card is `byok` under the hood, so ruling 4 never sees a new mode.
    mode: Optional[str] = None
    usage: Optional["SleepEngineUsage"] = None
    # model id -> list price per million tokens, for the model picker. A
    # parallel map, so `models` keeps its element type for an older app.
    model_prices: dict[str, "SleepEngineModelPrice"] = Field(default_factory=dict)
    # G49/G50 (2026-10-28) — the picker is data-driven: each card says what it is, so a client renders a new engine
    # without a release of its own. All optional and additive; an older app ignores them.
    # ``kind``: "auto" | "plan" (a subscription you sign in to — ruling 4's guard) | "key" | "local".
    kind: Optional[str] = None
    # The engine label a run on this card reports (``ENGINE_LABELS``: "claude-cli", "cursor-cli" …), so a preview's
    # engine maps back to its card.
    engine: Optional[str] = None
    # The bundled logo's name ("cursor", "opencode", "grok"); ``None`` for a card with its own glyph.
    mark: Optional[str] = None
    # How this engine is paid for, in words, when a metered path is possible (rail 2): shown before it is chosen.
    billing_note: Optional[str] = None
    # A saved model the tool no longer offers, in words — never silently swapped.
    model_note: Optional[str] = None
    # The exact command that signs the person in to this tool (they run it; Cicada never signs in for them).
    sign_in: Optional[str] = None
    # ROR-52, additive: `available` is false yet this is not "not installed": the tool's app (or an old copy of the tool)
    # is on this computer and Sleep can't run it. `detail` says what is missing; `next_command` is the one line to run.
    not_ready: bool = False
    next_command: Optional[str] = None
    # Vision item 4 (2026-10-28) — `models` described (`model_catalogue`): where each came from and when, its family,
    # when Cicada first saw it, what an alias last resolved to, and a format change in words. Additive.
    catalogue: Optional["ModelCatalogue"] = None


class SleepEngineModelsRefresh(CamelModel):
    """``POST /sleep/engine/models/refresh``: the card (``SleepEngineCandidate.id``) whose model list to re-read."""

    id: str = Field(min_length=1, max_length=40)


class CatalogueModel(CamelModel):
    """One model on a card. ``source``: ``harness`` (the person's own tool listed it), ``documented`` (the harness
    accepts it but did not list it), ``run`` (only a run reported it), ``default`` (the card's built-in default) or
    ``saved`` (the person's choice, which no list names now — never dropped)."""

    id: str
    source: str
    as_of: Optional[str] = None
    family: str = ""
    family_label: str = ""
    first_seen: Optional[str] = None
    new: bool = False
    resolves_to: Optional[str] = None
    resolved_at: Optional[str] = None
    # Ruling 46a (owner 2026-10-28): set on a model the tool bills outside the plan (a third-party model inside
    # Cursor) — said before it is chosen; Auto and a scheduled run never pick it.
    billing_note: Optional[str] = None


class ModelCatalogue(CamelModel):
    """A card's catalogue: ``source`` names the harness read (``claude --help``, ``agent models``, ``model/list`` …),
    ``asOf`` when; ``drift`` is a sentence when that read came back in a shape Cicada could not parse."""

    engine: str
    as_of: Optional[str] = None
    source: str
    drift: Optional[str] = None
    models: list[CatalogueModel] = Field(default_factory=list)


class SleepEngineModelPrice(CamelModel):
    input_per_million_usd: Optional[float] = None
    output_per_million_usd: Optional[float] = None
    # Ruling 12: where the figure comes from, when Cicada keeps it itself (G237); none = the installed LiteLLM's table.
    basis: Optional[str] = None


class SleepEngineUsage(CamelModel):
    """A candidate's caption source. ``kind``: ``plan-window`` (a window's
    used fraction 0.0-1.0, ``resets_at`` unix seconds, ``as_of`` the ISO time
    of the reading, ``source`` = ``codex-snapshot`` | ``last-cycle``) or
    ``list-price`` (a model's list price per million tokens and the last
    cycle's charged cost). The app derives every relative word from these."""
    kind: str
    window: Optional[str] = None
    used_fraction: Optional[float] = None
    resets_at: Optional[int] = None
    as_of: Optional[str] = None
    source: Optional[str] = None
    model: Optional[str] = None
    input_per_million_usd: Optional[float] = None
    output_per_million_usd: Optional[float] = None
    last_cycle_cost_usd: Optional[float] = None
    # A plan card: the newest run's share of each window and its list-price equivalent (the secondary
    # "would have cost" figure, never a charge).
    last_run_share: list[CycleUsagePlanShare] = Field(default_factory=list)
    last_run_equiv_usd: Optional[float] = None


class SleepEngineProvider(CamelModel):
    """One row of the API-key card's provider picker (R-AG11). Names and ids
    only; ``has_key`` is presence, never a value."""
    id: str
    label: str
    connection_id: str
    has_key: bool = False
    default_model: str
    key_url: str


class SleepEnginePreview(CamelModel):
    """What the NEXT cycle would actually run on, for one trigger source.
    ``engine`` is an ``ENGINE_LABELS`` id (``claude-cli|codex-cli|ollama|litellm``, see
    ``engine_select.engine_label``), not the picker's ``mode`` — a resolved
    "auto" or a prefs "byok" both read as "litellm" here, matching what
    ``sleep_cycle`` itself would stamp as ``last_engine``."""
    engine: str
    model: str
    why: str
    # How a run on this engine is billed (Sleep page v5), from the engine id alone —
    # no provider name: ``plan`` (a plan you signed in to), ``charged`` (per use, on a key),
    # ``local`` (this Mac) or ``unknown``. A scheduled preview is never ``plan`` (ruling 4).
    billing: Optional[str] = None


class SleepEnginePreviews(CamelModel):
    """Both previews, always both — ruling 4 (a scheduled cycle never spends
    plan quota) is made VISIBLE here rather than hidden: the picker renders
    ``manual`` and ``scheduled`` side by side so a prefs-chosen "agent" that
    silently degrades on the nightly schedule is obvious, never a surprise."""
    manual: SleepEnginePreview
    scheduled: SleepEnginePreview


class SleepEngineRole(CamelModel):
    """What one role runs on under the current choice (``engine_roles``): the engine slot it reads when it has no model
    of its own (``main`` or ``small``), the model it runs on, and whether that model is the role's own stored choice
    (``chosen``; only the Writer and the Researcher have a slot of their own, the Reader's choice is ``model`` and the
    Judge's ``disambiguation_model``). ``choosable``: this role takes a model of its own in a PUT's ``roles``."""
    role: str
    slot: str
    model: str = ""
    chosen: bool = False
    choosable: bool = False


class SleepEngineResponse(CamelModel):
    """The full GET/PUT /sleep/engine body. ``source`` tells the reader WHY
    ``mode`` is what it is — ``"env"`` (an explicit ``CICADA_LLM_MODE``),
    ``"prefs"`` (this endpoint's own pref, G122), or ``"default"`` (nobody
    chose, today's shipped behaviour) — mirroring ``ConnectionStatus.how``'s
    own "explain the state next to what decided it" shape. Prices and plan
    usage ride only on a candidate's ``usage`` (2026-09-28 ruling, Sleep page
    only)."""
    mode: str
    model: str
    disambiguation_model: str
    source: str  # "env" | "prefs" | "default"
    candidates: list[SleepEngineCandidate]
    preview: SleepEnginePreviews
    allow_overage: bool = False  # R-E13: Settings → Sleep "Keep going on extra usage"
    # R-AG12: ``mode`` is what runs; ``selected`` is the CARD that choice
    # belongs to (``openrouter`` for a ``byok`` mode with an ``openrouter/``
    # model, else the mode itself), so the app highlights the right card
    # without a second mode that ruling 4 would have to learn. ``provider``
    # is the key provider the chosen card reads through (the stored ``byok``
    # model's, or Auto's resolved key model's — R-AG14's "leaves your Mac"
    # note names it); ``providers`` is the API-key card's picker (R-AG11).
    selected: str = ""
    provider: Optional[str] = None
    providers: list[SleepEngineProvider] = Field(default_factory=list)
    # 2026-12-05 (G237): the credential the Anthropic API engine uses, the person's choice: `key` or `signin`.
    anthropic_credential: str = "key"
    # The four roles of a Sleep and what each runs on today (``engine_roles``), in the selector's order.
    roles: list[SleepEngineRole] = Field(default_factory=list)
    # "Leave room in my plan" (Sleep page v5): the line, the choices, whether it applies to
    # the engine a run you start would use, and which windows are enforced (from the last
    # run's observations; ``null`` = nothing could tell yet).
    reserve: Optional["SleepReserveStatus"] = None
    spend: Optional["SleepSpendStatus"] = None
    batch_api: Optional["SleepBatchApiStatus"] = None
    # A run of this bank is reading on the engine it resolved at its start or Continue, and that is not
    # what the choice above resolves to now: the change applies from the next start or Continue.
    run_keeps_engine: bool = False
    # Ruling 36 D1: the day the one-time step kept this person's local model as their explicit choice (Auto no longer
    # reaches one), while it still is; the app says so in one line. ``None`` for everyone else.
    auto_local_kept_on: Optional[str] = None


class SleepReserveStatus(CamelModel):
    pct: Optional[int] = None
    choices: list[int] = Field(default_factory=list)
    applies: bool = False
    windows: list[SleepReserveWindow] = Field(default_factory=list)


class SleepSpendStatus(CamelModel):
    """The spending limit (ROR-102): the figure, its choices, whether a run you start would be charged per use."""
    limit_usd: Optional[float] = None
    choices: list[int] = Field(default_factory=list)
    applies: bool = False


class SleepBatchApiStatus(CamelModel):
    """G237, the Labs switch *Half-price Sleep*. ``available``: a run you start, or a scheduled one, is charged on a
    Claude API key (no other engine can use it, so the app shows nothing otherwise). ``locked``: an operator's
    ``CICADA_SLEEP_BATCH_API`` decides it."""
    available: bool = False
    on: bool = False
    locked: bool = False


class SleepRunOptions(CamelModel):
    """Reading options: how often progress is saved, whether a run you start may continue
    itself after its plan window resets (TODO ruling 15; off), and the reserve line
    (off). A run snapshots them when it starts."""
    batch_size: int
    batch_size_choices: list[int] = Field(default_factory=list)
    continue_after_reset: bool = False
    reserve_pct: Optional[int] = None
    reserve_choices: list[int] = Field(default_factory=list)
    # TODO ruling 4b (owner, 2026-10-16; amended 2026-10-19): this machine lets SCHEDULED runs use the person's plan
    # (Claude or ChatGPT). On by default — only the person's explicit off stops it; nightly runs count against the plan.
    scheduled_use_plan: bool = True
    # ROR-102: a run on a key stops at this many dollars (`sleep_spend`); null is the person's off.
    spend_limit_usd: Optional[float] = None
    spend_limit_choices: list[int] = Field(default_factory=list)
    # G243: the Mac does not sleep on power while a run reads. Off by default; never wakes a sleeping Mac or holds a lid.
    keep_awake: bool = False
    # Ruling 80 (owner 2026-11-24): old bulk saves (old bookmarks, saves out of an export or archive file) are read on the
    # lightest model of the engine you chose, after every other save. On by default; off reads everything on your model.
    light_old_saves: bool = True
    # G243 (owner 2026-11-30): with the lid closed and an external display, Caffeinate lets the display sleep after
    # 10 minutes without input while it holds the Mac awake. On by default.
    keep_awake_screen_off: bool = True
    # G237 (owner 2026-12-22): Sleep's calls on a Claude API key go through the Message Batches API, half the price; a
    # Sleep can take hours. Off by default.
    batch_api: bool = False


class CaffeinateManual(CamelModel):
    """The manual keep-awake on THIS machine: ``until`` ISO (null: until turned off), whether the screen stays on, and
    its status line ("Kept awake by you · 3 h 12 m left")."""
    on: bool = False
    until: Optional[str] = None
    screen_on: bool = False
    words: str = ""
    on_battery: bool = False     # held on battery: macOS lets a closed lid sleep anyway; plugging in is recommended


class CaffeinateManualScreen(CamelModel):
    """``PUT /caffeinate/manual``: keep the screen on, or let it turn off, for the hold already on."""
    screen_on: bool


class CaffeinateStatus(CamelModel):
    """G243, Caffeinate: whether this machine is kept awake for Sleep, in one state and one line of plain words
    (``keep_awake.snapshot``). The switch itself is ``keepAwake`` on ``/sleep/run-options``."""
    on: bool = False
    # off | ready | holding | on_battery | waits_power | cooling | not_needed | unavailable; unknown reads as ready.
    state: str = "off"
    level: str = "ok"            # ok | warn (warn: Sleep cannot be kept awake as things stand)
    words: str = ""
    until: Optional[str] = None  # when the current hold ends by itself (ISO, UTC)
    lines: list[str] = Field(default_factory=list)
    # The screen-off switch (``keepAwakeScreenOff`` on ``/sleep/run-options``), so the popover needs one read.
    screen_off: bool = True
    # The person's own keep-awake from the menu bar (owner 2026-11-30), apart from the Sleep hold.
    manual: CaffeinateManual = Field(default_factory=lambda: CaffeinateManual())


class CaffeinateManualBody(CamelModel):
    """``POST /caffeinate/manual``: for how long (until_off | 1h | 4h | morning) and whether the screen stays on."""
    for_: str = Field(alias="for")
    screen_on: bool = True


class SleepRunOptionsUpdate(CamelModel):
    """A PUT body; omitted fields are left alone (``reservePct: null`` clears it, ``spendLimitUsd: null`` is off)."""
    batch_size: Optional[int] = None
    continue_after_reset: Optional[bool] = None
    reserve_pct: Optional[int] = None
    scheduled_use_plan: Optional[bool] = None
    spend_limit_usd: Optional[float] = None
    keep_awake: Optional[bool] = None
    light_old_saves: Optional[bool] = None
    keep_awake_screen_off: Optional[bool] = None
    batch_api: Optional[bool] = None


class SleepTriggerBody(BaseModel):
    """``POST /sleep/trigger``'s optional body. ``continue: true`` resumes the paused run;
    with no paused run, or no body at all, it is a fresh run (the documented curl stays)."""
    model_config = ConfigDict(populate_by_name=True)
    continue_run: bool = Field(False, alias="continue")


class SleepParkedRetryBody(CamelModel):
    ids: Optional[list[str]] = None


class SleepEndRunResponse(CamelModel):
    status: str
    message: str


class SleepQueueItem(CamelModel):
    id: str
    timestamp: str = ""
    origin: str = "unknown"
    title: Optional[str] = None
    state: str = "waiting"          # waiting | reading | read | filed | could_not_be_read | parked
    reason: Optional[str] = None    # empty_answer | timed_out | unparseable | refused | other
    attempts: int = 0
    batch: Optional[int] = None
    device: Optional[str] = None    # the machine it came from (an episode's `device`); None = this server
    #: 2026-12-02: since when its unread part has waited (`episode_waiting.waiting_since`): a session Sleep read and that
    #: went on waits from its first new turn, not its start. The age a client shows; `timestamp` stays the sort key.
    waiting_since: Optional[str] = None


class SleepKeptSource(CamelModel):
    """One source's share of the older saves not read yet: how many, and its newest item's time."""
    origin: str
    count: int
    newest: Optional[str] = None


class SleepKept(CamelModel):
    """``GET /sleep/kept`` (owner 2026-11-23; ruling 80 changed what it holds): the older saves Sleep has not read yet —
    ``sources`` the whole breakdown, ``items`` one source's page (newest first) when ``origin`` was asked, else empty."""
    total: int = 0
    sources: list[SleepKeptSource] = Field(default_factory=list)
    origin: Optional[str] = None
    offset: int = 0
    items: list[EpisodeQueueItem] = Field(default_factory=list)


class SleepQueueResponse(CamelModel):
    total: int
    #: 2026-12-02: how many rows really wait (`sleep_queue.waiting`: every row but a filed one), so no client derives it.
    waiting: int = 0
    offset: int = 0
    items: list[SleepQueueItem] = Field(default_factory=list)
    #: Ruling 80 (meaning changed from ruling 62's "kept for lookup"): the older saves Sleep has not read yet, waiting
    #: their turn in the pile; the Sleep page's one line says how many and ``kept_per_night`` (the one constant, how many
    #: Sleep reads a night, newest first). A save waiting for tonight is a row in ``items``, not counted here.
    kept: int = 0
    kept_per_night: int = 0


class CaptureQueueSource(CamelModel):
    """One source's waiting items on a phone's view: how many in all, how many are the asking device's own."""
    origin: str
    count: int
    mine: int = 0


class CaptureQueueItem(CamelModel):
    """One waiting item the asking device sent itself (never another device's)."""
    id: str
    title: Optional[str] = None
    url: Optional[str] = None
    timestamp: str = ""
    state: str = "waiting"          # as `SleepQueueItem.state`
    origin: str = "unknown"
    waiting_since: Optional[str] = None   # as `SleepQueueItem.waiting_since`


class CaptureQueueWaiting(CamelModel):
    """One waiting item on a phone's full view (ruling 101, 2026-12-06): what the Mac's Queue row shows beside its
    title and nothing more — never a preview, a body or a link. ``device`` is the sending device's own name."""
    id: str
    title: Optional[str] = None
    origin: str = "unknown"
    state: str = "waiting"          # as `SleepQueueItem.state`
    reason: Optional[str] = None    # as `SleepQueueItem.reason`
    attempts: int = 0
    change: Optional[str] = None    # new | updated | removed (`episode_revision.waiting_state`)
    waiting_since: Optional[str] = None
    device: Optional[str] = None


class CaptureQueueResponse(CamelModel):
    """``GET /capture/queue`` (a device token's read-only view of tonight's Sleep): counts per source, the asking
    device's own waiting items, every waiting item by title (``items``, ruling 101) and the older saves' count — the
    numbers `GET /sleep/queue` gives the Mac."""
    total: int
    sources: list[CaptureQueueSource] = Field(default_factory=list)
    mine: list[CaptureQueueItem] = Field(default_factory=list)
    items: list[CaptureQueueWaiting] = Field(default_factory=list)
    kept: int = 0
    kept_per_night: int = 0


class SleepEngineRoleChoice(CamelModel):
    """One role's own model in a PUT (``SleepEngineChoice.roles``); a null model clears it."""
    model: Optional[str] = None


class SleepEngineChoice(CamelModel):
    """A PUT body. ``model``/``disambiguation_model`` are ``Optional`` so
    ``sleep_engine_prefs.validate_and_write`` can tell "omitted" from
    "explicitly cleared" via ``model_fields_set`` — the same idiom
    ``routers/connections.py::PrefsBody`` already uses for ``tier``."""
    mode: str
    model: Optional[str] = None
    disambiguation_model: Optional[str] = None
    # R-E13: omitted leaves the stored opt-in alone; false clears it.
    allow_overage: Optional[bool] = None
    # Ruling 85: a model of its own for a role (``writer``, ``researcher``). Omitted leaves every stored role alone; a
    # role given as null, or with a null model, goes back to following the Reader's model; a role not named is kept.
    roles: Optional[dict[str, Optional[SleepEngineRoleChoice]]] = None


class OwnerUpdateRequest(CamelModel):
    """PUT /settings/owner body. `handle`/`email` are stored in owner.json
    only (never in the entity page, never sent anywhere else — CLAUDE.md's
    rail: owner.json holds a name, never a secret, and these two are opt-in
    identity, not credentials)."""

    name: str
    handle: Optional[str] = None
    email: Optional[str] = None


class OwnerSettingsResponse(CamelModel):
    name: str = ""
    handle: Optional[str] = None
    email: Optional[str] = None
    # R1's resolved value — "owner" on a fresh install/bank, the legacy
    # "rodrigo" on a pre-G117 bank until the name is set, else the
    # name-derived slug. Always non-empty.
    observer: str = "owner"
    entity_id: Optional[str] = None


# --- G198: agents that edit pages, and who wrote what ---


class PageEditor(CamelModel):
    harness: str
    label: str
    since: Optional[str] = None


class PageEditorsResponse(CamelModel):
    """``GET/PUT /settings/editors``: the harnesses the person lets edit a page directly, and the local ones they
    could add. Machine-wide (``$CICADA_HOME/editors.json``), never in a bank. ``defaults`` are the agents trusted
    while the person never changed the list (owner, 2026-10-14); ``customized`` says whether they have."""
    trusted: list[PageEditor] = Field(default_factory=list)
    candidates: list[PageEditor] = Field(default_factory=list)
    defaults: list[PageEditor] = Field(default_factory=list)
    customized: bool = False


class PageEditorsUpdate(CamelModel):
    """A patch: ``{harness: true}`` adds one, ``{harness: false}`` removes it."""
    trusted: dict[str, bool] = Field(default_factory=dict)


# --- ruling 84 (2026-11-26): the folders Cicada's own agent may read, the person's choice ---


class AgentFolder(CamelModel):
    """One row of the list: a folder of the person's home by name (never its path), its state (``default``, ``on``, ``off``,
    ``refused``, ``protected``), the rule's own verdict (``why``), whether a choice can change it, and the reason in words."""
    id: str
    name: str
    state: str
    why: str = ""
    granted: bool = False
    locked: bool = False
    added: bool = False
    reason: str = ""


class OutboundSwitch(CamelModel):
    """One thing Cicada asks for on its own (``services/outbound.py``): whether it is on, and what holds it off."""
    id: str
    on: bool
    fixed: bool = False
    off_with: str | None = None


class OutboundResponse(CamelModel):
    switches: list[OutboundSwitch] = Field(default_factory=list)


class OutboundUpdate(CamelModel):
    switches: dict[str, StrictBool] = Field(..., min_length=1, max_length=32)


class AgentFoldersResponse(CamelModel):
    folders: list[AgentFolder] = Field(default_factory=list)


class TrainingRecordStatus(CamelModel):
    """``GET /settings/training-record`` (G283, ruling 115): counts and sizes, never a word of a record."""
    on: bool = False
    records: int = 0
    since: str | None = None
    bytes: int = 0
    max_bytes: int = 0
    #: ``full``, ``disk`` or ``key`` when nothing new is kept although it is on.
    stopped: str | None = None
    missed: int = 0


class TrainingRecordUpdate(CamelModel):
    on: bool


class AgentFolderChange(CamelModel):
    folder: str = Field(..., max_length=1024)
    on: bool = True


class AgentFolderAdd(CamelModel):
    path: str = Field(..., max_length=4096)


class AgentFolderRemove(CamelModel):
    folder: str = Field(..., max_length=1024)


class BlameCommit(CamelModel):
    hash: str
    date: str
    subject: str = ""
    author: str = "unknown"
    author_kind: str = "unknown"
    author_provider: Optional[str] = None
    # An agent edit's reason (its commit's `Reason:` line); None for every other commit.
    reason: Optional[str] = None
    trigger: Optional[str] = None
    # "user" when the person applied an agent's proposed edit (the commit names both).
    accepted_by: Optional[str] = None


class BlameContributor(CamelModel):
    author: str
    author_kind: str = "unknown"
    author_provider: Optional[str] = None
    lines: int = 0
    last_date: Optional[str] = None
    commits: list[str] = Field(default_factory=list)   # newest first


class BlameSection(CamelModel):
    title: str
    line_start: int
    line_end: int
    contributors: list[BlameContributor] = Field(default_factory=list)


class BlameLine(CamelModel):
    line: int
    section: str
    commit: Optional[str] = None


class PageBlameResponse(CamelModel):
    """``GET /entities/{id}/blame``: who wrote each section of the page's prose, when and why — from git, never
    stored (`page_blame`). ``lines`` only with ``?lines=true``. Not a Store domain: the app reads it when the card's
    Where this comes from opens and caches it in memory."""
    entity_id: str
    commits: list[BlameCommit] = Field(default_factory=list)
    sections: list[BlameSection] = Field(default_factory=list)
    uncommitted_lines: int = 0
    lines: Optional[list[BlameLine]] = None
    # G198 review B3: the blame is still running (or git could not answer in time). The app keeps its last copy and
    # asks again; nothing here is an empty page.
    pending: bool = False


# --- Conversation Upload ---


class ConversationUploadResponse(CamelModel):
    status: str
    episodes_created: int
    # G20 delta re-import: episodes rewritten in place because a re-exported
    # thread grew/changed (same source_id, new content). Wire = episodesUpdated.
    episodes_updated: int = 0
    duplicates_skipped: int
    message: str
    source: str = "unknown"


# --- Memory Banks (M6) ---


class BankInfo(CamelModel):
    name: str
    active: bool = False
    entity_count: int = 0
    episode_count: int = 0
    created_at: str = ""
    description: str = ""
    # G139 R-O18 — the in-place bank that IS the memory folder; the app hides
    # it from Delete (the server refuses it too, 409).
    legacy: bool = False
    # G117 round 4 (T-Demo) — `demo_guard.is_demo`: the demo banner and the
    # tour's demo stops read it; never inferred from the name (R-CS10).
    demo: bool = False
    # G181 phase 2 — the bank's identity in banks.yaml (a random hex id), what a client on another machine compares
    # instead of a path. None for a bank the backend has not given one yet.
    id: Optional[str] = None


class BankListResponse(CamelModel):
    banks: list[BankInfo] = []
    active: str = ""


class BankTrashResponse(BankListResponse):
    """G139 — the roster after a delete, and where the bank went, relative to
    the memory folder (never an absolute path on the wire)."""
    trashed_to: str = ""


class BankExportContents(CamelModel):
    """What an export without history holds, and how many values of each kind it masks (`sensitive_text.KINDS`)."""
    pages: int = 0
    conversations: int = 0
    masked: dict[str, int] = {}
    locked_notes: int = 0


class SearchIndexStatus(CamelModel):
    """G139 — Settings → Privacy & data's search-index row. `state` is
    `search_index.ensure_fresh`'s own word."""
    state: str
    built_at: Optional[str] = None
    documents: Optional[int] = None


class BankCreateRequest(CamelModel):
    name: str
    description: Optional[str] = None


class BankDuplicateRequest(CamelModel):
    new_name: str


class BankRenameRequest(CamelModel):
    new_name: str


class BankOrderRequest(CamelModel):
    """The memory switcher's order: every bank's name, first to last (app-fixes-1109)."""

    names: list[str]


# --- Chat-history import (M7) ---


class BankImportDateRange(CamelModel):
    # Min / max original conversation date (YYYY-MM-DD) across staged episodes.
    # Both ``None`` when nothing dated was staged (e.g. memories-only import).
    from_: Optional[str] = Field(default=None, alias="from")
    to: Optional[str] = None


class BankImportResponse(CamelModel):
    episodes_staged: int = 0
    # G20 delta re-import: episodes rewritten in place for grown/changed threads
    # (same source_id, new content). Wire = episodesUpdated.
    episodes_updated: int = 0
    duplicates_skipped: int = 0
    date_range: BankImportDateRange = Field(default_factory=BankImportDateRange)
    format: str = "unknown"
    # G87 / Wave-1 1.6: whether `{name}` is the bank Sleep actually consolidates.
    # An import into a NON-active bank stages real episodes that nothing will
    # ever process — the app branches its toast on this rather than showing a
    # plain success message that silently hides the consequence.
    active: bool = False
    # Track I T2 (R-IA10): the shim now runs the one pipeline, which knows both.
    vendor: Optional[str] = None
    origin: Optional[str] = None


# --- One intake (Track I T2/T2b) ---


class IntakeIgnored(CamelModel):
    """A file the export carries that is not a conversation, said by name."""

    name: str
    reason: str


class IntakeCounts(CamelModel):
    conversations: int = 0
    memories: int = 0
    projects: int = 0
    prompts: int = 0
    items: int = 0
    # G219: a Notion export's plain pages and database rows.
    pages: int = 0
    rows: int = 0
    # G190: a Claude export's artifacts, read as documents.
    artifacts: int = 0


class IntakeDelta(CamelModel):
    """What an import WOULD do, from ``intake.plan`` (G20 made visible first)."""

    new: int = 0
    grown: int = 0
    unchanged: int = 0


class IntakeTitle(CamelModel):
    title: str
    date: Optional[str] = None
    #: ROR-126 — the chat's identity across re-exports (``import_choices.key_for``), what the app sends back to leave
    #: it out. ``status`` is what an import would do to it; ``deselected`` is a chat the person left out of an earlier
    #: import into this bank (offered unticked, never counted as new).
    key: Optional[str] = None
    status: Optional[Literal["new", "grown", "unchanged"]] = None
    deselected: bool = False


class IntakeSniffResponse(CamelModel):
    """``POST /intake/sniff`` — what a dropped file is, staging nothing (G71 §4.3).

    ``recognized`` false with ``reason`` null and ``ignored`` set is a quiet
    skip (a lone ``user.json``); with a ``reason`` it is a file the app should
    name as unreadable, in these words."""

    recognized: bool = False
    kind: Literal["chat", "saved", "unknown"] = "unknown"
    vendor: Optional[str] = None
    origin: Optional[str] = None
    platform: Optional[str] = None
    members: list[str] = []
    ignored: list[IntakeIgnored] = []
    counts: IntakeCounts = Field(default_factory=IntakeCounts)
    date_range: Optional[BankImportDateRange] = None
    delta: IntakeDelta = Field(default_factory=IntakeDelta)
    titles: list[IntakeTitle] = []
    titles_truncated: bool = False
    reason: Optional[str] = None
    warnings: list[str] = []
    #: A saved-content file's watch history (G71, 2026-10-16): left out when the sniff did not ask for it, else the
    #: videos and days it becomes. The app shows its "Include watch history" switch when either is non-zero.
    history_excluded: int = 0
    history_videos: int = 0
    history_days: int = 0


class IntakeJobRef(CamelModel):
    id: str
    total: int = 0


class IntakeImportResponse(CamelModel):
    """``POST /intake/import``. With ``job`` set (a 202, Track I T2b) the counts
    are what was known at acceptance; poll ``GET /intake/jobs/{id}``."""

    episodes_staged: int = 0
    episodes_updated: int = 0
    duplicates_skipped: int = 0
    date_range: BankImportDateRange = Field(default_factory=BankImportDateRange)
    format: str = "unknown"
    active: bool = True
    bank: str = "default"
    vendor: Optional[str] = None
    origin: Optional[str] = None
    members: list[str] = []
    ignored: list[IntakeIgnored] = []
    job: Optional[IntakeJobRef] = None


class IntakeJobStatus(CamelModel):
    """``GET /intake/jobs/{id}`` — process-local; gone after a restart or an hour."""

    id: str
    total: int = 0
    staged: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    done: bool = False
    error: Optional[str] = None


# --- Agent wiring (Track I T3, read-only) ---


class AgentWiringStep(CamelModel):
    """One command the APP may run after the person's click (spec decision 14).
    ``display == shlex.join(argv)`` so the disclosure can never show one thing
    and run another; ``touches`` are ``~/``-relative (R-IA15)."""

    #: ``plugin`` / ``plugin-off``: Antigravity, whose one plugin carries the server and the hooks. A step missing here
    #: fails the whole answer, not its row, so ``test_agent_wiring`` runs every adapter's steps through this model.
    step: Literal["mcp", "hook", "flush", "autorecall", "autorecall-off", "agents-md", "plugin", "plugin-off"]
    display: str
    argv: list[str]
    touches: list[str] = []


class AgentWiringRow(CamelModel):
    """One harness. ``recall: unknown`` is a probe that timed out or could not
    run — never ``off``, or the app would offer an ``mcp add`` that fails on a
    registered server. ``autosave: invalid`` is a settings file that does not
    parse (F8: ``registry.status`` alone would have said ``absent``).
    ``autorecall`` (G149) is the recall hooks' state; ``autorecall_on``/
    ``autorecall_off`` are what the Agents page runs, apart from ``connect``."""

    id: str
    installed: bool = False
    binary: Optional[str] = None
    recall: Literal["on", "off", "unknown"] = "off"
    autosave: Literal["on", "off", "stale", "invalid", "n/a"] = "n/a"
    # G110 gate A: the PreCompact/SessionEnd capture flushes, apart from
    # ``autosave`` (the Stop hook alone), so an install from before them reads on.
    autosave_flush: Literal["on", "off", "stale", "invalid", "n/a"] = "n/a"
    flush_on: list[AgentWiringStep] = []
    connect: list[AgentWiringStep] = []
    detail: Optional[str] = None
    autorecall: Literal["on", "off", "stale", "invalid", "n/a"] = "n/a"
    autorecall_on: list[AgentWiringStep] = []
    autorecall_off: list[AgentWiringStep] = []
    # 2026-10-23, Codex only: Cicada's marked block in ``~/.codex/AGENTS.md`` (``on | off | stale | invalid``); while it
    # is off or stale, ``connect`` carries the ``agents-md`` step that adds it.
    agents_md: Literal["on", "off", "stale", "invalid", "n/a"] = "n/a"
    # Integration support/evidence, separate from MCP registration and hook config. ``via: plugin`` (owner
    # 2026-10-19): Claude Code reaches Cicada through the Cicada plugin, which carries the server and every hook, so
    # the row is on and offers no argv.
    capabilities: dict[str, str] = {}


class AgentWiringResponse(CamelModel):
    """``GET /agents/wiring``. ``python``/``repo``/``memory`` ride along so the
    app can pin its allowlist to the same checkout (R-IA28) and build Cursor's
    deep link against the live memory root."""

    agents: list[AgentWiringRow] = []
    python: str = ""
    repo: str = ""
    memory: str = ""


class AgentSetupConfig(CamelModel):
    """A config merge the APP performs (round 4 D5): backup first, merge never
    replace, an unparseable file left untouched. ``path`` is ``~``-relative."""

    path: str
    key: str
    value: dict[str, Any]


class AgentSetupResponse(CamelModel):
    """``GET /agents/setup?harness=`` (round 4 C5, G76). ``kind`` says which of
    ``prompt`` / ``argv`` / ``display`` (a paste-into-your-agent prompt naming
    exactly those commands, ``display == shlex.join(argv)``), ``deeplink`` or
    ``config`` is set. A ``prompt`` with ``argv: []`` (OpenCode, Hermes,
    OpenClaw) is a config registration the agent performs itself, with
    ``config`` riding along for doing it by hand (round 4 C8, R-AG3); ``other``
    is the same with no ``config`` — any agent, its own MCP settings. A
    ``deeplink`` (Cursor) also carries a ``prompt`` for Cursor's own agent.
    ``remote`` is produced by ``claude``/``chatgpt``/``grok``: ``display`` holds
    exactly the two steps before Confirm on the G135 connector and ``note`` the
    honesty line; nothing is set to run (R-AG19)."""

    harness: str
    kind: Literal["prompt", "deeplink", "config-merge", "remote"]
    title: str
    prompt: Optional[str] = None
    argv: Optional[list[list[str]]] = None
    display: Optional[list[str]] = None
    deeplink: Optional[str] = None
    config: Optional[AgentSetupConfig] = None
    note: Optional[str] = None


class AgentLiveRow(CamelModel):
    """One agent's live ✓ (round 4 C8, R-AG5). ``via``: ``mcp`` (Cicada's stdio
    server saw it initialize), ``remote`` (a connector made for it was used) or
    ``config`` (its own MCP config names Cicada, not seen yet); null while not
    connected. ``last_seen_at`` is the latest sighting, even while disconnected.
    ``last_called_at`` (onboarding v3, additive) is the latest tool call — the agent asking Cicada something, never
    a connect or a harness's wiring check; null until one (``agent_seen.CALL_VIAS``). ``configured`` (additive,
    2026-12-01) is whether its own config names Cicada right now, apart from any sighting. ``last_local_at`` (additive,
    2026-12-22) is the latest sighting on one of the person's computers, never through the remote connector."""

    id: str
    connected: bool = False
    last_seen_at: Optional[str] = None
    via: Optional[Literal["mcp", "remote", "config"]] = None
    last_called_at: Optional[str] = None
    configured: bool = False
    last_local_at: Optional[str] = None


class AgentLiveResponse(CamelModel):
    """``GET /agents/live`` — polled while the Agents page is visible; not a Store
    domain, no ETag (a tiny body that changes by the second)."""

    agents: list[AgentLiveRow] = []


# --- Sources (media ingestion) ---


class SourceSaveRequest(CamelModel):
    url: str
    note: Optional[str] = None
    tags: list[str] = []
    # G48: conversation provenance from a live MCP client (`cicada_save_url`).
    # Optional — the menu-bar quick action and the app's paste field send none.
    session_id: Optional[str] = None
    harness: Optional[str] = None
    project_dir: Optional[str] = None
    # G91 (2026-11-30) — the reason given WITH the save (a paired phone's share sheet, where the save and its reason are
    # one act and one queued item): the record `POST /sources/saved-why` writes, by the same writer. When it carries
    # words, `note` is not written (it is what a server from before this field keeps). Additive: an older client sends none.
    why: Optional["SaveWhy"] = None
    # When a paired phone made the save (aware ISO), for a link sent with no reason: its outbox may hold it for days. A
    # time that is naive, in the future or before the phone was paired is ignored (the arrival time stands); a reason's
    # own `why.at` wins. Additive: an older Mac ignores it, an older client sends none.
    at: Optional[str] = None


class SaveWhy(CamelModel):
    """A save's reason sent with the save: reason keys and/or the person's own words, and when they said it."""

    model_config = ConfigDict(extra="forbid")
    reasons: list[str] = []
    text: Optional[str] = None
    # 2026-12-05 — the taste ladder: "Not for me" (`reject`) or a like, and the three optional rows (at most 5 picks
    # each, 40 characters each). Additive; sent only to a backend whose options carry `taste`.
    stance: Optional[str] = None
    feels: list[str] = []
    feels_like: list[str] = []
    ingredients: list[str] = []
    # When the person saved it on their device (aware ISO, not in the future). A phone's outbox may hold a save for
    # days, so this is not bounded by age; it dates the reason and, for a new link, the save itself.
    at: Optional[str] = None


class SourceSaveResponse(CamelModel):
    status: str
    media_entity_id: str
    episode_id: str
    title: str
    media_type: str
    thumbnail: Optional[str] = None
    message: str
    note_episode_id: Optional[str] = None  # G140 Q-R10 — the kept note's episode on a duplicate
    # G91 — the reason as recorded, when the save carried one (`why`). Absent from a server before the field, which
    # tells the sender its words were kept as a note instead.
    saved_why: Optional["SavedWhyRecord"] = None


class SourceUploadResponse(CamelModel):
    # Mirrors ConversationUploadResponse on the wire (status/episodesCreated/
    # duplicatesSkipped/message/source) so the shipped Swift client can decode
    # one shape for both upload flows. ``episodes_created`` is the count queued
    # after dedup; enrichment + writes finish in the background.
    status: str
    episodes_created: int
    duplicates_skipped: int
    message: str
    source: str = "unknown"


class SourceUploadCollection(CamelModel):
    """One grouping inside an export — an IG collection, a YT playlist, a
    Pinterest board, a bookmark folder — with how many items it holds."""

    name: str
    kind: str = "list"
    count: int = 0


class SourceUploadPreview(CamelModel):
    """`POST /sources/upload?preview=true` — what a dropped export CONTAINS.

    Staging-free by contract: answering this request writes no episode, no
    entity, no url_index entry and no commit, and touches no network.
    ``recognized`` is false both for a file we cannot parse at all and for one
    whose format we recognize but which yields nothing — ``warnings`` says which.
    """

    recognized: bool = False
    platform: str = "unknown"
    total: int = 0
    collections: list[SourceUploadCollection] = []
    warnings: list[str] = []
    #: G71 (2026-10-16): watch history left out (the caller did not ask for it), or — asked for — the watched
    #: videos and the days they become (one episode per day, never saves). Lets a drop offer the switch.
    history_excluded: int = 0
    history_videos: int = 0
    history_days: int = 0


class SourceRssRequest(CamelModel):
    # Exactly one of feed_xml / feed_url is required. ``feed_xml`` is the
    # keyless/offline path (paste or fetched-elsewhere XML); ``feed_url`` only
    # works when the network-fetch flag is enabled server-side.
    feed_xml: Optional[str] = None
    feed_url: Optional[str] = None
    tags: list[str] = []


class ReadState(CamelModel):
    """G166: how a saved link was read, and whether an agent may be asked to.

    ``status`` is ``none`` (never read, and no ask), ``waiting`` (the person asked
    an agent), ``ok`` (an agent read it), or the agent's outcome ``needs_login`` |
    ``blocked`` | ``not_found`` | ``failed``. ``by``/``tier`` are ``agent`` only
    when an agent read it. ``via`` is what the agent SAID it read with —
    self-reported, never proof; ``harness`` is the connection's label.
    ``askable``/``reason`` let the app decide "Ask an agent" without a host table
    of its own: ``askable`` false carries the plain sentence why (agent reading
    off, a video, a secret-bearing link) — never a site, because "Ask an agent" on
    one page is the person's own consent for it. ``wall`` (``walled`` | ``login`` |
    ``consent`` | ``refused``) is present when Cicada's own reader could not read
    the page and it holds no words; ``siteKey``/``siteLabel``/``siteAllowed`` name
    the site the person can let an agent read, and ``queuedBy: site`` marks a
    ``waiting`` that comes from that permission rather than from an ask."""

    by: Optional[str] = None
    status: str = "none"
    tier: Optional[str] = None
    at: Optional[str] = None
    asked_at: Optional[str] = None
    via: Optional[str] = None
    harness: Optional[str] = None
    note: Optional[str] = None
    host: Optional[str] = None
    wall: Optional[str] = None
    site_key: Optional[str] = None
    site_label: Optional[str] = None
    site_allowed: Optional[bool] = None
    site_icon_host: Optional[str] = None
    queued_by: Optional[str] = None
    askable: bool = False
    reason: Optional[str] = None


class MediaSourceItem(CamelModel):
    media_entity_id: str
    url: str
    title: str
    media_type: str
    site: Optional[str] = None
    # Owner 2026-10-20 — the key the item's own site mark is drawn under (`reading_hosts.site_of` over the link's URL:
    # a walled family's name, else the registrable domain), so every surface asks the same site and the same cache.
    # A name, never a URL; None when the URL names no valid site. Additive.
    site_key: Optional[str] = None
    channel: Optional[str] = None
    thumbnail: Optional[str] = None
    # `EntityMedia.preview`'s twin: the stored copy of the page's own picture, from the page alone. Additive.
    preview: Optional[str] = None
    saved_at: str
    tags: list[str] = []
    status: str = "active"
    related_count: int = 0
    # §3.4 relevance: confidence x recency-decay x personal weight, in [0,1].
    relevance: float = 0.0
    personal_relevance: Optional[str] = None
    # G99d — the user's actual save/bookmark/like date, recovered from the
    # source export (see api/services/saved_at.py). Distinct from `saved_at`
    # above, which — despite its name — has always meant "when Cicada
    # ingested the item" (kept as-is rather than rewritten out from under
    # existing readers). `None` means unknown, never a guess. Recency sorts
    # (GET /sources ?sort=recent, the app's Recent toggle) should prefer this
    # and fall back to `saved_at`.
    content_saved_at: Optional[str] = None
    # G245 (2026-12-21) — the day it was saved, only when that is known (null for a save a list held before Cicada first
    # read it), the day the post itself was published, and where "newest saved" puts it (seconds, bigger is newer; a
    # number to order by, never a date to show). A client that shows one day shows `day`, else `posted` as such, else none.
    day: Optional[str] = None
    posted: Optional[str] = None
    saved_sort: float = 0.0
    # G191 — the person's answer to "What made you save this?", read from the link's episode (the one record of it),
    # with when they said it and when the browser says the bookmark was made. `None` when nobody was asked or the
    # person dismissed the question. Additive and defaulted: an older client is unaffected.
    saved_why: Optional["SavedWhyRecord"] = None
    # G191 v3 — every answer, oldest first (a bookmark removed and saved again keeps one dated reason per moment of
    # saving); `saved_why` is the newest of them. Empty when nobody was asked.
    saved_why_history: list["SavedWhyRecord"] = []
    # G191 v3 — the newest moment this link was saved by the browser's own clock (the episode's `added_at`, or a later
    # re-save an answer names): the menu bar's bookmark history orders by it. `None` when the browser kept no instant.
    last_saved_at: Optional[str] = None
    # G191 v3 — the newest site-capture thumbnail Cicada holds for this page (ruling 25; `/explore/captures/...`,
    # served from the bank), for the bookmark history's row. `None` when the page was never captured.
    capture_thumb: Optional[str] = None
    # G191 v4 — the browsers this bookmark has left: one entry per browser whose bookmark file no longer holds it, with
    # the sync instant that first saw it gone (`bookmark_seen` `left`). Cicada keeps the bookmark; this is its status.
    # Empty while every browser that had it still does, and for a link no browser synced.
    left_browser: list["BookmarkLeft"] = []
    # Ruling 87 (owner 2026-11-30) — since when this save is off the list it was saved on (an unbookmark, an unsave on
    # the site, an unstar, a bookmark gone from every browser), as an ISO instant with its zone; null while it is
    # kept. One field for every source: a card draws "Unsaved" and the day from it. Saving it again clears it.
    unsaved_at: Optional[str] = None
    # G221 (2026-11-23) — the site's own folders this save is filed in (`save_folders`), and the reasons those folders
    # carry: a folder's reason is said about the FOLDER and a save inherits it only while it has none of its own, so
    # it is never in `savedWhy`. Additive and defaulted: an older client is unaffected.
    save_folders: list["SaveFolderRef"] = []
    folder_why: list["FolderWhy"] = []
    # G102 cheap slice (R12): the link's own description — OpenGraph at ingest
    # or the Sleep-tail backfill's summary — cut at ~280 chars on a word
    # boundary, and the ids of the entities the page is `about` (the media
    # page's `related:` list, written only by `link_recon`). Both additive and
    # defaulted so an older client is unaffected; `None`/`[]` mean the link
    # has not been described/related yet, never a guess.
    description: Optional[str] = None
    about: list[str] = []
    # G124 R6 — the media entity's own `origin:` / `folder:` frontmatter
    # (written by media_ingestor.write_media_entity) so the Sources page can
    # filter the Feed's items to one source and group them by bookmark folder,
    # Pinterest board or iCloud device without a second endpoint. Optional:
    # a page ingested before origins were stamped simply has neither.
    #: G181 phase 3: the id of the person's device whose token posted the save (its episode's ``device``); null for
    #: what the server's own machine saved.
    device: Optional[str] = None
    origin: Optional[str] = None
    folder: Optional[str] = None
    # Track V (R-V2/R15) — read back from the media page's own `media:` block,
    # exactly where `site`/`channel` above already come from, and NOT from
    # `url_index.json`: putting them in the index too would create a second
    # thing to migrate and a second thing to disagree. Additive + defaulted,
    # and no ETag input changes (`/sources` still ETags over the same
    # components), so the ship-together rule is satisfied by there being
    # nothing to ship. Wire names: `provider`, `durationS`.
    provider: Optional[str] = None
    duration_s: Optional[int] = None
    # G133 — `paper` for a paper page (R-LS14), with the byline the Feed row
    # shows and searches; both absent for every other media row.
    kind: Optional[str] = None
    paper: Optional[PaperSummary] = None
    # G166 — additive and defaulted: an older client and every older ETag body
    # decode unchanged. `None` for a video or a paper (not read here); otherwise
    # the read state and whether "Ask an agent" is on offer.
    read: Optional[ReadState] = None


class SourceListResponse(CamelModel):
    items: list[MediaSourceItem]
    total: int


class ChromiumBookmarksFile(CamelModel):
    """Round 4 (C9): one Chromium-family browser's default-profile `Bookmarks`
    JSON, read by the app (the backend never opens a profile). ``browser`` is a
    `bookmark_sync.CHROMIUM_BROWSERS` key."""

    browser: str
    data_b64: str


class BookmarkSyncRequest(CamelModel):
    # The bookmark files the companion app read, base64-encoded. Each field is
    # optional, but the route answers 422 unless at least one carries data:
    # the backend never reads a browser's file itself (the `~/Library` rail).
    # `forbid` (round 4 phase A final review, finding 3): an unknown field is
    # a 422, never silently dropped — that is how a pre-round-4 route saw no
    # data in a `chromium`-only body and read Chrome's file instead.
    model_config = ConfigDict(extra="forbid")
    chrome_data_b64: Optional[str] = None
    safari_data_b64: Optional[str] = None
    # Round 4 (C9) — the Chromium family beside Chrome's legacy field.
    chromium: Optional[list[ChromiumBookmarksFile]] = None
    # R5 — exact folder-path prefixes at segment boundaries; "" = everything;
    # omitted = everything (unchanged behaviour).
    folders: Optional[list[str]] = None


class BookmarkSyncSourceSummary(CamelModel):
    origin: str
    # R4 — the `sync_state.json` key this source's sync stamped
    # (`chrome-bookmarks` / `safari-bookmarks`), so the app can refresh
    # exactly the channel row that changed.
    channel: str = ""
    found: int = 0
    new: int = 0
    skipped: int = 0
    # R-SR13 — Safari only; 0 for every other browser.
    reading_list: int = 0
    favorites: int = 0
    # G191 — this channel had no seen-set before this pass: a first sync, which never asks why.
    first_sync: bool = False


class FreshBookmark(CamelModel):
    """G191 — one bookmark this sync newly saved. `added_at` is the browser's own instant (aware UTC), when the
    file records one (Chrome; Safari's Reading List); absent, never a guess."""

    url: str
    title: str = ""
    origin: str = ""
    channel: str = ""
    episode_id: str = ""
    media_entity_id: str = ""
    added_at: Optional[str] = None
    # G191 v3 — a link Cicada already held, saved again in this browser (removed and bookmarked again): a new moment
    # of saving, asked about like a new one (`bookmark_sync._resaved`).
    resave: bool = False


class BookmarkSyncResponse(CamelModel):
    new: int
    skipped: int
    sources: list[BookmarkSyncSourceSummary] = []
    # G129 slice 2 — how many `removal` inbox items this sync proposed, and
    # (mutually exclusive in practice, but both default absent) why none were
    # computed when the rails refused (folder-scope mismatch since the last
    # sync on some channel this pass touched).
    removals_proposed: int = 0
    removals_skipped: Optional[str] = None
    # G191 v4 — how many links this sync marked as gone from their browser (a status, never a question; the removal
    # question above is never asked for a bookmark any more, so `removals_proposed` stays 0).
    left_marked: int = 0
    # G191 — what this sync newly saved (at most `bookmark_sync.FRESH_CAP`) and how many in all.
    fresh: list[FreshBookmark] = []
    fresh_total: int = 0


class SavedWhyEarlier(CamelModel):
    """An edited answer's earlier wording, kept for the history the app shows."""

    reasons: list[str] = []
    labels: list[str] = []
    project: Optional[str] = None
    text: Optional[str] = None
    at: Optional[str] = None
    via: Optional[str] = None
    # 2026-12-05 — the taste ladder as stored: `like` (default) or `reject`, and his picks per row.
    stance: str = "like"
    feels: list[str] = []
    feels_like: list[str] = []
    ingredients: list[str] = []


class SavedWhyRecord(CamelModel):
    """G191 — the person's answer to "What made you save this?" on a saved link's source record: the reason keys
    (with their labels), the project it was for, their own words, when they said it (`at`) and when the browser
    says the bookmark was made (`added_at`)."""

    reasons: list[str] = []
    labels: list[str] = []
    project: Optional[str] = None
    text: Optional[str] = None
    at: Optional[str] = None
    added_at: Optional[str] = None
    # G191 v3 — when the person last changed this answer (`PUT /sources/saved-why`); `None` when never.
    edited_at: Optional[str] = None
    # 2026-11-23 — where it was given: an origin key ("chrome-bookmark", "cicada"); `None` before this was recorded.
    via: Optional[str] = None
    # 2026-11-23 — what the answer said before each edit, oldest first (`at`: when those words were set).
    before: list[SavedWhyEarlier] = []
    # 2026-12-05 — the taste ladder as stored: `like` (default) or `reject`, and his picks per row.
    stance: str = "like"
    feels: list[str] = []
    feels_like: list[str] = []
    ingredients: list[str] = []


class BookmarkLeft(CamelModel):
    """G191 v4 — "No longer in Chrome since Oct 15": which browser (its name and its channel) and since when."""

    browser: str
    channel: str
    since: str


class SaveFolderRef(CamelModel):
    """G221 — one folder a save is filed in on its site: the site's origin key and the name as the site shows it."""

    origin: str
    name: str


class FolderWhy(CamelModel):
    """G221 — the reason a folder carries (said about the folder, never about the save), as a save in it inherits it:
    always `inherited`, so no surface can show it as the person's own answer about that save."""

    origin: str
    folder: str
    reasons: list[str] = []
    labels: list[str] = []
    text: Optional[str] = None
    at: Optional[str] = None
    edited_at: Optional[str] = None
    inherited: bool = True


MediaSourceItem.model_rebuild()


class SavedWhyRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    reasons: list[str] = []
    project: Optional[str] = None
    text: Optional[str] = None
    # Review B1 — when the person answered, as the app recorded it: an answer the app held through Sleep's write
    # window (a 409) or a backend restart keeps its own time. Aware, not in the future, at most a day old.
    at: Optional[str] = None
    # G191 v3 — the moment of saving this answers (the browser's instant from the sync's `fresh` item), so an answer
    # for a bookmark saved again is a new dated reason and the same moment answered again replaces its own.
    added_at: Optional[str] = None
    # 2026-11-23 — where the answer was given, as an origin key ("chrome-bookmark", "cicada").
    via: Optional[str] = None


class FolderReasonRequest(CamelModel):
    """G221 — give a site's folder ONE reason (or change the one it has): the keys of a save's own answer and/or a few
    words. `dry_run` writes nothing and says how many saves it would queue for the next run; more than 100 need `confirm`."""

    model_config = ConfigDict(extra="forbid")
    site: str
    folder: str
    reasons: list[str] = []
    text: Optional[str] = None
    dry_run: bool = False
    confirm: bool = False


class FolderReasonCounts(CamelModel):
    """How many saves filed in the folder: all, queued for Sleep's next run by this change (``makes_readable``: the older
    pile and the saves with nothing to read, each a model read), not in the pile already, and, on a clear, no longer
    carrying the folder's reason."""

    saves: int = 0
    makes_readable: int = 0
    already_readable: int = 0
    no_longer_readable: int = 0


class FolderReasonResponse(CamelModel):
    origin: str
    folder: str
    reason: Optional[SavedWhyRecord] = None
    changed: bool = False
    #: False for a dry run, and for a change held back until `confirm` (`needs_confirm`); nothing was written.
    applied: bool = False
    needs_confirm: bool = False
    counts: FolderReasonCounts = FolderReasonCounts()


class SiteFolderRow(CamelModel):
    name: str
    saves: int = 0
    #: Saves filed here in the older pile, not read yet (ruling 80; the name is kept): what a reason given to this
    #: folder would queue for the next run.
    index_only: int = 0
    reason: Optional[SavedWhyRecord] = None


class SiteFoldersResponse(CamelModel):
    site: str
    origin: str
    saves: int = 0
    unfiled: int = 0
    folders: list[SiteFolderRow] = []


class SavedWhyEditRequest(CamelModel):
    """G191 v3 — the person changes one answer, named by when it was given (`at`)."""

    model_config = ConfigDict(extra="forbid")
    url: str
    at: str
    reasons: list[str] = []
    project: Optional[str] = None
    text: Optional[str] = None
    via: Optional[str] = None
    # 2026-12-05 — the taste ladder: "Not for me" (`reject`) or a like, and the three optional rows (at most 5 picks
    # each, 40 characters each). Additive; sent only to a backend whose options carry `taste`.
    stance: Optional[str] = None
    feels: list[str] = []
    feels_like: list[str] = []
    ingredients: list[str] = []


class SavedWhyResponse(CamelModel):
    episode_id: str
    media_entity_id: str = ""
    saved_why: SavedWhyRecord
    # G191 v3 — every answer on the link now, oldest first.
    history: list[SavedWhyRecord] = []


class BookmarkRemoveRequest(CamelModel):
    """G191 v3 — forget a bookmark in Cicada (the media page archived, its episode tombstoned)."""

    model_config = ConfigDict(extra="forbid")
    url: str


class BookmarkRemoveResponse(CamelModel):
    episode_id: str
    media_entity_id: str = ""
    status: str = "archived"


class SavesFilter(CamelModel):
    """Which saves, as ``GET /saved/items`` filters them (`saved_items.SavedFilter`)."""

    model_config = ConfigDict(extra="forbid")
    source: str | None = Field(None, max_length=120)
    stream: str | None = Field(None, max_length=120)
    folder: str | None = Field(None, max_length=200)
    author: str | None = Field(None, max_length=80)
    account: str | None = Field(None, max_length=80)
    group: str | None = Field(None, max_length=80)
    q: str | None = Field(None, max_length=200)


class SavesRemoveRequest(CamelModel):
    """G245 — remove many saves from Cicada in one step: ``ids`` (their pages) or everything a ``filter`` keeps.
    ``expect`` is the number the person confirmed; without it, or when the number is another by now, nothing is
    written and the answer says how many there are."""

    model_config = ConfigDict(extra="forbid")
    ids: list[str] | None = Field(None, max_length=10_000)
    filter: SavesFilter | None = None
    #: With ``filter``: the saves the person took out of "select all".
    except_ids: list[str] = Field(default_factory=list, max_length=10_000, alias="except")
    expect: int | None = Field(None, ge=1)


class SavesRemoveResponse(CamelModel):
    #: How many saves the request names now.
    count: int
    #: Nothing was written: ask the person about ``count``, then send it as ``expect``.
    needs_confirm: bool = False
    #: The saves removed, for an Undo (`POST /sources/saves/restore`).
    removed: list[str] = Field(default_factory=list)


class SavesRestoreRequest(CamelModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(..., min_length=1, max_length=10_000)


class SavesRestoreResponse(CamelModel):
    restored: int


class SavedWhyOption(CamelModel):
    key: str
    label: str


class SavedWhyProject(CamelModel):
    id: str
    name: str


class SavedWhyOptions(CamelModel):
    reasons: list[SavedWhyOption] = []
    #: G191 v7 — the reason bank the panel suggests a few from; `reasons` stays the fixed row.
    more: list[SavedWhyOption] = []
    projects: list[SavedWhyProject] = []
    max_text: int = 500
    #: 2026-12-05 — the taste rows' chips (`saved_why.taste_options`); absent from an older backend.
    taste: Optional["SavedWhyTaste"] = None


class SavedWhyTasteChip(CamelModel):
    label: str
    uses: int = 0
    last: Optional[str] = None
    sites: list[str] = []


class SavedWhyTaste(CamelModel):
    """2026-12-05 — Feels, Feels like and Ingredients chips, best first, from his own past picks and words by code;
    `design_sites`: sites where he picked The design on 2+ saves (a later save from one is a design save)."""

    feels: list[SavedWhyTasteChip] = []
    feels_like: list[SavedWhyTasteChip] = []
    ingredients: list[SavedWhyTasteChip] = []
    design_sites: list[str] = []
    max_items: int = 5
    max_chars: int = 40


class SavedWhySuggestRequest(CamelModel):
    """G191 v7 — the saved link the panel asks the search model about (never stored, never logged)."""
    url: str
    title: str = ""


class SavedWhySuggestScore(CamelModel):
    key: str
    score: float


class SavedWhySuggestResponse(CamelModel):
    #: `model` when the installed search model scored the bank, `none` when it is not installed.
    basis: str = "none"
    scores: list[SavedWhySuggestScore] = []


class BookmarkFolderNode(CamelModel):
    """One folder in a bookmark tree: `count` includes every leaf beneath it."""

    name: str
    path: str
    count: int = 0
    children: list["BookmarkFolderNode"] = []


class BookmarkTreeSource(CamelModel):
    origin: str
    total: int = 0
    tree: BookmarkFolderNode


class BookmarkTreePreview(CamelModel):
    """`POST /sources/sync-bookmarks?preview=true` — folder trees, stages nothing."""

    sources: list[BookmarkTreeSource] = []


class SafariTabsSyncRequest(CamelModel):
    """Bytes of Safari's CloudTabs.db, read by the app (R1) — plus the WAL
    sidecar when one exists (R2) and an optional exact-name device filter."""

    safari_tabs_db_b64: str
    safari_tabs_wal_b64: Optional[str] = None
    devices: Optional[list[str]] = None


class SafariTabsDevice(CamelModel):
    """One device in a CloudTabs.db, with its importable-tab count."""

    name: str
    count: int = 0


class SafariTabsSelectedDevice(SafariTabsDevice):
    """A device on a sync RESULT — the same row plus whether the request's
    device filter included it. A separate model rather than an
    ``Optional[bool]`` on the preview row: a preview has no selection yet,
    and serializing ``selected: null`` there would make the app's decoder
    carry a field that means nothing until the user has chosen."""

    selected: bool


class SafariTabsPreview(CamelModel):
    """`POST /sources/sync-safari-tabs?preview=true` — per-device counts, stages nothing."""

    total: int = 0
    devices: list[SafariTabsDevice] = []
    warnings: list[str] = []


class SafariTabsSyncResponse(CamelModel):
    new: int
    skipped: int
    seen: int = 0
    devices: list[SafariTabsSelectedDevice] = []


# --- Maintenance (G21 dedup sweep) ------------------------------------------


class MaintenanceDedupSweepRequest(CamelModel):
    # Default True: an unguarded POST from a naive client must never write.
    dry_run: bool = True
    # Caps how many candidate pairs are judged (bounds LLM calls on a large
    # graph). None (default) means "no cap".
    limit: Optional[int] = None


class MaintenanceMergePair(CamelModel):
    loser: str
    winner: str


class MaintenanceNudgePair(CamelModel):
    a: str
    b: str


class MaintenanceDedupSweepResponse(CamelModel):
    dry_run: bool
    candidate_pairs: int = 0
    # Merges actually performed (only possible when dry_run=false).
    merged: list[MaintenanceMergePair] = []
    # Merges the judge would have performed, held back because dry_run=true.
    proposed: list[MaintenanceMergePair] = []
    # Pairs the judge was uncertain about — same shape as the Nudge Inbox.
    nudged: list[MaintenanceNudgePair] = []
    # G113 slice 3b — pairs skipped without a judge call because the user
    # already rejected them (`merge_rejections`). Distinct from `nudged`: a
    # rejected pair never re-reaches the judge at all, so it is neither
    # merged, proposed, nor nudged.
    skipped_rejected: int = 0
    # G183(e) — Sleep's write window opened mid-sweep, so the merging stopped
    # there; the pairs after it were not judged. Retry when Sleep finishes.
    stopped_for_sleep: bool = False
    # G183(e) fix round 1 — merges refused because they would change a path
    # another writer left uncommitted (put back untouched; retried next sweep),
    # merges whose write or commit failed and were put back exactly, and
    # whether a put-back itself failed (the sweep stopped there).
    skipped_dirty: list[MaintenanceMergePair] = []
    # Fix round 2 — merges refused because a path they would write could not be
    # put back exactly (unmerged index stages, a symlink, not a regular file).
    skipped_unsafe: list[MaintenanceMergePair] = []
    failed: list[MaintenanceMergePair] = []
    recovery_failed: bool = False


class MaintenanceEnrichLinksResponse(CamelModel):
    """What one `POST /maintenance/enrich-links` run did (G102 cheap slice).
    Mirrors `link_enrichment.BackfillReport.as_dict()`; `remaining` is the
    live count of media pages still owed a description, `remainingRecon` the
    pages still owed relations, `deferred` the failed fetches inside their
    30-day backoff and the pages whose site refused them (never asked again),
    `held` the pages not asked for because of what their site answered
    (`link_enrichment.SiteRecord`). `engine`/`engineDetail` say which engine the run resolved
    (a $0 run reports the configured engine but makes no call). `reread` counts
    pages read again for a reason the person gave after they were described
    (vision item 1, 2026-10-28)."""
    selected: int = 0
    reused: int = 0
    summarized: int = 0
    fetched: int = 0
    failed: int = 0
    skipped: int = 0
    reread: int = 0
    extracted: int = 0
    related: int = 0
    remaining: int = 0
    remaining_recon: int = 0
    deferred: int = 0
    held: int = 0
    llm_calls: int = 0
    engine_aborted: Optional[str] = None
    commit: Optional[str] = None
    engine: Optional[str] = None
    engine_detail: Optional[str] = None


class NotesSyncRequest(CamelModel):
    # The raw delimited dump the companion app read from Notes.app
    # (`AppleNotesReader.swift`). Required: the backend never runs osascript.
    notes_dump: str
    # 2026-11-04 — each note's Notes account by note id ("iCloud", "On My Mac", a mail account's name), beside the dump
    # rather than in it, so a backend that predates it ignores the key and still reads every note.
    note_accounts: Optional[dict[str, str]] = Field(default=None, max_length=100_000)
    # G234: the ids of the notes that are locked, beside the dump for the same reason. Used to drop and retire, counted,
    # never stored. None from an older app, which is told apart by this: there a record with no text is taken as locked.
    locked_note_ids: Optional[list[str]] = Field(default=None, max_length=100_000)
    # G234: locking gives a note a new id, so what was kept under its old id is found by these: hashes of each locked
    # note's name (`notes_sync.locked_key`), made in the app. Compared, never stored.
    locked_note_keys: Optional[list[str]] = Field(default=None, max_length=100_000)
    # ROR-15: the ids (among those in the dump) of the notes the person pinned in Notes, read by the app from Notes' own
    # store only when it already holds Full Disk Access. None = the app could not tell: every pin stays as it was.
    pinned_note_ids: Optional[list[str]] = Field(default=None, max_length=100_000)
    # A.4 (G245): each unlocked note's folder path by note id (names, outermost first, ending in the folder the dump
    # names), and every folder the app listed in Notes' own order (`[{account, path}]`) — beside the dump so an older
    # backend ignores both. A locked note has no entry; a folder is a filing label, never a note's words.
    note_folder_paths: Optional[dict[str, list[str]]] = Field(default=None, max_length=100_000)
    # G245 (arrival join): each unlocked note's CREATION moment by note id, Notes' locale-free local ISO time (read with the
    # dump record's own UTC offset), beside the dump so an older backend ignores it. Absent from an older app: such a note
    # has no creation day and is never dated by its last edit (`arrival_join`).
    note_created: Optional[dict[str, str]] = Field(default=None, max_length=100_000)
    note_folders: Optional[list[dict]] = Field(default=None, max_length=5_000)


class NotesSyncResponse(CamelModel):
    new: int
    updated: int
    skipped: int
    total: int = 0
    # Notes dropped by CICADA_NOTES_EXCLUDE_FOLDERS before dedup/ingest.
    excluded: int = 0
    # G234: locked notes this read found; nothing of them is kept but this count.
    locked: int = 0
    # G234: episodes this read retired because their note is locked.
    retired: int = 0

# --- Capture channels (G62) --------------------------------------------------


class ChannelPart(CamelModel):
    """Round 4 (R-SR14): one extra count a channel's last sync stamped — Safari's
    `reading-list` and `favorites`, a tab-group sync's `tabs`, the `people`
    Contacts enriched. The key is an enum; the app owns the words."""

    key: str
    count: int = 0


class SourceChannel(CamelModel):
    """One capture channel as the Capture page sees it. `connected` is derived
    from persisted state only (registries, sync_state.json, env, origin counts)
    — never from the transient result of a sync/import button press."""

    id: str
    label: str
    connected: bool = False
    count: int = 0
    last_sync: Optional[str] = None
    # G71 — the last poll's failure, when there was one. Present so the Capture
    # page can say "last sync failed · <reason>" instead of silently showing a
    # stale success. Never carries a credential: connectors build this string
    # from an exception type + message only.
    last_error_code: Optional[str] = None
    last_error: Optional[str] = None
    detail: Optional[str] = None
    # R-S5 — the count no longer rides pre-formatted inside `detail`. The
    # registry baked `f"{n:,}"` into the line and the app printed it verbatim,
    # so a server-side `en_US` grouping sat beside the app's own locale-correct
    # one in a single window (critique B1). `count_noun` is the SINGULAR noun
    # ("bookmark", "saved item"); the client pluralises with `+ "s"` — every
    # noun the registry and its adapters ship is regular, pinned by
    # `test_channel_detail_numbers.py::test_every_shipped_noun_pluralises_by_adding_s`.
    # `None` means this branch has nothing to count, which is what makes
    # "0 pins · Last sync failed" unrepresentable rather than merely unlikely.
    count_noun: Optional[str] = None
    # True only for a connector's "items pulled THIS run"
    # (`channel_registry._connector_channel`), which is not a channel total —
    # the client renders it "+N nouns this sync", the words the server used to
    # bake in itself.
    count_is_delta: bool = False
    # Round 4 (R-SR14) — additive, `[]` for every channel that stamped none;
    # rode the "r4-sources" bump of CHANNELS_SHAPE (the ETag ship-together rule).
    parts: list[ChannelPart] = []
    actions: list[str] = []


class SourceChannelsResponse(CamelModel):
    channels: list[SourceChannel] = []


class FolderAuthorshipRule(CamelModel):
    """G133 / R-F2 — whose words the files under ``glob`` are: ``user`` or ``agent``."""

    glob: str
    authorship: str


class FolderRecord(CamelModel):
    """One watched folder (``<bank>/sources/folders.json``). ``path`` is display
    and relink only — the backend never opens it (R-F1)."""

    id: str
    label: str
    path: str
    device: str
    include: list[str] = []
    exclude: list[str] = []
    authorship: list[FolderAuthorshipRule] = []
    project_id: Optional[str] = None
    created_at: Optional[str] = None
    last_sync: Optional[str] = None
    papers_pending: bool = False
    # G95 (2026-11-03): ``meetings`` for a folder of meeting transcripts (Hex, any recorder's export), else ``notes``.
    kind: str = "notes"
    recorder: Optional[str] = None
    channel_id: str = ""


class FolderListResponse(CamelModel):
    folders: list[FolderRecord] = []


class FolderRegisterRequest(CamelModel):
    label: str
    path: str
    include: Optional[list[str]] = None
    exclude: Optional[list[str]] = None
    authorship: Optional[list[FolderAuthorshipRule]] = None
    # R-LS13 — the app pre-fills the folder's name; "" means "no project".
    project_name: Optional[str] = None
    # G95 (2026-11-03): a folder of meeting transcripts (no project, no papers, no authorship rules); ``recorder`` is
    # the app that writes it (``hex``), or none for a plain folder of transcripts. Set on the first add, never flipped.
    kind: Literal["notes", "meetings"] = "notes"
    recorder: Optional[Literal["hex"]] = None


class FolderUpdateRequest(CamelModel):
    label: Optional[str] = None
    authorship: Optional[list[FolderAuthorshipRule]] = None


class FolderFileIn(CamelModel):
    """R-LS8 — one file the app read: bytes as base64, re-hashed server-side."""

    relpath: str
    mtime: float
    sha256: str
    content_b64: str


class FolderSyncRequest(CamelModel):
    files: list[FolderFileIn] = []
    deleted: list[str] = []
    # The Mac's IANA zone: a meeting file names its local start ("2026-11-03 1601 …"), read in this zone (ruling 34).
    tz_name: Optional[str] = Field(default=None, max_length=64)


class FolderSyncError(CamelModel):
    relpath: str
    reason: str


class FolderSyncResponse(CamelModel):
    preview: bool = False
    files_new: int = 0
    files_changed: int = 0
    files_unchanged: int = 0
    files_deleted: int = 0
    agent_files: int = 0
    stage1_passes: int = 0
    papers_found: int = 0
    created: int = 0
    updated: int = 0
    renamed: int = 0
    tombstoned: int = 0
    papers_created: int = 0
    removals_proposed: int = 0
    papers_pending: bool = False
    errors: list[FolderSyncError] = []
    # G104 slice 3: a meeting whose held file was deleted while another copy remains asks the app to post one path again
    # (at most one per meeting, the newest remaining); the app posts it or, when it cannot read it, names it in `deleted`.
    resend: list[str] = []


class FolderRemoveResponse(CamelModel):
    removed: bool


class WisprFlowSettings(CamelModel):
    """G134 — per bank. Dictation is opt-in (R-LS23); `owner_speaker_names` is the
    only way a meeting speaker is ever the owner (R-LS22)."""

    enabled: bool = False
    include_dictation: bool = False
    owner_speaker_names: list[str] = []


class WisprMeetingIn(CamelModel):
    row: dict[str, Any] = {}
    utterances: list[dict[str, Any]] = []


class WisprFlowPayload(CamelModel):
    """The app's whitelisted projection (R-LS21). The backend re-reads only the
    whitelisted keys from each dict, whatever else arrives."""

    meetings: list[WisprMeetingIn] = []
    notes: list[dict[str, Any]] = []
    todos: list[dict[str, Any]] = []
    history: Optional[list[dict[str, Any]]] = None
    deleted_meeting_ids: list[str] = []
    deleted_note_ids: list[str] = []


class WisprFlowCaptureResponse(CamelModel):
    meetings_seen: int = 0
    notes_seen: int = 0
    dictation_days: int = 0
    dictation_refused: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    tombstoned: int = 0
    todo_claims: int = 0
    todos_skipped_no_owner: int = 0
    # Meetings whose to-do claims wait for a running Sleep cycle to end (L final review, finding 5).
    todos_pending: int = 0


class CalendarLocalWindow(CamelModel):
    """``from``/``to`` on the wire (round 4 C6); ``start``/``end`` in Python,
    where ``from`` is a keyword. Aware ISO-8601 times."""

    start: str = Field(alias="from")
    end: str = Field(alias="to")


class CalendarLocalCalendar(CamelModel):
    id: str
    title: str = ""
    account: Optional[str] = None
    # 2026-11-04 — what kind of account the calendar is in (`icloud`, `google`, `exchange`, `local`, `subscribed`,
    # `other`), from EventKit's own source type, so the Sources page draws each account with its own mark. Optional:
    # an older app sends none.
    provider: Optional[str] = Field(default=None, max_length=32)


class CalendarLocalEvent(CamelModel):
    """One EventKit event (C6). ``id`` = ``calendarItemExternalIdentifier``, plus
    ``|`` and the occurrence start for a recurring event."""

    id: str
    calendar_id: str = ""
    title: str = ""
    start: str
    end: Optional[str] = None
    all_day: bool = False
    location: Optional[str] = None
    notes: Optional[str] = None
    url: Optional[str] = None
    attendees: list[str] = []
    organizer: Optional[str] = None
    last_modified: Optional[str] = None


class CalendarLocalSyncRequest(CamelModel):
    """``POST /sources/calendar-local/sync`` (G142). One request carries the
    WHOLE window — a tombstone needs the complete set (R4B-13)."""

    window: CalendarLocalWindow
    calendars: list[CalendarLocalCalendar] = []
    events: list[CalendarLocalEvent] = []


class CalendarLocalSyncResponse(CamelModel):
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    tombstoned: int = 0
    bank: str = ""


class RemindersLocalList(CamelModel):
    """One Reminders list the person ticked (G219). ``shared``: the person said others add to it, so its items are
    never read as the person's own words."""

    id: str
    title: str = ""
    account: Optional[str] = None
    shared: bool = False
    # 2026-11-04 — the account's kind, as for a calendar (`CalendarLocalCalendar.provider`).
    provider: Optional[str] = Field(default=None, max_length=32)


class RemindersLocalReminder(CamelModel):
    """One EventKit reminder (G219). ``id`` = ``calendarItemExternalIdentifier``. Every time is ISO-8601 with its
    offset; ``due`` may be a bare date (an all-day due date)."""

    id: str
    list_id: str = ""
    title: str = ""
    notes: Optional[str] = None
    url: Optional[str] = None
    created: Optional[str] = None
    last_modified: Optional[str] = None
    completed: bool = False
    completed_at: Optional[str] = None
    due: Optional[str] = None
    due_all_day: bool = False
    priority: int = 0


class RemindersLocalSyncRequest(CamelModel):
    """``POST /sources/reminders-local/sync`` (G219). One request carries every open reminder of the lists it names
    plus those completed since ``completed_since`` — a tombstone needs the complete set."""

    completed_since: str
    lists: list[RemindersLocalList] = []
    reminders: list[RemindersLocalReminder] = []


class RemindersLocalSyncResponse(CamelModel):
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    tombstoned: int = 0
    bank: str = ""


class MailAccount(CamelModel):
    """One Mail account the person ticked (G155): Mail's own id and name, and the addresses it receives at. Never a
    password and never a message."""

    id: str = Field(max_length=200)
    name: str = Field(default="", max_length=120)
    addresses: list[str] = Field(default_factory=list, max_length=50)


class MailMessage(CamelModel):
    """One message of a ticked account. A header pass (``/screen``) carries no ``body``; the words pass (``/sync``) carries
    it for the messages the first pass kept. ``key`` is the app's own handle (account, mailbox, Mail's id), echoed back."""

    key: str = Field(max_length=200)
    account: str = Field(default="", max_length=120)
    mailbox_kind: str = Field(default="other", max_length=16)
    message_id: str = Field(default="", max_length=998)
    in_reply_to: str = Field(default="", max_length=998)
    references: str = Field(default="", max_length=8000)
    sender: str = Field(default="", max_length=400)
    to: list[str] = Field(default_factory=list, max_length=100)
    cc: list[str] = Field(default_factory=list, max_length=100)
    subject: str = Field(default="", max_length=500)
    date: str = Field(max_length=64)
    junk: bool = False
    flagged: bool = False
    vip: bool = False
    #: Gmail's ``[Gmail]/Important`` holds the message (the app matched its Message-ID): read as ``IMPORTANT``.
    important: bool = False
    headers: dict[str, str] = Field(default_factory=dict)
    body: Optional[str] = Field(default=None, max_length=60_000)


class MailRequest(CamelModel):
    """``POST /sources/apple-mail/screen`` and ``/sync`` (G155)."""

    accounts: list[MailAccount] = Field(default_factory=list, max_length=40)
    messages: list[MailMessage] = Field(default_factory=list)


class MailScreenResponse(CamelModel):
    keep: list[str] = []
    already: list[str] = []
    skipped: dict[str, int] = {}
    seen: int = 0


class MailSyncResponse(CamelModel):
    seen: int = 0
    already: int = 0
    empty: int = 0
    unreadable: int = 0
    threads: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: dict[str, int] = {}
    bank: str = ""


class TabGroupTab(CamelModel):
    title: str = ""
    url: str = ""


class TabGroupRecord(CamelModel):
    """One open tab group the app read from Chrome's session file (round 4, G160). ``key`` is Chrome's per-session
    token (hex); ``saved_guid`` only when the person saved the group."""

    key: str = ""
    title: str = ""
    color: str = "grey"
    collapsed: bool = False
    saved_guid: Optional[str] = None
    tabs: list[TabGroupTab] = []


class TabGroupsSyncRequest(CamelModel):
    """``POST /sources/tab-groups/sync`` — one browser profile's WHOLE set of open groups (a tombstone needs it)."""

    browser: str
    profile: str = "Default"
    groups: list[TabGroupRecord] = []


class TabGroupsSyncResponse(CamelModel):
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    tombstoned: int = 0
    groups: int = 0
    tabs: int = 0
    bank: str = ""


class WatchHistoryVisit(CamelModel):
    """One visit to a YouTube video page, as the app read it from the browser's own History (G71, 2026-10-16)."""

    url: str
    title: str = ""
    visited_at: str


class WatchHistorySyncRequest(CamelModel):
    """``POST /sources/watch-history/sync`` — YouTube videos watched in a browser, read on this Mac by the app."""

    browser: str
    profile: str = "Default"
    visits: list[WatchHistoryVisit] = []


class WatchHistorySyncResponse(CamelModel):
    received: int = 0
    kept: int = 0
    ignored: int = 0
    added: int = 0
    videos: int = 0
    days_created: int = 0
    days_updated: int = 0
    days_unchanged: int = 0
    bank: str = ""


class SpotifyPlayIn(CamelModel):
    """One finished play the app saw Spotify's Mac app report (its ``PlaybackStateChanged`` notification)."""

    ended_at: str
    title: str = ""
    by: str = ""
    album: str = ""
    kind: str = "music"
    ms: int = 0
    uri: str = ""


class SpotifyListeningSyncRequest(CamelModel):
    """``POST /sources/spotify/listening/sync`` — what the person listened to in Spotify on this Mac."""

    plays: list[SpotifyPlayIn] = []


class SpotifyListeningSyncResponse(CamelModel):
    received: int = 0
    kept: int = 0
    ignored: int = 0
    added: int = 0
    days: int = 0
    days_created: int = 0
    days_updated: int = 0
    days_unchanged: int = 0
    bank: str = ""


class MessagesConversationIn(CamelModel):
    """One conversation the app lists or posts (G179). ``id`` is the app's hash of ``chat.guid`` — the phone number or
    address inside it never crosses. ``name`` is what the person sees (the contact's name, else the chat's own);
    ``from_me``/``from_them`` are counts the detectors may read, never words."""

    id: str
    name: str = ""
    display_name: str = ""
    service: str = "iMessage"
    group: bool = False
    from_me: int = 0
    from_them: int = 0
    #: A group's members (2026-10-28): each one's participant key, the name the person sees for them, and the id of
    #: their own one-to-one chat when there is one — never a handle.
    members: list["MessagesMemberIn"] = []
    #: A one-to-one chat: the ONE address-book card holding the other side's handle, by its Contacts id.
    contact: Optional[str] = None
    #: chats-ux-v2 — a note to self: the chat's handle is one of the person's own accounts (the app's finding; the
    #: handle never crosses). Every line is theirs; no correspondent, no card.
    self_chat: bool = False


class MessagesMemberIn(CamelModel):
    """One group member: ``key`` is the app's hash of the chat and the member's handle — never the handle itself."""

    key: str
    name: str = ""
    direct: Optional[str] = None
    #: The ONE address-book card holding this member's handle, by its Contacts id (`contact_identity`); never the
    #: handle. Absent when no card, or more than one, holds it.
    contact: Optional[str] = None


MessagesConversationIn.model_rebuild()


class MessagesAttachmentIn(CamelModel):
    """An attachment's NAME and type — the file itself is never read or sent."""

    name: str = ""
    mime_type: Optional[str] = None
    uti: Optional[str] = None
    total_bytes: int = 0
    #: A sticker placed on a message, not a file sent (``attachment.is_sticker``).
    is_sticker: bool = False


class MessagesRowIn(CamelModel):
    """One ``message`` row of a ticked conversation, as the app read it. ``attributed_body`` is the archived blob,
    base64 — decoded here (``typedstream``), never in the app."""

    rowid: int = 0
    guid: str = ""
    date: int = 0
    is_from_me: bool = False
    text: Optional[str] = None
    attributed_body: Optional[str] = None
    associated_message_type: int = 0
    item_type: int = 0
    is_system_message: bool = False
    date_edited: int = 0
    date_retracted: int = 0
    attachments: list[MessagesAttachmentIn] = []
    #: A tapback row's target (``p:<part>/<guid>`` or ``bp:<guid>``) and, for an emoji tapback, its emoji.
    associated_message_guid: Optional[str] = None
    associated_message_emoji: Optional[str] = None
    #: An inline reply's target message (``thread_originator_guid``).
    thread_originator_guid: Optional[str] = None
    #: A group row's sender, as its participant key (``MessagesMemberIn.key``); absent for the person's own row.
    sender: Optional[str] = None


class MessagesSyncRequest(CamelModel):
    """``POST /sources/messages/sync`` — rows of ONE ticked conversation: past the app's ROWID cursor, plus rows
    edited or unsent since its last pass."""

    conversation: MessagesConversationIn
    messages: list[MessagesRowIn] = []


class MessagesSyncResponse(CamelModel):
    conversation: str = ""
    messages_seen: int = 0
    kept: int = 0
    reactions: int = 0
    events: int = 0
    empty: int = 0
    unsent: int = 0
    edited: int = 0
    attachments: int = 0
    decoded: int = 0
    #: Tapbacks placed on a stored message, and those whose message is not stored (never kept).
    reactions_kept: int = 0
    reactions_orphaned: int = 0
    replies: int = 0
    sittings: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    tombstoned: int = 0
    actor: dict[str, Any] = {}
    group: bool = False
    bank: str = ""


class MessagesActorIn(CamelModel):
    """The person's mark: ``agent`` | ``person``, or ``null`` to clear it and go back to the detector's answer."""

    kind: Optional[str] = None
    label: Optional[str] = None


class MessagesConversationUpdate(CamelModel):
    id: str
    name: Optional[str] = None
    service: Optional[str] = None
    ticked: Optional[bool] = None
    #: Present → the mark changes (``{"kind": null}`` clears it); absent → untouched.
    actor: Optional[MessagesActorIn] = None
    clear_actor: bool = False
    #: 2026-11-03 — the person's pin: the chat lists first on the Sources page (`chat_live`'s rule).
    pinned: Optional[bool] = None


class MessagesSettingsUpdate(CamelModel):
    suggest_agents: Optional[bool] = None
    conversation: Optional[MessagesConversationUpdate] = None


class MessagesSettings(CamelModel):
    suggest_agents: bool = True
    conversations: dict[str, dict[str, Any]] = {}
    #: Episodes re-rendered because the person changed who a conversation is with.
    reattributed: int = 0


class MessagesConversationsRequest(CamelModel):
    conversations: list[MessagesConversationIn] = []


class MessagesConversationOut(CamelModel):
    id: str
    ticked: bool = False
    group: bool = False
    actor: dict[str, Any] = {}
    suggestion: dict[str, Any] = {}
    marked: Optional[dict[str, Any]] = None


class MessagesConversationsResponse(CamelModel):
    suggest_agents: bool = True
    conversations: list[MessagesConversationOut] = []


class MessagesWaitingConversation(CamelModel):
    conversation: str
    service: str = "iMessage"
    name: str = ""
    kind: str = "unknown"
    messages: int = 0
    sittings: int = 0
    latest: str = ""
    ticked: bool = False
    #: The correspondent's own page (`messages_source.waiting`), so the app draws the chat with its picture.
    page: Optional[str] = None


class MessagesPhotoIn(CamelModel):
    """One ticked chat's shared Messages photo (2026-10-16): PNG or JPEG bytes the app shrank to ≤ 128 px, or none —
    the chat shares no photo, so a stored one goes."""

    conversation: str
    photo_b64: Optional[str] = None


class MessagesPhotosRequest(CamelModel):
    """``PUT /sources/messages/photos`` — the chats the app looked up this pass; any other chat's photo is untouched."""

    photos: list[MessagesPhotoIn] = []


class MessagesPhotosResponse(CamelModel):
    stored: int = 0
    removed: int = 0
    unchanged: int = 0
    #: Each posted chat's linked page (`messages_photos.links`), or null while it has none.
    pages: dict[str, Optional[str]] = {}


class MessagesWaitingResponse(CamelModel):
    """``GET /sources/messages/waiting`` — the Sleep page's and Home's bubbles. Not a Store domain."""

    conversations: list[MessagesWaitingConversation] = []
    messages: int = 0


class ContactRecord(CamelModel):
    """One card the app read through the Contacts framework (G154). Names and WHICH facts the card holds — never an
    address or a number (R-SR8). ``photo_b64`` is the card's thumbnail, sent only when it has one."""

    id: str
    given_name: str = ""
    family_name: str = ""
    has_organization: bool = False
    has_job_title: bool = False
    has_email: bool = False
    has_phone: bool = False
    has_birthday: bool = False
    photo_b64: Optional[str] = None
    #: Owner ruling 2026-10-20 — the address book's own "me" card (`CNContactStore.unifiedMeContact`): it belongs to
    #: the owner's page (G169), is never matched to a namesake and never waits. A flag about the owner, not a card fact.
    is_me: bool = False
    #: Ruling 55: the card's numbers as the keyed hash the app makes on this Mac (`phone_numbers`), never a
    #: digit: R-SR8 holds. Empty unless the feature is on; anything not shaped like a hash is refused at the door.
    phone_keys: list[str] = []


class ContactsLocalSyncRequest(CamelModel):
    """``POST /sources/contacts-local/sync`` — the WHOLE address book (a removal needs the complete set)."""

    contacts: list[ContactRecord] = []
    # Review of #393: the app's Contacts connection this sync belongs to (minted at Connect). A sync from a connection
    # the person ended is dropped (`contacts_local.connection_ended`); an older app sends none.
    connection: Optional[str] = None


class ContactsLocalSyncResponse(CamelModel):
    contacts: int = 0
    matched: int = 0
    people: int = 0
    ambiguous: int = 0
    unmatched: int = 0
    sources_added: int = 0
    sources_removed: int = 0
    photos: int = 0
    #: Owner ruling 2026-10-20 — cards that matched no page and wait outside the bank for a first mention.
    waiting: int = 0
    bank: str = ""


class ContactsBookCard(CamelModel):
    """One card of ``PUT /sources/contacts-local/book``: its names and thumbnail, nothing else (R-SR8)."""

    id: str
    given_name: str = ""
    family_name: str = ""
    photo_b64: Optional[str] = None


class ContactsBookRequest(CamelModel):
    """The whole address book, for the Contacts page's faces (``contacts_book``); ``connection`` as on the sync."""

    cards: list[ContactsBookCard] = []
    connection: Optional[str] = None


class ContactsBookSaved(CamelModel):
    total: int = 0


class ContactsBookRow(CamelModel):
    """A face. ``key`` is the card id hashed, ``entity_id`` the page that carries the card, ``photo`` a hash of its
    thumbnail for the picture's address; never a fact of the card."""

    key: str
    name: str = ""
    entity_id: Optional[str] = None
    photo: Optional[str] = None


class ContactsBookResponse(CamelModel):
    """``GET /sources/contacts-local/book``: not a Store domain, no ETag; the app holds it in memory."""

    total: int = 0
    in_memory: int = 0
    cards: list[ContactsBookRow] = []


class LinkedInConnectionsPreview(CamelModel):
    """``POST /sources/linkedin-connections/preview`` — what an import would do; counts only, nothing written."""

    connections: int = 0
    matched: int = 0
    ambiguous: int = 0
    unmatched: int = 0
    skipped: int = 0
    with_company: int = 0
    exported_on: str = ""
    bank: str = ""


class LinkedInConnectionsImportResponse(CamelModel):
    """``POST /sources/linkedin-connections/import`` — what the import wrote onto pages Cicada already had."""

    connections: int = 0
    matched: int = 0
    ambiguous: int = 0
    unmatched: int = 0
    sources_added: int = 0
    claims_written: int = 0
    claims_closed: int = 0
    older: int = 0
    removed_kept_out: int = 0
    #: A name-only match refused because the bank holds a same-name doubt for that name (counted, never named).
    doubted: int = 0
    exported_on: str = ""
    bank: str = ""


class LinkedInConnectionsStatus(CamelModel):
    """``GET /sources/linkedin-connections`` — the kept export's day and size; never a name."""

    exported_on: str | None = None
    imported_at: str | None = None
    connections: int = 0
    bank: str = ""


class LinkedInConnectionRow(CamelModel):
    """One connection in ``GET /sources/linkedin-connections/list`` (G245, ruling 78 (c)): a name, read now."""

    id: str
    name: str
    headline: str = ""
    url: str | None = None
    #: The day connected, and how exactly it is known (``day`` · ``week`` · ``month``; a page that said "3 weeks ago" is a
    #: day counted back from the day it was read). ``None`` for a connection with no date.
    day: str | None = None
    precision: str | None = None
    #: The one person page this connection is, when there is exactly one.
    page: str | None = None
    #: G245 (arrival join): Sleep joined a first-name page to this connection — the page's id, the day it was joined, the
    #: days between the two first-seen days and the first-name page's own day. The person's "Not them" is
    #: ``POST /entities/{page}/arrival-join/undo``. ``None`` when nothing stands on this row.
    joined: Optional["LinkedInConnectionJoin"] = None


class LinkedInConnectionJoin(CamelModel):
    page: str
    #: The first-name page's own title (a word the person wrote), for the row's line.
    name: Optional[str] = None
    on: Optional[str] = None
    delta: Optional[int] = None
    holder_day: Optional[str] = None


class LinkedInConnectionsList(CamelModel):
    """``GET /sources/linkedin-connections/list`` — the person's connections, newest first. The one route that names
    them: local API only (absent from ``/mcp`` and ``/v1``), 409 on a demo bank, never written to a bank, a log or the
    telemetry ledger."""

    rows: list[LinkedInConnectionRow] = []
    total: int = 0
    offset: int = 0
    next: int | None = None
    kept: int = 0
    exported_on: str | None = None
    read_on: str | None = None
    bank: str = ""


class FollowedAccountRow(CamelModel):
    """One followed account in ``GET /sources/follows/list`` (G245, ruling 79 (b)): a name, a handle, a link — never a bio,
    a count or a picture."""

    id: str
    name: str
    handle: str
    url: str
    #: The day the current stretch of following began (first seen in a read).
    day: str | None = None
    #: The one page this account is, when there is exactly one; ``proposed`` says the match is by name alone.
    page: str | None = None
    proposed: bool = False
    gone_on: str | None = None


class FollowedAccountsList(CamelModel):
    """``GET /sources/follows/list`` — the accounts the person follows, newest first. The one route that names them: local
    API only (absent from ``/mcp`` and ``/v1``), 409 on a demo bank, never written to a bank, a log or the telemetry
    ledger."""

    rows: list[FollowedAccountRow] = []
    total: int = 0
    offset: int = 0
    next: int | None = None
    kept: int = 0
    gone: int = 0
    read_on: str | None = None
    whole_on: str | None = None
    site: str = ""
    site_name: str = ""
    bank: str = ""


# --- Saved-content connectors (G71 §2) ---


class ConnectorField(CamelModel):
    """One credential the connector needs. ``present`` says whether it is
    stored; the VALUE is never returned by any endpoint, ever."""

    name: str
    label: str
    secret: bool = False
    present: bool = False


class ConnectorStatus(CamelModel):
    id: str
    label: str
    connected: bool = False
    fields: list[ConnectorField] = []
    last_sync: Optional[str] = None
    last_error: Optional[str] = None
    detail: Optional[str] = None
    # "oauth" (Pinterest: save app id/secret, then authorize in a browser) or
    # "credentials" (everything else; ``app_sign_in`` says whether a browser sign-in is offered).
    login_mode: str = "credentials"
    # Ruling 47 tier 2: what the connector reads, in the person's words (the connect step says it before Save), and
    # where the person gets their own token. ``None`` on the saved-content connectors.
    reads: Optional[str] = None
    token_help: Optional[str] = None
    tier: int = 1
    # G232: this build can connect with Cicada's own app (Reddit's installed app: no fields, a browser sign-in), how
    # the connector is connected now (``app``) and whether its sign-in lapsed (Connect again).
    app_sign_in: bool = False
    how: Optional[str] = None
    reconnect: bool = False
    # Choosing what is read (owner 2026-11-09): ``chooses`` — this connection can be narrowed (a sign-in with containers
    # to pick from); ``scope`` — ``pending`` (just connected: nothing is read until the person chooses), ``everything``
    # or ``chosen``; ``scope_count`` — how many items are chosen; the nouns are the connector's own words.
    chooses: bool = False
    scope: Optional[str] = None
    scope_count: int = 0
    choose_noun: Optional[str] = None
    choose_everything: Optional[str] = None
    choose_chosen: Optional[str] = None
    # G155: a sign-in on the person's own OAuth client (Google's Personal mode). ``client_needed`` — the downloaded
    # file is not chosen yet; ``setup_url`` — the page that makes it. ``None``/false on every other connector.
    client_needed: bool = False
    setup_url: Optional[str] = None


class ConnectorScopeItem(CamelModel):
    id: str
    title: str
    kind: str = "page"


class ConnectorScope(CamelModel):
    """What the person let Cicada read from a connected service (``scope.py``)."""

    mode: str                                   # everything | chosen | pending
    items: list[ConnectorScopeItem] = []
    unchoose_words: str = ""


class ConnectorScopeBody(CamelModel):
    mode: str
    items: list[ConnectorScopeItem] = []


class ConnectorContainers(CamelModel):
    items: list[ConnectorScopeItem] = []
    more: bool = False


class ConnectorsResponse(CamelModel):
    connectors: list[ConnectorStatus] = []


class ConnectorAuthorizeResponse(CamelModel):
    authorize_url: str
    state: str
    # Ruling 104 (phone parity slice 7): the exact loopback address the vendor returns to, which a phone's app listens
    # on to catch the code. Additive; the Mac reads ``authorize_url`` and ``state`` as before.
    redirect: Optional[str] = None


class ConnectorSyncResult(CamelModel):
    status: str            # ok | skipped | error
    reason: Optional[str] = None
    new: int = 0
    seen: int = 0
    error: Optional[str] = None
    # G71 follow-up (Task 14): pay-per-use connectors (X) report the number of
    # billed resource reads this sync incurred, distinct from `new`/`seen` —
    # every connector defaults to 0, so this is additive, not a shape change.
    resources_read: int = 0


# --- Provider connections (G50) ---


class ConnectionKind(str, Enum):
    subscription = "subscription"
    usage = "usage"
    local = "local"


class LoginHint(CamelModel):
    mode: str  # terminal | device-code | key | oauth (R-AG10: a key card that also signs in) | ant (the app installs
    #            Anthropic's `ant` if missing, then runs `command` on the person's click; 2026-12-05) | none
    command: Optional[str] = None


class ConnectionStatus(CamelModel):
    id: str
    label: str
    kind: ConnectionKind
    available: bool = False
    connected: bool = False
    plan: Optional[str] = None
    plan_label: Optional[str] = None
    tier: Optional[str] = None
    account: Optional[str] = None
    price_usd_month: Optional[float] = None
    price_note: Optional[str] = None
    billing: str = "usage"  # subscription | usage | free
    engine_role: Optional[str] = None
    detail: Optional[str] = None
    # 2026-11-06 — the one line to run when `available` is false because the tool is not on this Mac (`install_hints`),
    # so the app draws it in a copyable box beside `detail`. Absent when the tool is here. Additive.
    next_command: Optional[str] = None
    # G63: one sentence explaining *why this card says Connected*, authored
    # next to the probe that decided it so the copy can never drift from the
    # check. None when the connection isn't connected — there is nothing to
    # explain yet, and `detail` already carries the "here's how to connect" hint.
    how: Optional[str] = None
    # What this connection currently does for Cicada. The registry assigns
    # these across the probed set (only one adapter is the engine at a time),
    # so an adapter can't know its own answer.
    powers: list[str] = []
    # G74(a) — the user has picked this connection as the Sleep engine. Only
    # meaningful on `claude-plan`; a machine-global preference, never a probe.
    use_for_sleep: bool = False
    # 2026-12-05 (G237): on the two Anthropic API rows (`byok-anthropic`, `anthropic-signin`), which credential the
    # person chose for that engine: `key` (the default) or `signin` (their `ant` sign-in). Absent on every other row.
    credential: Optional[str] = None
    login: Optional[LoginHint] = None
    # G50/G215 (key cards only): the key's last four characters ("…a1b2" — no route returns a key), where it lives
    # (``file``: secrets.env 0600; ``sealed``: G281; ``environment``: a shell export the backend inherited;
    # ``unopened``, on a card that is not connected: kept, sealed, and can't be opened on this computer), when its provider last
    # accepted it, and what the provider's own terms mean for a personal memory (never a price, ruling 12).
    key_hint: Optional[str] = None
    key_store: Optional[str] = None
    verified_at: Optional[str] = None
    terms_note: Optional[str] = None


class LoginSession(CamelModel):
    session_id: str
    connection_id: str
    mode: str
    state: str = "pending"  # pending | done | failed
    command: Optional[str] = None
    code: Optional[str] = None
    url: Optional[str] = None
    raw_output: str = ""
    detail: Optional[str] = None


class ConnectionsResponse(CamelModel):
    connections: list[ConnectionStatus]


class StatusConnections(CamelModel):
    connected: list[str] = []
    engine: Optional[str] = None


# --- Consumption / traceability (G51) ---


class ConsumptionSummary(CamelModel):
    # ``None`` is unknown: no call in range carried a figure (a model litellm's bundled table does not price).
    cost_usd: Optional[float] = None
    equiv_cost_usd: Optional[float] = None
    invocations: int = 0
    tokens: int = 0
    memory_writes: int = 0
    sleep_runs: int = 0
    agentic_writes: int = 0
    streak_current: int = 0
    streak_best: int = 0
    range: str
    since: Optional[str] = None


class CalendarDay(CamelModel):
    date: str
    memory_writes: int = 0
    events: int = 0
    tokens: int = 0
    cost_usd: Optional[float] = None       # unknown, never 0.0, when no call that day carried a figure
    equiv_cost_usd: Optional[float] = None
    level: int = 0


class ConsumptionCalendar(CamelModel):
    days: list[CalendarDay]
    weeks: int


class ContributorCalendar(CamelModel):
    """`/consumption/calendar`'s shape for one `Cicada-Author` (G124 R14).
    ``days`` reuse ``CalendarDay`` with events/tokens/cost at zero so the app
    renders it with the same heatmap and no new cell type."""

    author: str
    days: list[CalendarDay] = []
    weeks: int = 53


class ConsumptionStats(CamelModel):
    by_model: list[dict]
    by_stage: list[dict]
    by_connection: list[dict]
    by_bank: list[dict]
    hour_histogram: list[int]
    peak_day: Optional[dict] = None
    longest_sleep_run: Optional[dict] = None
    favorite_model: Optional[str] = None
    lifetime_tokens: int = 0
    first_event: Optional[str] = None
    series: list[dict]
    range: str


class ConsumptionFeedback(CamelModel):
    """G113: the grounded-reward ledger as numbers. Ids/enums-derived counts only."""
    range: str
    since: Optional[str] = None
    resolutions: int = 0
    corrections: int = 0
    rate: Optional[float] = None
    agreement: list[dict] = []
    calibration: list[dict] = []
    by_action: list[dict] = []
    audits: dict = {}
    dedup: dict = {}
    #: Ruling 29: Sleep's settles, kept apart from the person's verdicts, and how many the person took back, by rule.
    sleep_settles: dict = {}


class ConnectionConsumption(CamelModel):
    id: str
    label: str
    billing: str
    connected: bool = False
    price_usd_month: Optional[float] = None
    cost_usd: Optional[float] = None
    equiv_cost_usd: Optional[float] = None
    invocations: int = 0
    tokens: int = 0
    throttle_events: int = 0
    by_model: list[dict] = []


class ConsumptionConnections(CamelModel):
    connections: list[ConnectionConsumption]
    range: str


class HarnessStats(CamelModel):
    claude_code: Optional[dict] = None
    codex: Optional[dict] = None


# --- Remote connector (G135) ---


class RemoteConnectorOut(CamelModel):
    id: str
    label: str
    app: str
    scopes: list[str]
    created_at: str
    expires_at: Optional[str] = None
    revoked_at: Optional[str] = None
    last_used_at: Optional[str] = None
    last_client: Optional[str] = None
    state: str
    auth: str = "link"  # "link" (a shown-once secret) | "oauth" (the app signed in, ruling 32)
    #: Ruling 103: "phone" when a paired phone approved this sign-in, with that phone's device id; None for the Mac.
    approved_via: Optional[str] = None
    approved_device: Optional[str] = None


class RemoteSignInWaitingOut(CamelModel):
    """That a sign-in waits (ruling 32, security review of #359): no code, no name, no return host — a request is
    approved only by typing the code the person's own browser page shows."""
    ref: str
    created_at: str
    expires_at: str


class RemoteEarlierConnectionOut(CamelModel):
    id: str
    label: str
    app: str
    created_at: str


class RemoteSignInOut(CamelModel):
    """The waiting sign-in whose code the person typed. ``verified`` only for a metadata-document client, named with the
    host it was fetched from; a registered client shows no name, only when it registered. Never the code."""
    ref: str
    verified: bool
    client_name: Optional[str] = None
    client_kind: str
    client_host: Optional[str] = None
    client_registered_at: Optional[str] = None
    redirect_host: str
    loopback: bool
    app: str
    scopes_asked: list[str]
    created_at: str
    expires_at: str
    #: Live connections an app signed in to from this same return address, which approving may end (`replaces`).
    earlier: list[RemoteEarlierConnectionOut] = []


class RemoteSignInCodeIn(CamelModel):
    user_code: str


class RemoteSignInApproveIn(CamelModel):
    user_code: str
    scopes: list[str]
    expires_in_days: int = 30  # 7/30/90 only — every connector expires
    label: str = ""
    # The app the person says an unverified sign-in is (owner 2026-12-02), only from `oauth.PERSON_NAMES`.
    app: str = ""
    # Connections this one takes the place of: ids from the sign-in's own `earlier`, ended once it is approved.
    replaces: list[str] = []


class RemoteScopesIn(CamelModel):
    """What a live connection may do from now on. `widen`: the person confirmed that it gains a permission."""
    scopes: list[str]
    widen: bool = False


class RemoteConnectorCreatedOut(CamelModel):
    connector: RemoteConnectorOut
    token: str
    link: Optional[str] = None
    mcp_url: Optional[str] = None


class RemoteConnectorIn(CamelModel):
    app: str
    label: str = ""
    scopes: list[str]
    expires_in_days: int = 30  # 7/30/90 only — never null (R-R3: every connector expires)


class RemoteSettingsIn(CamelModel):
    enabled: Optional[bool] = None
    public_base_url: Optional[str] = None


class RemoteStatusOut(CamelModel):
    enabled: bool
    port: int
    listener_up: bool
    listener_error: Optional[str] = None
    public_base_url: Optional[str] = None
    detected_url: Optional[str] = None
    effective_url: Optional[str] = None
    tailscale: str
    ngrok_installed: bool
    reachable: Optional[bool] = None
    funnel_command: str
    ngrok_command: str
    #: Only on a `PUT /remote/settings` that turned the connector off: what became of its public address, in words.
    funnel_note: Optional[str] = None
    #: That a sign-in waits for its code (never how many, whose or which): the phone shows its box on this.
    sign_in_waiting: bool = False


class RemoteFunnelIn(CamelModel):
    """``POST /remote/funnel`` (ruling 59). ``action`` is ``on`` or ``off``. ``shown`` is the command the person read, for
    ``on``: compared with what would run and never run itself. There is no port and no argv to send."""

    action: str
    shown: Optional[str] = None


class PageEditRequest(CamelModel):
    """``POST /entities/{id}/edits`` — the person's own edit of a page's words or aliases (owner rulings 2026-10-14):
    the same request ``cicada_edit_page`` takes (``page_edits``), committed alone under the person. The link-view
    switcher sends one ``edits`` row, ``[T](url)`` → ``[T](url "bookmark")``, with ``all`` and ``pin`` set, so Sleep's
    next rewrite keeps the view (G198's ``corrections``)."""

    reason: str
    edits: Optional[list[dict]] = None
    section: Optional[str] = None
    text: Optional[str] = None
    add_aliases: Optional[list[str]] = None
    remove_aliases: Optional[list[str]] = None


class PageEditResponse(CamelModel):
    entity_id: str
    changes: list[str] = []
    sections: list[str] = []
    pinned: int = 0


class LinkCapture(CamelModel):
    """One dated picture of a linked page. Empty until the exploration pipeline lands; a Looks screenshot of the same
    URL stands in meanwhile (``kind: look``)."""

    day: str
    at: Optional[str] = None
    kind: str = "capture"
    image: str


class LinkLook(CamelModel):
    """A saved look (G196) of the same URL: its day, its screenshot on Cicada's API, its palette."""

    id: str
    day: str = ""
    image: str
    palette: list[dict] = []


class LinkFact(CamelModel):
    """What Cicada knows about one URL a page's prose links to — every fact a link card draws. Nothing here was
    fetched to answer: a URL Cicada never read carries only what the page itself says (owner ruling 3, 2026-10-14)."""

    url: str
    views: list[str] = []
    site: Optional[str] = None
    page_id: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    saved_at: Optional[str] = None
    read_at: Optional[str] = None
    preview: Optional[str] = None
    captures: list[LinkCapture] = []
    looks: list[LinkLook] = []
    icon: bool = False


class PageLinksResponse(CamelModel):
    """``GET /entities/{id}/links``: the link facts of a page's prose, one per distinct URL, in first-seen order.
    Engine-free, never fetches, on demand and ETagged — not a Store domain (the card's in-memory cache)."""

    entity_id: str
    links: list[LinkFact] = []
