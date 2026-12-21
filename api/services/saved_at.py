"""Normalize the "when did the user actually save this" formats the
``media_ingestor`` parsers hand back (Netscape ``add_date``, Chrome
``date_added``, Google Takeout ``time``, TikTok's export ``Date``,
LinkedIn's free-form saved-date column, and — via ``safari_tabs`` — Safari's
Core Data timestamps) into one consistent shape: an ISO ``YYYY-MM-DD`` date
string, or ``None`` when the source value can't be trusted.

G99d: ``RawItem.added`` was populated by all five parsers and read by
nothing, so every ingested item recorded only its *ingest* timestamp — this
module is the missing other half. It never guesses: a value that fails to
parse, or parses to a date outside a sane range, returns ``None`` rather than
a wrong date. Callers must treat ``None`` as "unknown", never as "saved
today".

FOUR THINGS ARE NAMED ``saved_at`` IN THIS CODEBASE — this is the one place
that enumerates all of them, so the asymmetry is discoverable rather than
something a future reader trips over:

1. ``url_index.json``'s per-entry ``saved_at`` key (`media_ingestor.ingest_one`)
   → the *ingest* timestamp (full ``…T…Z`` datetime), feeding
   ``MediaSourceItem.saved_at`` / Swift ``MediaFeedItem.savedAt``. Pre-existing,
   unchanged by G99d.
2. The media entity's NESTED ``media.saved_at`` frontmatter key
   (`media_ingestor.write_media_entity`) → also the *ingest* timestamp
   (full ``…T…Z`` datetime). Pre-existing, unchanged by G99d, and write-only —
   nothing reads it back.
3. The episode's TOP-LEVEL ``saved_at`` frontmatter key
   (`media_ingestor.write_media_episode`) → the recovered TRUE user save date
   (bare ``YYYY-MM-DD``). NEW in G99d; absent when nothing was recoverable.
4. The media entity's TOP-LEVEL ``saved_at`` frontmatter key
   (`media_ingestor.write_media_entity`) → also the recovered TRUE user save
   date (bare ``YYYY-MM-DD``). NEW in G99d; absent when nothing was
   recoverable.

#1 and #2 predate this module and were never renamed (renaming a field read by
`GET /sources`' response model and the Swift decoders was the actually risky
move for zero functional gain). #3 and #4 are new and additive — no existing
reader's meaning changed. Anywhere the TRUE date needs to leave the
frontmatter layer (the wire model, ``url_index.json``), it is carried under
the DISTINCT name ``content_saved_at`` (`MediaSourceItem.content_saved_at` /
Swift ``MediaFeedItem.contentSavedAt`` / ``url_index.json``'s
``content_saved_at`` key) specifically so it never collides with #1/#2's
established, differently-scoped meaning.

Which of these says when a save was saved, and what to do when none does, is ``save_dates``' to answer (G245,
2026-12-21): #1 and #2 are when Cicada took it in, which for a list read in bulk is no save date at all.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

# Nothing Cicada ingests plausibly predates this — a parsed date earlier than
# it is far more likely a unit/scale bug (seconds read as microseconds, a
# WebKit timestamp misread as Unix epoch, ...) than a genuine save from 1970
# or 1601. This only exists to catch parse errors, not to reject old saves.
_MIN_SANE_YEAR = 2000

# WebKit/Chrome epoch (1601-01-01T00:00:00Z) -> Unix epoch (1970-01-01), in seconds.
_WEBKIT_EPOCH_OFFSET_SECONDS = 11_644_473_600


def _sane_iso_date(dt: datetime) -> str | None:
    """``dt`` -> ``YYYY-MM-DD``, or ``None`` outside the sane range.

    "Sane" = between :data:`_MIN_SANE_YEAR` and one day past now (a little
    slack for clock skew / timezone rounding at the source).
    """
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if dt.year < _MIN_SANE_YEAR or dt > now + timedelta(days=1):
        return None
    return dt.strftime("%Y-%m-%d")


def _epoch_seconds_to_iso_date(seconds: float) -> str | None:
    try:
        dt = datetime.fromtimestamp(seconds, tz=timezone.utc).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return None
    return _sane_iso_date(dt)


# Core Data / CFAbsoluteTime epoch: seconds since 2001-01-01T00:00:00Z. Safari's
# SQLite stores (CloudTabs.db, History.db) stamp REAL columns in this epoch,
# not the Unix one.
COCOA_EPOCH_OFFSET = 978_307_200.0


def from_cocoa_seconds(raw: object) -> str | None:
    """Core Data seconds -> ``YYYY-MM-DD``; ``None`` for anything unusable.

    Same contract as the sibling converters (G99d): the parser normalises at
    parse time and never carries a raw value downstream. ``<= 0`` is treated
    as "unset" — Safari writes 0 for a column it never populated.
    """
    try:
        seconds = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return _epoch_seconds_to_iso_date(seconds + COCOA_EPOCH_OFFSET)


def from_netscape_epoch(raw: object) -> str | None:
    """Netscape bookmark ``add_date`` — Unix epoch SECONDS, as a string."""
    if raw is None or raw == "":
        return None
    try:
        seconds = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return _epoch_seconds_to_iso_date(seconds)


def from_unix_seconds(raw: object) -> str | None:
    """A Unix-seconds ``timestamp`` (Meta's exports: Instagram's saved and liked
    posts), as an int, a float or a numeric string. ``<= 0`` is unset."""
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    try:
        seconds = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return _epoch_seconds_to_iso_date(seconds)


def from_webkit_micros(raw: object) -> str | None:
    """Chrome bookmarks ``date_added`` — microseconds since 1601-01-01T00:00:00Z."""
    if raw is None or raw == "":
        return None
    try:
        micros = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    seconds = micros / 1_000_000 - _WEBKIT_EPOCH_OFFSET_SECONDS
    return _epoch_seconds_to_iso_date(seconds)


def from_iso8601(raw: object) -> str | None:
    """Google Takeout ``time`` — ISO-8601, e.g. ``2023-04-01T12:34:56.000Z``."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return _sane_iso_date(dt)


def posted_day(raw: object) -> str | None:
    """A post's own day as a list showed it (G245), ``YYYY-MM-DD``: a bare day inside the sane range, else ``None``.
    Never a relative phrase turned into a day here — the reader names the day or sends none."""
    if not isinstance(raw, str):
        return None
    day = validate(raw.strip())
    return from_iso8601(day) if day else None


def from_plist_date(raw: object) -> str | None:
    """Safari ``Bookmarks.plist`` ``ReadingList.DateAdded`` -> ``YYYY-MM-DD`` (round 4, R-SR13).

    ``plistlib`` hands a ``<date>`` back as a naive UTC ``datetime``; a hand-edited
    file may carry an ISO string instead. Anything else is unknown, never a guess
    (G99d) — the same contract as the sibling converters.
    """
    if isinstance(raw, datetime):
        return _sane_iso_date(raw)
    if isinstance(raw, str):
        return from_iso8601(raw)
    return None


def from_tiktok(raw: object) -> str | None:
    """TikTok export ``Date`` — ``"YYYY-MM-DD HH:MM:SS"`` (naive UTC)."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return _sane_iso_date(datetime.strptime(text, fmt))
        except ValueError:
            continue
    return None


# --- G191: the exact instant, beside the day ---------------------------------
#
# ``RawItem.added`` stays a bare day (G99d). A browser that records the moment a
# bookmark was made (Chrome's ``date_added``, Safari's Reading List
# ``DateAdded``) also yields ``RawItem.added_at``: that instant as aware UTC to
# the second. It is what lets the app ask "what made you save this?" only about
# a bookmark made in the last minutes, and what the record keeps so a later
# reader knows WHEN the page was saved (a website changes; the day alone cannot
# say whether the page someone explores later is the page that was saved).
# Same contract as the day: never a guess, ``None`` outside the sane range.


def _sane_instant(dt: datetime) -> str | None:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    now = datetime.now(timezone.utc)
    if dt.year < _MIN_SANE_YEAR or dt > now + timedelta(days=1):
        return None
    return dt.isoformat()


def instant_from_webkit_micros(raw: object) -> str | None:
    """Chrome ``date_added`` -> aware-UTC ISO instant (seconds), or ``None``."""
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    try:
        micros = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    try:
        dt = datetime.fromtimestamp(micros / 1_000_000 - _WEBKIT_EPOCH_OFFSET_SECONDS, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return _sane_instant(dt)


def instant_from_plist_date(raw: object) -> str | None:
    """Safari ``ReadingList.DateAdded`` -> aware-UTC ISO instant (seconds), or ``None``."""
    if isinstance(raw, datetime):
        return _sane_instant(raw)
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            return _sane_instant(datetime.fromisoformat(text))
        except ValueError:
            return None
    return None


def validate_instant(value: str | None) -> str | None:
    """The write-boundary guard for ``RawItem.added_at`` (the ``validate`` of the instant):
    an aware ISO datetime passes through normalised to UTC seconds, anything else is ``None``."""
    if not isinstance(value, str) or "T" not in value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return _sane_instant(dt)


def validate(value: str | None) -> str | None:
    """Guard the write boundary — the one place ``write_media_episode``,
    ``write_media_entity``, ``ingest_one``, and ``_dedup_items``' backfill all
    funnel through before ever persisting a ``RawItem.added`` value.

    ``RawItem.added`` is contractually already normalized: every parser and
    connector is supposed to call one of this module's ``from_*`` functions
    first. But a future producer that forgets to — exactly what happened with
    the Pinterest connector's raw ``created_at`` before this fix (Devin round
    1, PR #26) — must not be able to leak a raw, un-normalized value (a Unix
    epoch, a WebKit timestamp, a full ISO-8601 datetime with a time-of-day)
    into frontmatter or ``url_index.json``. Rather than trust each producer
    and hope, this is the ONE seam-wide guard every write site calls, so a
    sixth future hole closes itself instead of needing its own review finding.

    Returns ``value`` unchanged if it is already a genuine bare
    ``YYYY-MM-DD`` date, else ``None`` — never guesses, never raises.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None
    return value


def sort_instant(value: str | None) -> datetime:
    """A recency-sort key's raw value (a bare ``YYYY-MM-DD`` from
    ``content_saved_at``, or a full ``YYYY-MM-DDTHH:MM:SS[.ffffff]Z``
    timestamp from the legacy ingest-time ``saved_at``) -> a comparable,
    timezone-aware ``datetime``.

    Review finding: comparing the two RAW STRINGS directly (the pre-fix
    behavior) mixed formats — on the same calendar day a bare date is a
    strict string-prefix of, and therefore sorts as "less than", a
    full-timestamp string, which happened to produce a plausible-looking
    order by accident of string length rather than by any documented rule.

    This function makes that rule explicit: a bare date carries no
    time-of-day, so it is anchored to 00:00:00 UTC — the START of that day.
    A same-day full-timestamp item (almost always a later moment that day)
    therefore still sorts after it, same relative order as before for that
    case, but now because 00:00:00 truly is earlier, not because "2026-03-14"
    is a shorter string than "2026-03-14T09:22:00Z". Ties (two equal
    instants) and cross-day comparisons were already correct and are
    unaffected.

    A missing/empty/unparseable value never raises — it sorts as the oldest
    possible instant (``datetime.min``, UTC) rather than crashing a sort or
    silently reading as "now".
    """
    text = (value or "").strip()
    if not text:
        return datetime.min.replace(tzinfo=timezone.utc)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def from_freeform(raw: object) -> str | None:
    """LinkedIn's saved-date column — format drifts across export
    generations; try ISO-8601 first, then a small set of known concrete
    shapes, before giving up.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    iso = from_iso8601(text)
    if iso is not None:
        return iso
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%m/%d/%Y, %I:%M %p",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y",
        "%m/%d/%y",
    ):
        try:
            return _sane_iso_date(datetime.strptime(text, fmt))
        except ValueError:
            continue
    return None


#: A phone's clock may run a little ahead of the Mac's; past this a time is "in the future".
CAPTURE_SKEW = timedelta(seconds=60)


def capture_instant(raw: object, *, not_before: str | None = None, now: datetime | None = None) -> str | None:
    """The time a paired phone says it made a capture (a note, a link saved with no reason), as aware-UTC ISO seconds,
    or ``None`` when it cannot be trusted: then the caller dates the capture by its arrival, as before.

    Never a 422: a queued item with a bad clock must still arrive, dated when it reached the Mac. Untrusted when
    unparseable, naive (no zone), in the future (past :data:`CAPTURE_SKEW`), or before ``not_before`` (the device's
    pairing time: a phone cannot have captured anything for this Mac before it was paired). "Decay counts from when it
    was said" (Rails, Sleep): this is the one place that bounds the said-time a phone supplies."""
    if not isinstance(raw, str) or "T" not in raw:
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    now = now or datetime.now(timezone.utc)
    if dt > now + CAPTURE_SKEW or dt.year < _MIN_SANE_YEAR:
        return None
    if not_before:
        floor = validate_instant(not_before)
        if floor and dt < datetime.fromisoformat(floor):
            return None
    return dt.isoformat()
