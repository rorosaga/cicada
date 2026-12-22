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


<<<<<<< HEAD
**`POST /ask` can name an open question** (2026-12-22, ruling 120, `ask_question`). With `withQuestion: true` (off by
default, so agents' replies are unchanged) the answer carries `question: {id, gaps} | null`: the inbox id of the one open
question about the same subject, chosen by `mcp_tools.questions_about`, the check behind `cicada_check_nudges(mode="ask")`,
over the query and the cited pages, and the lines of `gaps` that say the same thing (the client leaves them out while the
question shows; `gaps` itself is whole). `skipQuestions` (at most 200 ids) are the ones this conversation has shown. `null`
when nothing is about it, when `failure` is set and on any fault; the client reads the question from `GET /inbox` and answers
it at `/inbox/{id}/resolve`. No model call beyond the search model's; not counted as a fading question's offer.

**Schedule and reading options (ruling 4b, owner decision 2).** `GET/PUT /sleep/schedule` answer the schedule plus,
while it runs on its own, `warning` and `warningCode` when a scheduled run would have no engine it may use
(`ScheduleResponse`, `engine_readiness`); the PUT body is unchanged and the app never sends them back.
`GET/PUT /sleep/run-options` carry `spendLimitUsd` (ROR-102: a figure, or `null` for the person's off; 422 otherwise; `sleep_spend`), and `scheduledUsePlan` (machine-wide, on unless the person turned it off — ruling 4c,
2026-10-19; an off is stored as `false`; `null` is 422).
`POST /ask` with no engine — an API model with no key, or Auto with no plan and no local model (ruling 31: never a key
nobody chose) — answers that it has no engine, naming the pages it found, and calls nothing.
**Silence's switch (ruling 105 amended, 2026-12-21).** `GET /inbox/silence` answers `{state, waiting: {kind: n}, left: {why:
n}}`: `on`, `off`, or `held` (questions 30 days old were open before the rule arrived, so its first run waits). Counts
only. `POST /inbox/silence?on=true|false` sets it and answers the same; it settles nothing, the next Sleep does.
**The web-check sweep (ruling 27b, 2026-10-19).** `POST /inbox/web-check?dryRun=true|false[&limit=N][&includeRecent=true]`
answers counts only (dry run) or `{"status": "started"}` and runs in the background; `GET /inbox/web-check` its counts.
409 while Sleep, the tidy or another sweep runs. Not a Store domain, no ETag (`features.md`).
=======
### [Sleep runs, engines, change counts and banks](api/sleep.md)
>>>>>>> origin/dev

Read when changing what a run reports, the engine routes, or which bank a request runs in.


### [Skills, files and reminders](api/skills.md)

Read when changing skill routes, `/files` or reminders.

- <a id="reminders-g272-ruling-108"></a>[Reminders (G272, ruling 108)](api/skills.md#reminders-g272-ruling-108)

### [Speed: caching, ETags, polls and a stuck backend](api/speed.md)

Read when changing a read the app polls, caching, compression or work on the event loop.

