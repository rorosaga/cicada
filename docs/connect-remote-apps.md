# Add Cicada to claude.ai or ChatGPT (web and phone)

Cicada runs on your Mac (or your server). claude.ai and ChatGPT run in the cloud, so they reach your memory through
one public address that **you** open, to one port only: Cicada's remote connector (`8765`), which serves nothing but
the memory tools and the sign-in. The app signs in, you approve it in Cicada, and from then on every conversation in
that app is kept as it happens (ruling 32). How it works and what it checks: `docs/architecture/network.md`
("Sign-in for the remote connector").

## 1. Open the card

Cicada → Settings → Devices → **Claude and ChatGPT**. It is three steps, and each shows the one thing to press.

## 2. Tailscale, then a public address

- **Tailscale** (free): *Get Tailscale* opens the App Store; *Open Tailscale* starts it so you can sign in. The step
  ticks itself once Tailscale is signed in.
- **Public address**: **Turn on** runs the one command Cicada shows for this (`tailscale funnel --bg --https=443 8765`;
  on a server, `cicada funnel on` in your own terminal). Nothing else on your Tailscale is touched: if something of
  yours holds port 443 it uses 10000 instead, and if both are held it says so.

  The first time, your tailnet has to allow it. Cicada reads that from Tailscale before you click; if it isn't allowed
  yet, **Turn on** comes back with Tailscale's own approve page as the next button. Approve it there (it turns on HTTPS
  and adds Funnel to your tailnet's policy in one go; you need to be an owner or admin of the tailnet), and Cicada
  finishes by itself. HTTPS publishes your machine's and tailnet's names on a public certificate log, and that can't be
  undone, so rename the Mac first if its name is personal (the card says so only when this would be the first time:
  a Mac already serving HTTPS, such as the reach from your phone, is on the log already). The public name can then take up to 10 minutes.

  Your address is `https://<machine>.<tailnet>.ts.net`, shown with **Copy** once it answers. Renaming the machine
  changes it. It stays open across restarts until you **Turn off** at the bottom of the card, which closes it too. With
  Cicada quit it stays open, pointing at a port any program on this computer could take, so turn it off first if you
  are stopping for a while. If Cicada is already gone, `tailscale funnel status` lists it and
  `tailscale funnel --https=443 --set-path=/ off` closes it.
- **Your own address** instead (ngrok, a domain): *Use my own address* at the bottom of the card. ngrok you run
  yourself, Cicada never does, with your account's free static domain (a random ngrok address changes on every restart,
  and the app would lose Cicada each time):

  ```sh
  ngrok http 8765 --url https://<your-static-domain> --inspect=false
  ```

Never funnel or forward port `8000` — that is the full API, and it stays on this machine (and your tailnet) only.

## 3. Add it to the app

*Open claude.ai* and *Open ChatGPT* in the card's third step go straight to the page below. Your server URL is
your address plus `/mcp`, for example `https://<machine>.<tailnet>.ts.net/mcp`.

- **claude.ai** (Free allows one custom connector; Pro, Max, Team and Enterprise more): Customize → Connectors
  (`claude.ai/customize/connectors`) →
  **+ Add** → *Add custom connector* → name it Cicada, paste the URL → keep the detected sign-in (OAuth) → **Add**,
  then connect. Once added on your account it works in the Claude desktop, iOS and Android apps too.
- **ChatGPT** (every tool on Business, Enterprise and Edu; read and fetch only on Pro; added on the web, per OpenAI's
  help page read 2026-12-01): chatgpt.com/plugins → **+** → *Add custom MCP server* → name and description → Connection: *Public
  endpoint*, paste the URL → Authentication: OAuth → *I understand and want to continue* → *Create as a plugin*. Start
  a new conversation and pick Cicada with `@`. ChatGPT asks before each tool that writes; for capture, allow it always.

- **Muse** (web and phone): it has no field for an address, it adds a connector when asked in a chat. On the Mac's Agents page,
  **Muse** → *Connect* → *Open Muse* opens a new chat with the request filled in (and copied); send it, wait about a
  minute for its **Connect** card, press it, then **Connect** again on Meta's notice. Seen on muse.ai on 2026-12-21; on
  the phone the same link should open the Muse app, not yet seen there, so paste the message if the chat opens empty.
  Muse asks before writes by default, so the first save may ask: *Always allow* stops it asking.

## 4. Type the code into Cicada

The app opens a Cicada page showing an eight-character code. Press **Copy code and open Cicada** there, on the Mac or the
phone, and paste it in the box that opens. While a sign-in waits, Cicada also shows that box at the top of the Mac's screen
by itself, and one row on the phone's Capture and Home. If nothing opened: *Enter a code* on the Mac's Agents page, or
Settings → Devices → Connected apps on the phone. Cicada then shows who it is (an app that only registered itself is shown as
*Unverified app*, whatever it calls itself: say which one you started, *Gemini* or *Muse*) and where it returns, then
choose what it may do (search, read and record are the defaults; *record* includes keeping each conversation; add
*read raw conversations* to let the app pick up a conversation you had with Claude Code, Codex or Antigravity, by
asking "continue the conversation about …") and when
it expires (7, 30 or 90 days), and **Approve**. The app's page moves on by itself. Only the code on your own page can
approve a sign-in, so a request someone else started cannot be approved by mistake; if you see requests you didn't
start, **Deny all**. *Permissions* on a connected app's row changes what it may do later, without connecting again; if the
app doesn't see the change, ask it to list Cicada's tools again. Nothing is typed into the public page: no password exists there to steal.

On a server with no app, approve from the server itself — see `docs/architecture/headless.md` ("Sign-in on a server
with no app").

## 5. What happens next

- Each conversation becomes one episode, written turn by turn, marked as relayed by that app. Cicada does not count a
  relayed message as your own words when it decides what deserves a page or answers its own questions, because the
  app's model passed it on; an export of that app's conversations, imported later, replaces the relayed copy with
  your exact words.
- The app renews its own access. To end it, **Revoke** it under *Connectors* — it stops at once.
- The older secret link (`…/c/<token>/mcp`, from *New connector*) still works for apps without sign-in; prefer
  sign-in where the app supports it, since a link is a password in a URL.

## Personal agents that cannot use MCP (the agent API, G213)

Some personal agents can make an HTTP request but cannot add an MCP server. For those, Cicada has a small HTTP API
(`POST /v1/recall`, `/v1/save_note`, `/v1/write_claim`, …) described for agents at `/v1/llms.txt` and
`/v1/openapi.json`. It is on the same public address as above (the listener, step 2) and on the backend's own port for
an agent on your own machines.

1. Make a token for the agent, named after it, on the machine Cicada runs on: `cicada agent add "<name>"` (or
   `POST /agent-api/tokens` with the server's own token; a button in the app comes later). It is shown once, scoped (search, read and record by
   default), expires in 7, 30 or 90 days, and you can revoke it at any time.
2. Give the agent the paragraph Cicada prints with it. It says where Cicada is, which header to send, and to read
   `llms.txt` first. Everything the agent saves is marked as written by that agent, and a fact it records is never
   stored as your own words.

Which door fits which agent (reported by vendor blogs and press as of 2026-10-22; re-check before relying on it):

| Agent | Door |
|---|---|
| Poke | The connector (step 3): it adds a remote MCP URL in its settings. |
| Grok Bot (xAI) | The connector by its public URL; the agent API if it is asked to build a client instead. |
| Meta Muse | The connector (step 3) by chat: *Open Muse* on its row on the Agents page fills the request in; press Connect twice and type the code there (step 4), which names it Muse; or the agent API if it can only call HTTP. It runs in Meta's cloud, so only the public address works. |
| Instinct | The agent API: it says it cannot plug into MCP but can work with an API. Give it the paragraph by message. |
| Dots (OpenAI) | Through ChatGPT's own connectors (step 3) until OpenAI documents a Dots connector; the agent API if it can call one. |

A cloud agent can only reach a public address (a Funnel or ngrok URL); a tailnet-only address works only for agents
running on your own devices.
