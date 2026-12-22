# Capture and Sleep

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

## Where the detail is

Read the topic you are touching. A change that makes a topic file wrong updates that file; a new heading
gets its line here. A note elsewhere that quotes this file and a title means the topic file that holds it:
`grep -rn "<title>" docs/architecture/capture-and-sleep/`.

### [Capture: the hooks and what they keep](capture-and-sleep/capture-hooks.md)

Read before changing a capture hook or what a captured conversation holds.

- <a id="awake--capture"></a>[Awake — capture](capture-and-sleep/capture-hooks.md#awake--capture)

### [Capture: dates, ids and local sources](capture-and-sleep/capture-episodes.md)

Read when changing how an episode is dated, named or staged, or a source read on the Mac.


### [Capture: connected accounts, contacts and LinkedIn](capture-and-sleep/capture-connectors.md)

Read when changing a connector, the contacts book or LinkedIn connections.


### [Capture: followed accounts and ticked chats](capture-and-sleep/capture-chats.md)

Read when changing Messages, WhatsApp, Telegram or a followed account.


### [Capture: reading history, screenshots and saves](capture-and-sleep/capture-saves.md)

Read when changing history, screenshot traces or what a save keeps and when it is read.


### [Capture: from every agent](capture-and-sleep/capture-agents.md)

Read when changing what is captured from an agent or a hookless app, or its memory notes.

- <a id="an-agents-own-memory-notes-ruling-43-2026-10-27"></a>[An agent's own memory notes (ruling 43, 2026-10-27)](capture-and-sleep/capture-agents.md#an-agents-own-memory-notes-ruling-43-2026-10-27)
- <a id="capture-from-every-agent-capture-everywhere-2026-10-14"></a>[Capture from every agent (capture-everywhere, 2026-10-14)](capture-and-sleep/capture-agents.md#capture-from-every-agent-capture-everywhere-2026-10-14)

### [Capture: imports, turns and the awake read](capture-and-sleep/capture-imports.md)

Read when changing a re-import, per-turn or posted capture, or the awake read.


### [Capture: renames, books and memory from another app](capture-and-sleep/capture-books.md)

Read when changing a rename at the source, a books source or an AI app's memory export.

- <a id="a-rename-at-the-source-ror-122-ruling-69"></a>[A rename at the source (ROR-122, ruling 69)](capture-and-sleep/capture-books.md#a-rename-at-the-source-ror-122-ruling-69)
- <a id="books-a-scanned-isbn-apple-books-a-goodreads-export-g39-g233-2026-11-04"></a>[Books: a scanned ISBN, Apple Books, a Goodreads export (G39, G233, 2026-11-04)](capture-and-sleep/capture-books.md#books-a-scanned-isbn-apple-books-a-goodreads-export-g39-g233-2026-11-04)
- <a id="memory-from-another-ai-app-g254-ruling-93-owner-2026-12-01"></a>[Memory from another AI app (G254, ruling 93, owner 2026-12-01)](capture-and-sleep/capture-books.md#memory-from-another-ai-app-g254-ruling-93-owner-2026-12-01)

### [Sleep: the stages and edited conversations](capture-and-sleep/sleep-stages.md)

Read before changing a Sleep run; then the topic for the part you touch.

- <a id="sleep--5-stage-nightly-batch"></a>[Sleep — 5-stage nightly batch](capture-and-sleep/sleep-stages.md#sleep--5-stage-nightly-batch)

### [Sleep: revisions and agents' edits](capture-and-sleep/sleep-revisions.md)

Read when changing what an edit to a conversation, a file or a source does to a page.


### [Sleep: two people with one name](capture-and-sleep/sleep-same-name.md)

Read when changing how same-named people or things are told apart or joined.


### [Sleep: joining, revisiting and picking pages](capture-and-sleep/sleep-joins.md)

Read when changing when two pages or a mention and a page are joined.


### [Sleep: decay writes, synthesis and catch-up](capture-and-sleep/sleep-writes.md)

Read when changing what a night writes back, the page synthesis or a merge.


### [Sleep: the inbox, engines and the spending limit](capture-and-sleep/sleep-runs.md)

Read when changing how a run tends the inbox, picks an engine or what it may spend.


### [Sleep: offline, other plan engines and progress](capture-and-sleep/sleep-pauses.md)

Read when changing what a lost network does, the Cursor, OpenCode or Grok engines or what a run reports.


### [Sleep: sensitive text, questions and new pages](capture-and-sleep/sleep-promotion.md)

Read when changing what is held back, what Sleep asks or what gets a page.

- <a id="what-may-be-sensitive-g235-ruling-60-2026-11-04"></a>[What may be sensitive (G235, ruling 60, 2026-11-04)](capture-and-sleep/sleep-promotion.md#what-may-be-sensitive-g235-ruling-60-2026-11-04)
- <a id="what-sleep-asks-g239"></a>[What Sleep asks (G239)](capture-and-sleep/sleep-promotion.md#what-sleep-asks-g239)
- <a id="entity-promotion"></a>[Entity promotion](capture-and-sleep/sleep-promotion.md#entity-promotion)

### [Sleep: held names, one person and arrivals](capture-and-sleep/sleep-arrivals.md)

Read when changing how a new name or a new connection is matched to a person.


### [Sleep: guesses, skills and placeholder people](capture-and-sleep/sleep-skills-people.md)

Read when changing a guess, a skill page or a person known only by a relation.

- <a id="placeholder-people-2026-10-14"></a>[Placeholder people (2026-10-14)](capture-and-sleep/sleep-skills-people.md#placeholder-people-2026-10-14)

### [Sleep: page quality and fact context](capture-and-sleep/sleep-quality.md)

Read when changing what a fact keeps or how repeated facts fold.

- <a id="page-quality-2026-10-09"></a>[Page quality (2026-10-09)](capture-and-sleep/sleep-quality.md#page-quality-2026-10-09)
- <a id="facts-keep-their-context-2026-10-27"></a>[Facts keep their context (2026-10-27)](capture-and-sleep/sleep-quality.md#facts-keep-their-context-2026-10-27)

### [Sleep: pages as articles and reminders](capture-and-sleep/sleep-pages-decay.md)

Read when changing a page's prose or the prompt-hook reminder.

- <a id="pages-as-articles-g194-2026-10-09"></a>[Pages as articles (G194, 2026-10-09)](capture-and-sleep/sleep-pages-decay.md#pages-as-articles-g194-2026-10-09)
- <a id="remind-me-in-the-prompt-hook-g272-ruling-108"></a>["Remind me" in the prompt hook (G272, ruling 108)](capture-and-sleep/sleep-pages-decay.md#remind-me-in-the-prompt-hook-g272-ruling-108)

### [Sleep: decay and delete](capture-and-sleep/sleep-decay.md)

Read when changing how a fact fades or what the person's Delete removes.

- <a id="temporal-decay"></a>[Temporal decay](capture-and-sleep/sleep-decay.md#temporal-decay)
