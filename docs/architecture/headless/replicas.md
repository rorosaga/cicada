<!-- Part of ../headless.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Copies and moving the home

## The home publishes its log (G132 phase 1, ruling 51a/d/e — built, off by default)

The first half of phase 1: the machine that holds the bank (the home) can publish its history so a replica (phase 1's
second half, not built yet) can follow it. **Off by default**: on only with `CICADA_SYNC_PUBLISH=on` or
`$CICADA_HOME/sync/settings.json` `{"publish": true}`, which `PUT /sync/publish` writes (the server's own token only;
the Settings → Devices switch arrives with the replica). The environment wins over the file both ways. Off, `/sync/log`,
`/sync/pack`, `/sync/status` and `/sync/publish/from-here` answer a plain 404, nothing is written under
`$CICADA_HOME/sync/`, the capture writers record nothing, and the lifespan, the MCP door and every client route never
read the switch (`test_sync_off_unchanged.py`). **A demo bank is never published**, nor a bank that is not its own git
repository. Every route takes a full device token or the server's own; a capture-only device gets 403.

- **The log** (`sync_log`, `GET /sync/log?since=<seq>&limit=≤1000`): `{bankId, head: {seq, sha}, entries: [{seq, sha,
  parent, at}], more}`. A commit's **seq** is its position on the first-parent chain from the root (the root is 1):
  derived, no trailer, the same on every device holding the same history, and it only grows (no bank writer rewrites
  history). The sidecar `$CICADA_HOME/sync/<bank key>/log.db` is disposable (rebuilt from `git log --first-parent`);
  it catches up from loose commit objects read with zlib (a just-made commit), else one read-only `git log`. The log
  never carries a subject, a path or a title. **A rewritten history freezes it** (51e3): when the last published commit
  is no longer the first parent of what follows it on HEAD's chain (a hand amend, a reset, a rebase), every route answers
  409 `history_rewritten` with its last seq and sha and a sentence, and stays frozen — new commits heal nothing —
  until the person's "publish from here" (`POST /sync/publish/from-here`, the server's own token), which starts the
  sidecar over; replicas then copy the bank again. A failed git read answers 503 and freezes nothing.
- **The pack** (`sync_pack`, `GET /sync/pack?have=<sha>`): a git bundle of `have..HEAD`, or the whole history without
  `have`, built with `git bundle create` into a private temporary folder outside every bank and removed once sent —
  read-only on the bank (no ref, index or lock), and since a bundle holds only committed objects, never a derived index
  or an untracked file. Headers `X-Cicada-Seq`, `X-Cicada-Head`, `X-Cicada-Bank-Id`; 204 when nothing is new; 404
  `unknown_base` for a `have` this home never published (ask again without it); 413 past `CICADA_SYNC_PACK_MAX_MB`
  (2 GB). Only its size and seq are logged.
- **The status frame** (`sync_status`, `GET /sync/status`): `{bankId, seq, log, home: {device, name}, sleep, schedule:
  {mode, enabled, hour, minute, intervalHours, nextAt}, queue: {waiting, parked}, engine: {label}}`. `sleep` is the SSE
  `sleep` event's payload, built by the same function (`sync_status.sleep_event`, which `/sync/events` now calls);
  the queue is episode ids only, never a title; the engine label is `plan`, `key`, `local`, `auto` or `none` (never a
  provider's or model's name).
- **The primer** (51e): `/sync/log` and `/sync/status` bring `_state.md` current first (`state_dictionary.refresh_admitted`:
  it still commits alone, and is skipped while Sleep holds the pages), so a replica never serves an older primer than
  the home's.
- **The capture commit** (`capture_commit`, 51e1): only while publishing, `transcript_capture.write_session` — the one
  writer behind the session, turn and relay capture paths, at the point its write completes — records the path, the
  sha256 of what it wrote and the hash of what the path held before its chain began (`$CICADA_HOME/sync/<bank
  key>/captured.json`: paths, hashes, times). A daemon thread (it ends when nothing waits) commits a path once it has
  settled 10 s, at most once a minute per bank (all due paths in one commit), and only while the file still hashes to
  what the writer recorded: the bytes it checks are the bytes it commits, through a private index
  (`git_service.commit_contents_sync`), so nothing else staged or dirty rides in. `Capture <date>`, manifest lines
  `episodes/<id>.md: created|updated (source: n/a, trigger: sync/capture)`, `Cicada-Author: cicada`, under write
  admission shared, skipped while Sleep writes. A path someone else changed after the writer is dropped and left
  uncommitted; when what the writer wrote over was someone's uncommitted edit, that edit is committed first, alone, as
  `Uncommitted edit kept apart <date>` with no author (trigger `sync/kept-apart`). Kept apart is only ever bytes that
  are neither committed nor a capture writer's: each record keeps every hash its own chain wrote, so when another
  writer's `add -A` (a poll, a Sleep batch) committed one of them meanwhile, the path is clean and nothing older is put
  back on top of it (review of #565). Measured cadence (an owner-bank copy,
  28 captured sessions, 1,090 reply gaps, p50 211 s): a session's busiest hour makes p50 8 / p90 24 / max 41 commits.
  The capture path itself still commits nothing and runs no model. Each capture commit moves `git_head`, so the app's
  `version` event and the ETags keyed on it move with it.
- **Idempotent tool writes** (51a): `POST /tools/call` takes an `Idempotency-Key` on a mutating tool (cli_map's
  `mutates`), scoped by the device (or `server`) and the pinned bank id, under the route `/tools/call:<tool>`, kept 8
  days (`idempotency.TOOLS_TTL_S`; every other route keeps a day). A resend replays the first answer; a refusal (a
  `REFUSAL_CODES` code) or an error is never kept, so it runs again. A read is never keyed. While publishing, the reply
  adds `seq` — the home's head once the write committed — and a body's `base_seq` is recorded beside it in the sidecar
  (`bases`), never enforced. Off, the reply is byte-for-byte what it was.

## A computer keeps a copy (G132 phase 1 B, ruling 51a/d/e2 — built, off unless set)

**The mode.** `runtime_layout.mode()` is `local`, `client` or `replica`. Replica: `CICADA_REPLICA_OF` (else
`$CICADA_HOME/replica_of`, one line, 0600 — `PUT /sync/replica` writes it with the device token after checking the
home answers with that token and publishes a memory that is not a demo), the same address rule as `api_base` and the
device token in `$CICADA_HOME/device_token`. **A copy sends its home that device token and nothing else**
(`runtime_layout.replica_token`): never `CICADA_API_TOKEN`, which can hold this computer's own master token, and never
the master token itself — the follower, its event stream, the outbox, the forwarded app writes, `GET /sleep/status` and
the hooks' capture all read the one function. With no device token (or one that is not a `cic_dev_` token, or is the
master token) the copy fails closed: status `no_token`, in words, and nothing is copied or sent
(`test_replica_tokens.py`, set up by environment and by file). Both a client address and a home set: **client**, and
`mode_conflict()` says so
in words (logged at start, shown by `GET /sync/replica`). Unset, nothing changes (`test_replica_off_unchanged.py`): the
mode is what it was, the lifespan schedules as before, the route table and the guard are inert, no thread starts, and
a home that does not publish adds no header.

**What a replica runs.** Its own backend on loopback, with a lifespan of its own (`main._replica_lifespan`): no
scaffold, migration, owner seed, schedule, catch-up, poll, connector sync, remote listener, Telegram or reindex job —
only the query embedder's warm-up, the words index and the follower. **The backstop** (`replica_guard`) refuses every
bank writer outside the follower's apply (`replica_guard.applying()`): git's write subcommands and `.git` writers
(`git_service._git_sync`, the private-index commit), `markdown_parser.write` / `write_new` (and so
`episode_ids.create_episode` and every capture writer), with `ReplicaReadOnly` (a `PermissionError`; under git also
a `GitError`, which every caller handles); `state_dictionary.refresh` is a no-op (`reason: replica`), so `GET /state`
serves the home's `_state.md`. Every GET route walked on a copy writes nothing and none answers 500
(`test_replica_get_routes_write_nothing.py`).

**Bootstrap and follow** (`replica`). With no copy: the home's `/sync/status` (bank id and name), the whole
`/sync/pack`, `git_service.bootstrap_from_bundle_sync` into `<root>/banks/<name>` (`-copy` when the name is taken),
registered in `banks.yaml` **under the home's bank id** with `replica: true`, and made active; every other bank on the
computer is left as it was, inactive. The marker `$CICADA_HOME/sync/<bank key>/replica.json` (`{home, bankId, seq,
sha, appliedAt}`) is this computer's alone. Then a reader thread holds the home's `/sync/events` open: a `version`
whose `git_head` is not the copy's wakes the follower, and each `sleep` event is kept as the home's frame. The follower
also wakes every 10 s by itself, and on a write's `seq`. It asks `/sync/pack?have=<copy's sha>` and
`git_service.fast_forward_sync` applies it under the bank's write lock: fetch into `refs/cicada/home` (`fetch` is now
a write subcommand), **the ancestry checked by the copy itself** (`merge-base --is-ancestor`, never a seq trusted),
a dirty tracked file refused, each changed file written atomically (a temp file beside it, fsynced, `os.replace`) and
each removed one unlinked, then `update-ref HEAD <new> <old>` and the index brought to it. The page cache and
`bank_index` are invalidated, the words index catches up inline (`ensure_fresh(wait=True, max_age_s=0)`), and the
meaning index catches up in the background from the changed episode stems only (`index_episode_stems`; a changed
entity page runs the hash-skipping sync). Offline it backs off 1 s doubling to 60 s. A 401/403 (a revoked device)
stops it at once: status `revoked`, nothing more fetched or sent. A rewritten home (409 `history_rewritten`) or a
head that does not descend stops it (`home_rewritten`, `diverged`) and says so — unless the home's `purged` counter
(ruling 98, an emptied Recently Deleted) is past the copy's: then the copy is thrown away whole and made again, so the
old history cannot come back; otherwise only the person's "Copy again"
(`POST /sync/replica/recopy`) writes the home's tree over the copy. Only seqs, counts and timings are logged.

**Writes are transactions** (`tx_outbox`, `$CICADA_HOME/spool/tx/`, 0700/0600, oldest first). Three doors:

- **The tool door.** cli_map's `replica` column says where a tool runs on a copy: every `mutates` row and the reads
  of the stores the home keeps outside every bank (`cicada_video_queue`, `cicada_reading_queue`,
  `cicada_explore_queue`) are `home`, every other `local`. The stdio MCP server and the `cicada` command send a `home`
  row to this computer's own backend (`tool_client.call(local=True)`; the CLI after its ruling 21a probe and
  `require_person`), whose `/tools/call` keeps it in the outbox and sends it to the home's `/tools/call` with its
  `Idempotency-Key` and the bank id. The home's answer comes back; its `seq` wakes the follower and the reply waits up
  to about 2 s for the copy to reach it (read-your-writes). Unreachable: "Queued for the home…" (`code:
  queued_for_home`), sent in order when the home answers again. A replica's transaction (it carries `base_seq`) that
  saves an episode — a note, a link — commits alone at the home under its harness, as a remote save does (R-R11
  widened to a copy's writes: **ruling 51e4**, acting owner 2026-10-29, pending the owner's confirmation), so the copy
  can read it back; a save made on the home itself (its stdio MCP, its own command line) stays uncommitted until
  Sleep, byte for byte.
- **The app's REST writes** (`replica_routes`, hand-written, every non-GET route; `replica_forward`, one ASGI
  middleware): `forward` (the same route at the home, keyed, naming the home's bank id; 503 `home_away` when the home
  is unreachable, nothing changed), `capture` (the same, but kept in the outbox and answered 202 `queued` while the
  home is away), `refuse` (409 `replica_read_only`: bank lifecycle, devices, the remote listener, publishing,
  maintenance runs, the home's source sign-ins), `local` (this computer's engine sign-ins, search model, skills
  folders, sealed traces, reads computed here). The app's bank name is checked against the copy first; only this
  computer's own token is accepted. A home that publishes adds `X-Cicada-Seq` to every write's answer, so a forwarded
  write waits for the copy to catch up too. `test_replica_routes_inventory.py` fails on a route the table misses.
- **The hooks.** On a copy, capture goes to the home the way a client's does (`hook_client.captures_elsewhere`,
  the existing spool and its targets); recall reads this computer's own backend, the copy. **What waits is sent by the
  backend, not by the next firing** (B3, 2026-11-24): after every catch-up the follower sends the hooks' spool to the
  home through `replica.request` — the same transport as the outbox and the follower itself (direct, the door, the
  relay) — session and turn entries only, in order, and tells the home what is left. **A hook that does not know it is
  on a copy** (its `$CICADA_HOME` is not the folder holding `replica_of`, or the copy was set in the backend's
  environment alone) posts a transcript path to this backend; `replica_forward` hands that to `replica_gateway`, which
  reads the one transcript under the harness root and keeps the session in the same spool (`200 queued`) instead of the
  old `409 replica_read_only`, which the hook logged and let go. `test_machine_capture_sync.py` pins both, on a copy and
  on a plain client: one waiting episode at the home, `device` the capturing machine's, exactly once, after a home that
  was away, a 202 whose write then failed, and a home that restarted after its 202.
- **A session its own hook kept for this backend goes when the backend is up** (B3, 2026-11-25). The follower sends
  `/capture/session` and `/capture/turn`; an entry of `/capture/transcript` (the hook's own request to this computer's
  backend, kept while the backend restarted — the dev auto-update does it every few commits) names a file the home cannot
  read and used to wait for *another session to end here* so a hook could resend it: on a copy it held the machine's
  `unsent` count, and so the chip's light, for weeks. `local_spool` (a daemon thread started with the backend, in either
  mode: first pass 5 s after the start, then each minute while one waits, three a pass) takes an entry only when its target
  is this backend's own loopback address and port (another port or address waits for its own server). **One path, two
  ends:** on a copy `replica_gateway.keep_session` (what the route answers a live request with) reads the one transcript
  under the harness root and keeps the session as a `/capture/session` entry for the follower, which is woken; on the home
  or a single computer `routers.capture.transcript_job` (the writer the route runs) writes it into its own bank. They differ
  only in where the session lands, which is what the mode already decides for a live request; neither opens a path the
  harness-root check refuses. A gone or refused transcript finishes — removed, counted in `rejected`, never retried; an empty one is removed and not
  counted (nothing was lost, and the hook's own flush, answered 200, does not count it either);
  a demo-only bank or a failed read leaves the entry for the next pass. The marking rules hold (removal under the spool
  lock, only the file that was sent), so the hook's own later resend and this thread may meet on one entry: one episode.
  The counts fall as entries go and the follower re-announces them at once. `test_local_spool_drain.py` and, with a real
  backend restarted on the measured state, `test_machine_capture_sync.py` pin it.
- **What a device says it holds (`unsent`).** A copy adds `unsent` (`{waiting, held, rejected}`: its outbox and its
  hooks' spool, counts only) to `POST /sync/devices/me` whenever the numbers change; a plain client adds it to each
  `/capture/session` post (the others it still holds, not the one being sent). The home keeps it beside the device rows
  (`device_unsent`, `$CICADA_HOME/sync/device_unsent.json`, outside every bank) and `GET /devices/status` serves it per
  device as `unsent` (waiting + held; `null` = that machine never reported, always for the server's own row).

The outbox keeps hook_spool's rules: no answer, 401/403, `sleep_writing` and 5xx wait (and stop the flush, so order
holds); 400/404/405/413/422 are dropped and counted; 409 `bank_mismatch` is held aside and retried every 10 minutes;
any other refusal (the item was answered elsewhere) leaves the outbox and is kept in `rejected.json` by id, tool or
route and code, never its arguments (the G132 g1 gate's first answer: shown, never silently lost). An entry expires
after 7 days, a day before the home's key.

**Reads are local; §3a holds.** MCP read tools, the handshake (built from the copy, R12 and the budget unchanged), the
app's pages and `/search` answer from the copy. `/sync/status` on a copy is the home's frame (Sleep from the home's
own events, schedule, engine label, name) with the copy's seq and queue and an `outbox` block beside it (counts: this
device's transactions, held, rejected, and its hooks' captures waiting); the SSE `sleep` event is the home's payload
plus the same `outbox`; `GET /sleep/status` is the home's (503 `home_away` with the last frame when it is away); the
inbox and the queue are the copy's files, so at the same seq they are the home's (`test_replica_two_machines.py`).
"Sleep now" pressed on a copy is the home's `POST /sleep/trigger`.

`GET /sync/replica` (a full device or this computer's own token) says the mode, the follower's words, seqs and how far
behind it is, and the outbox counts; `PUT`/`DELETE /sync/replica` and `POST /sync/replica/recopy` are this computer's
own token only (`auth.MASTER_ONLY_WRITE_PREFIXES`). A change of mode takes effect from the backend's next start.

**Entering and leaving safely (reviews of #566 and #567).**
- *The mode is the one the backend started in* (`replica_guard.freeze()` in the lifespan): writing or removing
  `replica_of` while it runs changes nothing until `POST /sync/replica/restart`. `PUT /sync/replica` answers 409 while
  Sleep runs or a write is in flight, before anything is written; the restart waits for an apply in flight (the
  follower stops taking work and the bank's write lock is taken before the process image is replaced).
- *Leaving.* The bootstrap records the bank this computer had open (`previous`, in the marker and on the copy's
  registry record). `DELETE /sync/replica` — and, at the latest, the first start in local mode (`replica.leave_copy`)
  — makes it active again (else the first bank that is not a copy, else the root's own memory). A copy is never
  written outside replica mode: `replica_guard` also refuses every writer while the active bank is a `replica: true`
  one, and `bank_registry.activate_bank` refuses to open a copy unless the computer is in replica mode. The follower of
  a backend whose `replica_of` was removed stops at once (`stopping`) and never copies again.
- *An apply cut short* (the process killed, a restart, a git refusal) is finished by the next one: the apply journal
  `.git/cicada-apply.json` (`{old, new, whole}`) is written before the first file; `finish_interrupted_apply_sync` — run
  before every apply and by the follower first — rewrites `old..new` from `new`'s blobs with no dirty check, moves HEAD
  to `new` from wherever it is, resets the index and drops the journal. A first copy cut short is taken up again
  under the same bank and id, never a second `-copy`; the follower asks for what is new since the copy's own HEAD.
- *A forwarded write that timed out* answers 503 `home_unsure` ("may or may not have been saved there"), and the same
  write sent again within an hour reuses its `Idempotency-Key`; only a home that was never reached answers
  `home_away` ("this was not changed").
- *Keys outlive the outbox.* `/capture/note`, `/capture/file` and `/sources/save` keep their keys 8 days, as the tool
  door does (`idempotency.LONG_ROUTES`); every other capture route is one write by its own content (a session's id, a
  source's items), which `test_tx_outbox.py` lists route by route.

Known limits of phase 1: a copy's media files and pictures posted from it live at the home (outside every bank) and
are not copied; `cicada_continue` reads this computer's own continuity registry; `cicada_ask` uses this computer's
engine; an interactive app write made while the home is away is refused, not queued (phases 4/5).

## Moving the home (G132 phase 2, ruling 51a — built, only while a memory is shared)

Owner, 2026-10-29: *"Changing the 'main machine' should be easy"*; *"Sleep page on the app should show the selected
device running consolidation and you should be able to easily switch."* One concept, **the home**: the device that
orders every write and runs Sleep. `home_move` moves both together, or neither. **Unset or off, nothing changes:** a
computer that publishes nothing and keeps no copy writes none of the files below, starts no thread, and answers
`GET /sync/home` with `{"shared": false}`; the app draws nothing new. **A demo bank never moves** (it is never published
or copied, and a move on one is refused).

**The record** (`home_record`, `_home.json` at the bank's root, committed alone through `commit_contents_sync` — exactly
its bytes, nothing staged rides in — under `Cicada-Author: cicada`, trigger `sync/handoff`): `{v, bankId, term, kind:
move|take-over, seq, after, from: {device, name}, to: {device, name}, at, signer, key, sig}`. `term` grows by one per
hand-off (no record is term 0). `seq`/`after` are the last commit the old home ordered — on a take-over the taker's own
head, the take-over point. `sig` is ES256 over the canonical JSON of the rest, by the signer's key; a reader accepts the
record only when the signature holds **and** the key's thumbprint is the one the registry holds for that signer. Ids
and the names the person gave, never an address or a token. Every device learns the new home **from the commit
itself**, at the same seq.

**The signing key** (`device_key`): a P-256 key in `$CICADA_HOME/sync/device_key.pem` (0600), made the first time this
computer needs one; its public half is registered in the device registry (`sign_jwk`, set once, never moved). **Why a
file and not the Keychain or the Secure Enclave:** the backend writes the record, and it runs headless too (a Linux
server, the launchd agent with no app open), so a hand-off must not wait on the app; a Keychain item that a background
process creates or reads raises the person's Keychain prompt; and the master token, which already lets its holder do
anything on this computer, is a 0600 file in the same folder, so the key adds no weaker point. A full computer's
*token* stays unbound (`FULL_DEVICE`, unchanged): its hooks are stdlib-only and cannot sign each request; the record
needs one signature per hand-off, which the backend makes. The app may later wrap the key in its own Keychain item.

**The registry moves with the home** (`device_tokens`, outside every bank). Tokens are issued by a home, so a new home
must accept the devices the old one issued: every full device mirrors the group's registry from its home
(`GET /sync/devices`, full devices and the server's own token, only while shared; kept in `$CICADA_HOME/sync/<bank
key>/devices.json`, 0600) — ids, names, kinds, revocations, each token's **sha256** (a verifier of a 256-bit secret,
never the token), the phone's bound-key thumbprint, the public signing key, the address, how far its copy is. A replica
asks again whenever the home's answer to its announcement carries a different registry digest. A new home takes the
mirror into its own store (`import_rows`: upserted by id, a revoke never undone, `is_self` only its own row), so every
token keeps working there. **The home has its own row** (`is_self`, made on the first share, never listed among "your
devices"): the id the record names, the key it signs with, and the token it sends once it follows another home
(`$CICADA_HOME/sync/self_token`, 0600). Pairing codes are never shared: a new device pairs with the current home.

**How a replica learns the new home's address (phase 2, before the relay):** from the registry, never from the bank.
Each replica announces itself to its home after every catch-up (`POST /sync/devices/me`: its signing key, its address,
the copy it keeps and its seq). Its address is `CICADA_DEVICE_URL` when set (checked like `CICADA_API_BASE`), else the
address this computer serves on the person's tailnet (the Devices page's reach step, read at most every five minutes),
else none — and a device with no address is never offered as the home. Addresses stay out of the bank's history, so
phase 3's relay replaces them without a commit.

**The move** (`POST /sync/home/move {device}` on the home — the person's own token or one of their full devices; a
copy's Sleep page forwards it; `cicada home move <device>`). Checked first: shared, not a demo, this computer is the
home, nothing pins its part in the environment (`CICADA_REPLICA_OF`, `CICADA_SYNC_PUBLISH`), the target keeps a copy of
this memory, has an address, and answers `/sync/peer` with the home's own token. Then, in the background:

1. The target catches up — to within 25 commits, for at most 5 s (a copy that streams forwarded saves never reaches the
   head exactly; it takes the rest after the record anyway).
2. **The doors close:** `$CICADA_HOME/sync/handoff.json` `leaving` (fsynced). From that instant no new write is admitted
   here: the app's writes and the tool door's answer 503 `home_moving` with the sentence, Sleep starts no run, and the
   stdio MCP door refuses a write in words. A device's outbox and the hooks' spool keep a 503 and send it again — to
   the new home, once they follow it.
3. **Sleep parked** (51a): a running Sleep is cancelled at its next safe point (never mid-write; what it filed stays
   filed); a paused run is ended (its record lives on this computer only); the queue is untouched. Not at a safe point
   within 10 minutes: the move is called off.
4. Writers admitted before the close finish their whole write and commit (`write_admission.wait_for_writers`, Sleep's
   own wait, ≤ 60 s) — as under Sleep's window, a write is never cut mid-way. **Then the bank is sealed**
   (`handoff.json` `sealed`): every bank writer is refused (`replica_guard.blocks`, in the writers themselves) but the
   hand-off's own commits.
5. What is still uncommitted is carried: every capture record committed (`capture_commit.sweep(everything=True)`), then
   any other uncommitted file — a save made on this computer, which stays uncommitted until Sleep, a hand edit, a tracked
   root file changed by hand — in one commit of its own, **with no author** (`Uncommitted edits carried to the next
   home`, trigger `sync/handoff-carry`, the kept-apart convention), so the next home has it and this computer's tree is
   clean when it starts following. `_state.md` is put back to what HEAD holds instead (a cursor the next home
   regenerates, which commits alone and never travels as an edit); the schedule and an untracked file at the root (a
   migration's marker) stay this computer's.
6. The record naming the target (term + 1), signed by this computer, **is the last commit this home makes**;
   `handoff.json` says `left`.
7. The target fast-forwards to it like any commit, verifies it (signature + the registry's thumbprint for the old home)
   and **promotes** itself: `promote.json` first, then the registry taken into its own store, its copy made its own
   bank (`replica: false`, the marker removed), publishing on, the old home's schedule adopted (Sleep moves with the
   home), `replica_of` removed — and it starts again in place (`os.execv`), as the home. What it queued in its own
   outbox while the old home was closed is then applied here, in order, through its own doors (each keyed once), and
   the hooks' `/capture/session` and `/capture/turn` entries naming its own bank go the same way
   (`home_move.drain_own_spool`, at start, whether or not `spool/tx` exists); another bank's entries wait.
8. The old home, once the target answers `/sync/peer` as the home of that term, **demotes** itself: `demote.json`
   first, then its own token as `device_token`, its bank marked a copy (in place, with a marker), publishing off,
   `replica_of` = the new home's address — and it starts again in place, following it.
9. Every other replica re-points the moment the record reaches it (`home_move.after_apply`, after every catch-up):
   the registry gives the new home's address, written to `replica_of` (read on every request), so its follower and its
   queued transactions go there. A replica that was off finds the new home itself: its home answers 404 (it no longer
   publishes) or not at all, and after `PEER_AFTER_OFFLINE_S` (20 s) it asks every device of the group with an address
   (`GET /sync/peer`) which one is the home under a newer record.

**One orderer at every instant.** A computer admits only while it is the home *by its own durable evidence*: local mode,
publishing this bank, no `handoff.json`, and its history's last record not naming another device. Every step that
changes that evidence is written before the step that depends on it, so a crash anywhere leaves at most one device that
may admit: cut before the record committed, the old home's next start undoes `leaving`/`sealed` (`finish_at_start`,
before its mode is read) and it is the home again — the target never saw a record, so it never promoted; cut after (or
an error after the commit landed), the record names the target, the old home stays closed and goes on demoting
(`resume_after_start`); the target cut mid-promotion, or the old home mid-demotion, finishes its journal first thing at
its next start (idempotent), and until then it is still a replica and admits nothing. Between steps 2 and 7 nobody
admits — that is the write downtime. **A target that never comes** (it died for good after the record): after a
minute the old home's Sleep page offers to take the memory back — only while the target does not answer as the home,
on the person's OK; nothing is behind (it made the last change), and it commits a take-over record of the next term
naming itself, so a target that does come back later is fenced like any old home. **The person's
confirmation stands in for a quorum Cicada does not have:** with two devices that cannot see each other, only the
person can say the other is gone; the term makes sure the history never forks into two that are both kept.

**A lost home** (`GET /sync/home/take-over` then `POST /sync/home/take-over {behind, confirm: true}`, this computer's own
token only; `cicada home take-over`). Only on a copy, only while its home does not answer (a fresh 3 s ask; an answer
means a move instead, said in words), and only on the person's OK after they were shown how far behind it is — "This
computer is N changes behind the last home it saw, <home>, <when>" (the last seq it heard of minus its own; when it
last heard, or caught up) — and only on that number (`behind`; a changed one is shown again, 409 `changed`). It commits
the take-over record itself (term + 1, the take-over point = its own head, signed by its own key; the apply's
exception) and promotes as in step 7.

**The old home comes back.** While it publishes, a home asks every device of the group with an address, at its start
and every minute, whether another holds this memory under a newer term (`check_peers`). The first that does: its doors
close at once (`handoff.json` `superseding`), Sleep is parked, its admitted writers finish, it is sealed
(`superseded`), carries what is uncommitted (step 5) and demotes.
Its follower then meets a home whose history does not hold its head (404 `unknown_base`, or not a fast-forward) and
**reconciles** (`home_move.reconcile`): when the home's record is newer than its own, verified, and its take-over point
is in this copy's history, the commits past that point are **set aside** on `refs/cicada/set-aside/term-<n>` — never
merged, never dropped — and the copy takes the home's history. They are **offered back as transactions**, in the
outbox, applied by the new home through its own bodies:

- **every other change as the call that made it** — the mutating tool calls and the app's writes this computer admitted
  as the home after the take-over point, which a publishing home journals (`admitted_log`, `$CICADA_HOME/sync/<bank
  key>/admitted.jsonl`, 0600, outside every bank, 8 days, only answers that landed; never the video or exploring
  leases, a hand-off, Sleep's controls, devices or banks, and never a route that changes no memory: a saved list's tile
  pictures or the picture search, `NOT_OFFERED_ROUTES`, which once held 123 MB of base64 pictures in 8 days, G273);
- **every episode the range added or changed, as the episode** (`POST /capture/offered`, `offered_episode`): its file
  through the new home's own writer — scrubbed, its id minted there under the id rule, `processed: false` for Sleep,
  never into a demo bank, `offered_from`/`offered_term` recorded — once: its conversation (same `session_id` and
  `source`) or its words already there answer `already`. Calls go first, so a save they make again is not written twice.

What Sleep wrote from those conversations is not replayed: the new home writes it again when it reads them. A copy that
was never that home (another replica that had received commits the taker had not) sets them aside the same way and
offers their episodes; it has no calls to offer. **Counted in words** on the Sleep page and in `cicada home status`
(`set_aside.json`): "N changes made on this computer after <home> took over are kept aside here, never merged. E
conversations and notes and C other changes were sent to <home> to apply; what Sleep wrote from them, <home> writes
again when it reads them."

**Surfaces.** `GET /sync/home` (`home_move.overview`): `{shared, role, term, home: {id, name, me, online, seq, sleep},
devices: [{id, name, me, online, keepsCopy, behind, lastSeenAt, canBeHome}], moving, takeOver, setAside, note}`.
`GET /sync/peer` (an open path that checks the bearer itself against this computer's store and the registry it
mirrored; ids and numbers only). The command line: `cicada home status`, `cicada home move <name or id>`, `cicada home
take-over [--yes]` — ruling 21a's door (the backend's own routes after `/healthz`), refused from an agent's shell
(`require_person`); a take-over shows the lag and asks, `--yes` confirms the number it showed. The app: the Sleep page's
strip (`app.md`). `POST /sync/replica/recopy` that races "Stop keeping a copy" answers 409 `no_longer_a_copy` with a
sentence (review of #567), never a 500.

**Measured** (owner-scale synthetic bank, two real backends on loopback, this Mac at nice 10; see the PR):
12 hand-offs alternating between two computers on an 8,000-entity / 9,000-episode / 470-question bank, a save posted
every 100 ms to each computer's own door throughout. **Hand-off, the request to the new home admitting: p50 6.0 s, p95
6.6 s** (max 7.8) — closing, parking, carrying and committing the record p50 1.1 s / p95 2.5 s; the new home's
fast-forward, check, promotion and restart p50 3.8 s / p95 4.0 s (most of it the backend starting again). **Write
downtime, no write admitted anywhere: p50 8.7 s, p95 10.5 s** (max 11.3) — longer than the hand-off because the copy's
own door is also restarting and its first forwarded saves wait for read-your-writes; through the old home's door p50
8.0 s / p95 9.2 s, its own restart included. Nothing is lost in that window: the doors answer 503 and the outboxes and
spools send again. A write on a publishing home pays for its journal line: `/tools/call` (a backlog item, commits alone)
p50 88.2 / p95 104.9 ms with the journal vs 87.5 / 102.8 without it, 85.0 / 98.3 ms with publishing off (interleaved,
n=80 each, in process).

**Review of #569 (the rules that close the gaps):**
- *Two homes at one term.* A higher term wins; at an equal term (two take-overs at once, a take-over racing a move) the
  lower device id wins (`home_move.outranks`) — the same answer in the peer watch, a copy's search for a home and a
  reconcile, so the loser supersedes itself. A take-over first asks every device of the group and is refused while
  any answers as the home at its term or later.
- *A claim is verified before it is followed.* `GET /sync/peer` returns the device's HEAD record with its signature;
  a copy re-points and a home supersedes itself only on a record that verifies (the registry's key, a signer not
  revoked, this memory, that device, that term). A revoked signer's record never holds.
- *A home never trusts a mirror*: the mirrored registry is consulted only by a copy, is never created by a read, and is
  dropped at promotion (its store holds the group then).
- *What a set-aside home offers.* Each journal line records the commit the call produced (`headAfter`); at a reconcile
  every call whose commit the new home's history does not hold is offered (never a seq compare), the set-aside range is
  where the two histories part (their merge base). The command line's writes on a home are journaled; the remote
  connector's are counted by tool and named in words, never replayed (another device's door would give them that
  device's trust); the remote door refuses writes while the home is closed. An offered conversation that continues one
  already at the new home updates it in place (its later turns kept); one that diverged is kept as its own episode.
- *Crash-safe reconcile:* the set-aside ref, then every offer kept in the outbox (a refused keep stops it, nothing
  rewritten; an offer kept again is kept once), then the rewrite.
- *Applied once across a move:* the home exports its idempotency keys (their sha256 and the answers they replay,
  `GET /sync/keys`); a copy takes them with the registry, and a target takes the closed old home's final set before it
  promotes, so a write sent again after the move replays its first answer.
- `cicada home take-over --yes` needs `--behind N`, the number it showed; a Sleep run that claims its slot after the
  doors closed lets go at once, and a move that finds one running once sealed is called off.

Known limits of phase 2: a phone paired with an old home keeps sending there; its captures reach the new home only
while that computer is up and follows (a copy accepts only its own token for a write, so a phone's post is refused —
phase 4 re-pairs the phone with the group). A transaction a copy queued and the old home applied after the take-over
point is offered back by the old home only if it returns. The remote connector's writes are named, not replayed (they
their episodes are offered like any other). Commits a lost home made that no device received are gone with it — the
lag the person was shown.
