<!-- Part of ../network.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# The remote connector, sign-in and reach

**The remote connector (G135) — the one way in from outside this Mac.** Off by default
(`~/.cicada/remote/settings.json`). When on, a **second listener on `127.0.0.1:8765`**
(`CICADA_REMOTE_PORT`) serves **only MCP and the agent API** (below) — none of the FastAPI routers — to cloud AI apps
through a tunnel **the person** runs (Tailscale Funnel or ngrok); **Cicada never starts, stops or
reconfigures a tunnel** (two dated exceptions, each the person's click on the command shown: the tailnet-only serve of
the backend, owner 2026-10-29, and the funnel of this listener's port, ruling 59, both below) — `GET /remote/status`
only detects one — on PATH or in
the standard install folders, since an older LaunchAgent's PATH is bare (F2-back R-B15). Access is a per-connector
capability token `cic_rc_<id>_<secret>`: shown once, only its sha256 stored in
`~/.cicada/remote/connectors.db` (0600, never in a bank), scoped (`search`/`read`/`record` default;
`sources`/`answer`/`ask` opt-in — `sources` gates every verbatim word of the person's, recall's
episode excerpts and the inbox `Cause:` quote alike; `pending`, `mark_processed` and `repo_context`
never), expiring
(7/30/90 days) and revocable. It arrives as a secret link (`/c/<token>/mcp`) or a bearer header —
one verifier — or, since ruling 32, through sign-in (below), the way the docs now steer every app that supports it. Tools outside a connector's scopes are absent from `tools/list`; any `Origin` header
is refused; the listener has no access log (a secret link's path IS the token). Every remote write
commits alone as `Cicada-Author: <app harness>`, `Cicada-Session: rc_…`, trigger
`remote/<harness>`, no engine; a remote claim is `origin: remote:<id>` and can never be the
person's own words. Each call leaves one ids-only `remote_call` ledger row, filed beside `read` in
`reads-*.jsonl` so it never ticks the app's consumption domain; since 2026-12-02 the row carries `duration_ms`, the call's
time inside Cicada (the client's own steps not included), so a slow call shows in the owner's own ledger. Every server-side fetch of someone
else's URL goes through `net_guard` (`is_global`, never `is_private`, because tailnet addresses are
neither; the name lookup runs off the event loop).

**What the relay needs of this listener (ruling 57, 2026-11-04).** claude.ai on the web and phone and ChatGPT reach Cicada only here,
so their default relay (`cicada_capture_turns`) needs a public address: one click since ruling 59, or a tunnel the person runs.
The Claude desktop app's local relay needs no address.

**Sign-in for the remote connector (ruling 32, owner 2026-10-19).** So claude.ai (web, desktop and its phone apps)
and ChatGPT can add Cicada as a custom connector, the G135 listener is also an **OAuth 2.1 authorization server**
(`api/remote/oauth.py`), and still serves nothing else: `/mcp`, the two protected-resource documents,
`/.well-known/oauth-authorization-server`, `/authorize`, `/authorize/wait`, `/authorize/status`, `/token`, `/register` and
`/revoke`; every other path is a 404 and no FastAPI router is reachable. **Discovery:** a request to `/mcp` without a valid token is a 401
whose `WWW-Authenticate` carries `resource_metadata="<base>/.well-known/oauth-protected-resource/mcp"` and the default
scopes; that document names `<base>` as the one authorization server; the AS metadata advertises the code flow only,
`S256` only, `none`/`client_secret_post`/`client_secret_basic`, `client_id_metadata_document_supported` and
`authorization_response_iss_parameter_supported` (so ChatGPT uses its stable redirect URI). `<base>` is the person's
saved address, else the `Host` the tunnel forwarded. **Registration:** DCR (`/register`: https or loopback-http redirect
URIs only, ≤ 5, no fragment or credentials; unused clients pruned after a day, ≤ 200) or a Client ID Metadata Document
(an https `client_id`, fetched through `net_guard` under the ToS rail — 4 s, ≤ 64 KB, no cookies, no redirects — its
`client_id` must equal the URL, public clients only, cached a day; a client id that is not plain ASCII, or whose
host is not lower-case letters, digits, dots and dashes exactly as httpx would connect to it — a full-width dot, an
IDN, a host two parsers read apart — is refused before any fetch, so the host shown as publisher is the one asked). **Consent is never on the public page:** `/authorize`
checks the client and the redirect URI first (exact match; an `http` loopback URI matches on any port, RFC 8252 — Claude
Code's), and a mismatch is an error page, never a redirect (no open redirect); then it shows an eight-character code
and waits (no form, framing denied; owner 2026-12-02, `signin_page.py`: the menu-bar bookworm drawn as pixels, arrows
to the app's mark, a Copy button, and once approved a green check, then the way back by itself; the mark is drawn only
for a metadata-document client, from `guess_app`, never from the return address; one script under a per-response
nonce asks the read-only `GET /authorize/status` (`pending|approved|denied|expired|unknown|done`, cookie-bound, never
issues a code) and then goes to `/authorize/wait`; with scripts off a `<noscript>` refresh does the same). **The person
approves by typing (or pasting) that code** into the app — Settings → Devices → Connected apps, the Connect sheet's code step,
or (ruling 103, 2026-12-06) the paired phone's Settings → Devices → Connected apps after Face ID, over its own key-signed
token, never the public listener — and only then sees who it
is and where it returns, choosing the scopes (what the app asked, else the defaults) and the expiry (7/30/90 days). The
app never lists codes and never offers a request to approve with a click (security review of #359: whoever starts a
sign-in collects its result from `/authorize/wait`'s redirect, PKCE included, so a stranger who registers an app called
"Claude" returning to claude.ai — or reuses Claude's public metadata-document client id — and waits for a click would
get the tokens; a typed code only the person's own page shows closes that). Waiting requests are listed only as
waiting, each with Deny, plus Deny all. A registered (DCR) client is never named or branded: it is "Unverified app
(registered <time> ago)" with the generic mark, and its connector's app is `other`; only a metadata-document client is
named, as "<its name>, published by <the host it was fetched from>" — the name is letters, digits, spaces, dashes and
apostrophes only, and one that claims a status ("published by", "verified", "official"…) is dropped. **Gemini (owner 2026-12-02):** the Gemini app on the web (Settings → Connected Apps → Custom apps; Google: personal accounts in the US, added on the web, then on its phone apps too) signs in by DCR with all six of its `oauth-redirect*.googleusercontent.com` callbacks in one registration (so a registration holds up to eight), PKCE S256, discovery at `/.well-known/oauth-authorization-server` first. It is still a registered client, never named by what it claims: the person names it, by `app: gemini` on `POST /remote/oauth/approve` (one of the two names a person may give an unverified client, `oauth.PERSON_NAMES`: `gemini` and `muse`; Claude and ChatGPT publish who they are, so a registration claiming one of them is refused, and a verified client keeps its own name), and its connector's app is `gemini`, harness `gemini-web`. **Muse (owner 2026-12-09):** Meta's agent app has no settings screen for servers; asked in a chat to add the address as a connector with sign-in, it shows a Connect button and signs in over streamable HTTP with a bearer on every call (seen with the real Muse on the web, 2026-12-21: it reads the discovery document, registers itself, uses PKCE S256, returns to `agent.meta.ai/api/hatch/oauth/callback` and asks for every scope the server lists; Meta shows its own notice with a second Connect first. The callback is not assumed: any https one registers, and none names the app). It is a registered client too, so the person names it, `app: muse`, and its connector is app `muse`, harness `muse` (episodes read "Muse", commits carry `Cicada-Author: muse`, never the person's own words). The app's default grant for it is search, read, record, ask and reminders (owner 2026-12-21: "both ways read and write"; it was read-only from 9 to 21 Dec), never the raw conversations. **What an app asks for is only a wish:** only a verified Claude or ChatGPT starts with what it asked; any other, verified or not (a stranger can publish a client document too), starts within search, read and record, and raw conversations never start on, for anyone (Mac and phone). *Open Muse* opens `muse.ai/thread/new?prompt=…`, which fills the request in and never sends it; the prompt names the address and `cicada_handshake`, never a token or a code, and says in the person's words that saving every turn unasked is wanted (the real Muse put "don't save until I ask" above the server's contract, 2026-12-21). Its app keeps the list of tools it saw first, so the prompt and the Permissions sheet both say to list them again after a change. The older secret link works for a Muse that cannot sign in. Muse has no export or history API, so what it did reaches memory only through its own `record` saves. **The sign-in comes to the person (ruling 116, owner 2026-12-21):** the page's one main button copies the code and opens
`cicada://sign-in`, a constant that carries nothing; the Mac (`SignInLink`) and the phone (`+native-intent.ts`) open the
empty box for the code and drop anything else a link holds. While a sign-in waits the Mac's notch also shows that box by
itself (`SignInPromptPolicy`): its title names an app only when the person started one from Cicada in the last 15 minutes, never
takes the keyboard by itself, shows once per sign-in, stays away 10 minutes and then an hour after being closed or left,
and after three in a row until the person opens the box, starts connecting an app or connects one, so a stranger can show
it three times. Every close counts, also inside those 15 minutes.
The phone shows one row on Capture and Home, from `GET /remote/status`'s `signInWaiting` (that one waits, nothing else)
when the app comes forward, and is never notified. **An app is never drawn from its return address:** the browser of whoever
started the sign-in receives the redirect, so anyone can register `agent.meta.ai` or `claude.ai` and read the code off it
(done with a made-up client in the security review of #1524, which got working tokens without Meta). So the mark stays
neutral on the code page and in the panel, exact address or not; reopen it only when an app proves itself at `/token`, for
example with a key its maker publishes. The panel says Cicada can't tell and lets the person name it (Gemini, Muse) with
one tap, which alone gives it its mark, name and starting permissions. Nothing else does: not the page or box the code is
typed in, not the app the person was connecting, and not a link (on the phone every outside link under `connect/` opens
the neutral box). **Replacing:** `match` lists the live connections whose client registered this same return
address (`earlier`; none for a loopback one), offered only once the app is named, off until ticked; `approve` ends exactly
those ids (`replaces`) after the new one stands. **Changing permissions** without connecting again is
`PATCH /remote/connectors/{id}`, the Mac's alone (no phone, no device token): it holds from the app's next call, and a
permission the app gains is refused (409) unless `widen` says the person confirmed it, which the Mac asks in words and
behind the app lock. The page carries its icons as data inside itself. The loopback API is `GET /remote/oauth/requests`
(ref and times only), `POST /remote/oauth/match` and `POST /remote/oauth/approve` (by `userCode`, ten misses then a
minute's wait; a code is found however it is pasted: any space, invisible character or dash, width and case, or
inside longer text, the same rule in `normalize_code` and the app's `RemoteSignInText.normalizedCode`), `POST /remote/oauth/requests/{ref}/deny` and `…/deny-all`, behind the API token. The waiting page is
bound to its browser by an HttpOnly, Secure, `__Host-` cookie (Path=/, no Domain), so a leaked request id collects nothing; the client's `state` is
echoed untouched and `iss` rides every response, errors included. At most 50 requests wait; past that one is dropped —
the oldest of the source holding the most (the last address the tunnel appended to `X-Forwarded-For`, an IPv6
address as its /64, hashed), never the new one refused — so a flood evicts itself before the person's one sign-in; one unanswered for ten minutes
expires. The code is the one value stored in the clear (the page must show it again), and it is blanked when the
request is answered, denied or dropped.
**Tokens:** the code is single-use, 120 s, bound to the client, the redirect URI, the PKCE challenge and the resource;
a replayed code revokes what it issued. Access tokens (`cic_at_<connector>_<secret>`) live an hour; refresh tokens
(`cic_rt_…`) rotate on every use, and a rotated one presented again more than 30 s later (a client's own concurrent
refresh is forgiven) ends the whole grant and revokes the connector, so Settings shows it. An access token is good only for the resource it was issued for (its
audience). Every token, code, client secret and browser binding is stored as its sha256 only (`~/.cicada/remote/connectors.db`,
the same 0600 file), compared in constant time, and none is ever logged; the client's `state` is dropped once the
code is used. Approval creates an ordinary connector row (`auth: oauth`) — hashed, scoped, expiring, revocable — whose
app is read from where the code goes (claude.ai → Claude, chatgpt.com → ChatGPT, a loopback redirect from Claude's own
metadata document → Claude Code, else Other), so its writes carry that app's harness; revoking it in Settings ends its
access and refresh tokens at once, and a grant never outlives it. A signed-in connector has no link and cannot be
rotated. **Rate limits** (in memory): registration 10 then 2 a minute; authorization 10 then 6 a minute per source,
with no global ceiling (many sources could spend one; the 50-request cap and the fetch bucket already bound the cost);
token and revocation 30 a minute per registered client id and 300 in all — an unregistered id spends nothing (it is
refused as `invalid_client`), and a spent bucket still admits a valid refresh token or a live, unused authorization
code, so spamming an app's public client id cannot stop its sign-in or its renewal; document fetches 10 then 2 a
minute, each inside one overall 4 s deadline. A full client table (200) drops its oldest client that never got a grant
rather than refuse a new one, and any client — registered or a metadata document's — with no grant and no live request
is pruned after a day. A redirect URI with a backslash, a control character or a port that does not parse is refused,
registered or presented. **Origin:** refused everywhere except a GET of the two
sign-in pages (a browser navigation). Not supported: `private_key_jwt`, `client_credentials`, OpenID scopes.

**The agent API on the listener (G213; owner 2026-10-22, ruling 36 D3 — amends "serves only MCP").** A cloud agent
that cannot speak MCP (a texted personal agent, an agent that builds its own client from an OpenAPI document) can
reach only a public URL, so the listener also answers `POST /v1/<op>`, `GET /v1/me`, `GET /v1/openapi.json`,
`GET /v1/llms.txt` and `GET /llms.txt` — the same operations, envelope and status codes as the backend's own `/v1`
(`api.md`, "The agent API"), run by `api/remote/agent_api.call` through the one shared `RemoteRuntime`. Same gate,
same order: the `Origin` refusal, the token (`cic_at_`, `cic_rc_`, or an agent token `cic_api_` — which opens `/v1`
only, never `/mcp`), the per-connector rate limit, the 1 MB body cap; the `sources` scope still gates every verbatim
word of the person's, and a claim is `origin: remote:<id>`, never the person's own words. The two documents are open
(static, nothing about the person). No FastAPI router is reachable through it.

**The tunnel for sign-in is the person's, to this listener only.** claude.ai and ChatGPT reach the Mac from their own
servers, so the person exposes the G135 listener's port publicly with a stable hostname — Tailscale Funnel, by the one
click below, or `ngrok http 8765 --url <their-domain>`. That is the one public port Cicada is ever reached on: the backend's own port
(8000) is never funnelled (the headless rail, `headless.md`). What the person runs is in
[`docs/connect-remote-apps.md`](../../connect-remote-apps.md).

**One click opens it (ruling 59, owner 2026-11-04; amends "never `funnel`").** Settings → Devices → Connected apps, or
`cicada funnel on` in the person's own shell, runs **exactly the command shown** (`GET /remote/funnel`'s `command`,
`POST /remote/funnel`, `reach.run_funnel`): `tailscale funnel --bg --https=443 <connector port>`, and
`tailscale funnel --https=<its port> --set-path=/ off` to close it. Off until clicked; never at install, on start or by
an agent. The same seam as the serve below: the argv is built in one function from `store.remote_port()` and the
person's own ServeConfig; the request carries an action and the command the person read (`shown`, compared, never run,
so a machine that changed since they read it runs nothing); argv only, 10 s, stdin closed; never `up`, a login or
`reset`. The route is master-token only (`auth.MASTER_ONLY_WRITE_PREFIXES`), absent from MCP and `/v1`, and the CLI's
`funnel on|off` refuse from an agent's shell.
- **Allowed yet? Read, never asked of the control server (2026-12-01).** `GET /remote/funnel`'s `allowed` is whether
  `tailscale status --json`'s `Self.CapMap` (else the older `Capabilities`) grants both `https` and `funnel`, and, when a
  `https://tailscale.com/cap/funnel-ports?ports=…` capability is there, the port the click would use: the same check the
  CLI makes before it opens anything (`funnel.go`, `verifyFunnelEnabled`, v1.104.7). `null` when the client reports no
  capabilities. Not allowed, the CLI asks the control server for an approve link, prints it at once and waits for the
  capability (`enableFeatureInteractive`), so the click waits 5 s instead of 10 (`FUNNEL_APPROVE_TIMEOUT`) and hands the
  link back; the app opens it on the person's click and, once `allowed` turns true, sends the same click again (`app.md`).
  The link is only ever one Tailscale printed, on Tailscale's own hosts.
- **Only this port.** The API's port and the door's are refused if `CICADA_REMOTE_PORT` is ever set onto them, before
  Tailscale is even asked, and nothing opens unless this listener is up. The API's port is both the configured one and the
  socket's own (`scope["server"]`), since `uvicorn --port` leaves the setting at 8000.
- **The port (read from `serve_v2.go`, v1.104).** Funnel allows 443, 8443 and 10000, and a port is served or funnelled,
  never both. Three behaviours decide the code: a funnel on a held port silently replaces its `/` and opens every other
  path on it, so a port holding anything (any config, foreground ones and tailnet-only serves of this same port
  included) is never used; 8443 is the backend's tailnet mapping and not a candidate at all; 443 first (the clean
  address, what these docs always said), 10000 only when the person's own mapping holds 443, as `headless.md`'s example
  does. Both held: `taken`, in words, nothing replaced. The off names `--set-path=/` because without it the CLI deletes
  every handler on the port.
- **Read back, never assumed.** Nothing about it is stored (`settings.json` keeps `enabled` and `public_base_url` only);
  every answer is the ServeConfig plus, on a click or a page open, `reach.probe` through the address. `ok` is the
  ServeConfig afterwards, never the return code: with Funnel not allowed the CLI prints a link and waits, or exits 0
  having changed nothing. `url` is on the wire only when the probe just passed. **Its one limit:** from this machine the
  name should resolve over the tailnet (reasoned from MagicDNS, not yet measured), so a passing probe proves the mapping and the listener, not public DNS (up to 10
  minutes the first time, Tailscale's figure); the page says so once after the click. Only a device off the tailnet
  proves the rest.
- **The mapping outlives the listener (review of #607).** A `--bg` mapping names a port, and with the listener down anyone
  local may take that port and be public with no auth. So:
  - **The switch closes it, in the same act, before the listener stops.** Turning the connector off runs each off for the
    connector's own door and says so (`funnelNote`, "The public address closed too."). Turning it on again never reopens
    it. Decided because *off* is what the person asked for, and a door left open behind it is the one failure that exposes
    something else. If the off fails, the connector still goes off and the sentence says the address is open. If Tailscale
    can't be read at that moment (a hung read, a stopped daemon, signed out, too old), nothing is known, so the sentence says
    it couldn't be checked and may still be open, never the silence of nothing to close (`reach.FUNNEL_UNREAD_STEPS`).
  - **A listener that is down is never read as nothing there.** The port is asked (`reach.port_accepts`: connect and close,
    nothing sent, on every read). Something accepts: `otherProgram: true`, "Another program on this machine is on the
    connector's port, and this address makes it reachable from the internet. Turn it off.", first on the page, over the
    bind failure that is the same fact. Nothing accepts: "still open and nothing answers it now, but any program that takes
    the connector's port will be public" (the serve proxy's 502 to strangers, not yet seen on a real funnel). Both offer the off.
  - **A clean quit does not close it.** `--bg` persists across restarts and reboots, and a restart or an update would
    otherwise drop an address only a click may reopen, so a start cannot put it back. With the backend down Cicada can say
    nothing and only the person's own `tailscale funnel` command closes it. **On the next start:** the listener comes back
    if the switch is on, and if its port is held, the page and `cicada funnel status` say the above and the log carries one
    line (`listener.warn_if_exposed`, which reads Tailscale only if the port accepts, so a normal start never does). A start
    never closes it: that program may be a second Cicada whose address this is. Nothing pushes those words to a person who
    never opens the page. Tying the mapping to the backend's life (a foreground funnel) was rejected: it needs Cicada to
    reopen it on every start, which this ruling forbids. Uninstalling Cicada does not touch Tailscale either.
  - **Any other public mapping is reported, never closed (`others`).** Every funnelled handler proxying to a loopback port
    but for the connector's own `/`: left on an old port after `CICADA_REMOTE_PORT` moved, or the person's own, which look
    alike from here. Each comes in words with the command that closes that one mapping, to copy, and *Turn on* still works
    beside it. Cicada keeps no record of what it opened, so it cannot prove one is its own, and it never removes the
    person's. The API's port there is named as such.
- **The command to copy is safe too.** `/remote/status`'s `funnelCommand` was a bare `tailscale funnel --bg <port>`, which
  means 443. Pasted on a machine serving the API at `/` on 443 it took that serve away and made the connector public
  there; with the API or anything else on another path of that port, that went public too. The field
  stays (the app and older `cicada setup` read it) and follows the click's rule: `--https=` the port it already holds, or
  the first free one. With none safe it is words, a shell comment with nothing a shell acts on, because an older app
  shows it in a box to copy: both ports held, Tailscale not answering, or the port set onto the API's. `cicada setup`
  now says `cicada funnel on`. An app newer than its backend still shows that older backend's bare command.
- **What HTTPS publishes is said before the click:** the app's line above *Turn on*, `funnel status`, and stderr before
  `funnel on` runs. Enabling HTTPS publishes the machine's and the tailnet's names on a public certificate log, for good.
  Said only while it would be news: when a mapping already serves HTTPS on the machine's own name (the tailnet-only
  `8443` reach included), its certificate is on the log already, so `off` carries no message and `namePublic: true`
  (`reach.name_has_certificate`) and the app's step shows its button alone.
- **Connector off at the click:** it is turned on first, and back off if the door then doesn't open, so a failed click
  changes nothing. The off leaves the connector as it is. An address saved by hand comes first (`address`: clear it), since
  the listener names only that one.
- **Failures, in words with the fix:** missing, not running, signed out, off (`FUNNEL_STEPS`), too old (`--bg`, `--https`
  and `--set-path` arrived in 1.52), Funnel not on for the tailnet (Tailscale's own link), HTTPS certificates off (the DNS
  admin page), the `funnel` attribute missing from the policy (the access controls page), a refused operator, a hung CLI;
  a link only ever to Tailscale's own hosts.
- **What a stranger gets** (requested against a real scratch listener; `test_remote_funnel`): every path but the list
  above 404s (`/`, `/healthz`, `/graph`, `/docs`, `/openapi.json`, `/remote/*`, `/devices`); `/mcp`, `/v1/*` and a bad
  `/c/…` link are a 401 with no data; the open documents are the protected-resource and authorization-server metadata and
  the static `/llms.txt`, `/v1/llms.txt` and `/v1/openapi.json`, which name no person and no memory. `/authorize` for an
  unknown client is an error page, never a redirect; a sign-in anyone starts only shows a code, approved only by typing it
  in the app (loopback, master token) and no route on the listener approves anything. Turning on HTTPS writes the machine's
  name into a public certificate log (the app says so before the click).

**Reach for the person's own devices is guided (G212, 2026-10-29), and one click may serve it (dated amendment to
G132 (c), owner 2026-10-29: "Yes, one click").** Settings → Devices reads two bounded (2 s), read-only CLI answers
(`tailscale status --json`, `tailscale funnel status --json`) and shows the one next step; a serve of the backend port
to the tailnet (`tailscale serve --bg --https=8443 <port>`) or closing a funnel of it is shown as a command to copy.
On the serve step, *Run it for me* runs **exactly that shown command**; on a served address, *Stop serving* runs that one
mapping's off (`tailscale serve --https=<its port> --set-path=/ off`, which leaves any other handler on that port),
named in its confirmation before the click
(`POST /devices/reach/serve`, master token, `reach.run_serve`). The app sends only the action (`serve` | `stop`); the
backend builds the argv from its own port and the person's own ServeConfig, never from a request; the tailscale binary is
resolved like every other read (`find_tool`, then the app bundle's CLI); argv only, never a shell; 10 s cap; stdin
closed so nothing waits on a prompt; any failure is a sentence (Serve not enabled on the tailnet names the admin URL
Tailscale printed; a refused operator says to run it in Terminal); then the state is read again and checked the way a
phone would. **This route never runs `funnel` or `up`**: closing a funnel of the backend stays a command to copy, and
every other step only says what to do. *Check again* is one
fetch of this machine's own served `/healthz` (no token, no redirect, no proxy env, 3 s) — the person's own address
read from their ServeConfig, never a URL a request names, so it is not a `net_guard` fetch of someone else's page and no
fetch gate applies; it runs only on the page's open or the person's click. No hosted relay sits in the path: a relay
(T3 Connect's shape) would put a third party in front of the bank, give it a stable public hostname, and let it mint
credentials (the end-to-end-encrypted relay decided for G132, which sees only ciphertext and mints nothing, is a
different shape — "Decided, not built", below). A paired phone's token is bound to a key in its Secure Enclave (`api.md`, "Key-bound device tokens"), so a
token copied off the overlay is useless.

**A failed poll is recorded, not raised** (`sync_state.record_error`) and surfaces per-channel as
`lastError`; a gate-skipped poll is recorded distinctly (`record_skip`) so a skip never reads as a
failure or as a stale success.
