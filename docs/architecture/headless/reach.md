<!-- Part of ../headless.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Second home, ways to reach the home, and backup

## Bringing in a second home (G132, ruling 109 — built: the plan; apply, journal and undo; the seal and the stores; the paired path)

Two homes are two banks of **different bank ids** that hold one person: two computers set up on their own (pairing one
to the other leaves its own bank inactive in `banks.yaml`), or a fresh server beside a Mac that already had a memory. A
copy of the same bank (same root commit) is not this case and is refused with a sentence; a demo bank is never a source
or a target. Ruling 108: the second (B) is brought into the home (A) once, reviewed and undoable, and **A is the only
writer before, during and after**. B is sealed with the move's own states, carries its uncommitted work into its own
history, freezes its head and sends one git bundle over the paired transport; A puts it in through its own writers,
under its flock and `write_admission`, with **zero model calls**; git never merges content. B's history is kept on
`refs/cicada/merged/<bank id>` (never a parent of A's line); packs, backups and moves carry it. B then follows A as a
device, its bank renamed `<name>-brought-in-<date>`, read-only, kept for the 30-day undo.

**The plan** (`bring_in.plan`; `cicada home bring-in <bundle|bank folder> --plan [--sha S] [--bank-id ID]`) is
read-only on both banks and writes only `$CICADA_HOME/merge/<merge id>/plan.json` and `episode_map.json` (0700/0600,
outside every bank). Per item:

| B's episode | Test | In A |
|---|---|---|
| `already` | same `session_id` + `source`, same or fewer words; or the same words anywhere | nothing; mapped to A's id |
| `continues` | same session, one a prefix of the other | `update` when B heard more: A's episode revised in place |
| `diverged` | same session, neither a prefix | its own episode, a new id |
| `new` | none of these | a new id (A mints it at apply: its own day, max + 1) |
| `deleted_here` | A's person deleted that conversation | refused, mapped to nothing, never named |
| `deleted_there` | B's person deleted it | its emptied record; listed when A still has it, for the person's own Delete |

A turn naming something A tombstoned is masked as at any capture. Every B page enters first under its own id, or
`<slug>-<n>` when A holds or retired it; then each **ticked** pair is one `page_join.merge`, its own commit, undoable
alone. Pre-ticked: the person's own page, and the same id after A's redirects with the same type and a shared title or
alias. Never pre-ticked: a shared name only, or a person by name only (same-name people hold doubt). A pair either
bank keeps apart is never offered. Every B claim comes over: sources and evidence through the episode map, a span
re-checked on the text A will hold (same offsets, else located exact, whitespace, case-insensitive, else `reasoning`;
never fuzzy), an id A already uses re-minted `clm_<day>_m<digest>` with `merged_from`. Ledger: per page, after = A's
lines + B's, never fewer. Every other tracked file of B is listed with the writer that carries it, or as regenerated
(`_state.md`, hubs, `_index.md`), or as staying on B.

**Apply** (`bring_in_apply.apply`, run by the home's backend: Sleep's state is its process's own, so only it can park
Sleep; reached through `POST /sync/bring-in/<id>/apply`, below) writes the plan once, from the
folder the plan read at the sha it froze (a moved source or a moved home is refused: plan again). **The window:**
`$CICADA_HOME/sync/merging.json` closes the doors first (`home_move.writes_closed`; the tool door answers 503
`home_merging` with a sentence, an outbox sends it again afterwards; Sleep does not start; `write_admission.holding`
refuses every guarded writer but the merge's own thread), a running Sleep is parked at its next safe point, and the
writers admitted before are waited out. Then one commit per step, authored `user`, trigger `merge/<step>`, trailer
`Cicada-Merge: <id>`: **episodes** (A mints the ids, `received_at` kept, `processed` as B had it with
`processed_by: merge/<id>`, scrubbed and masked by A's tombstones, `merged_from: <bank>/<B id>`; B's longer text of a
conversation A has updates it in place with a `revised` record and re-queues it); **pages** (each under its import id,
claims re-pointed through the episode, page and re-mint maps, each span re-checked on A's text, never fuzzily);
**choices** (kept-apart pairs and redirects, union, re-pointed, then everything beside the pages, below); **joins** (one `page_join.merge` per ticked pair, each
its own commit); **history** (`refs/cicada/merged/<bank id>` fetched through `git_service`, then the closing commit
`Brought in <name>'s memory` with `Cicada-Merged-From: <bank>@<sha>`). The journal (`merge/<id>/journal.json`, fsynced
around each step) makes a crash resumable: a backend that starts with the window open finishes the merge, or takes it
back, before the doors open; every step is idempotent (episodes and pages found again by `merged_from`). **Abort and
undo** put every file the merge wrote back as it was before it, in one commit that names every commit it takes back
(`Undoes: <sha>`, so each join reads as undone in its page's History); when a commit not the merge's also wrote one of
those files meanwhile, they go one commit at a time instead (a join through `page_join.undo`), so that edit stays.
Never a reset; the ref is deleted. The whole undo refuses before writing anything when a file the merge wrote changed
since, naming those pages.

**What comes beside the pages** (`bring_in_choices`, the **choices** step; slice 6). Each kind goes in through its own
store's `carry_in`, ids re-pointed, words scrubbed and masked like any writer's:

| Kind | Lands | When its id is taken |
|---|---|---|
| relationships (`graph_edges.yaml`), held names (`pending_entities.jsonl`) | the page the ticks end on | the same row is left; a name held in both is heard again, its held claims re-minted |
| uploaded pictures, looks (`design/`) with their files | the page's import id: a join moves them, undoing that join moves them back | a look gets `<id>-<n>`; the same picture of the same link is the one here |
| backlog items, site captures and maps | the page the ticks end on (a join moves none of them) | the project's next item id; a capture's id is its lease's, so the same one is left |
| open questions | the page the ticks end on | the next `inbox-<n>`; one already open here, or answered by a tick, is left |
| reminders, groups of saves, the saved-links index, `_preferences.md` | the bank | the next `R<n>`; a group of the same name is that group; a link saved here keeps its page; lines not said here yet |

An answered question needs no carrying: the answer is a claim and an episode. What stays on B, and the review says so:
the records of B's own connections (`sources/` but the index), what its Sleep settled and closed decisions (their undo
reads a commit of B's line), full-size captures (outside every bank) and any file nobody named. **Cut short,** the step
puts back what it had not committed and runs again. **The undo and daily use:** a page or a backlog item the person
changed since stops it; a file everything writes to (the index, groups, edges, held names, maps, preferences, open
questions, reminders, a look Sleep has read) does not: `take_back` removes the merge's own part and keeps what came
after, in the one commit unless another writer came between two of the merge's.

**The source's side** (`bring_in_source`, slice 3): B is sealed with the move's own states (`handoff.json` `leaving`,
then `sealed` once its admitted writers finished, `kind: bring_in`), so every bank writer there raises
`ReplicaReadOnly` with code `home_merging`; its uncommitted work is carried into its own history first and its head
frozen. It hands A a bundle at the frozen sha (`git bundle create`: a read) and its stores (`stores`): the tombstone as
a key set (key and hashes, no word), the vault as token to number, and Recently Deleted. A keeps them in the merge
folder until the **stores** step (first, doors closed, no commit): B's key set joins A's mask as a further set
(`delete_tombstone.carry_in`; `Index.names` checks every set), B's numbers are minted in A's vault and every imported
`[number:<id>]` re-keyed (same length, so spans hold), the digits leave the merge folder, and B's Recently Deleted
entries arrive with their `expires` (restored only where they were deleted). The undo takes the key set, the new tokens
and those entries back. `finish(done)` marks B's bank `broughtIn` in its registry (kept, inactive, never written; not
renamed, since its vault and tombstone are keyed by its name) and this computer follows A (`replica_of`, publishing
off, a restart copies A); `finish(aborted)` unseals; `restore_home` makes B a home again at its frozen sha after a
whole undo. **Packs** carry `refs/cicada/merged/*` in a first copy and in the one pack whose range holds the closing
commit (`Cicada-Merged-From`), and a copy's apply fetches them, so the next home after a move holds them too.

**The routes** (`routers/bring_in.py`, `bring_in_remote`; slice 4). On A, master-only: `POST /sync/bring-in/plan
{device}` (B seals, sends its bundle and stores; A plans; 202), `GET /sync/bring-in` (the running or last job, with its
step), `GET /sync/bring-in/<id>` (the review: counts, the page pairs with both names, the deletes, what comes beside the pages and what stays on B),
`POST .../<id>/apply {ticks}` (B page id to A page id or null; absent, the pre-ticked), `.../cancel`, `.../undo`, and
`GET /sync/bring-in/history` (the Sleep page's History rows, each with `undoUntil` for 30 days). A copy refuses them.
One job at a time, in a backend thread. On B, open paths that check the caller themselves (`home_move.peer_caller`,
as `/sync/peer`) and serve a bring-in only to the device it sealed for: `POST /sync/bring-in/source/seal`,
`GET .../source/bundle`, `GET .../source/stores`, `POST .../source/finish {outcome, token}` (done: B follows A with a
device token A minted; aborted: B a home again), `POST .../source/restore` (after a whole undo). **Which memory B
brings in** (`bring_in_source.source_path`): on a home, the one it serves; on a computer that already keeps a copy of
A (the common case: two computers set up on their own, then paired), its own earlier bank, inactive since
(`banks.yaml` `previous`), never the copy. That one is frozen by a mark (`$CICADA_HOME/sync/bring_in_source.json`),
needs no seal (nothing writes an inactive bank) and no token, and B follows A throughout. Any failure before the apply
tells B to unseal. B out of reach when the bring-in or its undo ends is told by the home's minute peer watch
(`retry_pending`); a home until then stays sealed, admitting nothing. **The offer** (`GET /sync/bring-in/offer?device=`
on A, `GET .../source/offer` on B) says `ready` with a count of conversations, `none`, or `unreachable`, so the app
offers a bring-in only for a computer that has a memory of its own; it writes nothing on either side. **A plan that
aged:** the home may keep writing while the person reviews. An apply the home moved under plans again (three times at
most) and keeps the person's ticks; a pair they never saw is never joined. A plan nobody answered is dropped by the
next plan, and after 12 hours B is told (`PLAN_KEPT_S`), so a computer never stays sealed for a review nobody
finished; the same home may ask again over its own earlier seal, another home is refused `busy`. **Nothing is left
outside a bank:** B's checkout and its stores leave the merge folder after an apply, an undo and a cancel
(`bring_in_apply._tidy`), or a hard delete could not reach them (ruling 98). **The real run:**
`python -m benchmarks.bring_in.two_homes <empty folder> [direct cut-short relay crashes]` starts two real backends on
their own homes and ports with made-up banks, pairs them, and checks the whole path, `kill -9` at each of 15 points,
B down at each end, and the relay, asking both every 100 ms who is a home. CLI: `cicada home bring-in-device <device>`, `bring-in-apply <id>`, `bring-in-undo <id>`.

**From a file** (proposed ruling, `TODO.md`; G279; `bring_in_remote.plan_from_file`): a `.cicada` file or an older export
is B with no computer behind it. `POST /memory-files/<id>/use {"as": "bring_in"}` plans from it; the review, apply, undo
and history are the ones above, the history row says `file: true`, and nothing is sealed, told or followed: `followed` and
`sourceRestored` are null. A plan closed or failed drops the file, so it is opened again rather than retried.

**Afterwards** B's own bank stays, marked `broughtIn`, for the 30-day undo; then `GET /sync/bring-in/kept` calls it
`removable` and Devices offers to remove it (`POST /sync/bring-in/kept/<bank>/remove`: to the trash, as any bank;
refused before the 30 days). A hard delete's rewrite of every ref, the kept history included, masks by B's carried key
sets too (`delete_tombstone.settled_index`). Logs of the whole exchange carry ids and counts, never a name or a line
(test 13, `test_bring_in_remote`).

**In the app** (`BringInSheet`, `BringInHistoryRows`): Settings > Devices > a computer's Edit sheet > "Bring In…" opens
the review (counts, the pairs ticked where surely the same); the Sleep page's History shows "Brought in <B>'s memory"
with Undo while it lasts.
**The 13 acceptance tests** (synthetic owner-scale pair, `benchmarks/bring_in/acceptance.py`): one writer; episodes;
ledger; spans; joins; whole undo; crash at every journal step; vault; deletes hold; no model; downtime p95 ≤ 120 s;
replicas fast-forward and moves carry the ref; privacy (ids and enums only).

## Direct first, the relay as fallback (G132 phase 3b — built, off unless a relay is set)

Everything a copy says to its home, and every home-move peer call, goes through one transport (`sync_transport`):
direct to the address the person configured — exactly phases 1–2's request when no relay is set — and, with a relay set
(Settings → Devices → Relay, or `CICADA_SYNC_RELAY`; off by default; `wss://`, `ws://` only on loopback), over the
relay when direct does not answer within 2 s or dies mid-request. A read asked again while its first ask is unanswered
waits for that answer (a sleeping home finds no pile of copies) for 20 s, then twice as long after each unanswered ask,
10 minutes at most: the other side may have taken the question and lost it in a restart. The home's link pushes each commit to every device's
mailbox, so a copy catches up while the home is asleep; a write is a sealed transaction the home runs through the same
route and the same idempotency key, so a write sent both ways is applied once. A computer paired over the relay with
no direct address follows `https://home.relay.invalid`. A move works over the relay alone (the three-machine test
moves the home with every direct path cut), and so does a first copy. The backend still binds 127.0.0.1; reach from
another machine is the person's tailnet or the relay. Details, the measured numbers and the threat model:
[`network.md`](../network.md), "One transport". `GET /sync/transport` shows the path the last request took, the counts,
the last fallback's time and the bind.

## Cicada's own tailnet node (G132 ruling 51g, 2026-12-04 — the home's node built)

Owner 2026-12-04: *"i think we should go with tailscale as default."* The person's own tailnet is the first route, joined
by a Tailscale node Cicada embeds, so no Tailscale app is needed: `cicada-tailnet` (`tailnet/`, Go on `tsnet`), a child
of the backend (`api/services/tailnet_node.py`). On the person's *Connect* (`POST /devices/tailnet/on`, the master
token's alone) it starts and asks Tailscale for a sign-in link (`authUrl`), which the person opens and signs in with
their own Tailscale account; from then on it starts with the backend until *Turn off* (`/off`, keeps the sign-in) or
*Sign out* (`/logout`). `GET /devices/tailnet` says the state in words: `missing`, `disabled`, `off`, `starting`,
`needs_login`, `running`, and `https` (`pending`, `available` with `url`, or `off` with `httpsError` when MagicDNS or
HTTPS is off for the tailnet).

- **The card after Rex's (owner 2026-12-05).** `login` (the Tailscale account the node last ran as, display only) is
  kept in the switch (`on.json`) so the Mac's card still says who is signed in while serving is off, and is dropped on
  sign-out; signing out while serving is off starts the node just long enough to sign out, so the next sign-in really
  asks. `PUT /devices/tailnet/hostname {hostname}` (master token) is the *Preferred Hostname*: lower case letters,
  digits and inner hyphens, up to 63, `""` back to `cicada-mac`; a running node restarts under it with its sign-in
  kept, and the same name again changes nothing. Every write of the switch is one locked read-change-write through its
  own temporary file (two saves at once once lost the race on a shared `on.tmp`, a 500).

- **A dev Mac gets the program from the auto-update (2026-12-05).** `scripts/dev/auto-update.sh` builds `cicada-tailnet`
  from the pulled commit (`make tailnet`'s tags and flags) into `$CICADA_HOME/bin` when `tailnet/` moved or the program is
  missing, replaces the old one in one step, restarts the backend when the node was running, and logs (never fails) when
  Go is absent (`scripts/dev/README.md`). Before this a Mac that only followed `dev` read `missing` on Settings > Devices.

- **What it serves.** The backend's HTTP API on its HTTPS name (`:443`, Tailscale's certificate), bytes forwarded to
  `127.0.0.1:<port>`, the shape of the person's own `tailscale serve`: the backend still binds loopback and still asks
  every request for its token. And the door's port, forwarded to the loopback door (sealed frames, pairing keys).
  Nothing else; it never funnels. Its one OS socket is WireGuard's UDP socket, on every interface as Tailscale binds
  it, answering only packets sealed with the person's tailnet's keys (the stated exception to the door's "never a
  wildcard"; ruling 51g, g3). No TCP port opens on any interface.
- **What it tells Tailscale.** Coordination (node name, keys, endpoints) and, without a direct path, relayed WireGuard
  it cannot read. Log upload, the peer API and router port mapping are compiled out (`tailnet/build-tags`, which
  `make tailnet`, `make test-tailnet`, CI and `build-backend.sh` all read; a Go test fails a build without them) and
  switched off at start.
- **Who it lets in.** Only untagged devices of the Tailscale user who signed it in, decided by a WhoIs on every
  connection before a byte reaches the backend: another user's device, a tagged device and a device shared in from
  another tailnet are closed. Tested on Tailscale's in-memory control server (`make test-tailnet`).
- **A scratch tailnet, for development.** `tailnet/cmd/scratch-control` runs Tailscale's test control server and a relay
  on loopback (no Tailscale account, no auth key; `POST /scratch/approve?url=<authUrl>` stands in for the person's
  sign-in); `tailnet/cmd/scratch-device` joins it as a phone and pairs by a QR's payload. With
  `CICADA_TAILNET_SCRATCH_TLS=1` and a loopback control server the node serves a self-signed certificate (refused for
  any other control server), which is how verify-cicada drives the row end to end.
- **Its name.** `cicada-mac` / `cicada-server` (`CICADA_TAILNET_HOSTNAME`), never the computer's own name: with HTTPS
  on, a node's name is published in the certificate logs.
- **Its state.** `$CICADA_HOME/tailnet/` (0700, outside every bank): the node key, `on.json` (the switch, a control
  server the person named), `ctl.sock` (0600, the backend's only way to talk to it), `node.log`. An auth key in the
  backend's environment never reaches it (every `TS_*` variable is dropped). `CICADA_TAILNET=off` keeps it shut (the
  suite sets it).
- **Headscale.** `controlUrl` (`https://` only) on `/on` names the person's own control server instead of Tailscale's.
- **A copy runs one too (g2, 2026-12-05).** The same program, switch and routes on a computer keeping a copy (its
  lifespan starts it when the person turned it on there; `/devices/tailnet/*` are `local` in `replica_routes`). The
  home's door says its node's name (`node`, beside `lan` and `tailnet`, in its `R` frame and its registry `door`), and
  the copy's `node` route dials that name on the door's port through its own node: `CONNECT <name>:<port>` on the
  control socket, which the node opens only to an untagged device of the user who signed it in (a WhoIs, the same rule
  as who may come in) and refuses for anything else (this computer, the LAN, the internet, another user's device). The
  sealed door handshake runs inside that stream as on any other route; `/sync/routes` names the route `node`.
- **Where it comes from.** `make tailnet` (and `install.sh` when Go is there) builds `tailnet/bin/cicada-tailnet`; the
  release app carries it in its backend's `bin/` (`build-backend.sh`, from the pinned `go.sum`).

## The route list and the home-network door (G132 ruling 51f — built; on while a memory is shared)

**Amended by ruling 51g (2026-12-04): the tailnet comes first, by Cicada's own node (above); everything below stays
as the fallback.** **Amended by ruling 51h (2026-12-08):** one opt-in hosted service (an encrypted off-site backup
plus a relay mailbox for the phone; off by default, end-to-end encrypted, never Sleep) is allowed; none is built, and
the list below is what runs. A copy's list, in order (g2): **`node`** — the home's door through the tailnet, dialled by the copy's
own node to the name the home's node has there (listed only while the copy's node runs and the home's door named its
node); `lan`; `tailnet` (the Tailscale app's address, when it runs on both); `configured`; `relay`; then the queue. Owner 2026-11-03: no rented server, no cloud mailbox, no Tailscale requirement — *"most people … will not have an always
on server, so only phone and their mac, and i want that to work perfectly"*. A copy (and the phone, for now a capture
device) keeps an ordered list of routes to its home and uses the first that answers: the home's **door** on the LAN,
the door on a tailnet when Tailscale already runs, the configured address, the relay only if set under Advanced — and
otherwise **queues**: reads come from its own copy, writes wait in its outbox and never expire until they reached the
home (*"we sync when a machine is on"*). Earlier routes are re-checked every minute and at once on a network change,
and it moves back as soon as one answers; switching Wi-Fi never re-pairs and fetches only what was missed.

The door is a sealed-frame endpoint a computer opens only while it shares a memory or has a paired device: never the
HTTP API (which still binds `127.0.0.1`), never a token; a device proves its pairing key in its first packet and
anything else is closed without a byte; only loopback, private and tailnet peers; rate-limited. A phone pairs in the
same room through it with the QR's one-time secret. On a server, the door binds loopback and the server's own private
and tailnet addresses only — **never a wildcard, never its public IPv4 or global IPv6** — rebinding when its
addresses change (`CICADA_SYNC_DOOR_HOST` to name them, `CICADA_SYNC_DOOR=off` to keep it shut); its port is kept in
`$CICADA_HOME/sync/door.json`. Details, numbers and the threat model: [`network.md`](../network.md), "The route list and
the home-network door".

**What a laptop home and a phone experience (the target household).** With the Mac awake on the same Wi-Fi, a capture
lands in its episode queue at once (~10 ms on loopback) and a copy is told of each commit by the door's watch. With the
Mac asleep (lid closed — the normal state), the phone's captures and a copy's writes wait on that device, reads come
from the device's own copy (as fresh as its last contact), and nothing is lost however long it stays shut; the
moment both are awake and a route answers, everything waiting lands once, in order, and a copy fetches `cursor..HEAD`.
Away from home, nothing reaches the Mac until slice 2 (router port mapping, IPv6, the DHT address record) or the
person's own tailnet; until then, away-from-home captures land at the next time the phone is home with the Mac awake.
No push wakes the phone (that needs a server holding Cicada's push key): it learns of new inbox questions when opened.

## Backup to one of your computers (G282 — built, off by default)

A Linux server that keeps a copy can also keep the backup: on the home, `cicada backup on <its name>`. Its backend's
backup pass (`backup.start`, started with the copy's follower) then pulls dated versions of every memory the home holds
into `$CICADA_HOME/backup/store/` on the server, under the service's own user, and nothing else changes there: no
schedule, power or system setting. `cicada backup status` on the server lists what it keeps; `cicada backup restore
<stamp> --to <folder>` writes a plain memory folder from one version, for when the home is gone. Design, the keep rule
and how a hard delete reaches the versions: `storage.md`, "Backups on another of the person's computers".
