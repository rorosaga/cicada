# API design

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

## Where the detail is

Read the topic you are touching. A change that makes a topic file wrong updates that file; a new heading
gets its line here. A note elsewhere that quotes this file and a title means the topic file that holds it:
`grep -rn "<title>" docs/architecture/api/`.

### [Pages, provenance, joins and the card](api/pages.md)

Read when changing a route that serves or edits a page, its provenance, joins or blocks.


### [Auth, request bounds and pairing](api/auth.md)

Read before adding a route: who may call it, its bounds, and how a device pairs.


### [What a paired phone may call](api/phone.md)

Read when changing a route the phone uses, its tokens or what it sends.


### [The app as a client, connections, devices and keys](api/connections.md)

Read when changing connections, device status, machine keys, agent requests or session capture.


### [Chat windows, storage, sources and saves](api/sources.md)

Read when changing a `/sources` route, a save, a list, or reading a chat app's window.


### [Sleep runs, engines, change counts and banks](api/sleep.md)

Read when changing what a run reports, the engine routes, or which bank a request runs in.


### [Skills, files and reminders](api/skills.md)

Read when changing skill routes, `/files` or reminders.

- <a id="reminders-g272-ruling-108"></a>[Reminders (G272, ruling 108)](api/skills.md#reminders-g272-ruling-108)

### [Speed: caching, ETags, polls and a stuck backend](api/speed.md)

Read when changing a read the app polls, caching, compression or work on the event loop.

