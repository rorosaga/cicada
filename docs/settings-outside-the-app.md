# Settings that live outside the app

Cicada's Settings shows good defaults and the choices that matter, in words. A few values can also be fixed by how
Cicada was set up on a machine — an environment variable the backend starts with, or a developer checkout's
`api/.env`. When one is set, the app honours it, says so in words, and links here. This page says how to change each.

Every variable below is read when the backend starts. After you change one, restart Cicada (quit and open the app; on
a server, restart its service) for it to take effect.

Where a value can be set:

- **The Mac app from a release:** the backend inherits the environment `launchd` gives it. Nothing here is set by the
  installer.
- **A developer checkout:** `api/.env` in the checkout, or the shell that starts the backend. The environment wins over
  the file.
- **A server without the app:** the systemd unit's environment, or the shell that starts it
  ([headless.md](architecture/headless.md)).

## The engine is fixed

Settings → Sleep says *"Cicada's setup on this Mac fixes the engine, so a choice here won't take effect."* when
`CICADA_LLM_MODE` is set (one of `auto`, `agent`, `codex`, `local`, `byok`). It outranks the choice made in the app and
in `cicada sleep engine`, which answer that the engine is fixed rather than change nothing silently.

To choose in the app again, remove `CICADA_LLM_MODE` from wherever it is set and restart Cicada. Cicada then uses
**Auto** unless you chose another engine: your Claude plan if you're signed in, else your ChatGPT plan, else a model
running on this Mac — never an API key you didn't choose (ruling 31 in [TODO.md](goals/TODO.md)).

## Where your memory lives is fixed

Settings → Devices says *"Cicada's setup on this Mac fixes the server, so it can't be changed here."* when
`CICADA_API_BASE` is in the app's environment. It points this Mac at a Cicada server elsewhere and wins over the choice
in Settings → Devices.

To choose in the app again (*This Mac* or *A server*), remove `CICADA_API_BASE` from the environment the app starts
with and open Cicada again. The address and device token the app saved itself are kept in `$CICADA_HOME/api_base` and
`$CICADA_HOME/device_token`; see "The Mac app as a client" in [headless.md](architecture/headless.md).

## What Cicada asks for online

Settings → Privacy & data has a switch for each thing Cicada asks a public service for on its own. A switch set in the
app holds at once, with no restart. A row that says *"Cicada's setup on this Mac keeps this off."* is held off by one of
these, set to `off`:

| Row | Variable |
|---|---|
| Lookups during Sleep | `CICADA_ALLOW_CONNECTOR_FETCH` (also stops accounts you connected from syncing on their own) |
| Cicada's own agent | `CICADA_HARNESS_AGENT` |
| Feeds and calendars | `CICADA_ALLOW_FEED_FETCH` (any value but `1`) |
| Logos and previews | `CICADA_ALLOW_LOGO_FETCH` (also stops both kinds of photo) |
| Photos of people | `CICADA_ALLOW_PERSON_PHOTO_FETCH` (also stops photos from social profiles) |
| Photos from social profiles | `CICADA_ALLOW_PERSON_PHOTO_PROXY` |

To choose in the app again, remove the variable and restart Cicada. A variable set to `on` is only the default: Off in
the app still holds. On a server without the app, these variables are the way to turn each one off.

## The usage ledger

Settings → Privacy & data turns the usage ledger on and off. The ledger records ids, counts and durations of what
Cicada did — never your words, never in a memory bank or git ([storage.md](architecture/storage.md), "Telemetry
ledger"). It is on by default and stays on this machine.

On a server without the app, set `CICADA_TELEMETRY=off` in the environment the backend starts with and restart Cicada.
While that is set, the switch in the app is off and can't be turned on; remove the variable to choose in the app.

## Cicada's own agent

Cicada can work an open question with your files, the web and your browser, as a Claude Code session on your plan
(ruling 84 in [TODO.md](goals/TODO.md)). Its switch is in the table above. `CICADA_HARNESS_SIGNED_IN=false` keeps the
agent, and stops it reading through your signed-in browser; it has no switch in the app.
