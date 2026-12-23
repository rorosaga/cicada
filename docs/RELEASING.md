# Releasing Cicada

How a version of Cicada gets from `dev` to a tester's Mac (G182). Plan and rulings:
[`docs/plans/2026-10-05-g182-releases.md`](plans/2026-10-05-g182-releases.md).

**Two channels.** `dev` is the developer channel: the owner's Mac follows it through `scripts/dev/auto-update.sh`, and
every build from a checkout (`make dev`, `make install-app`) is a *developer build* that never updates itself. `main`
holds only releases (TODO ruling 19): **a release is a pull request from `dev` to `main`, and merging it is the
release.** CI then builds and verifies it, waits for the owner's approval, tags `vX.Y.Z` at the merge commit and
publishes the GitHub Release. Nobody tags by hand. Installed release apps update themselves from it.

**`VERSION` is the one version.** It is plain semver (`0.4.0`), and everything that stamps a version must equal it:
`api/pyproject.toml`, uv.lock's `cicada-api` entry, the Homebrew formula's tag (`Formula/cicada.rb`'s
`url …, tag: "vX.Y.Z"`, G181), the app's `CFBundleShortVersionString` (stamped by `bundle.sh`), the tag, the release
title (`Cicada X.Y.Z`) and `latest.json`. `scripts/release/check_version.py` is the one judge —
CI, the release PR check and `make release` all ask it — and any disagreement fails the run.

## Cut a release (owner)

1. **Check `dev` is ready.** Suites green (`api/.venv/bin/python -m pytest api/tests -q -p no:cacheprovider`,
   `cd app/CicadaApp && swift test`), and the last dry run green (below). Optional: `make release-app` builds the
   installable app on this Mac and smoke-tests it in a temp folder; it installs nothing.
   Run `scripts/check-logo-upstream.py`: a line it prints is a mark to review by eye before it is replaced (the README in
   `app/assets/logo-set/`).
2. **Bump the version: `make release VERSION=x.y.z`.** It works in a temporary worktree — your checkout is never
   switched — and bumps `VERSION`, `api/pyproject.toml`, uv.lock's project line and the formula's tag on a `release/vx.y.z` branch off
   `origin/dev`, shows what it will push and asks, then pushes that branch and opens a PR to `dev` titled
   `chore(release): x.y.z`. It refuses a version that already has a tag or is not greater than the latest one. Use
   the next minor (`0.4.0`) for features, the next patch (`0.3.1`) for fixes. Merge that PR into `dev` as usual. If
   `dev` already says the version you want (the first release: `VERSION` is 0.3.0 and nothing is tagged), there is
   nothing to bump — skip to step 3.
   **Write the notes** in `docs/releases/x.y.z.md` and merge them into `dev` too: plain words for someone who has never
   used Cicada. `publish.sh` puts them under the fixed header, with a link to every change since the last tag; a
   release without the file gets GitHub's list of merged PRs instead.
   **Check what a downloader gets:** after a green, notarized dry run of the new version (below), push any commit to
   `ci/first-launch` (`git push -f origin HEAD:ci/first-launch`). `release-first-launch.yml` takes the two newest
   dry-run builds of different versions, and on a clean runner checks Gatekeeper on the quarantined download
   (`spctl`: Notarized Developer ID of `CICADA_TEAM_ID`; `stapler validate`), opens the new one and waits for its
   `/healthz`, and runs the updater's own code from the older build to the newer (`UpdateRealBuildTests`): it must
   stage the build of its own team and refuse the same build signed by nobody. It publishes nothing.
3. **Open the release PR: `make release-pr`.** It opens `dev` → `main` titled `Release vX.Y.Z`, refusing a version
   that is already released (and pointing at the PR when one is already open). The **Release PR** check
   (`.github/workflows/release-check.yml`) fails the PR unless its head is this repo's `dev`, every version stamp
   agrees, and `VERSION` is untagged and greater than the latest tag.
4. **Merge it with *Create a merge commit*.** That is the release. (A squash or rebase would give `main` commits `dev`
   does not have, and the next release PR would carry them back.)
5. **Watch CI:** `gh run watch $(gh run list --workflow=release.yml -L1 --json databaseId -q '.[0].databaseId')`.
   About 10 minutes, plus Apple's notary wait.
6. **Approve the release.** This is the owner's step, with one exception (2026-12-21): when the owner explicitly tells
   an agent to release, that agent may approve that one release's deployment itself. Without that instruction no agent
   approves; it asks the owner. When the build is green the run stops at *publish*,
   "Waiting for review": open the run (Actions → Release; GitHub also sends a notification) → **Review deployments** →
   tick `release` → **Approve and deploy**. Nothing is public before that; *publish* then takes about a minute.
   **Reject** fails the run and publishes nothing. **If nobody answers,** the version stays unpublished and testers keep
   the one they have; GitHub fails the job after 30 days. Approve within 14 days, though: the built files are kept that
   long, and after it *publish* has nothing to download, so use *Re-run all jobs*, which builds again and asks again.
7. **After it is public,** check what a visitor gets: once the website's button is live, push
   any commit to `ci/published-check`; the same first-launch workflow downloads the build through the website's own
   link (it must be the latest release's zip), checks Gatekeeper, opens it, and has an older signed build's own
   checker find the release on GitHub and download it. Then send testers the install line (next section). Installed apps pick the release up within six
   hours, or at once from Cicada → Check for Updates….

Both commands take `--dry-run` (`scripts/release/release.sh bump x.y.z --dry-run`, `… pr --dry-run`): every check, no
push, no PR. Neither ever pushes `main`, creates a tag or force-pushes.

## What CI does on `main`

`.github/workflows/release.yml` runs on every push to `main`. Runs for one commit queue behind each other; runs for
different commits never cancel or replace each other (`concurrency: release-<sha>`), and may overlap — the publish
step below keeps that safe.

1. **Plan** (ubuntu, seconds). Every version stamp agrees; then the remote's `v*` tags decide. `v$VERSION` already
   tagged → "already released", nothing is built or published, and the run is **green** (so re-running a merge, or a
   merge that carries no bump, is harmless). `VERSION` not greater than the latest tag → the run **fails**.
   Otherwise it releases, and the new release becomes "latest".
2. **Build** (`macos-26`, arm64, Xcode 26): `bundle.sh --release --with-backend` with the commit count as the build
   number → the app's `CFBundleShortVersionString` checked against `VERSION` → `smoke-test.sh` in a temp folder (its
   `/healthz` must report `VERSION` too) → zip → Ed25519 signature (checked against the committed public key) →
   `latest.json` (checked against `VERSION`) → `Cicada-macos-arm64.zip`, the same bytes under a name that never
   changes. Beside it, the **DMG** people download from the website (`scripts/release/make-dmg.sh`, from 0.9.2):
   the stapled app and a link to `/Applications` over a background picture (the website's green light behind Cicada), built with
   dmgbuild (pinned by hash in `scripts/release/dmg/requirements.lock`, run in a throwaway venv; it writes the window's
   layout into `.DS_Store` itself, so no Finder scripting and no prompt), signed with the same identity, notarized and
   stapled on its own (`notarize.sh` takes a `.dmg`), as `Cicada-X.Y.Z.dmg` and `Cicada-macos-arm64.dmg`. The zip stays
   the updater's and the cask's file. Uploaded as a run artifact.
3. **Publish** (ubuntu, the only job with write access; `scripts/release/publish.sh`): first waits for the owner's
   approval. The job names the GitHub environment `release`, whose settings hold the gate: required reviewer `rorosaga`,
   *Prevent self-review* off (releases are merged from the same account), deployments from `main` only. The environment
   holds no secrets, and the job uses only the run's own token. Plan, build and every dry run never enter it. Then it judges `VERSION` again against
   the live tags (a re-run reuses the plan job's answer, and a newer release may exist by then), and checks that its
   commit is still **main's tip** — only the commit at main's tip may publish. Then it creates the GitHub Release as a
   **draft** at the merged commit, titled `Cicada X.Y.Z`, and owns it by the id GitHub returns (never by looking it up
   again: the releases list lags). It uploads `Cicada-X.Y.Z.zip`, its `.sig`, `latest.json`,
   `Cicada-macos-arm64.zip`, `Cicada-X.Y.Z.dmg` and `Cicada-macos-arm64.dmg` to that id; notes are a fixed header (Apple silicon, macOS 14+, the install line, and
   whether Apple notarized the build) followed by notes generated from the PRs merged since the previous tag. It reads the
   draft back (tag, target, every asset's name and size), checks main's tip once more, and only then publishes it,
   spelling out the tag and the commit — which is when GitHub creates the tag. Finally the release must read back
   public under `vX.Y.Z`, and the repo's real `vX.Y.Z` tag must point at the merged commit.
   A run whose commit was superseded on `main`, while it waited for approval too, publishes nothing, deletes only the draft it made, and ends green
   ("superseded by <sha> — that run releases main").

**Only the newest release merge ships.** If two release merges land on `main` before the first one publishes, the
first run finds itself superseded and publishes nothing; the newer commit's run releases its `VERSION`. Should the two
carry different versions, the older version is never published — its changes ship inside the newer one.

**The website's download link** is `https://github.com/rorosaga/cicada/releases/latest/download/Cicada-macos-arm64.dmg`
from 0.9.2 on (`Cicada-macos-arm64.zip` before it): it always resolves to the newest release, so no release needs a
website edit. The button moves only after the first release carrying the DMG is public; `ci/published-check` accepts
either.

**The other install lines follow the release with no edit either (G181).** `scripts/install-server.sh` (Linux,
`curl … | bash`) installs the newest `vX.Y.Z` tag, and the tap (`brew tap rorosaga/cicada
https://github.com/rorosaga/cicada`) reads `Formula/cicada.rb` from `main`, whose tag the bump stamped. Between the
merge and the approved publish `brew install rorosaga/cicada/cicada` cannot fetch it yet, so approve soon after the build. The website's own
`install.sh` (a separate repo) should hand off by platform: on macOS to
`https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-release.sh`, on Linux to
`https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-server.sh` — never to a copy of either.

**A failed run advertises nothing.** A build or verification failure stops before the publish job: no tag, no release.
A publish failure before publication deletes the draft this run created, by its id, and nothing else (a draft has no
tag yet, so no tag is touched). A published release is never edited, re-uploaded to or deleted, and nothing
force-pushes. If the release reads back under the wrong tag after publication, or `vX.Y.Z` turns out to point at
another commit, the run fails loudly and leaves everything as it is: the log says what to check by hand (open the
release; if it is wrong, mark it a draft again, fix the tag, and re-run the Release workflow on `main`).

**To recover from a failed run:**

- **The failure was transient** (a runner, network or GitHub error) and the code is fine: re-run it (*Re-run all
  jobs*, *Re-run failed jobs*, or Actions → Release → Run workflow → `main`). A re-run builds the same commit and
  publishes **only while main's tip is still that commit**; if anything has merged to `main` since, it ends green
  without publishing, and the newer commit's run is the one that releases.
- **The release needs a fix:** a re-run cannot pick it up — it always rebuilds its own commit. Merge the fix into
  `dev`, then run `make release-pr` again and merge that PR: it is a new commit on `main`, and since the version is
  still untagged it may keep the same `VERSION`; its run releases the fixed code.
- A draft left behind by a cancelled run is never public; the next run for that commit replaces it, and any other
  commit's run leaves it alone (delete it by hand from the Releases page if it lingers).

**A hotfix for an older line** (after a newer release exists) is never published by CI and never becomes "latest", or
every app would be offered a downgrade: CI fails a `VERSION` that isn't greater than the latest tag. Build it with a
dry run and publish it by hand with `gh release create … --latest=false` (an owner decision, case by case).

**Dry run without releasing:** push any commit to `ci/release-dry-run` (`git push -f origin HEAD:ci/release-dry-run`)
or run the workflow from the Actions tab on any branch but `main`. It builds, smoke-tests and signs, and uploads the
zip, `.sig`, `latest.json`, the stable-name zip and both DMGs as an artifact — nothing is published, whatever the
tags say. `ci/first-launch` then also checks the DMG: Gatekeeper accepts it as a notarized download to open
(`spctl -t open --context context:primary-signature`), its ticket validates, and mounted it holds the zip's very app
(notarized) beside the Applications link over its background; `first-launch-evidence` keeps a screenshot of the
window. To redraw the picture: `uv run --no-project --with pillow==11.3.0 python scripts/release/dmg/make_background.py`.
Finder always draws icon names black over a picture (a custom background pins the icon view to the light appearance), so
the picture carries the white names itself; check the mounted window in both modes after changing icon size, text size
or positions.

## The rules on `dev` and `main`

Two repository rulesets (Settings → Rules → Rulesets), with nobody on their bypass list, the owner included:

| | `dev` | `main` |
|---|---|---|
| Force push, deletion | refused | refused |
| A change arrives by | a pull request, squash-merged | the release pull request, *Create a merge commit* |
| Approving reviews | none (one account) | none; the approval comes at *publish* |
| Checks that must be green | `crucial-backend`, `crucial-windows`, `web-ui-windows`, `tailnet-node`, `swift-lint` | the same without `swift-lint`, which runs on pull requests to `dev` only, plus `release-pr` |

Only checks that report on every pull request are required; a skipped job counts as passing. **Never require a job whose
workflow has a `paths` filter** (`desktop.yml`): where it doesn't start it never reports, and the pull request waits
forever. **Renaming or removing a required job** needs the ruleset changed with it, or every pull request waits for the
old name. A pull request opened before a required job existed needs a new push. On the release pull request the `dev`
checks are the ones `dev`'s own last push ran, so wait for that run. `ci/*` and feature branches have no rules.

**If CI itself is broken** and the fix can't go green: the owner opens the branch's ruleset, sets *Enforcement status* to
Disabled, merges the fix, and sets it back to Active. No agent does this.

## What testers run

Apple silicon (M1 or later), macOS 14 or later. In Terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-release.sh | bash
```

The script uses only what every Mac has (`plutil` reads the JSON; no `python3` or `git`, which open Apple's install window
on a Mac without the developer tools), refuses an app Apple has not notarized unless `CICADA_RELEASE_API` names a test
server, and returns once `~/.cicada/bin/cicada` and the backend answer, so an agent can go on at once.

It finds the latest release, downloads the zip with `curl`, checks its sha256 against `latest.json` and its signature
with `codesign --verify`, puts Cicada.app in `~/Applications` (or `/Applications`), moves an older copy to the Trash,
and opens it.

**From the browser instead:** download `Cicada-macos-arm64.dmg` from the Releases page (0.9.2 on; before that,
`Cicada-macos-arm64.zip`, unzipped), open it, drag Cicada onto Applications and open it from there. macOS asks once whether to open an app from the internet.
**With Homebrew:** `brew tap rorosaga/cicada https://github.com/rorosaga/cicada`, then
`brew install --cask rorosaga/cicada/cicada`. (Up to 0.8.2 the app was not notarized, and a browser download needed
System Settings → Privacy & Security → Open Anyway.)

**Where things live on a tester's Mac:** the app in `~/Applications/Cicada.app`; memory in `~/cicada/memory`; Cicada's
own files in `~/.cicada` (the launchers in `~/.cicada/bin`, logs in `~/.cicada/logs` — `backend.log`, `update.log` —,
the bytecode cache in `cache/pycache`, the optional larger search model's runtime in `extras/` and weights in
`models/`, the updater's one-shot notes `update-failed.json` / `update-deferred.json`, and an update still downloading in `updates/`). Agents and hooks run `~/.cicada/bin/cicada-*` (and agents with a shell, `~/.cicada/bin/cicada`, G180), which the app re-points at
itself each time it opens, so moving or updating the app never breaks them.

**Updates.** A release app checks GitHub's latest release on launch and every six hours while Settings → General →
*Install updates automatically* is on (the default). It downloads the new zip (a dropped download goes on from where it stopped), verifies its sha256 and its Ed25519
signature against the key built into the app, and installs it when you quit (or at once with *Restart to update*):
the old copy goes to the Trash, the background service is restarted on the new copy. While Sleep is reading, or the
backend answers too slowly to say, a quit waits for the next quit and the button says what restarting now costs (at most
the batch in progress, which is read again); a backend silent for two hours with no drain moving counts as hung and no
longer holds an update. A failed install keeps the old app and says why. With the switch off, Cicada never checks on its own; Cicada → Check for Updates… still does.
Developer builds never update themselves.

**Search model.** A fresh install searches by meaning with the small model built into the app. Settings → Privacy & data →
Search model offers the larger one (EmbeddingGemma): about 2 GB, installed into `~/.cicada`, downloaded once with the
tester's own Hugging Face token (they accept the model's license there first). Each memory keeps the model it was
built with.

## Dry-run branch

The dry runs are pushed to `ci/release-dry-run`; that branch is deleted after use and recreated by the next
`git push -f origin HEAD:ci/release-dry-run`.

## Downloads: every platform, built and tested, published nowhere (G181, G182)

`.github/workflows/downloads.yml` builds every file Cicada can honestly offer and installs each on a clean machine.
It runs on a manual dispatch or a push to `ci/downloads-dry-run` (`git push -f origin HEAD:ci/downloads-dry-run`; a
dispatch needs the file on `main`). It has `contents: read` only and no publish step: no GitHub Release, no tag.
**Publishing waits on the owner's licence and paid-download decisions;** until then `release.yml` stays as it is and
the website's downloads section shows "coming soon".

| File | Built on | Tested on |
|---|---|---|
| `Cicada-<v>-macos-arm64.zip` (+ `.sig`) | `macos-26`, the release build (ad hoc signed) | the release smoke test |
| `cicada-headless-<v>-macos-arm64.tar.gz` | `macos-26` | install, re-run, uninstall on the runner (launchd agent) |
| `cicada-headless-<v>-linux-x86_64.tar.gz` | `ubuntu-24.04` | Debian 12, Ubuntu 22.04/24.04, Fedora 41 under systemd: install, no-op re-run, update, uninstall |
| `cicada-headless-<v>-linux-arm64.tar.gz` | `ubuntu-24.04-arm` | the same four, on arm64 |

The last job collects them into one artifact, `cicada-downloads-<v>`, with `SHA256SUMS`, `SHA256SUMS.sig` (Ed25519 by
the update signing key over the file's bytes, base64) and `cicada-release-key.txt` (the public key). To check a
download: `sha256sum -c SHA256SUMS --ignore-missing`, then
`uv run --no-project --with cryptography python scripts/release/sign_update.py verify SHA256SUMS "$(cat SHA256SUMS.sig)"`.
The headless bundle is described in [`headless.md`](architecture/headless.md) ("A release bundle").

**When publishing is decided:** upload the artifact's files to the release with `publish.sh`, adding the stable names
the website links (`Cicada-macos-arm64.zip`, `cicada-headless-{macos-arm64,linux-x86_64,linux-arm64}.tar.gz`, as
`release.yml` already does for the app), and set `RELEASE_URL` in the website's `app/downloads.ts`.

**Not built, and why:**
- **Notarization.** It needs the owner's Apple Developer ID (the paid Apple Developer Program) and its CI secrets
  ("Adding a Developer ID and notarization later", below). Until then the app is ad hoc signed, as every release so far:
  a browser download is blocked by Gatekeeper until Open Anyway; `install-release.sh` (curl) is not.
- **FreeBSD and OpenBSD.** The `bsd-probe` job builds the server set from source in a FreeBSD 15.1 and an OpenBSD 7.8
  VM and tries the backend (`scripts/dev/probe-bsd.sh`; its report is an artifact). Measured 2026-12-09:
  **FreeBSD 15.1** builds 103 of the 105 packages (ONNX Runtime from the system's `py312-onnxruntime`) and the backend
  answers `/healthz`; two fail: `sqlite-vec` (PyPI has no source release, so no vector index) and `pypdfium2` (no
  pdfium for FreeBSD, so no PDF reading). Close, but a download would be a degraded Cicada with no CI-built bundle
  (GitHub has no FreeBSD runner; the bundle would be built in the VM against the system's Python), so none is offered
  yet: it needs sqlite-vec compiled from its C source and a pdfium build or a fallback. **OpenBSD 7.8** fails 12,
  among them `pydantic-core` (Rust; the backend cannot import without it) and ONNX Runtime (no build or port at all):
  not viable.
- **Intel Macs, 32-bit ARM, musl (Alpine), Windows.** The app is arm64 only (owner, 2026-10-05); ONNX Runtime and
  others publish no 32-bit ARM or musl wheels; Windows has no systemd or launchd and is its own piece of work.

## The update signing key

An Ed25519 keypair. The private key is the repo secret `CICADA_UPDATE_SIGNING_KEY` (PEM, PKCS#8) and the owner's
backup at `~/.cicada/release/update-signing-key.pem` (mode 0600); the public key is
`scripts/release/update-public-key.txt` (raw 32 bytes, base64), stamped into each release app as
`CicadaUpdatePublicKey`. **Never commit or print the private key.**

To rotate it (only if it leaks): generate a new pair, `gh secret set CICADA_UPDATE_SIGNING_KEY <
new-key.pem`, commit the new public key, and cut a release **signed with the old key** that carries the new public key
— an installed app only trusts the key it was built with. Then the next release can be signed with the new key.

## How often releases are checked and downloaded (G182, G92)

```sh
python3 scripts/release/update_counts.py
```

It reads GitHub's own download counts: for each release, the update checks made while it was the newest (reads of its
`latest.json`) and the app downloads (its zips). Nothing new is sent by any app, and no id, address or machine is
learned. It does not say which version a checking Mac runs, and it counts every fetch, so it is a ceiling, not a head
count. One running app checks at launch and every six hours.

## Naming a sponsor

A sponsor is named only once they said yes, by GitHub name alone: add their line to
[`sponsors.txt`](../app/CicadaApp/Sources/CicadaApp/Resources/credits/sponsors.txt) (`app`, `readme` or `app readme`), run
`python3 scripts/sponsors.py`, and commit both files with no name in the message; it shows with the next release.
To take a name out, delete its line and run the script again. Git's history keeps an old line: say so when you ask.

## Where Report a problem sends (owner 2026-10-26)

Help → Report a Problem… shows the person a redacted report and, in a release that carries a report address, one
**Send** that copies it and opens a new email to that address. The address is a private email and never lives in this
public repo: it is the repository **variable** `CICADA_REPORT_EMAIL`, which `release.yml` passes to `bundle.sh`, which
stamps it into the app's Info.plist as `CicadaReportEmail`. Set or change it with:

```sh
gh variable set CICADA_REPORT_EMAIL --body "<the address>"
```

The same address receives *Tell me when* from Settings → Devices → Back up off this Mac (G92): count the mail whose
subject is "Cicada: off-Mac backup". Without the variable the row is not drawn.

and it applies from the next release. Unset (and in every developer build) the app has no Send: the sheet offers Copy
and Save and says "Send this to the person who gave you Cicada". There is no fallback to public GitHub issues.

## Cicada's own Telegram app id (ruling 47a, owner 2026-10-28)

Telegram identifies a client app by an `api_id` / `api_hash` pair. Cicada's pair is the owner's, made once at
my.telegram.org → API development tools, and never lives in this public repo: `CICADA_TELEGRAM_API_ID` is a repository
**variable** and `CICADA_TELEGRAM_API_HASH` a repository **secret**; `release.yml` passes both to `bundle.sh`, which
writes them into the bundled backend as `api/data/telegram_app.json` (git-ignored). Set them with:

```sh
gh variable set CICADA_TELEGRAM_API_ID --body "<the api_id>"
gh secret set CICADA_TELEGRAM_API_HASH --body "<the api_hash>"
```

Unset (and in every developer build) the Telegram row asks for the person's own pair from my.telegram.org, kept as
`CICADA_TELEGRAM_API_ID` / `CICADA_TELEGRAM_API_HASH` in `~/.cicada/secrets.env` — which also wins over the release's.

## Keeping macOS permissions across updates

macOS (TCC) files every privacy grant — Full Disk Access, Contacts, Calendar, Automation, Screen Recording — against
the app's *designated requirement*. An ad-hoc signature has no signer, so its requirement is the build's own code hash
(cdhash): every new build is a new app to TCC, and an update silently drops every grant. Measured 2026-10-14 on a dev
install: Full Disk Access granted at one build read "Needs Full Disk Access" again after the next auto-update.

- **A developer install** (`make install-app`, `make dev`, the dev auto-update) signs with the self-signed
  **Cicada Local** identity when the keychain has it (`app/CicadaApp/sign_identity.sh`); its requirement is "this
  bundle id, signed by this certificate", which every rebuild keeps. Once per Mac, at the keyboard: `make signing-identity`
  (creates the identity, authorises codesign to use its key with the login password, proves it with a trial signature),
  then `make install-app`, then grant the permissions one last time (`scripts/dev/README.md`). Unattended, the install
  signs under a time limit and skips the update rather than wait on a prompt. Free, no Apple account. It is not a Gatekeeper-trusted signature and signs
  nothing for anyone else's Mac.
- **A release** is signed with Cicada's Developer ID, so its requirement is anchored on Apple's certificate chain and the
  Team ID: every release keeps every grant. The first notarized release replaced an ad hoc one, so people coming from
  0.8.2 or earlier grant their permissions one last time.

## When the Developer ID is active

Written 2026-12-09 as a plan; built 2026-12-10 ("How it is built", below). Until the secrets and the Team ID exist, every
release is ad hoc signed as before. Sources, all read on 2026-12-09 and 2026-12-10: Apple,
[Create Developer ID certificates](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/),
[Create a certificate signing request](https://developer.apple.com/help/account/certificates/create-a-certificate-signing-request/),
[Hardened Runtime](https://developer.apple.com/documentation/security/hardened-runtime),
[Resolving common notarization issues](https://developer.apple.com/documentation/security/resolving-common-notarization-issues),
[Customizing the notarization workflow](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow),
[App Store Connect API keys](https://developer.apple.com/help/app-store-connect/get-started/app-store-connect-api/), and
`xcrun notarytool submit --help` (Xcode 27).

### The Team ID is one variable

`CICADA_TEAM_ID`: a repository **variable** in CI, an environment variable on a Mac, and nowhere else. It is not a
secret (every signature carries it), but nothing in the repo names it and nothing guesses it: a Mac can hold
certificates and Xcode accounts of teams that are not Cicada's. `scripts/release/apple-team.sh` checks it, refuses the
teams that must never sign Cicada (kept as hashes), and picks the certificate of that team only. It is used to:

| Where | For what |
|---|---|
| `ci-signing.sh`, `notarized-app.sh` | pick the Developer ID Application certificate, by team |
| `check_signed.py --team` | every code file is signed by that team |
| `notarize.sh` | refuse before anything is sent to Apple |
| cicada-app `scripts/testflight.sh` | the build setting and the export options, the same variable |

### How it is built

`release.yml` (and the app job of `downloads.yml`), in this order; each is a script that can be run and tested alone:

1. **`ci-signing.sh setup`** reads the five secrets and the Team ID. All six: the certificate goes into a keychain made
   for the run. None: ad hoc. **Some: the run fails and names what is missing**; there is no quiet fallback, because an
   ad hoc release after a notarized one would drop every permission people gave the app.
2. **`bundle.sh` → `sign-app.sh`** signs every Mach-O inside out with the hardened runtime and a timestamp: the app with
   `Cicada.entitlements`, the executables inside it with `Cicada-helper.entitlements`.
3. **`check_signed.py`** holds every code file to what Apple checks (signature, hardened runtime, timestamp, team, SDK,
   no `get-task-allow`, entitlements, no code hidden in an archive), so most refusals are found before Apple is asked.
4. **`smoke-test.sh`** runs the hardened backend.
5. **`notarize.sh`** submits, waits up to four hours, prints every line of Apple's log even when it passes, staples,
   validates, and needs `spctl` to say "Notarized Developer ID". Refused: exit 1 with the reasons. Still in progress:
   exit 75; the build and the log are kept as the run's `notary-…` artifact, and
   `notarize.sh <that app> --resume <submission id>` finishes it without building again.
6. The **stapled** app is zipped, and put in the DMG, which is signed, notarized and stapled in turn; the Ed25519
   signature, `latest.json` and publishing are unchanged. The notes open with
   `release-notes-header-notarized.md` for a notarized build, `release-notes-header.md` otherwise.

**The rehearsal.** A push to `ci/release-dry-run` with no secrets set does all of this but step 5 with a certificate made
on the runner and thrown away, and opens the hardened app. `scripts/release/notarized-app.sh --rehearse` is the same on
a Mac, ad hoc, with no keychain. With the secrets set, the dry run is notarized for real and still publishes nothing.

**On a Mac:** `CICADA_TEAM_ID=<the Team ID> scripts/release/notarized-app.sh` builds, signs with the login keychain's
certificate, notarizes with the profile `cicada-notary` and writes `dist/Cicada-<v>.zip`. It publishes nothing.

**Entitlements.** Under the hardened runtime macOS refuses Contacts, Calendar, Reminders, the camera and Apple events
(Notes, Mail, the browser's page) to an app without the matching entitlement, and asks nothing. No developer or ad hoc build shows
it. `test_release_signing.py` therefore pairs every usage description in `bundle.sh` with its entitlement.

### His steps (the Account Holder's clicks; keys stay in his keychain and GitHub)

1. **Wait for Apple's email, then check.** At developer.apple.com/account the membership must read Active. Only the
   Account Holder can create a Developer ID certificate (Apple's page says so), and an individual is one.
2. **Make a certificate request.** Keychain Access, then Certificate Assistant, then *Request a Certificate from a
   Certificate Authority*: his email, a name such as "Cicada Developer ID", *Saved to disk*. The private key is made in
   his login keychain and never leaves it.
3. **Create the certificate.** Certificates, Identifiers & Profiles, then Certificates, then +, then **Developer ID
   Application** (not Installer: we ship no `.pkg`), upload the request, download the `.cer` and double-click it. Check
   in Terminal: `security find-identity -v -p codesigning` lists `Developer ID Application: <his legal name> (<TEAMID>)`.
   An individual's legal name is what Gatekeeper shows as the developer.
4. **Export it for CI.** Keychain Access, My Certificates, right-click the certificate, *Export* as `.p12` with a long
   password, then add two repository secrets himself and delete the file:
   ```sh
   base64 -i cicada-devid.p12 | gh secret set MACOS_CERT_P12
   gh secret set MACOS_CERT_PASSWORD        # pastes the .p12 password
   rm cicada-devid.p12
   ```
5. **Make the notary key.** App Store Connect, Users and Access, Integrations. The first time, the Account Holder presses
   *Request Access* for the API (Apple reviews it case by case, so do it early). Then Team Keys, *Generate API Key*,
   name "cicada-notary", role **Developer**. Download `AuthKey_<KEYID>.p8` (Apple: a key "can only be downloaded once"), note the
   Key ID and the Issuer ID shown above the table, then:
   ```sh
   gh secret set NOTARY_KEY_P8 < AuthKey_<KEYID>.p8      # the file as is; CI reads it as PEM
   gh secret set NOTARY_KEY_ID --body "<KEYID>"
   gh secret set NOTARY_ISSUER_ID --body "<the issuer uuid>"
   ```
   Keep the `.p8` outside every repo (`*.p8` is git-ignored in cicada-app; do the same here) and revoke the key from
   the same page if it ever leaks. If `notarytool` answers "forbidden" with Developer, regenerate with App Manager; we
   have not run it with his account yet.
6. **Set the variable last:** `gh variable set CICADA_TEAM_ID --body "<the Team ID>"`. Until all six are set a release
   run fails and says what is missing, so set them in one sitting.

An App Store Connect key cannot make this certificate: on 2026-12-10 the API answered "This operation can only be
performed by the Account Holder" to an Admin key. The request can be uploaded from any browser, a phone included.

Why an API key and not a keychain profile (`notarytool store-credentials`) or his Apple ID: a keychain profile lives in
one Mac's keychain, so CI cannot use it, and the Apple ID route needs an app-specific password of his personal account.
`notarytool` takes the key as `--key`, `--key-id`, `--issuer` (checked in its help), the key is revocable on its own, and
it carries no sign-in or two-factor prompt. For a one-off test on his Mac, `xcrun notarytool store-credentials
"cicada-notary" --key AuthKey_<KEYID>.p8 --key-id <KEYID> --issuer <ISSUER>` puts the same key in his keychain; that is
a keychain step, so only he runs it.

### What is left after the first notarized release

1. **The words that say "not notarized"**: the README, "What testers run" and "Keeping macOS permissions" above,
   `install-release.sh`'s comment, `headless.md`, and the website's download copy (a separate repo).
2. **The cask** in our own tap (step 7 of the sketch below).
3. **The headless macOS bundle** (`build-server-bundle.sh`) holds Mach-O files signed by nobody. Sign each with the same
   identity and `Cicada-helper.entitlements`, notarize a zip of the tree, keep shipping the `.tar.gz`. A standalone
   binary cannot be stapled, so Gatekeeper finds the ticket online. Prove it once on a clean Mac with
   `xattr -w com.apple.quarantine "0081;00000000;Safari;"` on the unpacked folder. It is published nowhere today.

The in-app updater checks the sha256, the Ed25519 signature, `codesign --verify --strict --deep` and who signed
(`UpdateInstaller.swift`, `AppleTeam.swift`, 2026-12-10): **an app signed by a Developer ID team takes updates only from that
team.** So once a notarized release is out, every later one must be signed by the same team: an ad hoc release, or one from a
new team after an account transfer, is refused by every installed copy and has to be downloaded by hand. Releases up to 0.8.2
are ad hoc and don't check, so they move to the first notarized one by themselves.

### What changes for a user

- **The browser download opens.** No *System Settings, Privacy & Security, Open Anyway* trip. macOS still shows its
  ordinary one-line "downloaded from the Internet, open?" prompt on the first launch of any downloaded app; that is not
  the block the testers hit today.
- **The curl line is unchanged** and keeps working.
- **Grants survive updates.** Full Disk Access, Contacts, Calendar and the rest are filed against a requirement
  anchored on Apple's chain and the Team ID, not the build's hash. **Once**, the first notarized release replaces an ad
  hoc one, so every tester re-grants one last time; say so in that release's notes.
- Notarization needs a network at submit time only. A stapled app opens offline.

### What it costs

- Nothing beyond the 99 USD membership that we know of: Apple's notarization page lists no per-submission charge, and
  the build keeps the `macos-26` runner it uses today. Each release run gets longer by the notary wait (Apple says
  "typically less than an hour"; the first submission, on 2026-12-10, took 2 h 35 min and came back with no issue).
- His time: about 20 minutes for steps 1 to 5, spread over Apple's API-access review.
- The certificate lasts years, not forever. Apple's page: software signed while the certificate was valid keeps
  running after it expires, but a new one is needed to sign the next release. Put a reminder on the date the
  certificate shows in Keychain Access.

### What can go wrong

- **A nested file is rejected** (not signed, no hardened runtime, no timestamp, built against a very old SDK). The log
  names the path. Our signer already signs every Mach-O, deepest first; a wheel's binary that appears after a
  dependency bump is the usual cause.
- **The hardened app crashes in the smoke test** ("code signature invalid", a JIT or `ctypes` failure): a missing
  entitlement. Add the one the log names, nothing more.
- **Apple's service is slow or down.** The run waits up to the timeout, then fails and can be re-run; the build is
  deterministic, so a re-run is safe.
- **`Contents/Resources/backend` is refused** as the old step 6 below warns: move it to `Contents/Frameworks/`.
- **Secrets leak into a log.** GitHub masks secrets it knows, but a base64 fragment printed by `set -x` is not
  masked: no tracing in those steps, and the keychain steps read from files, never the command line.
- **The certificate or key is lost.** Revoke at Apple, make a new one; no installed app is affected.
- **Legal name.** An individual's legal name is public in the signature and in Gatekeeper's prompt. Say so before
  enrolling a company later, which would change it.

## Adding a Developer ID and notarization later

The plan to follow is "When the Developer ID is active" above; this is the first sketch it grew from.

Without a Developer ID, builds are signed ad hoc — inside out, never with `--deep` — so the move is small:

1. **Enrol** in the Apple Developer Program (99 USD/yr; an individual can; the legal name shows as the developer).
   As Account Holder, create a **Developer ID Application** certificate; export it as a `.p12`.
2. **CI secrets:** `MACOS_CERT_P12` (base64 of the `.p12`), `MACOS_CERT_PASSWORD`, and for notarization an App Store
   Connect API key: `NOTARY_KEY_ID`, `NOTARY_ISSUER_ID`, `NOTARY_KEY_P8` (the file's text).
3. **Sign with it** (built; see "How it is built"): in `release.yml`, import the certificate into a temporary keychain (`security create-keychain`,
   `security import … -T /usr/bin/codesign`, `security set-key-partition-list`), and set
   `CICADA_SIGN_IDENTITY: "Developer ID Application: <Name> (<TEAMID>)"` on the build step. `sign-app.sh` then adds
   `--options runtime` (the hardened runtime) and `--timestamp` to every Mach-O, and `--entitlements
   scripts/release/Cicada.entitlements` to the app and the executables inside it (the interpreter, git).
4. **Entitlements** (`scripts/release/Cicada.entitlements`) start from what embedded Python needs:
   `com.apple.security.cs.allow-unsigned-executable-memory` (ctypes, onnxruntime) and
   `com.apple.security.cs.disable-library-validation` (the optional search model installs packages into
   `~/.cicada/extras`, not signed by your Team ID). Since 2026-12-10 both are in `Cicada-helper.entitlements`, and the
   app's own file holds its permissions. Remove the second if that download is ever dropped. Check them
   against the first `notarytool` log; add `com.apple.security.cs.allow-jit` only if the log asks.
5. **Notarize and staple** after signing, before zipping:
   ```sh
   ditto -c -k --keepParent Cicada.app notarize.zip
   xcrun notarytool submit notarize.zip --key AuthKey.p8 --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER_ID" --wait
   xcrun stapler staple Cicada.app
   ```
   then zip the stapled app for the release (so an offline first launch works). `notarytool log <id>` lists every file
   Apple rejected.
6. **If notarization objects to code under `Contents/Resources`,** move `backend/` to `Contents/Frameworks/` (or
   `Contents/Helpers/`) and update `CicadaRuntime.bundledBin` and the launcher target; the layout is otherwise the
   same. Python apps built with Briefcase and py2app notarize with signed code under `Resources`, so try as is first.
7. A `.dmg` (built since 0.9.2, see step 2 above) and a Homebrew cask — both only after signing,
   since Homebrew quarantines every cask download. The plan, in order (a backlog item; nothing is built until Apple
   confirms the Developer ID):
   1. **A cask in our own tap**, `Casks/cicada.rb` beside `Formula/cicada.rb` in this repo, so
      `brew install --cask rorosaga/cicada/cicada` installs the app (the formula stays the backend, CLI and MCP). It
      downloads the notarized zip the website links; a `.dmg` would be a second file to sign and adds nothing here.
      It is `version :latest` with `sha256 :no_check`: the tap is this repo's `main`, which is merged before CI has
      built the zip, so no commit on `main` can hold that release's hash. What stands in for the hash is Apple's
      signature, which Gatekeeper checks on the quarantined download. The app then updates itself.
   2. **homebrew-core and the official homebrew-cask** only once the notability bar is met. Homebrew's Package
      Acceptance Policy asks for 30 forks, 30 watchers or 75 stars; a self-submission by the repository owner asks
      for 90, 90 or 225. A repository under 30 days old is not eligible. Core also wants an immutable stable tag, and
      an official cask must pass Homebrew's Gatekeeper checks on the latest macOS (signed and notarized).
      As of 2026-12-09 the repository is public and months old, MIT licensed, with stable releases (v0.8.2), and has
      6 stars, 0 forks and 0 watchers: the signing and stable-release parts are met or planned, the notability part
      is not (about 219 stars short of the self-submission bar). Recheck the numbers and the policy page before
      submitting; our own tap needs no bar.

After that, a browser download opens without *Open Anyway*, and the curl line keeps working unchanged.
