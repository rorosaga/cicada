"""What each name in ``$CICADA_HOME`` holds, for the one door (G281 stage 2, slice 2).

``~/.cicada`` sits beside every memory and holds much of what a memory says in other shapes: queues of links and asks,
caches of pages read, sync packs, Recently Deleted, logs, the people a chat names. Stage 2 seals what can hold words, so
every read and write of those goes through ``private_store``, as conversations do since slice 1. **Nothing is sealed
yet**: the door does exactly what the code it replaced did.

Every top-level name Cicada makes there is in exactly one of four lists (``test_private_store_lint`` holds it):

* :data:`PRIVATE` — can hold words, or who a person is. Through the door; the tripwire watches them.
* :data:`PLAIN` — never holds words, each with its reason. The short named list the design asks for.
* :data:`KEYS` — sign-in keys, tokens and salts. Their own door (``connections/secrets``, ``sealed keys``,
  ``device_key``, ``trace_keys``), never this one; never copied by a backup (owner, 17 Dec).
* :data:`OUTSIDE` — written by another program (an engine's own files, the app, launchd), which a Python door can't
  reach. Each says what the sealing slice does about it.

A lock file (``*.lock``) and a socket (``*.sock``) are plain wherever they are: they hold no words, and a writer must
take a lock while a memory is locked.

``BACKUP`` names what the 17 Dec decision copies, sealed with the recovery key, once slice 5 makes that key: the
phone-numbers vault, the delete lists and the settings. Keys are never copied.
"""
from __future__ import annotations

#: Can hold words (or who someone is). ``name -> what it holds``. Folders and single files alike, by top-level name.
PRIVATE: dict[str, str] = {
    # queues
    "video_queue": "videos waiting to be watched, with their titles",
    "explore_queue": "sites and links waiting to be explored",
    "reading_asks": "links an agent is asked to read",
    "mention_asks": "saves a conversation talked about, waiting for depth",
    "agent_requests": "what agents asked the person",
    "refresh_queue": "sources waiting to be checked again",
    "export_requests": "exports asked for",
    "inbox_catchup": "questions waiting for a catch-up",
    "question_revisits": "open questions Sleep looks at again",
    "fading-offers": "offers to keep fading pages",
    "goodreads_waiting.json": "a Goodreads export waiting to be read",
    "site_later.json": "pages saved to read later",
    "spool": "captures waiting for the backend (also written by the app and the hooks)",
    "harness_sessions": "Cicada's agent's sessions",
    "harness_seen": "what Cicada's agent has already asked",
    "reminder-due-said.json": "reminders already said",
    "idempotency": "the first answer to a capture, kept for its resend",
    "repairs": "the conversations a one-time repair changed, as they were, for 7 days (`scripts/agent_typed_repair.py`)",
    # caches of what was read
    "cache": "page heads read again at start",
    "previews": "link previews: titles, descriptions, pictures",
    "image-cache": "pictures of links",
    "logos": "site logos, by site",
    "link_enrich": "what a link's page said",
    "lazy-articles": "articles read on demand",
    "readmes": "repositories' readmes",
    "page-reads": "pages an agent read",
    "web_context": "web lookups and their answers",
    "web_check": "web checks and their answers",
    "site_lookup": "what a site is",
    "books": "book lookups and covers",
    "derived": "saved posts and links joined to pages",
    "handshake": "the primer each agent is sent",
    "continuity": "where each folder's work stopped",
    "continuity-hook-hints": "folders and repositories the hook saw",
    "captures": "site captures",
    "look-reads": "what design pictures show",
    "design-index": "the design board's index",
    "alias_reads": "names two pages share",
    "full_name_reads": "full names joined to short ones",
    "typo_reads": "misspelt names",
    "two_name_reads": "names that may be one, by page id",
    "which_one_reads": "which person a name meant",
    "described_landing_reads": "saves described in a conversation",
    "inbox_judged": "questions already judged",
    "inbox_tidy": "questions tidied away",
    "sensitive_sweep": "where sensitive words were found",
    "group-suggestions": "suggested groups of people",
    "group-sorting": "how groups of people were sorted",
    "saved_join.json": "saves joined to pages",
    "saved_lists.json": "saved lists and their items",
    "youtube_lists.json": "YouTube playlists",
    "substack_lists.json": "Substack lists",
    "save-looks": "what a saved page looked like",
    "chat-marks-backfill.json": "chats already marked",
    "source-edits": "agents' edits of source files",
    # sync, devices, copies
    "sync": "sync packs on their way, devices' unsent captures (its keys: KEYS_INSIDE)",
    "replica_of": "the memory this computer copies",
    "devices": "paired devices and their names (its tokens: KEYS_INSIDE)",
    "remote": "the remote connector's clients and their grants",
    "merge": "a memory being brought in",
    "exports": "exported memories",
    "given": "to whom pages were given, and when",
    "incoming": "a memory from a file, waiting for the person to say what to do with it",
    "backup": "dated versions of every memory (G282)",
    # deleting
    "recently_deleted": "what was deleted, for 30 days",
    "tombstones": "what was deleted, so it never comes back",
    "work": "a history rewrite in progress",
    # logs and counts
    "logs": "what Cicada's processes log",
    "telemetry": "usage counts, by ids that name pages",
    "traces": "activity traces (already sealed: trace_store)",
    "training-record": "what Cicada asked its models and their answers (already sealed: training_record)",
    # people and media
    "people": "contacts, phone numbers (the vault), arrival joins",
    "pictures": "people's photos, chat pictures",
    "files": "media files and their pages",
    "telegram": "Telegram cursors, consents and photos (its session: KEYS_INSIDE)",
    "github": "GitHub access log",
    # Sleep and agents
    "sleep": "Sleep's runs, plans and per-memory state",
    "agents": "what each agent saw",
    "skills": "skill requests and updates",
    "skills-archive": "put-aside skills",
    "state": "agents' memory notes",
    "working-rules": "the working rules agents are sent",
    "jobs": "device jobs' sandboxes",
    "repos": "clones of the person's repositories",
    "bench": "benchmark copies of memories",
    # settings (personal, no conversation words)
    "owner.json": "the owner's handle and email",
    "memory_places.json": "where each memory folder is",
    "connections.json": "which engines are connected",
    "reading.json": "reading settings",
    "reading-last.json": "when each reader last ran",
    "agent_methods.json": "the methods Cicada's agent may use",
    "agent_folders.json": "folders agents work in",
    "agent-harness.json": "Cicada's agent's harness",
    "agent-browser.json": "the agent browser's sessions",
    "editors.json": "which harnesses may write page prose",
    "numbers_switch.json": "the phone-numbers switch",
    "chat_window_switch.json": "the chat window reader's switch",
}

#: Never holds words. ``name -> why it stays plain``.
PLAIN: dict[str, str] = {
    "models": "downloaded model weights: public files",
    "extras": "a model's install scratch: public files",
    "bin": "Cicada's launchers: code, read before the backend starts",
    "release": "the installed release: code",
    "plugins": "harness plugins: code, read by other programs",
    "sockets": "the hook worker's socket: no file content",
    "api_base": "this backend's address",
    "storage_usage.json": "sizes by kind",
    "storage_app.json": "the app's sizes by kind",
    "model_catalogue.json": "the public list of models",
    "embedding-models.json": "which search model is installed",
    "embedding-health.json": "whether the search model answers",
    "models.json": "which models are installed",
    "keep_awake_manual.json": "an on/off switch and a time",
    "judge-log-on": "an on/off switch",
    "training-record-on": "an on/off switch",
    "sleep-update-off": "an on/off switch (`sleep_update.OFF_FILE`)",
    "two-names-on": "an on/off switch",
    "update-helper.pid": "a process id",
    "read-pages.json": "when `cicada read pages` last opened a page of each site: site names and times",
}

#: Keys, tokens and salts: their own door, never this one; never copied by a backup.
KEYS: dict[str, str] = {
    "secrets.env": "provider keys (connections/secrets)",
    "secrets.age": "provider keys, sealed (sealed keys)",
    "secrets.lock.json": "the sealed keys' lock (sealed keys)",
    "secrets-unopened-": "sealed keys this Mac can't open, set aside (sealed keys)",
    "key_checks.json": "when each key was last checked (connections/secrets)",
    "api_token": "the backend's token (auth)",
    "device_token": "this device's token (runtime_layout)",
    "chat-mark-salt": "the salt chat marks are hashed with (chat_marks)",
    "remote-salt": "the salt the hook hashes remotes with",
    "traces.key": "the traces' key (trace_keys)",
    "training-record.key": "the training record's key (trace_keys)",
    "google-books.json": "a Google Books key",
    "connectors": "connectors' sign-in tokens",
    "tailnet": "the tailnet node's keys (written by the tailnet helper)",
}

#: Keys inside a private folder: the folder goes through the door, these files are never copied by a backup.
KEYS_INSIDE = ("sync/self_token", "sync/device_keys.json", "sync/device_key.pem", "sync/door.json",
               "devices/devices.db", "telegram/session")

#: Written by another program. ``name -> who writes it, and what the sealing slice does``.
OUTSIDE: dict[str, str] = {
    "codex": "the Codex engine's own home (its sessions and database): pointed at a scratch wiped after a run",
    "engine-scratch": "engines' working folders: wiped after a run",
    "agent-chrome": "a browser profile from before 5 Dec: removed, never started again",
    "chat-media": "the app's chat pictures (ChatMedia.swift): the app's half of the door",
}

#: What the 17 Dec backup decision copies, sealed with the recovery key, after slice 5 (G282): the phone-numbers vault,
#: the delete lists and the settings. ``people`` holds the vault beside caches: only ``people/<memory>/numbers.json``
#: and ``contact_numbers.json`` go. The other settings that matter (sources ticked, chats followed) are in the memory
#: itself, which the backup already keeps.
BACKUP = ("people/*/numbers.json", "people/*/contact_numbers.json", "recently_deleted", "tombstones", "devices",
          "reading.json", "connections.json", "editors.json", "agent_methods.json", "agent_folders.json", "owner.json")

#: Names under ``$CICADA_HOME`` the app and launchd write beside Cicada's own (the app's outbox and log, launchd's
#: backend log): the folder is private, the writer is another program's.
OUTSIDE_INSIDE = ("spool/app", "spool/capture", "logs/update.log", "logs/backend.out.log", "logs/backend.err.log")


def kind(name: str) -> str | None:
    """``private``, ``plain``, ``keys`` or ``outside`` for a top-level name in ``$CICADA_HOME`` (a hidden temp file
    ``.<name>.<random>`` is its name's), None for a name no list knows."""
    if name.endswith((".lock", ".sock")):
        return "plain"
    for table, label in ((PRIVATE, "private"), (PLAIN, "plain"), (KEYS, "keys"), (OUTSIDE, "outside")):
        if name in table:
            return label
    bare = name[1:] if name.startswith(".") else name   # a temp file beside its file: ``.<name>.<random>``
    for known, label in _FULL:
        if bare.startswith(known) and (known.endswith("-") or bare[len(known):len(known) + 1] in (".", "-")):
            return label
    for stem, label in _STEMS:
        if bare.startswith(stem) and bare[len(stem):len(stem) + 1] in (".", "-"):
            return label
    return None


def _stems() -> list[tuple[str, str]]:
    out = []
    for table, label in ((PRIVATE, "private"), (KEYS, "keys"), (PLAIN, "plain")):
        for known in table:
            stem = known.rstrip("-")
            if "." in stem and not stem.startswith("."):
                stem = stem.split(".", 1)[0]
            out.append((stem, label))
    return sorted(out, key=lambda s: -len(s[0]))   # the longest first: reading-last before reading


_STEMS = _stems()
_FULL = sorted(((n, label) for table, label in ((PRIVATE, "private"), (KEYS, "keys"), (PLAIN, "plain"))
                for n in table), key=lambda s: -len(s[0]))
