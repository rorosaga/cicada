<!-- Part of ../features.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Caffeinate, open decisions, the Chats page, the Sleep trigger and upload

**Caffeinate (G243; 2026-11-06, rebuilt 2026-11-30, ROR-161).** One switch, `keepAwake` in `/sleep/run-options` (machine-global, off by default): keep the machine that runs Sleep awake for Sleep, and only then. `keep_awake` holds a power assertion, never a system setting: `caffeinate -i -s -t <lease> -w <backend pid>`, no root. **Smart, not always:** a once-a-minute job (`keep_awake.watch`, a prefs read while the switch is off) holds only when a run is reading, when the next daily run is within 10 minutes, or when a scheduled time went by unread and the catch-up is about to run it; `sleep_cycle.run` also asks at its start and lets go in its outermost `finally`. **It cannot leak:** released on every exit path, ended with the backend process (`-w`), ended by itself after a 20-minute lease nothing renewed (`-t`), and a hold that is only waiting for a run is capped at 6 hours (a run that is reading keeps its hold for its whole run: the cap counted the wait before it too, and let go mid-run on 2026-12-14). **Power decides** (`keep_awake.decide`, from `machine_power`: `pmset -g batt`, the lid from `ioreg`, the system's thermal pressure level; all read-only): on power it holds; on battery only with the lid open, from 50% and let go below 25%, saying plugging in is recommended; lid closed on battery it does not hold (nothing without root does: a limited-power assertion is refused as not privileged on macOS 27) and says "Lid closed: needs power"; critical heat lets go. Lid closed on power it holds, verified by the owner's lid test (2026-11-30): plugged in with the lid closed and only Cicada's hold, a real Sleep run read and committed for 41 minutes with no gap; when it let go the Mac slept, and a hold taken in one of its short wakes kept it awake again. With the lid closed the session is locked and the screen dark: agents in a terminal or a browser over its debugging port work, ones that drive the screen do not. A renewal starts the new lease and waits until macOS lists its assertion before ending the old one: ending the old one first left an instant with nothing held, and the closed-lid Mac slept in it (`keep_awake._wait_asserting`). It never wakes a fully sleeping Mac at an exact time (that is `pmset schedule`, root). **Clamshell mode (owner 2026-11-30):** plugged in, lid closed, an external display on: macOS keeps the Mac fully awake, and the status adds "Lid closed, external display: fully awake" (`Power.clamshell_display`: the lid closed and `system_profiler` listing a display that is not the built-in one, read only with the lid closed). While Caffeinate holds there with the display drawn ("Graphics" in `pmset -g systemstate`) and nobody has touched the Mac for 10 minutes (`HIDIdleTime`), the watch runs `pmset displaysleepnow` once per stretch without input (`keep_awake.screen_off_if_idle`), so the monitor goes dark while the Mac stays held; never a display assertion. A switch, `keepAwakeScreenOff` on `/sleep/run-options`, on unless turned off, is the popover's second toggle. Screen-driving agents (macos-harness, screenshots) do not work while the display sleeps: the session locks with it, and the owner keeps that lock (2026-11-30), so nothing wakes the display for them; agents in a terminal or a browser over its debugging port keep working. **The manual keep-awake (owner 2026-11-30: "the same as what they normally run by hand, caffeinate -dimsu, built into Cicada and turned on from the menu bar"):** the menu bar's Caffeinate group (`KeepAwakeMenu`, in the menu's `keepAwakeItems` slot agreed with the menu redesign) has "Keep this Mac awake" ▸ Until I turn it off / For 1 hour / For 4 hours / Until tomorrow morning (08:00; today's if before 06:00), Keep the screen on (`-d -i -m -s`, the default, like `-dimsu`) or Screen can turn off (`-i -m -s`), and Turn off. While on, the item reads "Keeping this Mac awake · 3 h 12 m left", the worm carries the same mug, and on battery a line says plugging in is recommended (it still holds). The backend holds it (`keep_awake.manual_*`): its own lease beside the Sleep hold, the same 20 minutes renewed by the minute watch with no gap (#1022), `-t` never past the person's end, `-w` the backend; the choice is kept in `$CICADA_HOME/keep_awake_manual.json` (0600, outside every bank) so a restart takes it again, and a spent one is let go and removed. `POST /caffeinate/manual {for, screenOn}`, `PUT {screenOn}` (keeps the end), `DELETE`; `GET /sleep/caffeinate` lists it under `manual` and first in `lines`. On a copy these routes are local: they keep the machine they were asked on awake. A home that does not sleep by itself (a server) reports `not_needed`: the switch belongs to whichever machine is the home. **Status:** `GET /sleep/caffeinate` and `keep_awake.snapshot()` (what the Devices row reads for the home's row) answer `{on, state, level, words, until, lines}` with state `off | ready | holding | on_battery | waits_power | cooling | not_needed | unavailable`; `level` is `warn` only when Sleep cannot be kept awake as things stand. `keep_awake.events()` keeps why the hold started and ended (enums, numbers and times). **A stalled night explains itself:** a run's summary and its run ref carry `slept_ms` (how long the machine slept while the run read, from `machine_state`'s two clocks, summed over its legs) and `awake {held, blocked, released}`, and the run's card says "This Mac slept for 6 h during this run", with why Caffeinate could not help when it could not. **Heat:** with the switch on, serious or critical heat makes a run wait between batches until the machine cools, at most 15 minutes (`keep_awake.cool_down`). A copy answers `GET /sleep/caffeinate` itself as `unavailable`, "Set on the main machine": Sleep and its hold are the home's, and the Devices row shows the home's own status on its chip. **A run paused while the machine slept (2026-11-30):** a scheduled run's offline pause is replaced by the schedule as soon as the network is back, not after the six hours an engine pause waits (`sleep_paused.schedule_may_replace(network_back=)`); and with Caffeinate on, on power, with the network back, the catch-up probe goes on with it by itself after a steady settle (`sleep_catch_up.resume_owed`; the hold is wanted for it, `RESUME`). A person's run still waits for their Continue (ruling 15). **A run never starts in a wake that will not last (2026-11-30, switch on or off):** the catch-up's settle is awake time, so a machine that slept again between noticing a missed time and running it starts the settle over (`sleep_catch_up.SLEPT_IN_SETTLE_S`, by `machine_state`'s clocks); and the schedule's own timer leaves its time to the catch-up when the machine woke less than two minutes ago with nothing holding it (`keep_awake.may_start_scheduled`). A closed laptop that is not held therefore reads when it is next opened and stays awake, in minutes, instead of in slices through the night. Staying awake changes nothing about what may run (ruling 4). **In the app (owner 2026-11-30: "a coffee mug icon button that opens the feature's settings"):** the page's one mug is `CaffeinateButton(compact: true)` at the trailing edge of the main machine's chip in the Devices row (`MachineChips`): a 20 pt glyph with no fill of its own, plain when off, filled when on, with an amber dot when Sleep cannot be kept awake; it is not drawn where it does not apply (a machine that never sleeps, a copy). It opens `CaffeinatePopover()`: the switch, the backend's status line as sent, and one caption; no fold, no sheet (DR-81). Both read `CaffeinateModel.shared` (`GET /sleep/caffeinate`, fetched by the main chip when the page shows and each minute while it does, and after a write; optimistic with rollback; the button itself draws nothing until the status is known, so it cannot fetch it, #1010). The lamp popover no longer carries the switch. **The menu bar (owner 2026-11-30):** while the Mac is held (`holding` or `on_battery`, never a hold only planned), the worm carries a six-by-five pixel mug in its frame's empty bottom-left corner (`BookwormOverlays.mug`, gold around a white cup so it reads on light and dark bars, under the count pill), its hover text ends "· keeping this Mac awake for Sleep", and the menu gains the line "Keeping this Mac awake for Sleep · until it finishes" (on battery: "plugging in is recommended"). `MenuBarManager` reads the same model each minute and whenever a run starts or ends. A run's card says "This Mac slept for 6 h 12 m during this run", with why Caffeinate could not help when it could not (`RunPresentation.asleep`, from one minute asleep).

### Open decisions (G253, owner 2026-12-01)

An agent's question to the person, waiting on them for a short time. It is an inbox file of kind `decision`
(`api/services/decisions.py`), so it is answered through the inbox's one resolver; it is not one of Sleep's questions.

- **Ask.** `cicada_ask_decision(question, options?, recommend?, why?, expires_in_hours?)` on every door (stdio, the
  device door, the remote connector under `record`), or `POST /decisions` (`question`, `options`, `recommend`, `why`,
  `expiresInHours`, `asker`, `ref`) for a local script. The record keeps who asked (`asked_by`: author, session,
  harness, the connector's app) and, for a script, its `ref`. 72 hours by default, 1 hour to 14 days. The same question
  still open from the same conversation is that one. A recommendation with no list is the one option offered.
- **Where it shows.** First in `GET /inbox`, the soonest to end first (above Sleep's questions; `InboxItem.decision`
  carries `decisions.wire`); `GET /decisions` (`{open, closed}`); `cicada_check_nudges(mode="decisions")`, which also
  tells the asking conversation what became of its own. **Agent-led, on its own topic (rulings 92, 112):** one line on every
  primer's Now block counts them and says where they wait (the live count is part of the handshake's cache key), and
  `cicada_check_nudges(mode="ask")` and recall lead with the soonest one the person is talking about, never one about
  something else (`skip=true` lets it pass for the session). In the app they are cards on Home and above the Inbox's questions, and the rail's badge counts only them.
- **Answer.** `POST /inbox/{id}/resolve` with an option and/or the person's words. In the app the words are the
  person's own; from an agent (`via: agent`) they are the agent's account (`relayed_by`), never the person's verbatim.
  The record moves to `inbox/decided/<id>.md` (`outcome: answered`, `answer`), and one episode (`source: decision`,
  queued for Sleep) holds the question as the asker's turn and the answer as the person's turn or the relaying agent's.
- **Close.** An hourly job (`decisions.tend`) moves an expired one (`expired`, committed as `cicada`); the asker closes
  its own (`cicada_ask_decision(close, outcome)` by session, `POST /decisions/{id}/close` by `ref`: `went_ahead`,
  `withdrawn`, `answered_elsewhere`). Closed decisions keep their number (`next_inbox_num` reads `decided/`).
- **A question is never lost between its writer and its reader (2026-12-11, `inbox_shape`).** One asked with no options
  was saved as `required_input: text`, a word the reader refuses, so nobody saw it. The values a question may carry are the
  schema's (`InboxKind`, `RequiredInput`), and `markdown_parser` checks every inbox file it creates against them, for every
  kind and every writer: a new one that breaks them is refused. One already saved still shows (`text` reads as `freetext`,
  any other unknown word as what its options or its kind ask for) and its file is not rewritten. One that cannot be read at
  all is counted: `GET /inbox/unreadable`, a line under the Inbox's questions, `cicada inbox`; the log names it once per
  version of the file, never with its words.
### The Chats page (G253, ruling 92)

The person's chats with AI from every provider in one list (`chat_list`, `GET /chats`): Claude Code, Codex, Cursor,
Gemini CLI and Antigravity sessions, turns a hookless app relayed (claude.ai, ChatGPT, the Claude desktop app), and
ChatGPT and Claude exports — one row per conversation, its provider's mark, title, time and the first line of its
latest reply. **Chats with people (slice 3):** every Messages, WhatsApp or Telegram chat the person ticked or follows is
one row (`kind: people`, keyed by its source and conversation hash, every sitting under it), titled by the correspondent or
the group, its last message the preview, under its own **People** section below the person's AI chats (the newest six,
"Show all N" for the rest); it opens the chat's app; it can be pinned, renamed or archived, never moved to agents. The page is the second way in (ruling 92):
the decisions waiting on the person sit on top as cards; then their own chats by day (Pinned, Today, Yesterday, This
week, Earlier); agents' chats under one folded line ("Agent chats · N", `chat_marks.role`); the archived under another.
A row opens where the chat lives (`episode_copy.open_target`: a Claude Code or Codex session resumes in a terminal — `claude --resume`, `codex resume`, found by `session_stats.default_transcript_exists` from file names only — an export
opens at its provider; else the provider's app). Its menu: Pin, Rename…, Move to agent chats / my chats, Archive — the
person's marks (`chat_shelf`, `_chats.yaml`, `POST /chats/{id}`, committed as theirs) win over everything derived.
Not a Store domain: read when the page opens, kept in memory.

### 4. Manual Sleep trigger
"Run Sleep cycle now" + next-scheduled indicator. A person's trigger **drains the queue** (see Sleep — Consolidate reads
everything, TODO ruling 13); `POST /sleep/cancel` says so ("Batches already filed stay filed"), and while a drain runs the
bank-switching routes answer 409. `POST /sleep/trigger` takes an optional `{"continue": true}` (Sleep page v5).

**A new memory reads nightly (owner 2026-10-22).** A bank this install just created — the first-boot default bank (`seed_owner_if_brand_new` wrote its owner page) or `create_bank` with its owner page (never the demo) — gets `sleep_schedule.yaml` written once as `daily` 03:00 (`sleep_scheduler.seed_new_bank_schedule`, never over an existing file); a bank that already existed with no file still reads as `manual`. A scheduled run uses the plan per ruling 4c. Onboarding's Done says so ("It reads tonight at 3:00, and now for what you brought in.") and Open Cicada starts one run when something came in during setup.

**Schedule modes (G125 R6/R7).** Settings → Schedule offers four modes on `ScheduleConfig.mode`:
`manual`, `daily` (hour/minute), `interval` (`interval_hours`, 1–168, default 6), and `after_import`
— no writer hooks an import; `sleep_scheduler` installs a 5-minute `IntervalTrigger` probe that
fires `run(user_triggered=False)` only once the queue has *settled* (idle, non-empty, and the
newest unprocessed episode is ≥ `AFTER_IMPORT_SETTLE_MINUTES` (10) old — `SleepDebt` carries
`newest_unprocessed_at` so the probe and `next_run_at` share one scan). `enabled` is derived
(`mode != "manual"`) and always written on the wire so an older client still decodes; an old
`PUT {enabled,hour,minute}` with no `mode` is accepted and mapped onto `daily`/`manual`. Every
scheduled path — daily, interval, or the settle probe — passes `user_triggered=False`, so a
scheduled cycle never spends Claude or ChatGPT plan quota (the standing ruling in `TODO.md`), **and reads everything
waiting, in batches** (ruling 16: unattended, on the scheduled engine — on a key that is spend up to the person's limit, `sleep_spend`; a
paused run is left for the person to continue or end; the tail still runs over it).

**The schedule is the active bank's own (follow-ups 2026-10-19).** The jobs' triggers are built from the schedule the
bank had when they were registered (startup, a schedule save), so a bank switch has to move them: every switch route
(`POST /banks/{name}/activate`, the demo's two doors through `_activated`, a new demo) calls
`sleep_scheduler.follow_active_bank`, which re-registers from the new bank's `sleep_schedule.yaml` — a bank on `manual`
gets no job at all, one on 05:00 fires at 05:00, and switching back restores the old trigger. Because an active bank can
also change by a path that is not a route (a registry edited underneath the backend, a restore), each job carries the
schedule it was registered for (`registered`), and `_run_if_idle` / `_run_after_intake_if_settled` compare it with the
active bank's own (`trigger_key`: mode plus time or step) **before** anything else: different → re-register from the
active bank and run nothing on the old time. Two banks on the same schedule share one trigger and the fire runs the
active one. A schedule file that is there but cannot be parsed is not `manual` to this check (`read_schedule` →
`None`): the fire runs as registered and logs it once per bank, so a corrupt file never unregisters every job;
`save_schedule` writes atomically (temp file, fsync, `os.replace`), so a fire never reads one half-written. Before this, `_run_if_idle` never re-read the mode, so a bank switched to `manual` was consolidated on the
last bank's 03:00.

**A missed scheduled time catches up, once (owner 2026-10-19).** `daily` and `interval` are timers in the backend's own
process: one due while the Mac sleeps fired late on wake, past APScheduler's grace, and was dropped; one due while the Mac
is off was never seen (the next start computes the *next* time) — a laptop closed at night never ran its schedule. The
schedule's own job now keeps a minute's grace (`coalesce`, `misfire_grace_time=60`), and beside it `sleep_catch_up`
installs a 5-minute probe (first look a minute after start; `manual` and `after_import` get none). Each look reads
the **active bank's own** schedule (`load_schedule`), never the one the probe was registered with — a switch
re-registers the jobs (above), and a probe in flight across one still never catches a bank set to `manual` or
`after_import` up on another bank's time — and a demo
bank (`demo_guard.is_demo`) is never read. The probe asks for the
latest due time with nothing since — `daily`: the latest HH:MM at or before now; `interval`: the last anchor plus N
hours — and, however many were missed, runs **once**, naming the latest. "Since" is the latest of: `handled_at` (every
scheduled fire, on time or caught up, stamps it **before** reading — a fire that then finds a running cycle, a pause or a
failure has had its turn), `last_run_at` (`sleep_cycle.run` stamps every run that reads, the person's included), the
newest `runs.json` summary and the newest real `Sleep cycle` commit (the record that predates the stamps), and `since`
(when this schedule — mode and time — was first seen, so a schedule set at 14:00 never catches up that morning; on the
first start after an upgrade, the schedule file's own modification time). The stamps live machine-local in
`$CICADA_HOME/sleep/<bank>/schedule.json` (`sleep_local`, timestamps only): the schedule is a fact about this Mac's
process, the bank's history cannot say that a fire found nothing or failed, and in-memory scheduler state does not
survive a restart. **The settle:** a missed time is first noticed, then run one probe later if still missed; a gap
between probes over ten minutes is a wake or a start and the settle begins again, so it never lands on login or the
moment the lid opens. **Rails:** `user_triggered=False` (ruling 4/4b — a plan only through the person's switch, never
flipped here; with the switch off on a plan the catch-up fails as the 03:00 run does, once per missed time, never on
every wake, because the stamp precedes the read); it reads everything waiting (ruling 16, `_scheduled_drain`); never on
a running cycle (it looks again next probe, and checks again after counting the queue); a paused run gets the engine-free upkeep only, as `_run_if_idle` does; the
bank active when it fires (`bank_registry.unpin`, G183(d)); nothing readable (only parked or index-only history) runs
nothing and the time counts as handled, so a capture later that day waits for the next time as on any day. The run's
summary carries `catch_up_for` (`sleep_runs`, `SleepRunRef.catch_up_for`), which Past nights says in words (`app.md`).
**Past nights is one card per consolidation (owner 2026-10-26):** when it ran and who started it, what it included, the
engine and models, the plan usage or cost with its basis (ruling 12), how long it read and how it ended; its dropdown
lists the conversations it read, the pages it made and changed and the questions it raised and settled, each opening
where it lives (`GET /sleep/runs/{id}/items`, `GET /sleep/history/{commit}/items`; `api.md`, `app.md`).
A plan-pinned scheduled run (`CICADA_LLM_MODE=agent|codex`, one batch, no run summary) catches up the same way but its
row carries no catch-up words.
**A scheduled run the write window refused is tried again the same night (2026-11-25; amends "runs once").** The stamps
precede the read so a run that *failed after it started* is never repeated on every wake (the plan's and the person's
money; unchanged). A run refused at the write window before it read anything (`write_admission`: a writer admitted
before it still held the bank past `WAIT_MAX_S`) read nothing and spent nothing, yet both stamps said the night was
taken, so one slow write cost a whole night with nothing to say so (the 2026-11-24 03:00 run: the cron fired 2 min 36 s
late, the catch-up took it, a write held the bank, 63 conversations waited the next day). `sleep_cycle.run` now stamps
`last_run_at` only once the window is open (it did before, so a refused run counted as a run) and, for a scheduled run
that is neither upkeep nor a Continue and only on a `daily`/`interval` bank (`after_import` probes again by itself),
records the refusal in `schedule.json` (`window_refused`: the time it serves, first and last refusal, count — timestamps
only). The probe tries it again through the very gates of a catch-up (the settle, never on a running cycle, never over a
pause, `user_triggered=False`, ruling 4 untouched): at most **4 attempts** for one time (the run and three retries), the
next one **10 min, then 30 min, then 90 min** after the last refusal, and none past **6 h** from the first, so it is one
night's run and a stuck writer is never hammered. A run that opens the window clears the record (the retries end on a
run that read, which also keeps the tried-once rule for one that then failed), and so do a pause and a queue with
nothing readable. While a record stands, `GET /sleep/status` and `GET /status` serve a calm `notice` — never `error`
(2026-11-26: nothing was read, used or broken, so it is not the error state; wire in `api.md`) — from
`sleep_catch_up.refusal`: one line (`text`: "Last night's 03:00 run hasn't started yet. Next try after 03:12." while
tries remain, "Last night's 03:00 run didn't start. It runs again at 03:00." after the last) and the full sentence
(`detail`: something was still writing, nothing was read or used, try N of 4, or that it tried 4 times, will run at its
next scheduled time and can be started by hand). The app shows only the line, where the page puts its quiet notes, with
`detail` as its help and VoiceOver hint; the status chip, the worm, the run object and Getting started never read it as a
failure, and a real `error` wins. The run's own `progress` carries the full sentence; its `error` stays empty. The
record is machine-local and survives a restart, so a morning with an idle Sleep still says it. A person's own click is unchanged (`WINDOW_BUSY`, never retried
for them). `_open_window` also carries a wall-clock bound over the whole wait (`WAIT_MAX_S + WINDOW_START_SLACK_S`):
`wait_for_writers` bounds its wait only from the moment its thread runs, and a default thread pool kept busy queued it
for as long as the pool stayed busy — with the probe (APScheduler runs one at a time) held behind it. **The menu bar counts what waits for Sleep:** `GET /status` `episodes.readable`
(`sleep_debt.readable_count`) is the bookworm's badge (`app.md`).

### 5. Conversation upload
**One chat-export pipeline (Track I).** Claude, ChatGPT and Gemini exports — a whole .zip, a
folder, or one file — go through `api/routers/intake.py`: every member a parser knows (a Claude
zip's conversations, memories and projects), the known extras (`user(s).json`, feedback and
comparison files, ChatGPT's `chat.html` viewer) skipped **by name**, the vendor's `origin` stamped
on every path, per-message times kept as `turns: [{offset, ts, speaker}]` outside `content_hash`,
and re-imports updating grown threads in place (G20) without duplicating. `POST /intake/sniff`
previews and stages nothing; `POST /intake/import` stages. **A file that does not go in gets words (2026-11-06):** a
file that is cut short, a zip that is not whole and a JSON no parser knows answer `CUT_SHORT_JSON_REASON`,
`BAD_ZIP_REASON` and `UNKNOWN_JSON_REASON` — what is wrong and which file to drop (`conversations.json`, or the whole
`.zip`), never the parser's message (`Expecting value: line 1 column 1 (char 0)`; G199) — and a background write that stops
records `intake_jobs.WRITE_FAILED`, the exception's class staying in the log. The app (`IntakeFailureWords`) names every
failed file with its reason, three at most then "and N more" (a bare reason named none), and maps every transport error to
a sentence of its own. **A large export is slow, not failed:** measured on a synthetic ChatGPT-shaped file (invented
text) on a busy Mac, the time is the secret scrub (`episode_scrub`, ~0.5 s a megabyte), not the JSON parse (0.6 s for 26
MB): a 25 MB file sniffed in 7 s, a 150 MB one in 110 s, and its import took about 3.5 min — the same plan runs
twice, once to preview and once to import; the parse's peak memory was ~2.6x the file. The app's 60 s default ended the
request with "The request timed out." while the server went on and wrote every conversation (6,332 here), so
`uploadMultipart` waits up to `APIClient.uploadTimeout` (1 h, an idle timeout) and a file of 50 MB or more says so under
the wait ("A file this big takes a few minutes."). Nothing about what is imported, scrubbed or staged changed. `/conversations/upload` (deprecated,
`Deprecation: true`) and `/banks/{name}/import` are shims over it.

---

**Closed beliefs (G118/G93, 2026-10-07).** The timeline and belief chips share
`Claim.isValid`: a close date or successor means history, including a legacy
successor-only claim with no close date. Search preserves these markers and
renders a closed event with its day/state as a past event or earlier state,
using the existing row layout (DR-48) and date formatting (DR-58).

Swift claim validity uses the same machine-local day as backend claim writers:
future starts and elapsed stated ends are excluded, end dates are inclusive,
and `due` objects supply an end while milestone targets never do. `expectedEnd`
is decoded from the existing wire field. The Find palette uses this local-day
convention for its future-start label too (DR-48, DR-58).
