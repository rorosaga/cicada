<!-- Part of ../network.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Backup, the relay, one transport and the tailnet node

## Backup to another of the person's computers (G282 — built, off by default)

What passes is only between the person's own paired computers, over the route a copy already takes to its home
(`replica.request`: the home-network door, the tailnet, the person's relay), with the backup computer's own device token.
The home answers the `/backup/device/*` routes only for the computer the person chose; a phone's token is refused them
(`auth.CAPTURE_ROUTES`). Choosing the computer, *Back up now* and restoring are the person's acts on the home
(`auth.MASTER_ONLY_WRITE_PREFIXES`). No public service and no outside URL is involved. Design: `storage.md`, "Backups on
another of the person's computers".

## Decided, not built (G132, ruling 51)

Everything above describes what ships. The owner decided on 2026-10-29 ([TODO ruling 51](../../goals/TODO.md),
[the plan](../../plans/2026-10-29-g132-sync-engine.md)) how the person's devices will reach each other without a VPN;
none of it is built, and until G132's phase 3 ships, reach is the overlay described above. The topology it serves — one
home, replicas, transactions — is in [`headless.md`](../headless.md), "Decided, not built".

**Every device dials out.** Each device (the home, every other computer, the phone) opens an outbound connection to a
relay, which forwards frames between that person's own devices. **Nothing on a device listens on a public port**; the
backend's loopback bind is unchanged. NATs and captive networks do not matter, because no device is ever dialled.
**Direct when possible:** on the same LAN or tailnet the devices talk directly and the relay is the fallback (the way
Tailscale's own DERP is). Tailscale stays supported and optional; it stops being required.

**The relay's trust model: untrusted by design.** Frames are **end-to-end encrypted** to the person's devices with the
bank's device-group key, carried by pairing (the QR that exists today). The relay sees **only ciphertext, sizes, timing
and device ids** — never a page, a transcript or a token — and it **cannot read or forge memory**: a frame it alters or
invents fails to decrypt or verify on the device, and the home still checks every transaction's token and applies it
through the tool bodies. No plaintext memory leaves the person's devices. Revoking a device removes it from the device
group and **rotates the group key**, so a revoked device's key opens nothing sent afterwards. The relay mints no
credential: pairing, device tokens and the phone's Secure-Enclave key binding (`api.md`) stay between the devices.

**The mailbox.** For a home that is asleep and a phone that was off, the relay stores and forwards: a device's
transactions wait there, encrypted, and are delivered when the home reconnects; deltas wait the same way. The mailbox is
**bounded and expiring**. Its count per sending device is metadata the relay already sees, and the queue view on every
device shows it beside the consolidation queue, never as content.

**Hosted by default, self-hostable.** Cicada is to run one relay so that downloading the app is the whole setup, and
anyone can run the same relay themselves — one container on a machine with a public address — and paste its URL in
Settings; either way a self-hosted relay is where the devices meet, not a VPN. **Choosing a host, an account, a domain or
any spend is the owner's decision, and nothing goes live without the owner's OK.**

**The remote connector through the relay.** The G135 listener's public address (what claude.ai and ChatGPT call,
ruling 32) may live at the relay and be forwarded to the person's devices over their outbound connection, so the person
needs no funnel and no Tailscale. The relay stays blind here by **TLS passthrough** — it routes on the server name, and
the certificate and the decryption live on the device — **never by terminating TLS**. Reads are answered by any online
replica, writes are transactions queued for the home. The person's own funnel to the listener stays an option.

**Open, decided in the build (the G132 row's phase gates):** what happens to a transaction the home rejects while its device is offline; the phone's
partial-replica scope. The mailbox's bounds and expiry, the device-group key and the relay's stack were decided in phase
3a, below.

## The relay: built on localhost, not deployed (G132 phase 3a, ruling 51c)

Built 2026-10-29 and tested on 127.0.0.1 only. **Nothing is deployed, no account or domain exists, nothing is spent**;
choosing the host is the owner's (ruling 51c). Nothing in the backend imports the relay server, nothing at startup
imports the device side, so a normal install starts no process and opens no connection
(`test_sync_relay_isolation.py`). Phase 3b wires the device side into the follower and the outbox.

**Direct first, the relay as fallback (owner, 2026-10-30: "cant we just connect between devices").** Devices talk to
each other directly whenever they can: on the same LAN, over a tailnet, or through a hole-punched path. The relay is
only (1) the fallback when no direct path exists, (2) the mailbox for a home that is asleep or a phone that was off, and
(3) the public address the Claude and ChatGPT connector reaches (phase 4, TLS passthrough). Hosting and a domain wait:
a relay URL is the person's setting, off by default, and only the self-host container (or the suite's in-process relay)
on localhost has ever been used. **Built in phase 3b (below, "One transport").** **The frames are identical on either path:** the E2E layer below is
transport-agnostic — a frame is signed and encrypted end to end before any transport sees it, and a receiver runs the
same `Endpoint.open` (membership, signature, counter, epoch key) whether the bytes came over a direct socket or out of
the relay's mailbox. A frame that arrives twice, once each way, is refused the second time by its counter, so a device
may try both paths for the same frame. What direct needs, for 3b:

- **Discovery.** On a LAN, mDNS/Bonjour (`_cicada._tcp`), advertising only the mailbox id's hash and a port, never a
  name; on a tailnet, the address the person already gave (`CICADA_REPLICA_OF` / `api_base`, phase 1); otherwise each
  device's candidate addresses, exchanged as an encrypted `control` frame through the relay (rendezvous only).
- **NAT traversal**, in order of cost: (a) none — LAN and tailnet are already reachable; (b) our own UDP hole punching
  with the relay as the rendezvous (it relays the encrypted candidate frames and never carries the session), with QUIC
  or a websocket over the punched path; (c) iroh (QUIC with hole punching and its own relay fallback, Python 1.2.0 and
  Swift bindings; 1.0 in June 2026; its FFI is "tier 2") if (b) proves fragile. Either way the punched path carries the
  same frames.
- **Authentication on a direct path** is the same challenge the relay uses — a fresh nonce signed by a key on the
  home-signed membership — so a device admits a peer exactly as the relay admits a device, and no Cicada token crosses
  the wire. TLS on a direct socket is transport hygiene, not the trust boundary.
- **Choosing a path.** Try direct, fall back to the relay after a short timeout; queue through the relay whenever the
  peer is offline. Acks are per path (the relay's relay seq, a direct session's own), the sender counter is shared.

### One transport: direct first, the relay as fallback (G132 phase 3b — built, off unless a relay is set)

**One interface.** Every request a device makes of another — the follower's pack and log, the status frame, the
outbox's transactions, the registry and keys, and the home-move peer calls — goes through `sync_transport.request`
(to the home) or `sync_transport.ask_peer` (to one device by its registry row). **With no relay set it is phases 1–2's
direct request, the same code**: nothing relay-side is imported or started (`test_sync_transport.py`,
`test_sync_relay_isolation.py`). With a relay set and the memory shared (never a demo), the backend runs one relay link
(`sync_relay_link`, an asyncio task on its own loop) and the transport chooses:

- **direct first** — the peer's configured address (`replica_of`, a registry address, or a verified discovered one)
  must accept a TCP connection within 2 s (a success is trusted 5 s); then the request goes direct, with its token;
- **the relay as fallback** — no answer, or a direct request that dies mid-way with no answer, is sent over the relay
  with the same `Idempotency-Key`, and direct is tried again after 30 s. The relay path never carries a token
  (`Authorization` is stripped): the receiver knows the sender by its signed frame;
- **the relay-only address** — a device paired over the relay with no direct address follows
  `https://home.relay.invalid` (RFC 2606: never resolves), so a direct try costs nothing.

**Ruling 51f (owner, 2026-11-03) replaces "direct, then the relay" with an ordered route list, and makes the relay an
Advanced option**; the next section is how requests travel now. What follows about the relay stays true when a person
sets one.

**What travels over the relay.** The home's link pushes each new HEAD as one `delta` to every device (`previous..HEAD`,
with `seq`, `head` and `base` inside the ciphertext); a device keeps it until its follower asks for that base, so a copy
catches up from the mailbox while the home is asleep. What the copy already holds is dropped when it next asks (a coalesced bundle can overtake deltas that arrive after it), and a delta whose base is behind the copy but whose head is past it still applies. A device that stays away is **coalesced**: once four deltas wait
for it the home drops them at the relay (`supersede`) and sends one bundle from the commit that device last announced
(`copy_head` on its registry row). A write is one `tx` frame to the home, run there **in process** through the same
route and the same `idempotency.run_once` a direct request reaches, as the device whose relay key signed it
(`auth.RELAY_DEVICE_SCOPE`, a scope key no network server can set; the device's row is looked up again, so a revoke
in between is a 401, and the master-only and capture-only rules apply); the answer comes back as a `control` frame, and
an answer that arrives after the caller stopped waiting is kept for the outbox's next try (no second frame is queued
for it). The status frame is latest-only (`status`, every 15 s when it changed; a device keeps its own counter for
status frames apart, because the relay hands it the latest status before the frames that waited). Every other request
(the registry, keys, `/sync/peer`, a pack) is a `control` request answered by a `control` reply or, from the relay's
home, a `delta`/`stream`; the same read asked again while unanswered waits for the first answer. A first copy is a
`stream` spooled to a 0600 file. Relay state is `$CICADA_HOME/sync/relay-state.json` (0600, outside every bank; the
counter saved before a frame is sent, what a frame changed saved before it is acknowledged; a message cut by a
dropped connection is received again from its first part). Logs carry kinds, counts and timings only.

**Measured** (a synthetic owner-scale bank — 8,000 pages, 9,000 episodes, 470 inbox items — a home and a copy on
loopback, the copy reaching the home through a cuttable forwarder and an in-process relay; nice 10): a home commit
reaches the copy p50 365 / p95 412 ms direct and p50 473 / p95 518 ms over the relay alone (n=20 each, interleaved; the
relay leg is the home's 0.5 s head poll plus one sealed delta); a write made right after direct is refused, or after
direct forwarded it and dropped the answer, lands at the home once in ~0.55 s; a copy starting with the home asleep and
10 commits waiting is caught up 0.17 s after its backend is up, from the mailbox alone (a peer not heard from in 90 s
gets 1.5 s per read, not 20 s; the home re-seals its status every 30 s as the heartbeat that tells asleep from quiet);
a first copy over the relay (pairing confirmed → HEAD equal, the restart included, a ~9.5 MB bundle) takes 8.1 s
against 7.2 s direct; idle, a relay set costs the home +0.27–0.38 s and the copy +0.06–0.14 s of CPU per 120 s.

**Applied once across both paths** (`test_sync_relay_three_machines.py`): a write that went direct, landed, and lost
its answer is resent over the relay under the same key and replayed, not re-run; a delta whose base is not the copy's
head is never applied (ancestry is checked before any file is written); a relay frame already accepted is refused by
its counter.

**The group.** A replica that is not in the relay group yet enrols over the direct path it already trusts
(`POST /sync/enrol`, its own token): its relay keys' public halves go on its registry row (`relay_ed`, `relay_x`) and
the home posts a new epoch before answering. Revoking a device (`DELETE /devices/{id}`) also takes it out of the group:
a new epoch it holds no key to, and the relay closes its socket. **Revoking cannot take back the copy it already
holds** (the Devices page says so). Phase 2's move calls `Home.hand_off` once the target answers as the home (`_wait_and_demote`; before, the target
took the group first and asked itself for the record, a stall under load) — the membership names
the target; the group record goes to the target alone — and the target, once its record arrives, `Home.take_over`s the
group — before it promotes it still asks the old home for its history (`_home_route`). A take-over (or a take-back)
starts the group again: a new mailbox rooted in the taker's key, the same devices, announced on the old mailbox with the
signed take-over record; a device follows it only when that record verifies against the registry, outranks the record
it holds and names the device whose relay key sent the notice.

### Cicada's own tailnet node (ruling 51g, G132, 2026-12-04 — the home's node built)

The person's own tailnet is the default route (owner 2026-12-04), joined by `cicada-tailnet`, a Tailscale node Cicada
embeds (`tsnet`); the whole description, its routes and files are in [`headless.md`](../headless.md), "Cicada's own tailnet
node". What it means for the network rails:

- **What leaves this computer.** The node speaks to Tailscale's coordination server (node name, public keys,
  endpoints) and, when no direct path exists, through Tailscale's DERP relays, which carry WireGuard traffic they cannot
  read. This is the accepted trade of ruling 51g; the person may name their own Headscale instead (`https://` only).
  Nothing is sent before the person's *Connect*, and nothing about the memory ever goes to either. **Nothing else:**
  Tailscale's log upload, router port mapping (UPnP, NAT-PMP, PCP) and the peer API are compiled out of the node
  (`tailnet/build-tags`; a Go test fails a build without them) and switched off at start. Measured 2026-12-04: a
  signed-in node on a scratch tailnet held only loopback connections for 60 s.
- **No new public door, one stated exception.** The node's listeners exist only on the tailnet, inside the node (no TCP
  port on any interface), so the door's binding rule (never a wildcard, a public or global address, nor a carrier's
  100.64/10) is untouched. The exception is WireGuard's UDP socket, which Tailscale's code binds on every interface (the
  Tailscale app does the same): it answers only packets sealed with the keys of the person's own tailnet, and binding
  it narrower would push every byte through the relays (ruling 51g, g3). The node never funnels; ruling 59's funnel stays the person's own Tailscale app's, on their click.
- **Identity before bytes.** A WhoIs on every connection admits only untagged devices of the user who signed the node
  in; the backend's token and a phone's key binding stay on top (ruling 28, G212).
- **Dialling out, a copy's only (g2, 2026-12-05).** A copy reaches its home's door through its own node with `CONNECT`
  on the node's control socket (the unix socket, 0600, the backend's alone): **no new listener, TCP or otherwise**. The
  node opens such a stream only to an untagged device of its own user, by WhoIs; a loopback, LAN, public or other
  user's address is refused before a packet leaves. Measured 2026-12-05 on a scratch tailnet with a copy capturing to
  its home over the node: both nodes held only loopback TCP (control, relay, the home's loopback door) and WireGuard's
  UDP sockets for 60 s.
- **Its certificate.** The HTTPS name is Tailscale's (Let's Encrypt via the tailnet), so the tailnet must have MagicDNS
  and HTTPS on; until then `GET /devices/tailnet` answers `https: off` with the reason. **The node asks for it itself
  (2026-12-11, G132):** as soon as it listens, not when a first caller's handshake needs one, and `https: available`
  (with `url`) means a real handshake on its own address succeeded; it is checked again every hour. A certificate that
  fails stays `pending` with the reason in `httpsError` and is tried after 20 s, 1 min, 4 min, then every 15 min
  (Let's Encrypt refuses a name after five failed checks in an hour, so a caller's handshake never asks for one). What
  Tailscale logs about the certificate, and nothing else, is in `$CICADA_HOME/tailnet/node.log`. Before this, listening
  counted as available: a phone's first try met a TLS error on an address the pairing code had just given it. Turning
  HTTPS on publishes the node's name in certificate logs, which is why the node is never named for the computer.
