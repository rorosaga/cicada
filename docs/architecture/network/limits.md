<!-- Part of ../network.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Telegram, the ToS rail, credentials, video and Cicada's agent

**47a amended — one-to-one chats only, each with the other person's consent (owner, 2026-10-28).** Telegram's terms, read the same day: API Terms §1.5 — "you are prohibited from using, accessing or aggregating data obtained from the Telegram platform to train … or otherwise engage in the development, enhancement or deployment of artificial intelligence, machine learning models" — and telegram.org/tos/content-licensing, "Large Language Models and AI": "Telegram firmly prohibits the scraping, indexing, harvesting, aggregation or use of data obtained from its platform to train, fine-tune, validate or otherwise engage in the development, enhancement, benchmarking or deployment of artificial intelligence, machine learning models and similar technologies. Exceptions may be granted in instances where all relevant users individually provide explicit, informed, affirmative and continued consent that is strictly limited to the specific content and chat, channel, or non-global context window for which it was requested." Sleep reads a sitting with a model, so the owner chose "1:1 with consent": group chats and channels are never offered and the backend refuses them; ticking a one-to-one chat needs the person to confirm, per chat and in plain words, that the other person agreed — explicitly, knowing what it means, for that chat only — said to be the person's responsibility, which Cicada cannot verify; the confirmation is kept with its date outside every bank (`$CICADA_HOME/telegram/consents.json`, 0600, a chat id and a time); unticking withdraws it and stops the reading. **Revisit** if Telegram grants Cicada an exception or changes those terms.

**How 47a is built.** `telegram_port` is the one seam to Telegram (plain values out, a fake in every test): Telethon v1
(MIT, pure Python, one hashed wheel for the Mac and a server, the whole login one `StringSession` string, no message
database of its own) over TDLib (Boost, faster at a full sync, but a native `libtdjson` to sign per platform and its
own encrypted message store — a second copy of the chats outside the bank). It is imported only when the person
connects. Its AES runs on `cryptg` (CC0, a hashed wheel); Telethon also imports `pyaes` unconditionally, which PyPI
ships as an sdist only while the release installs wheels only, so pyaes 1.6.1 (MIT) is carried as source in
`api/vendor/pyaes` (byte for byte from PyPI's sdist, its sha256 in `api/vendor/__init__.py`), loaded under its own
name by `telegram_port.load_telethon` when no installed one exists; the release lock is compiled `--only-binary :all:`
with pyaes left out, `test_release_build` fails any locked package with no wheel for the target, and the build's
import check loads the client (#504 review B5). **One-to-one is Telegram's peer, never a flag** (#504 review B4): a
user's marked peer id is positive, a group's negative, a channel's `-100…`; the tick route accepts only a chat
Telegram itself lists as one-to-one with a user, the flush drops any non-user peer's update, and the ingest refuses a
batch whose peer is not a user or does not match the conversation. `telegram_account` keeps the session at `$CICADA_HOME/telegram/session` — 0600 in a 0700 folder, beside
`secrets.env` but not in it, because `secrets.env` is projected into the environment every spawned `claude -p` and hook
inherits; a file anyone else can read is refused. **Connecting is "link a device" (ruling 49, owner 2026-10-29):**
`POST /sources/telegram/qr` asks Telegram for a sign-in token (`auth.exportLoginToken` through Telethon's `qr_login`,
`telegram_port.qr_start`/`qr_wait`) and answers `state: qr` with its `tg://login?token=…` link and expiry; a background
task waits for the person's phone to accept it (Telegram → Settings → Devices → Link Desktop Device), swaps in a fresh
token each time Telegram expires one (≈30 s; `QR_ROUNDS` = 10, then `off` with a sentence), and moves to `connected` —
or `password` for a two-step account, the one thing still typed. The wait is Telegram's own lifetime for the token
(measured on Telegram's clock through the client's time offset) less `QR_MARGIN_S`, never under `QR_FLOOR_S`, so a Mac
whose clock is off cannot burn the rounds; a refresh that finds the last token already scanned (`loginTokenSuccess`, or
a DC move then the import) is a sign-in, kept like any other. Any failure from the client in a sign-in step — a flood
wait, a socket error — answers a sentence (422), never a 500, and an unsigned client is closed. The link is held in memory only while shown, never
logged or kept. The status carries a `version`; `GET /sources/telegram/status?since=<version>&wait=≤25` answers as soon
as it moves (in-process reads every 50 ms, nothing asked of Telegram), which is how the QR step sees a scan land
(chats-ux-v2, 2026-10-29). **Chat pictures (chats-ux-v2):** `GET /sources/telegram/chats/{id}/photo` asks Telegram's API
for a listed one-to-one chat's small profile photo (`telegram_port.profile_photo`), two at a time, and keeps it — or
that it has none — a week at `$CICADA_HOME/telegram/photos/<id>.jpg` (0600, ids only, deleted on disconnect); the only
peer is Telegram itself. A tick also stores it in the chat-photo store (`messages_photos`), where it is the page's
picture through the chat's correspondent; an untick forgets it. Number → code (`/connect`, `/code`) stays as the fallback. Stopping a sign-in half way (Disconnect while
`qr`, `code_sent` or `password` with no kept session) closes the client without a log-out — there is no session to
end. The session appears in Telegram → Devices as "Cicada", the OS family and Cicada's version
(`telegram_port.device_label`), never the Mac's name. **No local reader (ruling 49):** Telegram for macOS's own store
is a cache (the owner's probe: 59 one-to-one chats, median 1 message, none older than a year), so the official API is
the one Telegram path. The number goes to Telegram once and is never kept; codes and
passwords never. Disconnect logs the session out at Telegram, then deletes the file (a failed log-out still deletes
it and says where to end it). Cicada's own `api_id`/`api_hash`: a release carries the owner's pair in
`api/data/telegram_app.json`, written by `bundle.sh` from CI's `CICADA_TELEGRAM_API_ID` variable and
`CICADA_TELEGRAM_API_HASH` secret (`docs/RELEASING.md`); a person's own pair in `secrets.env` wins. One pair serves every
install (Telegram Desktop and TDLib clients ship theirs the same way); until the owner sets it, a release has none and
Connect says to add one (`credentials: null` on the status). The only network
peer is Telegram's own servers; no private name goes anywhere else.

**The ToS rail — this one is not negotiable.** A fetched page is 4 s / ≤ 512 KB / no cookies / never
behind auth. Consent interstitials and login walls are classified and retired as `junk` **without a
byte fetched**. **A block is never retried with different headers.** No scraping behind
authentication, ever.

**What the plain reader takes from the one answer (`page_text`, G164, 2026-12-23).** In this order, each on the bytes
already fetched:
1. *A refusal answered 200* (a bot check, a captcha, an "access denied", told by its code, its title or its sentence, on
   a page with little other text) is `blocked`, in the one transport, so every reader stops there; so is any answer
   Cloudflare marks `cf-mitigated: challenge`. A sign-in page at the saved address is `login_wall`. Both are final
   (`FINAL_STATUSES`), count as the site refusing (`SiteRecord`) and list under Reading in your browser. The save-time
   read (`media_ingestor`) records both too.
2. *Cicada's own finder*; a page where it finds real text keeps exactly that.
3. *trafilatura's `extract`* (Apache-2.0, pinned below 3) only where it finds none. Its fetcher is never used, and a page
   whose data says `isAccessibleForFree: false` is not searched beyond what it shows.

Real text is at least 100 characters outside links, buttons, menus and cookie notices, in pieces of 25 or more (a script
without spaces counts for more). Neither finding any is `failed:empty_body`, tried again after 30 days as before. A page
that names its charset only in its own `<meta>` is read in it.

**Credentials** live in `~/.cicada/secrets.env` (0600) — **never in a bank, never logged**. The
shared `base.forget()` removes them on disconnect, so a fields-vs-stored drift can't orphan a
secret. Where a vendor bills per request (X's "owned reads"), the sync result carries the count so a
cost is stated plainly rather than hidden behind a "connected" checkbox.
**A key is checked before it is saved (G50/G215, 2026-10-22):** one free GET of the provider's own model list, sent
only to that provider's fixed host (`key_check.PROBES`), on the person's Save, through `net_guard`, 6 s, no cookies,
nothing logged. A refused key is never saved; an unreachable provider is "Save without checking", the person's choice.
Only the key's last four characters ever leave the backend (`keyHint`). Every key a card stores is in
`MANAGED_KEY_ENV`, stripped from every `claude`/`codex` child (`scrubbed_env`). Where the key lives next (OS secret
store; never projected into the environment) is a pending rail amendment — research providers-2 §4.5.

**Sealed to this Mac (G281, ruling 111d, 2026-12-11).** Off until the person turns on *Seal keys to this Mac* in
Settings → Privacy (`PUT /connections/sealed-keys`). Then `$CICADA_HOME` holds no `secrets.env`, but `secrets.age` (the
same lines, standard `age`, for a random X25519 key) and `secrets.lock.json` (that key locked to this Mac's Secure
Enclave, and the saved keys' names, never a value). `connections/secrets.py` stays the only door (`sealed_keys`, a lint
in `test_sealed_keys.py`), so no reader changed.
- **The chip.** `enclave/main.swift` (`cicada-enclave`, ~60 lines, Apple's CryptoKit only): a P-256 key made in the
  Enclave, `AfterFirstUnlockThisDeviceOnly`, no user presence, and CryptoKit's documented HPKE (RFC 9180,
  `P256_SHA256_AES_GCM_256`) to lock the `age` key to it. No keychain item, no prompt. It is built by `make enclave`,
  the installer, the dev updater (`build_enclave`) and the release (`build-backend.sh` 3c), and found like the tailnet
  node (`enclave.binary`). The secret goes by pipe, with an empty environment. **Considered and not used:** the
  `age-plugin-se` plugin (MIT, one maintainer). It does the same with CryptoKit, but its keys are `WhenUnlocked`, so a
  locked screen at 03:00 could not open them, and it would be a third-party program in the path of every key; the
  helper is the same documented calls with nothing between.
- **What it stops, said where it is turned on:** a copy of the files (a backup, a synced folder, a stolen disk image)
  opens nowhere else. **Not** another program in this account on this Mac, which can run the same calls (measured: a
  second program opened a copied key in 5 ms with no prompt). Telegram's session file, device keys and the remote
  connector's tokens beside `secrets.env` are not in it (stage 2's other slices).
- **Never in between.** On: the sealed pair is written, a separate process opens it from disk and compares, and only
  then is `secrets.env` removed. Off: the plain file is written and read back before the sealed pair goes. A crash at
  any step is finished at the next start (`secrets.settle`), and a `secrets.env` written by hand beside the sealed file
  is taken in, as on Windows.
- **Can't be opened** (another Mac's copy, a damaged file, a chip not ready): never "no keys" and never written over.
  `sealed_away(name)` says a key is kept but out of reach; the card says so (`keyStore: unopened`) and asks for it again;
  Sleep, Ask and every run on that key stop with `engine_select.KEY_LOCKED`, and the schedule's warning is `key_locked`;
  the embedding model a memory uses never changes over it. A key pasted then starts a new sealed pair and the old one is
  set aside (`secrets-unopened-*`), tried at every start, and merged back if it opens; a key removed meanwhile stays
  removed. A backend that started before the keys opened tries again by itself (`keep_trying`), so no restart is needed.
- **After a restart.** A LaunchAgent starts only once the person has logged in, which is the first unlock the key needs.
  Not proven on a real restart; a key out of reach at night is said, never replaced.
- Not offered on Windows (Credential Manager already) or on a computer with no Enclave.
Cicada's own Codex sign-in lives in `~/.cicada/codex/` — Codex's files, never opened by Cicada,
never in a bank.

**Video (Track V, 2026-09-05).** Only a provider's own player URL is ever loaded — YouTube
(`youtube-nocookie.com/embed/…`, incl. `videoseries?list=`), Vimeo, TikTok and Loom — and an
oEmbed response is read for its *fields* only, never its `html` blob: the player URL is derived
from the id by `video_urls.resolve` / `VideoRef`, so nothing a provider returns is ever executed.
**A stream is never derived** — no `yt-dlp`, no CDN or `.m3u8` URL lifted out of a page — so a
direct file the app plays is one the *user* saved as a direct URL. Twitch stays external (its
player validates `parent` against the real embedding origin; synthesising one is circumvention),
X and Instagram stay external. A video's picture is the backend's stored preview (`media_preview`: oEmbed's
`thumbnail_url`, else YouTube's standard still for the id) — a still image, never a frame or a stream, and the app no
longer loads it from the provider. The app itself makes **no** network call to classify: oEmbed runs
only on the ingest/enrich path, under the gates that path already has, and the three new
provider calls take the rail's own 4 s / ≤ 512 KB numbers rather than the older, looser `_TIMEOUT`.

## Cicada's own agent and the network (ruling 84, owner 2026-11-25)

The G166 rail "Cicada never spawns a browser" is about Cicada's backend, which still never does: it opens no browser, signs in to nothing and fetches nothing behind auth.
Cicada's own agent (`harness_agent`) is the person's own harness session, run as they would run it, in two compartments that never meet: the **web** session holds
`WebSearch` and `WebFetch` (the plan's tools: no `net_guard`, no cookies, nothing signed in) and no file tool, and `WebFetch` reaches only the hosts the question
names when it names any; the **private** session reads files (the folders the person turned on in Settings, document kinds only, never a Cicada folder, and the rule proposes secrets and tooling folders off: `harness_files`, `agent_folders`) and holds nothing that can send. So what a page says can reach only a session that has nothing private to
send, and what the private session read can reach no address. A private person's name may be searched in public (the owner lifted that limit; ruling 44's and 54's
`name_guard` stays on ruling 54's step and the backend's lookups); a web page settles only a public thing (ruling 27's test). Every query and address the session used
is kept with the settle. **The signed-in browser is a third compartment (slice 2, 2026-11-26)** with its own session: it holds one tool, `Bash`, limited by a permission
rule to one launcher (no search, no fetch, no file tool), so a page it reads has nothing to send with and no way to send. The launcher's program (`api/harness_tools/read_browser.py`)
reads the person's own browser through a browser-harness daemon that is **already running** (it never starts a browser, never signs in, never types a credential) and opens only
(1) addresses on sites the person connected for reading, (2) that Cicada's code gave for this question (a source the page tracks, the site's own search for the name) or that a
page this run opened carried, on that page's own host; never an action, a private area, a download or a redirect; a final address off the connected set is reported and its text
never shown; at most six opens a question; only tabs it made, closed afterwards. The backend still opens no browser and fetches nothing behind a login: the person's own harness
session, as if they had asked it, is what reads. Network surface added: none in the backend (the daemon probe and the helper are local child processes). `mcp.md`, "Cicada's own agent".
