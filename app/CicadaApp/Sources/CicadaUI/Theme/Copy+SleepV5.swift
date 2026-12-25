import Foundation

/// Sleep page v5 (G163; TODO rulings 13, 15, 16): every string the run's new surfaces say — the sentence ladder's
/// new rungs, Pause / Continue / End this run, the strip's captions and the progress bar, Reading options, the
/// engine menu's *Keep plan free*, Details and Past nights, and the doors. Its own file for the reason
/// `Copy+HomeSleep` gives: one file per track.
///
/// Three rules hold here, each by a lint:
///  1. **Provider-neutral** (owner, 2026-09-30): no string names a provider or a model as the one doing a job. A
///     step is described ("the engine you chose"); a name appears only where it is the person's own current
///     choice, passed in as data (`SleepProviderNeutralLintTests`).
///  2. **Nothing is "read and kept"**: there is no journal (G163 SL-1), so a pause or a hard plan rejection mid-batch
///     reads that batch again, and no string says otherwise (`SleepV5RoomSentenceTests`).
///  3. **Ruling 12**: a plan's percentage, a price or a token count appears only in Details and the engine menu —
///     the reserve's figure is the one percentage here, and it is rendered only there (`PriceLintTests`).
/// Short labels join `sleepV5Labels`, which `HomeSleepCopyTests`' rules read too.
extension Copy {
    public enum SleepV5 {
        /// The Waiting list's two right-hand columns, named once.
        public static let columnOldest = "Oldest"
        /// ROR-118 round 5 - the list's last row: the older saves Sleep has not read yet, with their count in the Items column
        /// (the tooltip says the rest; ruling 80 changed its words, it used to hold what nothing read).
        public static let savesNotReadRow = "Saves not read yet"
        // MARK: Counting words

        public static func count(_ n: Int, _ locale: Locale) -> String { UsageFormat.count(n, locale: locale) }
        public static func conversations(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) \(n == 1 ? "conversation" : "conversations")"
        }
        public static func filedOf(_ filed: Int, _ frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(filed, locale)) of \(count(frozen, locale)) filed"
        }

        // MARK: The sentence ladder (lead ≤ 40, tail ≤ 80, clock-free: every time arrives as words)

        /// Onboarding UX 2026-12-03: how often a run saves is a reading option, never a new person's first sentence.
        public static let firstNightTail = "My first night. I'll read all of them."
        public static func sortingLead(_ done: Int, _ total: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Sorting \(count(done, locale)) of \(count(total, locale))."
        }
        public static let sortingTail = "Matching new names to what you have."
        public static func decidingLead(_ done: Int, _ total: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Deciding \(count(done, locale)) of \(count(total, locale))."
        }
        public static let decidingTail = "Checking pages for contradictions."
        public static let filingLead = "Filing…"
        public static func firstSaveTail(filed: Int, beliefs: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Filed the first \(count(filed, locale)). Your page has \(count(beliefs, locale)) \(beliefs == 1 ? "belief" : "beliefs") so far."
        }
        public static let pausingLead = "Pausing."
        /// Never "nothing read is lost": without a journal the part in progress is read again.
        public static let pausingTail = "Stopping at the next safe point. What is filed stays filed."
        /// T9 with nothing waiting (looks pass 2026-10-23): under "Nothing to read yet." the old tail said "Nothing's
        /// been filed in this memory yet" — the same nothing twice. This says where the first things come from.
        public static let firstRunEmptyTail = "Talk to a connected agent, or drop a file on me."
        public static let pausedLead = "Paused."
        public static func pausedByYouTail(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(filedOf(filed, frozen, locale)). The part it was reading is read again."
        }
        public static let pausedReserveLead = "Paused to leave room in your plan."
        public static func continueWhenYouLike(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Continue when you like. \(filedOf(filed, frozen, locale))."
        }
        public static func continuesAfter(_ when: String, filed: Int, frozen: Int,
                                   _ locale: Locale = .autoupdatingCurrent) -> String {
            "Continues after \(when). \(filedOf(filed, frozen, locale))."
        }
        public static func willContinueBySelf(_ when: String) -> String {
            "Will continue by itself after \(when). You said so for the runs you start."
        }
        public static let pausedPlanWindowLead = "Paused. Your plan window is full."
        public static let pausedPlanWeeklyLead = "Paused. Your plan's week is used up."
        public static let pausedOverageLead = "Paused at your plan's limit."
        /// ROR-96 — past the reset: the run still waits for the person (ruling 15), and the plan is no longer the reason.
        public static let planBackLead = "Paused. Your plan is back."
        public static func resetsContinue(_ when: String) -> String { "Resets \(when). Continue when you like." }
        public static func resetsThenContinue(_ when: String) -> String { "Resets \(when). Continue then." }
        public static let continueWhenItResets = "Continue when your plan resets."
        public static let pausedEngineLead = "Paused. The engine stopped answering."
        public static let pausedEngineFixLead = "Paused. The engine needs a look."
        /// The network left and did not come back while the run waited (2026-11-03): nothing to fix in the engine.
        /// One lead per cause, each the backend's own diagnosis in brief (#575 review).
        public static let pausedOfflineLead = "Paused. This Mac was offline."
        public static let pausedAsleepLead = "Paused. This Mac was asleep."
        public static let pausedConnectionLead = "Paused. The connection kept dropping."
        public static func pausedOfflineLead(cause: String?) -> String {
            switch cause {
            case "asleep": pausedAsleepLead
            case "connection": pausedConnectionLead
            default: pausedOfflineLead
            }
        }
        public static func continueWhenOnline(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Continue once it's online. \(filedOf(filed, frozen, locale))."
        }
        /// The same pause once the Mac is back (2026-11-30): past tense, and what happens next. Never "once it's
        /// online" while it is.
        public static func pausedWhileLead(cause: String?) -> String {
            switch cause {
            case "asleep": "Paused while this Mac slept."
            case "no_network": "Paused while this Mac was offline."
            default: pausedConnectionLead
            }
        }
        public static func backContinue(next: String?, filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            let lead = next.map { "Continue now, or it picks up at \($0)." } ?? "Continue now."
            return "\(lead) \(filedOf(filed, frozen, locale))."
        }
        public static func backGoesOn(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "It goes on by itself in a few minutes, or Continue now. \(filedOf(filed, frozen, locale))."
        }
        /// While a run waits for the network to come back, then reads that part again on its own.
        public static let waitingForNetworkLead = "Waiting for the network."
        public static func waitingForNetworkTail(_ cause: String) -> String {
            switch cause {
            case "asleep": "The Mac slept mid-read. That part is read again once it's back."
            case "no_network": "This Mac is offline. That part is read again once it's back."
            default: "The connection dropped. It tries again shortly."
            }
        }
        public static let readingStoppedLead = "Reading stopped."
        public static let readingStoppedTail = "See what needs a fix in Past sleeps, then try again."
        public static func continueToTryAgain(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Continue to try again. \(filedOf(filed, frozen, locale))."
        }
        public static func continueWhenFixed(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Continue when it is fixed. \(filedOf(filed, frozen, locale))."
        }
        // A run that makes room for an update between two steps, then goes on by itself (G294).
        public static let updateWaitingTail = "An update goes in after this step, then Sleep goes on."
        public static let updateLead = "Letting an update in."
        public static func updateTail(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Sleep goes on by itself. \(filedOf(filed, frozen, locale))."
        }
        public static let updateStoppedLead = "Stopped for an update."
        public static let keepPaused = "Keep this run paused after the update"
        /// Why a run that stopped for an update did not go on by itself; nil while it will.
        public static func updateBlocked(_ why: String?) -> String? {
            switch why {
            case nil: nil
            case "engine_changed": "What it reads with changed in between."
            case "too_late": "It waited too long to go on by itself."
            case "moved": "Sleep runs on another computer now."
            case "kept_failing": "It tried to go on three times."
            default: "It couldn't go on by itself."
            }
        }
        public static let restartLead = "Cicada restarted while reading."
        public static func restartTail(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(filedOf(filed, frozen, locale)). Continue when you like."
        }
        /// Unreachable today (a run refuses a bank switch); kept so the rung has words if it ever is.
        public static let bankSwitchedLead = "Paused. You switched memory."
        public static let bankSwitchedTail = "Continue when you switch back."
        public static func filedLead(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Filed \(conversations(n, locale))."
        }
        public static func parkedLine(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(conversations(n, locale).capitalizedFirst) could not be read. They wait at the foot of the Queue."
        }
        public static func newSinceYouStarted(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) new since you started"
        }

        // MARK: Controls

        public static let pause = "Pause"
        public static let pausing = "Pausing…"
        public static let continueRun = "Continue"
        public static let endRun = "End this run"
        public static let readingOptions = "Reading options…"
        /// The control row's third button (owner 2026-10-16); it opens the reading options sheet.
        public static let options = "Options…"
        /// ROR-118 round 4 - beside the room, "Options" with a slider mark (no ellipsis: a sheet, not a menu).
        public static let optionsShort = "Options"
        public static let optionsHelp = "How a run reads: how often it saves, and what it runs on"
        public static let seeYourPage = "See your page ›"
        public static let retry = "Retry"
        /// Why a parked conversation offers no Retry while a run reads or waits paused (the server refuses it then).
        public static let retryAfterRun = "Continue or end this run first, then Retry reads it again."
        public static let pauseHelp = "Stops at the next safe point. What is filed stays filed; the part it was reading is read again."
        public static func continueHelp(_ engine: String) -> String { "Continues this run on \(engine)." }
        public static let continueHelpGeneric = "Continues this run on the engine you chose."

        public static let endRunHelp = "Forgets this pause. Nothing waiting changes, and Read now starts a new run."
        public static let continueFailed = "Couldn't continue the run. Nothing changed."
        public static let startFailed = "Couldn't start reading. Nothing changed; try again in a moment."
        public static let engineUnread = "Couldn't read which engine is set."
        public static let engineUnsaved = "Couldn't change the engine. Nothing changed."
        public static let engineTryAgain = "Try again"
        public static let endRunFailed = "Couldn't end the run. Nothing changed."
        public static let retryFailed = "Couldn't retry. Nothing changed."
        public static let pausedAnnouncement = "Sleep paused."
        public static let continuedAnnouncement = "Sleep continued."

        // MARK: The run object and its bar (2026-11-26: one quiet object, no stepper, no legend)

        /// The run's own count on the object's trailing edge: conversations filed of the ones frozen at its start.
        public static func runCount(_ filed: Int, _ frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(filed, locale)) of \(count(frozen, locale))"
        }
        /// How long a run has read, measured and never a remaining time (G107): "45 s", "27 min", "1 h 4 min".
        public static func elapsed(ms: Int) -> String {
            let seconds = max(0, ms) / 1000
            if seconds < 60 { return "\(seconds) s" }
            let minutes = seconds / 60
            if minutes < 60 { return "\(minutes) min" }
            return minutes % 60 == 0 ? "\(minutes / 60) h" : "\(minutes / 60) h \(minutes % 60) min"
        }
        /// What the frozen stepper used to show, said once: the step a stop reached ("Stopped while sorting").
        public static func stoppedWhile(_ progressive: String?) -> String {
            progressive.map { "Stopped while \($0.lowercased())" } ?? "Stopped"
        }
        /// After a cancel: what the person should expect. No digits: the object's own count says how many.
        public static let stoppedKeepsFiled = "What is filed stays filed, the rest wait."
        /// After a run ended at a limit; the reset time is in Past sleeps.
        public static let stoppedAtLimit = "Your plan's limit was reached, the rest wait."
        /// While the last stage files: what a Pause or Cancel does now — the run object's one note and the controls'
        /// tooltip (2026-11-26; it sat under the controls, and before 2026-10-16 it was the stage caption, a third
        /// saying of "Filing"). A stop asked for
        /// now is honoured once this batch is committed (`sleep_cycle`: a cancel after writes began finishes its
        /// commit), so nothing is refused and nothing is lost.
        public static let filingWhisper = "Filing can't be interrupted. A stop waits until it's saved."
        public static let couldNotBeReadPhrase = "could not be read"
        public static func couldNotBeRead(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) \(couldNotBeReadPhrase)"
        }
        public static let oneMoreTry = "it gets one more try"
        /// After a count of conversations: "2 could not be read, they get one more try".
        public static func oneMoreTry(_ n: Int) -> String { n == 1 ? oneMoreTry : "they get one more try" }
        public static func filed(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String { "\(count(n, locale)) filed" }
        public static func readWaitingToFile(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) read, waiting to file"
        }
        public static func waiting(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String { "\(count(n, locale)) waiting" }
        public static func callsMade(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) \(n == 1 ? "call" : "calls") made"
        }
        /// The legend's lead while a run of several batches reads (2026-10-16; it was the sentence's tail, beside a
        /// second "62 of 287 filed" that the legend already said).
        public static func batchOf(_ index: Int, _ total: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Batch \(count(index, locale)) of \(count(total, locale))"
        }
        public static func batches(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) \(n == 1 ? "batch" : "batches")"
        }
        public static func pauses(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) \(n == 1 ? "pause" : "pauses")"
        }
        public static let progressLabel = "Run progress"

        // MARK: Reading options

        public static let optionsTitle = "Reading options"
        /// The sheet's one line of what will happen (2026-12-01: one line, no mechanics).
        public static func optionsIntro(waiting: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            waiting == 0 ? "Nothing is waiting." : "Reads \(conversations(waiting, locale)), oldest first."
        }
        public static let saveProgressEvery = "Save progress every"
        public static func everyN(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String { conversations(n, locale) }
        public static let runsOn = "Runs on"
        public static let continueAfterReset = "Continue by itself when my plan resets"
        public static let continueAfterResetCaption =
            "At most twice in 36 hours, never past a weekly limit."
        /// A plan whose windows Cicada can't tell apart (ruling 15 arms only a 5-hour window): the switch is shown
        /// with this caption instead, so "on" never promises a continue that can't happen.
        public static let continueAfterResetUnavailableCaption =
            "This engine doesn't say which limit it reached, so a run waits for you."
        /// Why an automatic continue did not happen (`autoContinue.blocked`), in words — `nil` for a reason that
        /// never arms at all (a person's pause, a restart, an engine failure, a scheduled run).
        public static func autoContinueBlocked(_ reason: String?) -> String? {
            switch reason {
            case "weekly": "It won't continue by itself past a weekly limit, so it waits for you."
            case "unknown_limit": "The engine didn't say which limit it reached, so it waits for you."
            case "no_reset_time": "No reset time was given, so it waits for you."
            case "used_twice": "It has continued by itself twice, so the rest waits for you."
            case "too_far": "The reset is more than 36 hours after the pause, so it waits for you."
            case "no_scheduler": "It couldn't set itself to continue, so it waits for you."
            case "off": "Continuing by itself is off, so it waits for you."
            case "bank_changed": "Another memory was open at the reset, so it waits for you."
            case "busy": "Another run was reading at the reset, so it waits for you."
            case "engine_changed": "The engine changed since it paused, so it waits for you."
            default: nil
            }
        }
        public static func scheduledReadsAll(engine: String, billing: String?) -> String {
            ["Scheduled runs read everything waiting too, on \(engine).", scheduledSpendClause(billing)]
                .compactMap { $0 }.joined(separator: " ")
        }
        /// The spend alone, for a sentence that already said "reads everything waiting" (`scheduledReadsAll`);
        /// `scheduledSpend` stands alone in the engine menu.
        public static func scheduledSpendClause(_ billing: String?) -> String? {
            switch billing {
            case "charged": "Charged per use; the spending limit is in the engine menu."
            case "local": "It stays on this Mac."
            default: nil
            }
        }
        /// Reading options' cost line (`ReadingOptionsCost`): said once, no figure (ruling 12).
        public static let chargedPerUse = "Charged per use, up to your spending limit."
        public static func scheduledOn(engine: String, charged: Bool) -> String {
            "Scheduled runs use \(engine)" + (charged ? ", charged per use." : ".")
        }
        public static let cancel = "Cancel"
        public static let optionsWriteFailed = "Couldn't save that. Nothing changed."

        // MARK: The engine menu (ruling 12's home for the reserve's figure)

        public static let keepPlanFree = "Keep plan free"
        public static let off = "Off"
        public static let spendLimit = "Stop a run at"
        public static func spendChoice(_ usd: Double) -> String {
            UsageFormat.currency(usd, whole: true)
        }
        public static let spendHelp = "Sleep runs only. A run stops here and files what it read, about one read over at most."
        public static let keyLimitTail = "Stopped at your API key's limit. Details in Past sleeps."
        public static func reserveChoice(_ pct: Int) -> String { "\(pct)% of the window" }
        public static func reserveValue(_ pct: Int, windows: [String]) -> String {
            guard !windows.isEmpty else { return "\(pct)% of each window it reports" }
            return "\(pct)% of the \(windows.joined(separator: " and the "))"
        }
        public static func reserveNotReported(_ window: String) -> String {
            "Your \(window) isn't reported by this engine, so it can't be kept free."
        }
        public static let reserveHelp =
            "Sleep stops starting new reads once a window passes this line. Reads already running finish."
        /// How a scheduled run spends (ruling 16), from `preview.scheduled.billing` — never a provider name.
        public static func scheduledSpend(_ billing: String?) -> String? {
            switch billing {
            case "charged": "It reads everything waiting and is charged per use, up to the spending limit here."
            case "local": "It reads everything waiting, on this Mac."
            default: nil
            }
        }
        public static let scheduledNeverSpendsPlans =
            "Scheduled cycles use a plan you signed in to unless you turn that off in Settings → Sleep; a cycle you "
            + "start yourself always may."

        // MARK: Details

        public static let runLiveTitle = "Reading all · in progress"
        /// The scheduled-spend note's own title — never the run's state, which the run row above already says.
        public static let scheduledRunTitle = "Started on its schedule"
        public static let runDoneTitle = "Reading all · finished"
        public static let runStoppedTitle = "Reading all · stopped"
        public static func runLiveText(filed: Int, frozen: Int, batches: Int, calls: Int?,
                                _ locale: Locale = .autoupdatingCurrent) -> String {
            var text = "\(filedOf(filed, frozen, locale)) in \(self.batches(batches, locale)) so far"
            if let calls { text += " · \(count(calls, locale)) \(calls == 1 ? "call" : "calls")" }
            return text
        }
        public static func runDoneText(filed: Int, frozen: Int, batches: Int, pauses: Int, readFor: String?,
                                pausedFor: String?, _ locale: Locale = .autoupdatingCurrent) -> String {
            var text = "\(filedOf(filed, frozen, locale)) in \(self.batches(batches, locale))"
            if pauses > 0 { text += ", \(self.pauses(pauses, locale))" }
            var times: [String] = []
            if let readFor { times.append("read for \(readFor)") }
            if let pausedFor, pauses > 0 { times.append("paused \(pausedFor)") }
            if !times.isEmpty { text += " · " + times.joined(separator: ", ") }
            return text
        }
        public static func scheduledRunNote(_ billing: String?) -> String? {
            guard billing == "charged" else { return nil }
            return "This run started on its schedule. It spends until the queue is empty or it reaches your spending limit."
        }
        public static func ownerBeliefsTitle(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Your page has \(count(n, locale)) \(n == 1 ? "belief" : "beliefs")"
        }
        /// `filed` is what the run read: a first batch that held all of it is "these N conversations", never "the first
        /// 25" of a run that read three (onboarding UX 2026-12-03).
        public static func ownerBeliefsText(atStart: Int?, afterFirstBatch: Int?, firstBatch: Int, filed: Int? = nil,
                                     _ locale: Locale = .autoupdatingCurrent) -> String? {
            var parts: [String] = []
            if let atStart { parts.append(atStart == 0 ? "It had none when the run began." : "It had \(count(atStart, locale)) when the run began.") }
            if let after = afterFirstBatch, after > (atStart ?? 0) {
                let gained = count(after - (atStart ?? 0), locale)
                if let filed, filed <= firstBatch {
                    parts.append("\(gained) came from \(filed == 1 ? "this conversation" : "these \(conversations(filed, locale))").")
                } else {
                    parts.append("\(gained) came from the first \(conversations(firstBatch, locale)).")
                }
            }
            return parts.isEmpty ? nil : parts.joined(separator: " ")
        }
        public static let ownerReadyTitle = "Your own page is ready"
        public static let ownerReadyText = "It fills as Cicada reads."
        public static func newPages(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(count(n, locale)) new \(n == 1 ? "page" : "pages")"
        }
        public static let parkedTitle = "Could not be read"
        public static func parkedText(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(conversations(n, locale).capitalizedFirst) failed twice and \(n == 1 ? "waits" : "wait") for you. Retry reads \(n == 1 ? "it" : "them") again."
        }
        public static func pausedTitle(_ reason: String) -> String {
            switch reason {
            case "user": "Paused by you"
            case "reserve": "Paused to leave room in your plan"
            case "plan_window", "plan_weekly", "overage": "Paused at your plan's limit"
            case "key_limit": "Paused at your API key's limit"
            case "spend": "Paused at your spending limit"
            case "plan_back": planBackLead
            case "engine": "Paused: the engine stopped"
            case "offline": "Paused: this Mac was offline"
            case "connection": "Paused: the connection kept dropping"
            case "restart": "Paused: Cicada restarted"
            case "update": "Paused to let an update in"
            case "bank_switched": bankSwitchedLead
            default: "Paused"
            }
        }
        public static func pausedReserveText(batch: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Batch \(count(batch, locale)) stopped starting new reads. What it had read was filed."
        }
        public static func pausedText(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(filedOf(filed, frozen, locale)). The rest wait until you continue or end this run."
        }
        public static func keepPlanFreeIs(_ value: String) -> String { "Keep plan free is \(value), set in the engine menu." }
        public static func sourceLine(filed: Int, read: Int, waiting: Int, couldNotBeRead: Int, parked: Int,
                               _ locale: Locale = .autoupdatingCurrent) -> String {
            var parts: [String] = []
            if filed > 0 { parts.append(SleepV5.filed(filed, locale)) }
            if read > 0 { parts.append("\(count(read, locale)) read") }
            if waiting > 0 { parts.append(SleepV5.waiting(waiting, locale)) }
            if couldNotBeRead + parked > 0 { parts.append(SleepV5.couldNotBeRead(couldNotBeRead + parked, locale)) }
            return parts.joined(separator: " · ")
        }
        public static func reasonWords(_ reason: String?) -> String {
            switch reason {
            case "empty_answer": "the answer came back empty"
            case "timed_out": "it took too long"
            case "unparseable": "the answer could not be understood"
            case "refused": "the engine declined it"
            default: "something went wrong"
            }
        }
        public static func queueStateWords(state: String, reason: String?, attempts: Int) -> String {
            switch state {
            case "reading": "reading"
            case "read": "read"
            case "filed": "filed"
            case "could_not_be_read": "could not be read · \(reasonWords(reason)) · \(oneMoreTry)"
            case "parked": attempts >= 2 ? "\(reasonWords(reason)) twice" : reasonWords(reason)
            default: "waiting"
            }
        }
        public static func showAll(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String { "Show all \(count(n, locale))" }

        // MARK: Past nights and the run

        public static let readingAll = "Reading all"
        public static func groupSummary(filed: Int, batches: Int, pauses: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            var parts = [conversations(filed, locale), self.batches(batches, locale)]
            if pauses > 0 { parts.append(self.pauses(pauses, locale)) }
            return parts.joined(separator: " · ")
        }
        /// A scheduled run that stood in for a time the Mac slept or was off through (owner 2026-10-19):
        /// "Missed 3:00 AM — caught up at 8:12 AM". `missed` carries its day when it is not the run's own day.
        public static func catchUpLine(missed: String, at: String, failed: Bool) -> String {
            "Missed \(missed): \(failed ? "tried" : "caught up") at \(at)"
        }
        /// G243 — why a run took a night: how long the machine slept while it read, and whether Caffeinate could help.
        public static func asleepLine(slept: String, held: Bool?, blocked: String?) -> String {
            let lead = "This Mac slept for \(slept) during this run."
            switch (held, blocked) {
            case (nil, _): return "\(lead) Caffeinate was off."
            case (_, "waits_power"?): return "\(lead) Caffeinate needed power to keep it awake."
            case (_, "cooling"?): return "\(lead) It was too hot to keep awake."
            default: return lead
            }
        }
        public static func groupTimes(readFor: String?, pausedFor: String?, parked: Int,
                               _ locale: Locale = .autoupdatingCurrent) -> String? {
            var text: [String] = []
            if let readFor {
                text.append(pausedFor.map { "Read for \(readFor), paused \($0)." } ?? "Read for \(readFor).")
            }
            if parked > 0 { text.append("\(conversations(parked, locale).capitalizedFirst) could not be read.") }
            return text.isEmpty ? nil : text.joined(separator: " ")
        }
        public static let batchesTitle = "Batches"
        public static let pagesItTouched = "Pages it touched"
        public static let whatHappened = "What happened"
        public static let took = "Took"
        public static let calls = "Calls"
        public static let window = "Window"
        public static func batchRow(_ index: Int, filed: Int, notFiled: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            var text = "Batch \(count(index, locale)) · \(self.filed(filed, locale))"
            if notFiled > 0 { text += " · \(count(notFiled, locale)) not filed" }
            return text
        }
        public static func pauseRow(from: String, to: String?, reason: String) -> String {
            let span = to.map { "Paused \(from) to \($0)" } ?? "Paused at \(from)"
            return "\(span) · \(pauseReasonWords(reason))"
        }
        public static func pauseReasonWords(_ reason: String) -> String {
            switch reason {
            case "user": "you paused it"
            case "reserve": "to leave room in your plan"
            case "plan_window", "plan_weekly", "overage": "the plan's limit"
            case "key_limit": "the API key's limit"
            case "spend": "your spending limit"
            case "engine": "the engine stopped"
            case "offline": "this Mac was offline"
            case "connection": "the connection kept dropping"
            case "restart": "Cicada restarted"
            case "update": "to let an update in"
            default: "paused"
            }
        }
        /// The Last cycle row's text under its "N new pages" title: only what the title does not already say.
        public static let ownerPageToo = "Your own page changed too."
        public static func pagesSummary(created: Int, ownerTouched: Bool?, _ locale: Locale = .autoupdatingCurrent) -> String {
            ownerTouched == true ? "\(newPages(created, locale)) and your own page." : "\(newPages(created, locale))."
        }
        /// Ruling 85a — how the run's pages were written, or `nil` when none was. Pages only saves touched go to the
        /// engine's lighter model; one that fails its check is written again by the main model, counted with it.
        public static func writerLine(light: Int, main: Int, redone: Int, _ locale: Locale = .autoupdatingCurrent) -> String? {
            guard light + main + redone > 0 else { return nil }
            let byMain = main + redone
            var line = "Pages rewritten: \(count(light, locale)) by the lighter model, \(count(byMain, locale)) by the main model"
            if redone > 0 {
                line += " (\(count(redone, locale)) of them tried on the lighter model first and redone after its check)"
            }
            return line + "."
        }
        /// The writer line's help: what decides which model writes a page.
        public static let writerHelp = "Pages only saves touched are written by the lighter model and checked; a page that loses "
            + "a fact, a link or a source on the way is written again by the main model. Every other page is the main model's."
        public static let runLoading = "Loading the run…"
        public static let runNotRecorded = "This run's detail was not recorded."
        /// A ledger stage in the page's own words; `nil` for one the page has no word for (never a guess).
        public static func stageWord(_ stage: String) -> String? {
            switch stage {
            case "extraction": "Read"
            case "disambiguation", "dedup": "Sort"
            case "conflict", "merge", "merge_light", "reconcile": "Decide"
            case "skills", "structural": "Notice"
            default: nil
            }
        }

        // MARK: Doors

        public static func consolidateAll(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            n > 0 ? "Read now: all \(count(n, locale))" : Copy.consolidateNow
        }
        public static let continueOnSleepPage = "Continue on the Sleep page…"
        public static func pausedMenuTitle(filed: Int, frozen: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Paused: \(filedOf(filed, frozen, locale))"
        }
        /// The paused header before the run's record has loaded: no count is better than a wrong one.
        public static let pausedMenuPlain = "Paused"
        /// Onboarding UX 2026-12-03: what the click reads, in words a new person has; how often it saves stays in the
        /// reading options.
        public static func readNowCaption(waiting: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            waiting == 1 ? "Reads the one waiting. Follow along on the Sleep page."
                : "Reads all \(count(waiting, locale)) waiting, oldest first. Follow along on the Sleep page."
        }
        public static let pausedDoorCaption = "A run is paused. Continue it on the Sleep page."
    }

    /// DR-59 over the v5 labels (short, plain, sentence case, priceless) — read by `HomeSleepCopyTests`' rules.
    public static let sleepV5Labels: [String] = [
        SleepV5.pause, SleepV5.pausing, SleepV5.continueRun, SleepV5.endRun, SleepV5.readingOptions, SleepV5.options, SleepV5.optionsShort,
        SleepV5.seeYourPage, SleepV5.retry, SleepV5.optionsTitle, SleepV5.saveProgressEvery,
        SleepV5.runsOn, SleepV5.continueAfterReset, SleepV5.cancel,
        SleepV5.keepPlanFree, SleepV5.off, SleepV5.runLiveTitle, SleepV5.runDoneTitle, SleepV5.runStoppedTitle,
        SleepV5.ownerReadyTitle, SleepV5.parkedTitle, SleepV5.readingAll, SleepV5.batchesTitle,
        SleepV5.pagesItTouched, SleepV5.whatHappened, SleepV5.took, SleepV5.calls, SleepV5.window,
        SleepV5.continueOnSleepPage, SleepV5.filingLead, SleepV5.pausingLead,
        SleepV5.pausedLead, SleepV5.pausedTitle("reserve"), SleepV5.pausedTitle("user"), SleepV5.spendLimit,
        SleepV5.pausedTitle("key_limit"), SleepV5.pausedTitle("spend"),
        SleepV5.pausedTitle("plan_window"), SleepV5.pausedTitle("plan_back"), SleepV5.pausedTitle("engine"), SleepV5.pausedTitle("restart"),
        SleepV5.pausedTitle("update"), SleepV5.keepPaused,
        SleepV5.pausedTitle("offline"), SleepV5.pausedTitle("connection"), SleepV5.consolidateAll(287), SleepV5.pausedMenuTitle(filed: 98, frozen: 287), SleepV5.pausedMenuPlain,
        SleepV5.scheduledRunTitle, SleepV5.retryAfterRun,
    ]

    /// Every sentence the ladder can speak with sample numbers — the neutrality, "read and kept" and length lints
    /// read this list (`SleepV5RoomSentenceTests`, `SleepProviderNeutralLintTests`).
    public static let sleepV5Sentences: [String] = [
        SleepV5.firstNightTail, SleepV5.sortingLead(31, 86), SleepV5.sortingTail,
        SleepV5.decidingLead(4, 12), SleepV5.decidingTail, SleepV5.filingLead,
        SleepV5.firstSaveTail(filed: 25, beliefs: 31), SleepV5.pausingLead, SleepV5.pausingTail, SleepV5.pausedLead,
        SleepV5.pausedByYouTail(filed: 74, frozen: 287), SleepV5.pausedReserveLead,
        SleepV5.continueWhenYouLike(filed: 98, frozen: 287), SleepV5.continuesAfter("3:40 PM", filed: 98, frozen: 287),
        SleepV5.willContinueBySelf("3:40 PM"), SleepV5.pausedPlanWindowLead, SleepV5.pausedPlanWeeklyLead,
        SleepV5.planBackLead, SleepV5.pausedOverageLead, SleepV5.resetsContinue("after 2:00 PM"), SleepV5.resetsThenContinue("Tue 2:00 PM"),
        SleepV5.continueWhenItResets, SleepV5.pausedEngineLead, SleepV5.continueToTryAgain(filed: 98, frozen: 287),
        SleepV5.pausedEngineFixLead, SleepV5.continueWhenFixed(filed: 98, frozen: 287),
        SleepV5.pausedOfflineLead, SleepV5.pausedAsleepLead, SleepV5.pausedConnectionLead,
        SleepV5.continueWhenOnline(filed: 98, frozen: 287),
        SleepV5.waitingForNetworkLead, SleepV5.waitingForNetworkTail("asleep"),
        SleepV5.waitingForNetworkTail("no_network"), SleepV5.waitingForNetworkTail("connection"),
        SleepV5.readingStoppedLead, SleepV5.readingStoppedTail,
        SleepV5.restartLead, SleepV5.restartTail(filed: 98, frozen: 287), SleepV5.bankSwitchedLead,
        SleepV5.updateWaitingTail, SleepV5.updateLead, SleepV5.updateTail(filed: 98, frozen: 287), SleepV5.updateStoppedLead,
        SleepV5.updateBlocked("engine_changed") ?? "", SleepV5.updateBlocked("too_late") ?? "", SleepV5.updateBlocked("moved") ?? "",
        SleepV5.updateBlocked("kept_failing") ?? "", SleepV5.updateBlocked("format") ?? "",
        SleepV5.bankSwitchedTail, SleepV5.filedLead(286), SleepV5.parkedLine(1),
        SleepV5.pauseHelp, SleepV5.endRunHelp, SleepV5.optionsIntro(waiting: 287),
        SleepV5.continueAfterResetCaption, SleepV5.chargedPerUse, SleepV5.scheduledOn(engine: "your key", charged: true),
        SleepV5.reserveHelp,
        SleepV5.scheduledSpend("charged") ?? "", SleepV5.scheduledSpend("local") ?? "",
        SleepV5.scheduledSpendClause("charged") ?? "", SleepV5.scheduledSpendClause("local") ?? "",
        SleepV5.scheduledNeverSpendsPlans, SleepV5.continueAfterResetUnavailableCaption, SleepV5.pausingTail,
        SleepV5.parkedText(1), SleepV5.pausedText(filed: 98, frozen: 287), SleepV5.pausedReserveText(batch: 5),
        SleepV5.scheduledRunNote("charged") ?? "", SleepV5.readNowCaption(waiting: 318),
        SleepV5.pausedDoorCaption, SleepV5.continueOnSleepPage, SleepV5.reserveNotReported("weekly window"),
        SleepV5.groupTimes(readFor: "2 h 14 m", pausedFor: "4 h 37 m", parked: 1) ?? "",
        SleepV5.ownerBeliefsText(atStart: 0, afterFirstBatch: 31, firstBatch: 25) ?? "",
        SleepV5.filingWhisper, SleepV5.batchOf(4, 12),
        SleepV5.stoppedWhile("Sorting"), SleepV5.stoppedWhile(nil), SleepV5.stoppedKeepsFiled, SleepV5.stoppedAtLimit,
    ]
}

extension String {
    /// The first letter up, the rest untouched — "1 conversation" stays "1 conversation", "one" becomes "One".
    public var capitalizedFirst: String { prefix(1).uppercased() + dropFirst() }
}
