import Foundation

/// G118 slice 2 — every sentence the provenance viewer says, in one place,
/// written for someone who has never heard the words "span", "episode" or
/// "hash" (the brief: plain and friendly, no jargon). Its own file rather than
/// more lines in `Copy.swift` because four round-3 tracks edit that file in
/// parallel; an `extension` here merges with none of them.
///
/// The honesty rules of design §4.9 live in these strings as much as in the
/// code: a derived match is never "You said", a stale quote never claims to
/// be where it was, and a hook-captured conversation never pretends to be the
/// whole session.
extension Copy {
    public enum Provenance {
        // MARK: The Reader (§4.4)

        public static let untitled = "Untitled conversation"
        /// G105 — the Stop hook keeps the person's turns and each final reply,
        /// never tool calls or code (`transcript_extract.py`). Said once, in
        /// the header, so the Reader never implies it shows the whole session.
        public static let captureHonesty = "Your words and each final reply. Tool calls and code aren't kept."
        public static func importedFrom(_ vendor: String) -> String { "Imported from a \(vendor) export" }

        public static let stale = "This changed after it was noted. The words may have moved."
        public static let grown = "This continued after it was noted."
        /// The chip's hover says it; opening the source says nothing (ROR-16).
        public static let inferred = "Cicada inferred this. No sentence says it in so many words."
        /// The owner's wording (2026-09-23 brief): a derived match is labelled
        /// for what it is — found by searching, not quoted by a contributor.
        public static let derived = "Found by searching for the name. This was noted before Cicada kept exact quotes."
        public static let truncated = "This is very long, so only the first part is shown."
        /// Owner 2026-11-23 — a waiting source Sleep read before, edited since: what the wash below means.
        public static func updated(parts: Int, removed: Int) -> String {
            let lead = "Changed since Sleep last read it."
            var said: [String] = []
            if parts > 0 { said.append(parts == 1 ? "The highlighted part is new" : "The \(parts) highlighted parts are new") }
            if removed > 0 { said.append(removed == 1 ? "one part was taken out" : "\(removed) parts were taken out") }
            guard let first = said.first else { return lead }
            let rest = said.dropFirst().joined(separator: ", ")
            return "\(lead) \(first)\(rest.isEmpty ? "" : "; \(rest)")."
        }
        public static func takenOut(_ words: String) -> String { "Taken out: \(words)" }
        public static func moreTakenOut(_ n: Int) -> String { "and \(n) more" }
        public static let deletedAtSource = "This was deleted where it came from."
        public static let gone = "This isn't in this bank any more."
        public static let failed = "Couldn't open this."
        public static let empty = "Nothing was captured here."
        /// What a citation says it opens (ROR-16): the source's own word, never "conversation" for a note.
        public static func showIn(_ kind: String?) -> String {
            switch kind {
            case "conversation": "Show in conversation"
            case "note": "Show in note"
            case "meeting": "Show in meeting"
            case "book": "Show in record"
            case "save": "Show what was saved"
            case "page": "Show on page"
            case "web": "Show what was looked up"
            case "video": "Show in watch record"
            default: "Show source"
            }
        }
        public static let retry = "Try again"

        public static let theAgent = "The agent"
        /// A message another agent sent into this conversation (G253): the sender by name where a record says who.
        public static func fromAgent(_ name: String?) -> String { "From \(name ?? "another agent")" }
        public static let setupMessage = "Setup message"
        public static let unlabelledMessage = "Unlabelled message"
        public static let someoneElse = "Someone else"
        /// A meeting's group track (Hex's `Them`): the call's audio, which may be several people.
        public static let othersOnTheCall = "Others on the call"
        /// The meeting header's summary line — the recorder's own, never the person's words (DR-11, DR-37).
        public static func meetingSummary(by recorder: String?) -> String {
            recorder.map { "Summary · written by \($0)" } ?? "Summary"
        }
        public static let meetingSummaryMore = "Show the whole summary"
        public static let meetingSummaryLess = "Show less"
        public static let meetingSummaryOpen = "Summary shown in full"
        public static let meetingSummaryClosed = "Summary folded"
        public static func meetingInvited(_ n: Int) -> String { n == 1 ? "1 person invited" : "\(n) people invited" }
        public static let meetingSummaryHelp = "The recorder's own summary of the meeting. Cicada reads it as the recorder's words, never yours."
        public static func meetingFacts(minutes: Int?, app: String?, attendees: Int?) -> String? {
            var parts: [String] = []
            if let minutes { parts.append(minutes >= 60 ? "\(minutes / 60) h \(minutes % 60) min" : "\(max(minutes, 1)) min") }
            if let app, !app.isEmpty { parts.append(app) }
            if let attendees, attendees > 0 { parts.append(attendees == 1 ? "1 attendee" : "\(attendees) attendees") }
            return parts.isEmpty ? nil : parts.joined(separator: " · ")
        }
        /// A tool on this Mac told the remote voices apart: its numbered voices are a model's guess, never names.
        public static func voicesSplit(by tool: String, voices: Int?) -> String {
            "Voices split on this Mac by \(tool)" + (voices.map { " (\($0) voices)" } ?? "") + ". Speaker numbers are its guess."
        }
        /// G110 gate B2 — the line Cicada writes where a long conversation's middle was not kept: its own note,
        /// never anyone's words.
        public static let notCaptured = "Not captured · Cicada's note"
        public static let fromThePage = "From the page"
        /// A quote an agent reported from a page (G166): Cicada never had the page and cannot check it, so the label
        /// says whose reading it is, by name (ruling 106: `AgentName`, "an unknown agent" when the record holds none).
        public static func fromThePageAsRead(by agent: String) -> String {
            "From the page, as \(agent) read it"
        }
        /// The Reader's line over a file's text that Claude extracted from an upload (`attachment [<name>]:`).
        public static func attached(_ fileName: String) -> String { "Attached · \(fileName)" }

        public static func turn(_ n: Int) -> String { "turn \(n)" }
        public static func turnCount(_ n: Int) -> String {
            n == 1 ? "1 turn" : "\(UsageFormat.count(n)) turns"
        }
        /// Ruling 39 — when Cicada received an item, said only when it is days after the item's own date
        /// ("3 May 2023 · added 24 Oct 2026").
        public static func added(_ day: String) -> String { "added \(day)" }
        public static let resume = "Resume"
        public static let close = "Close the conversation"
        public static let back = "Back to the previous conversation"
        public static func citedPassage(_ text: String) -> String { "Cited passage: \(text)" }
        /// The quiet marker beside a chat message that holds a cited passage (2026-10-20): one word on screen, the
        /// whole thought for VoiceOver — the span landed on, or another this conversation's citations name.
        public static let citedMarker = "Cited"
        public static let noteChecked = "Done"
        public static let noteUnchecked = "Not done"
        public static let citedHere = "Cited here"
        public static let alsoCitedHere = "Also cited here"
        public static let citedMarkerHelp = "Words from this message are cited by what Cicada noted"

        // MARK: The Reader as a column (DS-2 Task 4, R-DI6)

        public static let closeHelp = "Close (Esc)"
        /// The dotted line above the first message Sleep has not read.
        public static let newSinceRead = "New since Sleep read this"
        public static func resumeHelp(_ agent: String?) -> String { "Resume this conversation in \(agent ?? "its app")" }
        /// "Noted from this conversation (3)" — the count through `UsageFormat` (R-DI23).
        public static func noted(count: Int, kind: String?) -> String {
            let title = switch kind {
            case "page": notedFromThisPage
            case nil, "conversation": notedFromThisConversation
            case "note": "Noted from this note"
            case "meeting": "Noted from this meeting"
            default: "Noted from this"
            }
            return "\(title) (\(UsageFormat.count(count)))"
        }
        /// A rotor entry's words, composed here so no `Text(` line interpolates a count (R-DI23).
        public static func rotorPassage(_ n: Int) -> String { "Passage \(n)" }
        public static func rotorLabel(speaker: String, turn n: Int) -> String { "\(speaker), \(turn(n))" }
        /// A turn's accessibility label: who spoke, which turn, the words.
        public static func turnLabel(speaker: String, turn n: Int, text: String) -> String {
            "\(rotorLabel(speaker: speaker, turn: n)): \(text)"
        }
        // MARK: The Reader as a chat (owner, 2026-10-19)

        public static let today = "Today"
        public static let yesterday = "Yesterday"
        /// Ruling 32 — a relayed person's turn: on their side, never "You"; `app` is the person's own app.
        public static func relayedBy(_ app: String?) -> String { "Relayed by \(app ?? "an app")" }
        /// The capture line over a relayed conversation (the app is named once, on the person's first run).
        public static let relayHonesty = "Relayed by the app's model as you talked, so your side may not be word for word."
        public static let showMore = "Show more"
        public static let showLess = "Show less"
        public static let showMoreHelp = "Show the whole message"
        public static let showLessHelp = "Fold this message back"
        /// A chat message's words for VoiceOver and the rotors: who, when, what — no turn number (the layout has none).
        public static func chatRotorLabel(speaker: String, time: String?) -> String {
            [speaker, time].compactMap { $0 }.joined(separator: ", ")
        }
        public static func chatLabel(speaker: String, time: String?, text: String) -> String {
            "\(chatRotorLabel(speaker: speaker, time: time)): \(text)"
        }

        // MARK: What made it a conversation (2026-10-20): reactions, replies, attachments, edits, unsends

        public static let edited = "Edited"
        public static let chatSomeone = "Someone"
        public static let earlierMessage = "Replying to an earlier message"
        public static func replyingTo(_ who: String, excerpt: String?) -> String {
            guard let excerpt, !excerpt.isEmpty else { return "Replying to \(who)" }
            return "Replying to \(who): \u{201C}\(excerpt)\u{201D}"
        }
        public static let replyHelp = "Go to the message this replies to"
        public static func unsent(_ who: String) -> String { who == Copy.you ? "You unsent a message" : "\(who) unsent a message" }
        public static func forwardedFrom(_ who: String) -> String { "Forwarded from \(who)" }
        /// A reaction chip's hover: who reacted, and with what — "Sam reacted ❤️", "You and Sam reacted 👍".
        public static func reacted(_ who: [String], emoji: String) -> String {
            let names = who.count <= 1 ? (who.first ?? Copy.you)
                : who.dropLast().joined(separator: ", ") + " and " + (who.last ?? "")
            return "\(names) reacted \(emoji)"
        }
        public static func ranCode(_ n: Int) -> String { n == 1 ? "Ran code" : "Ran code \(n) times" }
        public static func attachmentKind(_ kind: String, generated: Bool) -> String {
            if generated { return kind == "image" ? "Generated image" : "Generated file" }
            switch kind {
            case "image": return "Image"
            case "video": return "Video"
            case "audio": return "Audio"
            case "sticker": return "Sticker"
            default: return "File"
            }
        }
        /// An attachment chip's words: its kind, then its name and size when known — "Image · photo.jpg · 1 MB".
        public static func attachment(kind: String, name: String, size: Int?, generated: Bool) -> String {
            var parts = [attachmentKind(kind, generated: generated)]
            if !name.isEmpty { parts.append(name) }
            if let size, size > 0 { parts.append(ByteCountFormatter.string(fromByteCount: Int64(size), countStyle: .file)) }
            return parts.joined(separator: " · ")
        }

        /// "Noted" row's who-line when the belief was since replaced.
        public static func notCurrent(_ label: String) -> String { "\(label) · \(noLongerCurrent)" }
        /// The header mark's hover — an id only ever in `.help` (DR-54).
        public static func episodeHelp(_ id: String) -> String { "Episode \(id)" }
    }
}

// MARK: - The evidence chip (§4.2) — Task 3

extension Copy.Provenance {
    public static let youSaid = "You said"
    /// DR-57 — a passage from a feed or a calendar: what arrived, never what the person said (⌘K, QA 2026-10-16).
    public static let fromTheFeed = "From the feed"
    public static let onYourCalendar = "On your calendar"
    public static let theAgentReplied = "The agent replied"
    public static func replied(_ agent: String) -> String { "\(agent) replied" }
    public static let inTheVideo = "In the video"
    public static let someoneElseSaid = "Someone else said"
    public static func said(_ name: String) -> String { "\(name) said" }
    public static let inferredLabel = "Inferred"
    public static let mentionedHere = "Mentioned here"
    /// Round-4 D1 — an app with no capture hook (Claude desktop, ChatGPT,
    /// Cursor) never tells Cicada its model; said in the hover, never guessed.
    public static let modelNotShared = "model not shared by this app"

    /// The two captions the brief asked for by name (2026-09-23): whether the
    /// words were QUOTED by whoever wrote the belief, or FOUND afterwards.
    public static let quotedCaption = "Quoted by the contributor"
    public static let derivedCaption = "Found by searching the conversation"

    public static let openConversation = "Open conversation"
    public static let opensTheConversation = "Opens the conversation."
    public static let previewQuote = "Preview quote"
    public static func moreEvidence(_ n: Int) -> String { "+\(UsageFormat.count(n)) more" }
    public static let fewerEvidence = "Show fewer"
    public static let previewNotFound = "Cicada couldn't find the name in this conversation."

    // MARK: Plain trust labels (§4.6) — what the `source_trust` axis MEANS,
    // not its enum name ("agent extracted" read as jargon to everyone but us).
    public static let youToldCicada = "You told Cicada"
    public static let cicadaNoticed = "Cicada noticed"
    public static let cicadaConcluded = "Cicada concluded"
    public static let fromASource = "From a source"
    public static let notRecorded = "Not recorded"
}

// MARK: - "Where this came from" on the entity card (§4.5) — Task 4

extension Copy.Provenance {
    public static let noConversations = "Recorded before Cicada kept conversation links."
    public static let noBeliefs = "No beliefs are recorded on this page yet."
    public static let unavailable = "Couldn't load where this came from."
    public static let notInBank = "No longer in this bank"
    /// G104 slice 3 — a quiet note beside a citation whose source was removed from where it came from.
    public static let sourceRemoved = "Removed from its source, kept as evidence"
    /// Ruling 97: a chat the person deleted.
    public static let sourceDeleted = "Deleted, what it taught is kept"
    /// G244 (ruling 76) — a quiet note beside a citation whose words an agent edited in their source. The words stay
    /// their speaker's; this only names the editor. The model is left out when it was not known.
    public static func correctedBy(_ harness: String, model: String? = nil) -> String {
        guard let model, !model.isEmpty else { return "Corrected by \(harness)" }
        return "Corrected by \(harness) · \(model)"
    }
    public static let staleCaption = "This conversation changed since, so the words may have moved"
    public static let inferredByCicada = "Inferred by Cicada"
    public static func showAllConversations(_ n: Int) -> String { "Show all \(UsageFormat.count(n))" }
    public static let showFewerConversations = "Show fewer"
    /// A contributor chip's hover: what "N beliefs · N edits" counts.
    public static func contributorHelp(_ name: String) -> String {
        "Beliefs on this page written by \(name), and edits \(name) made to it."
    }
    /// ROR-117 (owner 2026-11-05): the model that made a recording's words is named where a page shows who contributed;
    /// the one place a model is named as the one doing a job, because the owner asked for its name.
    public static let transcribedTheWords = "transcript"
    public static func transcribedHelp(_ name: String) -> String { "\(name) made the words of this recording." }
    /// ROR-117 / ruling 68: the model that wrote the page's summary from those words.
    public static let summarizedTheWords = "summary"
    public static func summarizedHelp(_ name: String) -> String { "\(name) wrote this page's summary from the recording's words." }
    public static let beforeProvenanceHelp = "Edits made before Cicada recorded who made them."

    public static func beliefs(_ n: Int) -> String { n == 1 ? "1 belief" : "\(UsageFormat.count(n)) beliefs" }
    public static func edits(_ n: Int) -> String { n == 1 ? "1 edit" : "\(UsageFormat.count(n)) edits" }
    public static func conversations(_ n: Int) -> String {
        n == 1 ? "1 conversation" : "\(UsageFormat.count(n)) conversations"
    }
}

// MARK: - The Reader's reverse direction (§4.4, G106 (ii)) — Task 5

extension Copy.Provenance {
    public static let notedFromThisConversation = "Noted from this conversation"
    public static let notedFromThisPage = "Noted from this page"
    public static let nothingNoted = "Nothing in memory cites this yet."
    /// R-PB10: `partial` means the server stopped at its page cap.
    public static let notedPartial = "Some pages that name this conversation aren't listed here."
    public static func alsoOn(_ names: [String]) -> String { "Also on: \(names.joined(separator: ", "))" }
    public static let nextCited = "Next cited passage"
    public static let previousCited = "Previous cited passage"
    public static func showOnGraph(_ name: String) -> String { "Show \(name) on the graph" }
    public static let noLongerCurrent = "No longer current"
}

// MARK: - Inbox and Ask (§4.7, P5) — Task 6

extension Copy.Provenance {
    public static let showInConversation = "Show in conversation"
}
