<!-- Part of ../network.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Routes and the home-network door

### The route list and the home-network door (ruling 51f, G132 phase 3b slice 1 — built; on while a memory is shared)

Owner, 2026-11-03: *"yes i think we should copy t3 code … if we can make it all run nicely and for free awesome"*; no
rented server, no cloud mailbox, no Tailscale requirement; *"we sync when a machine is on"*. The design is T3 Code's
connection model (research: [`2026-11-03-sync-without-a-rented-relay.md`](../../research/2026-11-03-sync-without-a-rented-relay.md) §12).

**Amended by ruling 51h (2026-12-08):** "no cloud mailbox" has one exception, an opt-in hosted service (an encrypted
off-site backup plus a relay mailbox for the phone), off by default, end-to-end encrypted, never Sleep. Not built.

**Every wait is bounded by silence (`sync_bounds`, G132, 2026-12-17).** A connection that dies with no close (a wifi
drop, a closed lid, a computer carried elsewhere) must not hold a copy for a request's whole timeout (600 s for a
pack), and a total is never the bound: a first copy may take minutes and be healthy. **10 s** to connect (nothing was
sent: "unreachable"); **30 s** without a byte in an answer already coming or in bytes going out (longer than a wifi
roam or a tailnet path change, short enough that a copy says offline and retries within a minute); while the home is
still working, TCP keepalive (10 s, then 4 probes 5 s apart) ends a connection to a computer that is gone, and the
door sends a `P` frame every 5 s to a client that asked (`k` in the request head; its `R` frame says `ping`, so the
client then treats 30 s of quiet as dead — the phone's reader, which takes only an answer's frames, never asks). The
caller's timeout stays the longest wait for an answer to start. Over the relay, a first copy is given up once nothing
arrived from the home for 90 s (its status heartbeat is every 30 s; each part of a stream counts). A pack that
stalled is asked for again from the copy's own HEAD: nothing of half a bundle is applied, none is left on disk, and a
body shorter than its `Content-Length` is never taken as whole.

**The route list (`sync_routes`).** Each device keeps an ordered list of routes to its home and uses the first that
answers: `lan` (the home's door at a private address of this network) → `tailnet` (the door at its tailnet address,
only when Tailscale already runs on both; never required) → `configured` (the address the person set — their
`tailscale serve` or their own TLS proxy — phases 1–2's HTTP request with the device token) → `mapped`/`ipv6` (slice 2,
not built) → `relay` (only if the person set one under Advanced) → **queue**. A route that did not answer is skipped for
60 s and then tried first again, so an earlier route is re-checked every minute; on a network change — this computer's
own addresses, read from the routing table every 5 s without a packet, or the app's word (`POST /sync/network`
`{event: changed|returned}`, its path monitor and its return to the front) — every route is tried again at once, and
the device moves back as soon as an earlier one answers. A LAN address that does not answer away from home costs one
1 s connect, then nothing for a minute. With no door route known and no relay set, a request is phases 1–2's direct
request exactly (`test_sync_transport.py`). `GET /sync/routes` shows the routes as kinds and states, never an address.

**Learned routes; identity is the keys.** A door tells every device that reaches it where it is now (its first frame),
and every device's own door is on its registry row (`door`: port, door key, LAN and tailnet addresses), so each device
keeps the routes of every device that may become the home. The app's Bonjour finds the door on a new network (`POST
/sync/discovered` `doors: [{host, port}]`), and the backend keeps a found door only after its own handshake proved it
is the home's. Switching Wi-Fi never means pairing again: the device reaches the same home, by its keys, on another
route, and fetches `cursor..HEAD` — only what it missed (`test_sync_door_three_machines.py`).

**The door (`sync_door`, D3: "encryption and security above all").** One TCP listener a computer opens only while it
shares a memory — it publishes its log, it is a copy, or a device is paired with it (a capture-only phone) — never for a
demo, `CICADA_SYNC_DOOR=off` to keep it shut. It is **a sealed-frame endpoint only: never the HTTP API, never a token,
never a bank path**. The backend's HTTP API still binds `127.0.0.1`.

- **Also carried inside HTTPS, for a phone (G279, 2026-12-11; `carried_door`).** A phone reaches its home by one HTTPS
  address, often through a node that forwards only that. Three open posts carry this same handshake and these same frames
  there, so the phone checks the home's key (it is in the pairing QR) with no new port and no second protocol. What bounds
  it, and both version mixes: `api.md`, "The home's key in the QR".
- **TCP, decided (ruling 51f, owner 2026-11-04).** The door's carrier stays TCP (owner 2026-11-04: "if you find TCP
  working better than UDP, then let's go for TCP"); a UDP door is parked in #590 (draft) after three security-review
  rounds each found a new availability bug in its hand-rolled reliable channel — unbounded reassembly memory, quadratic
  CPU from tiny pieces, then a session deadlock once its held-piece cap was reached — while the TCP door passed three
  rounds clean, and on real Wi-Fi the throughput difference does not matter. Revisit with slice 3 (the hole punch needs
  UDP), with a vetted transport (QUIC behind the authenticated gate, or a maintained library), never a hand-rolled
  channel. The app's Bonjour stays `_cicada._tcp`.

- **Who may connect.** T3 Code's rule, made exact: a connection on the loopback socket from loopback, on a private
  socket from a private address, on a Tailscale socket from Tailscale's ranges; anything else is closed before a byte
  is read.
- **A tailnet is Tailscale's only when it is really there** (security re-checks of #586). `100.64.0.0/10` is also
  carrier-grade NAT's shared space — a computer whose ISP uplink is CGNAT (common on 5G and satellite home lines)
  holds an address there with no Tailscale at all — and a stray router advertisement on the LAN can make a computer
  give itself an address in Tailscale's IPv6 range on its Wi-Fi. So an address counts as this computer's tailnet only
  when both hold (`tailscale_addresses`): (1) **it sits on Tailscale's own interface** (`utun*` on a Mac, `tailscale*`
  on Linux, read with the C library's `getifaddrs` — no process, no new dependency), which holds both a 100.64/10
  address and one in `fd7a:115c:a1e0::/48`; (2) **its 100.x is not the default route's IPv4 source** — a carrier's
  uplink is, Tailscale's is not, and no router advertisement changes IPv4 source selection. Anything else in those
  ranges is public: never bound, never advertised, never a door its neighbours can reach (`test_sync_door.py`: CGNAT
  alone, a stray router advertisement, Tailscale on `utun`/`tailscale0`, both, an exit node). Tailscale used as an exit
  node, and a tailnet with IPv6 turned off, are not recognised — the accepted fail-safe; their devices still reach
  the door on the LAN or the configured address.
- **Where it listens: never a wildcard, never a public or global address** (security review of #586). It binds
  loopback (`127.0.0.1`, `::1`) and each of this computer's own private (RFC 1918, IPv6 unique-local) and Tailscale
  addresses (below), read from the routing table, one socket each; every 5 s it compares that list with what it holds,
  binds a new network's address and closes a gone one. A server with a public IPv4 or a global IPv6 address never
  listens on it, so "nothing on a device listens on a public port" holds; slice 2's switch is the only thing that may
  ever amend that. `CICADA_SYNC_DOOR_HOST` names the addresses instead (a non-bindable one is ignored). The port is
  chosen once and kept (`$CICADA_HOME/sync/door.json`, 0600, with the door's X25519 key).
- **The handshake proves both ends and hides who connects.** The client's first packet is fixed-length: a fresh X25519
  key, then — sealed under `DH(fresh, door key)` — its P-256 public key and its signature over the door key, the fresh
  key and the time. The key must be a device of the group: its registered signing key (`sign_jwk`) or the key its
  token is bound to (a phone's Secure-Enclave key). The door answers with its own fresh key and **its computer's device
  key signature over the hello**, checked by the client against the registry's key for the device it meant to reach
  (a stolen door key alone cannot pose as the home). Session keys come from both DH results and the transcript: forward
  secret. Frames are `u32 length ‖ ChaCha20-Poly1305` with a counter nonce per direction; a replayed, dropped or
  reordered frame fails and closes the connection.
- **Unauthenticated first packets are dropped silently.** A hello that does not open, is more than 5 min old or new,
  repeats a fresh key already seen, or names no device of the group is closed without one byte sent back. Over TCP a
  scanner learns only that a port accepted a connection; it never learns what listens (a UDP door would show nothing
  at all — parked until slice 3, above).
- **Rate-limited.** Per source (an IPv4 address, an IPv6 /64) a bucket of 10 handshakes refilled one per 2 s (a failed one costs 3); at most 32
  connections waiting for their hello (3 s each) and 128 sessions; a frame at most 513 KiB, a request body 32 MiB, an
  idle session closes after 120 s.
- **Small and fuzzed.** The parser is two fixed-length reads and one bounded length; `test_sync_door.py` feeds it random
  bytes, truncations and single-bit flips (3,300 hellos, 500 replies) and checks it only ever drops.
- **What it carries.** Requests run **in process** through the same routes a device token reaches
  (`sync_inprocess`, shared with the relay link), as the device the handshake proved (`auth.RELAY_DEVICE_SCOPE`,
  `auth.DOOR_DEVICE_SCOPE`): its row is looked up again per request (a revoke is a 401 at once, and the revoked
  device's open sessions and watch are closed then and there; from then on its key is dropped at the door like a
  stranger's, so over the door alone it sees its home as unreachable — the door never tells an unproven key anything), the master-only rules
  hold, a capture-only phone reaches only `auth.CAPTURE_ROUTES` (since 2026-12-06 that includes ten Settings routes, `api.md` "Settings from a phone", Sleep's four run buttons, and the connected apps of ruling 103, `api.md` "Connected apps from a phone"), and a write carries its `Idempotency-Key` into the
  same `idempotency.run_once` — sent twice by two routes, applied once. A copy holds a watch on the door: the door
  reads the home's `HEAD` every 0.5 s only while a device watches and tells it of each commit at once.
- **Pairing in the same room.** Creating a capture pairing (`POST /devices/pairing`) opens the door and returns `door`
  beside the unchanged QR v1: the home's device id and signing key, the door key, port and addresses, and a one-time
  256-bit secret (ten minutes, one use) — the phone app's later QR v2. A device not yet in the group proves the secret
  with an HMAC in its hello's last 32 bytes; that session may make exactly one request, `POST /pair` with the code,
  redeemed capture-only and bound to the key its hello proved — only that pairing's own code (a secret never spends
  another pairing's), the tag compared in constant time. The answer is the device's id — never a token.
- **macOS.** Accepting connections needs no Local Network permission (TN3179); dialing a LAN address does, so a copy
  dials a non-loopback LAN door only when the app reports the permission and the agent plist names the app
  (`CICADA_SYNC_LAN_DIAL=on|off` overrides; Linux always may). Binding a LAN address raises the application
  firewall's question (whether the backend may accept incoming connections) when the firewall is on, so **on a Mac the
  door stays on loopback until the app reports its permissions step** (`lanAllowed` on `POST /sync/discovered` or
  `POST /sync/network`), then binds its private and tailnet addresses — nothing asks the person anything unasked; the app's
  first-share step (D4) covers Local Network and the firewall together.

**The outbox never drops an unsent write (D1).** With no mailbox, a write that never reached the home waits however
long and applies once when a route answers; only an entry the home may have seen (it answered, or a send's answer was
lost) keeps the 7-day bound before the home's 8-day key, and one that lapses is listed with the rejected ones
(`expired_may_have_landed`), never silently lost. Since nothing unsent expires, the outbox is bounded by 5,000
entries and 256 MB: a write that does not fit is refused in words ("this device's queue for the home is full … Nothing
that waits was dropped"; `queue_full` from the tool door, 507 from the route table), never queued in words and lost.

**Which route was used** is one telemetry row (`sync_route`) when a device's route changes or it starts queueing, and
once an hour per device and route at the door — `side`, `route`, `event`, `before` as enums only, never an address,
host or port. It is how the share of homes that need slice 2 gets measured, not guessed.

**Measured** (2026-11-03; loopback on this Mac, three backends and a phone-shaped client, synthetic data, the door
reached through forwarders the test cuts; the 5 end-to-end runs beside a full gate run, nice 10):

| What | Result |
|---|---|
| Door handshake (connect + both proofs), n=100 | p50 1.28 ms, p95 1.42 ms; a request on the session 0.2 ms |
| A dead LAN route away from home | 1.0 s once (the connect timeout), then skipped for a minute |
| A home commit reaches a copy over the door (watch → pack), n=25 | p50 384 ms; each run's first commit after the configured address is cut, 1.0–1.2 s (the copy moving its watch to the door) |
| Network switch: the home found at another address → copy caught up, 5 missed commits, n=5 | 290–603 ms (p50 315); ~5.3 KB over the new route, every handshake and status read included, against a ~15.9 KB full copy |
| Move back to the door after the app's word, n=5 | 0.8–1.8 s (p50 0.91 s; one request on the next commit) |
| Phone-shaped client: a capture on the same network / three queued captures after the home answered on a new network, n=5 | 11–18 ms / 18–40 ms; each kept once, one re-sent after a lost answer |
| Idle CPU per 120 s, a copy on the door's watch vs on the configured address's `/sync/events` (two alternating rounds) | home 0.39–0.46 s vs 0.50–0.83 s; copy 0.30–0.33 s vs 0.54–0.70 s — the door is cheaper idle |

**The phone, for now a capture device** (owner 2026-11-03: *"for now, the phone i mainly want it as a way to capture,
so wether im outside, same wifi or wherever, i can send stuff to the same queue to get digested"*). It runs the same
route list with no copy and no follower: its captures go to the existing capture routes (`/capture/note`, `/capture/file`,
`/sources/save`) with an `Idempotency-Key`, through the door, its capture-only token's scope applied in process; while
the home is asleep they wait in its own outbox, never expiring, and land once on the next overlap — on the same Wi-Fi
today, from anywhere once slice 2 makes the home reachable. `api/tests/_phone_like.py` is the reference client the phone
app's later build implements (G91).

**Slice 2, not built: reach away from home.** Behind "Reach my memory away from home" (off): the home maps the door's
port on its router (PCP, NAT-PMP, UPnP-IGD) and uses IPv6 where inbound is allowed, and publishes its current address as
a signed, encrypted record in the public Mainline DHT (re-published when the address changes, a TTL); the door admits a
public peer only then. The plan, libraries and rails: [`docs/plans/2026-11-03-g132-routes.md`](../../plans/2026-11-03-g132-routes.md).

**Pairing over the relay** (Settings → Devices, the app's PR): `POST /devices/pairing/relay` issues a one-time code
through `device_tokens` (ten minutes, single use) and the QR v2 `{v, code, relay, slot, home: {ed, x}}` (plus `url` when
the home has a direct address), and opens the typed path's Argon2id slot too. The new computer posts the QR or the typed
code with the relay's address (`POST /sync/relay/join`); the home's screen names what answered and, on the typed path,
both screens show the same six digits; the person confirms on the home (and, typed, on the new computer); then the code
is spent through `device_tokens.redeem`, the device's relay keys go on its row, the epoch is posted, and only then the
sealed welcome is sent. A second device answering voids the code: "Two devices answered this code, so neither was
added." The new computer keeps its token, `replica_of`, the relay setting and the endpoint (all 0600) and starts again
as a copy. The phone's binding to its Secure-Enclave key waits for phase 4.

**Discovery on the LAN — the app, never the backend.** Apple's TN3179 ("Understanding local network privacy",
2026-10-06): *"All Bonjour operations require local network access"*, and so does *"Making an outgoing TCP
connection"* to a local-network address (listening and accepting do not); macOS allows it automatically for *"Any
daemon started by launchd"*, root, and Terminal/SSH tools, but *"The exception for launchd daemons doesn't apply to
launchd agents"*. The backend is a launchd agent (`com.cicada.backend`), so a Bonjour call from it would raise the
Local Network alert on its own, under no app's name. So the app (which may ask, with its usage text) advertises and
browses `_cicada._tcp` with the instance name `c-<hash>` — the first 80 bits of `sha256("cicada-lan-v1\0" + bank id)`,
never a name, hostname or the bank id — and hands the backend what it resolved (`POST /sync/discovered`; since ruling 51f the advertised port is the door's, and a
found door is checked by the door's own handshake). An `https` address is
trusted only after the peer signs a fresh nonce the backend issued (`GET /sync/discovery` → the peer's open
`GET /sync/hello`) with the device key the registry holds for it — no token is sent to it before that — and only an
`https` address is kept (a token never crosses a LAN in the clear). The backend dials a verified LAN address only when
the app says the person allowed local network access **and** its launchd plist names the app as its responsible code
(TN3179's `AssociatedBundleIdentifiers`, written by `install-backend-agent.sh` with `CICADA_APP_BUNDLE_ID` when the app
passes its bundle id — Settings → General's install does since #573, and a release rewrites an older plist once);
otherwise the configured address and the relay carry everything. **Built in the app (#573):** the advertisement
(`DNSServiceRegister` for the door's port), the browse (`NWBrowser`), the resolve without a connection, the posted
`doors`, the `lanAllowed` answer of the first-share step, and the network hints (app.md, "The home-network door, the
app's side"). A door request stamps the device's `how` (`agent_seen`: `lan`, or `tailscale` from a tailnet peer) so
the home's Devices page names the route; `tx_outbox.counts` adds `full` (the last write was not kept and the queue
has not shrunk since, or not even a small one fits). Off on a single-machine install:
nothing is advertised and `/sync/hello` answers 404.

**The bind.** The backend's HTTP API still binds `127.0.0.1` only; `GET /sync/transport` shows it in words, with where
the person's other devices reach it (their tailnet's `tailscale serve`, or `CICADA_DEVICE_URL`). The HTTP API is never
served on the LAN: #572's pinned-certificate HTTPS listener was not built — ruling 51f's door (above) is the one LAN
listener, sealed frames only, no token.
