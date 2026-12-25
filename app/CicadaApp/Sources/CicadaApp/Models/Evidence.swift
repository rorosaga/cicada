import Foundation

// MARK: - Evidence (G118 slice 1 on the wire, read back by slice 2)
//
// A claim points at the words it came from as `(episode, start, end, kind,
// hash)` — offsets into a stored document, never a copy (`EvidenceModel`,
// `api/models/schemas.py`). Slice 1 shipped the field; the app dropped it
// because `Claim.CodingKeys` never named it. These types read it back, and
// every one decodes tolerantly: an older backend, a legacy claim with no
// evidence, or a kind this build has never heard of must never blank a view
// (design §4.1, R10 — the same rule `Epistemic`/`SourceTrust` follow).

/// What kind of words a span points at. The server stores six
/// (`claims.EVIDENCE_KINDS`): `user`, `assistant`, `page`, `reasoning`,
/// `speaker` (a meeting utterance, R-N2 / G134) and `media` (a video excerpt,
/// a timed `video [m:ss]:` line, R5 D4 / G140); `derived` exists ONLY on read payloads —
/// a name match found at read, never written (R-PB9, §4.9). `unknown` is the
/// forward-compatible tail and renders like `reasoning`.
enum EvidenceKind: String, Codable, Hashable, CaseIterable {
    case user, assistant, page, reasoning, media, speaker, derived, unknown

    init(wire: String?) {
        self = EvidenceKind(rawValue: (wire ?? "").lowercased()) ?? .unknown
    }

    init(from decoder: Decoder) throws {
        self.init(wire: try? decoder.singleValueContainer().decode(String.self))
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        try c.encode(rawValue)
    }

    /// Kinds whose stored offsets index words the Reader can wash. `reasoning`
    /// is the contributor citing itself (`start == end == -1`); `derived`
    /// offsets are real but are a name match, styled bold, never washed.
    var hasOffsets: Bool {
        switch self {
        case .user, .assistant, .page, .media, .speaker: true
        case .reasoning, .derived, .unknown: false
        }
    }
}

/// One evidence entry on a claim (`EvidenceModel`). `episode` is a
/// source-document id: `ep_*` is an episode, anything else an entity page (a
/// `page` span cites the media entity, `evidence.source_path`).
struct Evidence: Codable, Hashable {
    let episode: String
    let start: Int
    let end: Int
    let kind: EvidenceKind
    let hash: String
    /// Round-4 C3 (D1) — on an `assistant` span, the model and effort of the
    /// agent turn it cites, when capture recorded them. Absent everywhere else.
    let model: String?
    let effort: String?
    /// The day the words were said, as the person counts days (ruling 34). Absent on a page span and from an older
    /// backend, where the day in the episode's id is shown.
    let day: String?

    /// A span the Reader can land on and wash. Never true for `reasoning`
    /// (design §4.10) — offsets of -1 are "no sentence", not "sentence zero".
    var isSpan: Bool { kind.hasOffsets && !episode.isEmpty && start >= 0 && end > start }

    /// `ep_*` → an episode (a conversation); anything else → a page.
    var isEpisode: Bool { episode.hasPrefix("ep_") }

    init(episode: String, start: Int, end: Int, kind: EvidenceKind, hash: String = "",
         model: String? = nil, effort: String? = nil, day: String? = nil) {
        self.episode = episode
        self.start = start
        self.end = end
        self.kind = kind
        self.hash = hash
        self.model = model
        self.effort = effort
        self.day = day
    }

    enum CodingKeys: String, CodingKey { case episode, start, end, kind, hash, model, effort, day }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        episode = try c.decodeIfPresent(String.self, forKey: .episode) ?? ""
        start = try c.decodeIfPresent(Int.self, forKey: .start) ?? -1
        end = try c.decodeIfPresent(Int.self, forKey: .end) ?? -1
        // The server's own default is `reasoning` (`EvidenceModel.kind`): an
        // entry that names no kind makes no claim about whose words these are.
        kind = try c.decodeIfPresent(EvidenceKind.self, forKey: .kind) ?? .reasoning
        hash = try c.decodeIfPresent(String.self, forKey: .hash) ?? ""
        // `try?`: a mistyped optional must never drop the whole span (C3).
        model = (try? c.decodeIfPresent(String.self, forKey: .model)) ?? nil
        effort = (try? c.decodeIfPresent(String.self, forKey: .effort)) ?? nil
        day = (try? c.decodeIfPresent(String.self, forKey: .day)) ?? nil
    }
}

// MARK: - GET /episodes/{id}/span

/// `EpisodeSpan` — the cited words with context either side, for the hover
/// preview. `stale` and `grown` are never both true (amendment A7): `grown`
/// means the conversation continued and the offsets are still exact, so it
/// highlights; `stale` never does (§4.9).
struct EpisodeSpan: Codable, Hashable {
    let episode: String
    let text: String
    let before: String
    let after: String
    let start: Int
    let end: Int
    let length: Int
    let stale: Bool
    let grown: Bool
    let kind: EvidenceKind

    /// Built client-side for one case only: a span the document no longer
    /// reaches (`/span` answers 422 once a rewrite made the text shorter than
    /// `end`) is served as a stale span with no words (R-PU25), because "the
    /// words moved" is the truth and "couldn't open" is not.
    init(episode: String, text: String = "", before: String = "", after: String = "", start: Int, end: Int,
         length: Int = 0, stale: Bool = false, grown: Bool = false, kind: EvidenceKind = .user) {
        self.episode = episode
        self.text = text
        self.before = before
        self.after = after
        self.start = start
        self.end = end
        self.length = length
        self.stale = stale
        self.grown = grown
        self.kind = kind
    }

    /// ROR-16 (G235) — the words are held back: `text`, `before` and `after` are empty.
    var held = false

    /// 2026-12-21 — who the words are from, as the whole document's header has it; nil against an older backend.
    var harness: String?
    var origin: String?
    var source: String?
    var correspondent: String?
    var turnSpeaker: String?
    /// The turn stands on the person's side, but another agent typed it: `harness` is the app that received it.
    var typedByAgent = false
    /// The day the words were said, as the answer above them counts it (`yyyy-MM-dd`); nil for a page or an older backend.
    var day: String?

    enum CodingKeys: String, CodingKey {
        case episode, text, before, after, start, end, length, stale, grown, kind, held
        case harness, origin, source, correspondent, turnSpeaker, typedByAgent, day
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        held = try c.decodeIfPresent(Bool.self, forKey: .held) ?? false
        harness = try c.decodeIfPresent(String.self, forKey: .harness)
        origin = try c.decodeIfPresent(String.self, forKey: .origin)
        source = try c.decodeIfPresent(String.self, forKey: .source)
        correspondent = try c.decodeIfPresent(String.self, forKey: .correspondent)
        turnSpeaker = try c.decodeIfPresent(String.self, forKey: .turnSpeaker)
        typedByAgent = try c.decodeIfPresent(Bool.self, forKey: .typedByAgent) ?? false
        day = try c.decodeIfPresent(String.self, forKey: .day)
        episode = try c.decodeIfPresent(String.self, forKey: .episode) ?? ""
        text = try c.decodeIfPresent(String.self, forKey: .text) ?? ""
        before = try c.decodeIfPresent(String.self, forKey: .before) ?? ""
        after = try c.decodeIfPresent(String.self, forKey: .after) ?? ""
        start = try c.decodeIfPresent(Int.self, forKey: .start) ?? 0
        end = try c.decodeIfPresent(Int.self, forKey: .end) ?? 0
        length = try c.decodeIfPresent(Int.self, forKey: .length) ?? 0
        stale = try c.decodeIfPresent(Bool.self, forKey: .stale) ?? false
        // A slice-1 backend has no `grown`; absent reads as "not grown", which
        // is exactly what that backend meant.
        grown = try c.decodeIfPresent(Bool.self, forKey: .grown) ?? false
        kind = try c.decodeIfPresent(EvidenceKind.self, forKey: .kind) ?? .user
    }
}

// MARK: - GET /episodes/{id}/text

/// One turn of a document (`EpisodeTurn`) — offsets into the evidence text,
/// never a copy. `role` is `user` | `assistant` | `page` (and `speaker` once
/// the note-taker track extends the one marker parser, R-PB3); `marker` is
/// the word as written (`nil` for a marker-less block); `ts`/`speaker` exist
/// only where the episode stores a `turns` sidecar entry — a time is never
/// inferred (§4.4).
struct EpisodeTurn: Codable, Hashable, Identifiable {
    let index: Int
    let start: Int
    let contentStart: Int
    let end: Int
    let role: String
    let marker: String?
    let speaker: String?
    let ts: String?
    /// Round-4 C4 (D1) — on an assistant turn, the model and effort capture
    /// recorded for it; nil for every other role and before D1.
    let model: String?
    let effort: String?
    /// G140 — a `media` turn's position in the video, in seconds (a timed `video [m:ss]:` line); nil otherwise.
    let t: Int?
    /// G162 — on a `media` turn only: `verbatim` (captions) or `approximate` (a model's reading, or a record that
    /// never said). Nil against an older backend and on every other role.
    let fidelity: VideoFidelity?
    /// 2026-10-20 (`turn_extras`) — reactions, a reply's target, attachments, edited, forwarded-from, code runs; nil
    /// when the turn has none and against an older backend.
    var extras: EpisodeTurnExtras? = nil
    /// A meeting speaker's line (`meeting_transcripts.speaker_display`): with it `speaker` is the name to show; the kind
    /// says what a missing name is — `group` (a track of several people) or `unknown`. Nil on every other turn and
    /// against an older backend.
    var speakerKind: String? = nil
    /// G253 — a `user:` line another agent typed: its role is `assistant`, but this conversation's own agent did not write
    /// it. `sender` is the harness that sent it, nil when no record names one. False against an older backend.
    var typedByAgent = false
    var sender: String? = nil

    var id: Int { index }

    init(index: Int, start: Int, contentStart: Int, end: Int, role: String = "user",
         marker: String? = nil, speaker: String? = nil, ts: String? = nil,
         model: String? = nil, effort: String? = nil, t: Int? = nil, fidelity: VideoFidelity? = nil,
         extras: EpisodeTurnExtras? = nil, speakerKind: String? = nil,
         typedByAgent: Bool = false, sender: String? = nil) {
        self.typedByAgent = typedByAgent
        self.sender = sender
        self.extras = extras
        self.speakerKind = speakerKind
        self.index = index
        self.start = start
        self.contentStart = contentStart
        self.end = end
        self.role = role
        self.marker = marker
        self.speaker = speaker
        self.ts = ts
        self.model = model
        self.effort = effort
        self.t = t
        self.fidelity = fidelity
    }

    enum CodingKeys: String, CodingKey {
        case index, start, contentStart, end, role, marker, speaker, ts, model, effort, t, fidelity, extras, speakerKind
        case typedByAgent, sender
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        index = try c.decodeIfPresent(Int.self, forKey: .index) ?? 0
        start = try c.decodeIfPresent(Int.self, forKey: .start) ?? 0
        contentStart = try c.decodeIfPresent(Int.self, forKey: .contentStart) ?? start
        end = try c.decodeIfPresent(Int.self, forKey: .end) ?? start
        role = try c.decodeIfPresent(String.self, forKey: .role) ?? "user"
        marker = try c.decodeIfPresent(String.self, forKey: .marker)
        speaker = try c.decodeIfPresent(String.self, forKey: .speaker)
        ts = try c.decodeIfPresent(String.self, forKey: .ts)
        model = (try? c.decodeIfPresent(String.self, forKey: .model)) ?? nil
        effort = (try? c.decodeIfPresent(String.self, forKey: .effort)) ?? nil
        t = (try? c.decodeIfPresent(Int.self, forKey: .t)) ?? nil
        fidelity = ((try? c.decodeIfPresent(String.self, forKey: .fidelity)) ?? nil).flatMap(VideoFidelity.init(rawValue:))
        extras = (try? c.decodeIfPresent(EpisodeTurnExtras.self, forKey: .extras)) ?? nil
        speakerKind = (try? c.decodeIfPresent(String.self, forKey: .speakerKind)) ?? nil
        typedByAgent = ((try? c.decodeIfPresent(Bool.self, forKey: .typedByAgent)) ?? nil) ?? false
        sender = (try? c.decodeIfPresent(String.self, forKey: .sender)) ?? nil
    }
}

/// What a meeting transcript's reader header says (`EpisodeMeeting`, from the episode's own record): the recorder's
/// summary is the turn at `summaryTurn` — drawn as the header's card, never a bubble — and the rest are the meeting's
/// facts. `voicesSplitBy`/`voices`: a tool on this Mac told the remote voices apart, so `Speaker 1`/`2` are its guess.
struct EpisodeMeeting: Codable, Hashable {
    var recorder: String? = nil
    var summaryTurn: Int? = nil
    var summaryWriter: String? = nil
    var durationS: Int? = nil
    var app: String? = nil
    var attendees: Int? = nil
    var voicesSplitBy: String? = nil
    var voices: Int? = nil

    enum CodingKeys: String, CodingKey {
        case recorder, summaryTurn, summaryWriter, durationS, app, attendees, voicesSplitBy, voices
    }

    init(recorder: String? = nil, summaryTurn: Int? = nil, summaryWriter: String? = nil, durationS: Int? = nil,
         app: String? = nil, attendees: Int? = nil, voicesSplitBy: String? = nil, voices: Int? = nil) {
        self.recorder = recorder
        self.summaryTurn = summaryTurn
        self.summaryWriter = summaryWriter
        self.durationS = durationS
        self.app = app
        self.attendees = attendees
        self.voicesSplitBy = voicesSplitBy
        self.voices = voices
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        recorder = (try? c.decodeIfPresent(String.self, forKey: .recorder)) ?? nil
        summaryTurn = (try? c.decodeIfPresent(Int.self, forKey: .summaryTurn)) ?? nil
        summaryWriter = (try? c.decodeIfPresent(String.self, forKey: .summaryWriter)) ?? nil
        durationS = (try? c.decodeIfPresent(Int.self, forKey: .durationS)) ?? nil
        app = (try? c.decodeIfPresent(String.self, forKey: .app)) ?? nil
        attendees = (try? c.decodeIfPresent(Int.self, forKey: .attendees)) ?? nil
        voicesSplitBy = (try? c.decodeIfPresent(String.self, forKey: .voicesSplitBy)) ?? nil
        voices = (try? c.decodeIfPresent(Int.self, forKey: .voices)) ?? nil
    }
}

/// One reaction on a turn (`EpisodeReaction`): `by` is a turn marker — `user` (the person), `assistant`,
/// `speaker:<label>` — `kind` one of love · like · dislike · laugh · emphasize · question · emoji · sticker.
struct EpisodeReaction: Codable, Hashable {
    let by: String
    let kind: String
    var emoji: String? = nil
}

/// A file a turn carried — kind, name, size, type. Never a path; the file itself never reaches the bank.
struct EpisodeAttachment: Codable, Hashable {
    let kind: String
    let name: String
    var size: Int? = nil
    var mime: String? = nil
    var generated: Bool = false

    init(kind: String, name: String, size: Int? = nil, mime: String? = nil, generated: Bool = false) {
        self.kind = kind
        self.name = name
        self.size = size
        self.mime = mime
        self.generated = generated
    }

    enum CodingKeys: String, CodingKey { case kind, name, size, mime, generated }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        kind = (try? c.decodeIfPresent(String.self, forKey: .kind)) ?? "file"
        name = (try? c.decodeIfPresent(String.self, forKey: .name)) ?? ""
        size = (try? c.decodeIfPresent(Int.self, forKey: .size)) ?? nil
        mime = (try? c.decodeIfPresent(String.self, forKey: .mime)) ?? nil
        generated = (try? c.decodeIfPresent(Bool.self, forKey: .generated)) ?? false
    }
}

/// What made a turn part of a conversation beside its words (`EpisodeTurnExtras`). `replyTo` is the target turn's
/// `index`; `replyElsewhere` a reply to a message this document does not hold.
struct EpisodeTurnExtras: Codable, Hashable {
    var reactions: [EpisodeReaction] = []
    var replyTo: Int? = nil
    var replyElsewhere: Bool = false
    var attachments: [EpisodeAttachment] = []
    var edited: Bool = false
    var forwardedFrom: String? = nil
    var codeRuns: Int? = nil

    init(reactions: [EpisodeReaction] = [], replyTo: Int? = nil, replyElsewhere: Bool = false,
         attachments: [EpisodeAttachment] = [], edited: Bool = false, forwardedFrom: String? = nil,
         codeRuns: Int? = nil) {
        self.reactions = reactions
        self.replyTo = replyTo
        self.replyElsewhere = replyElsewhere
        self.attachments = attachments
        self.edited = edited
        self.forwardedFrom = forwardedFrom
        self.codeRuns = codeRuns
    }

    enum CodingKeys: String, CodingKey { case reactions, replyTo, replyElsewhere, attachments, edited, forwardedFrom, codeRuns }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        reactions = (try? c.decodeIfPresent([EpisodeReaction].self, forKey: .reactions)) ?? []
        replyTo = (try? c.decodeIfPresent(Int.self, forKey: .replyTo)) ?? nil
        replyElsewhere = (try? c.decodeIfPresent(Bool.self, forKey: .replyElsewhere)) ?? false
        attachments = (try? c.decodeIfPresent([EpisodeAttachment].self, forKey: .attachments)) ?? []
        edited = (try? c.decodeIfPresent(Bool.self, forKey: .edited)) ?? false
        forwardedFrom = (try? c.decodeIfPresent(String.self, forKey: .forwardedFrom)) ?? nil
        codeRuns = (try? c.decodeIfPresent(Int.self, forKey: .codeRuns)) ?? nil
    }
}

/// A message its sender unsent (`EpisodeUnsent`): where it was — before the turn with this `index`, one past the
/// last turn's when it came last — and who sent it. Never its words.
struct EpisodeUnsent: Codable, Hashable {
    let before: Int
    let speaker: String
    var ts: String? = nil
}

/// The span the Reader lands on (`EpisodeFocus`). A stale focus carries NO
/// offsets (R-PB2) — "stale never highlights" is unrepresentable, not a
/// client convention. `derived` is a name match found at read (R-PB9).
struct EpisodeFocus: Codable, Hashable {
    let start: Int?
    let end: Int?
    let kind: EvidenceKind
    let derived: Bool
    let stale: Bool
    let grown: Bool
    /// ROR-16 — the one shape; nil against an older backend.
    let span: SourceSpan?

    init(start: Int?, end: Int?, kind: EvidenceKind = .user, derived: Bool = false,
         stale: Bool = false, grown: Bool = false, span: SourceSpan? = nil) {
        self.span = span
        self.start = start
        self.end = end
        self.kind = kind
        self.derived = derived
        self.stale = stale
        self.grown = grown
    }

    enum CodingKeys: String, CodingKey { case start, end, kind, derived, stale, grown, span }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        start = try c.decodeIfPresent(Int.self, forKey: .start)
        end = try c.decodeIfPresent(Int.self, forKey: .end)
        kind = try c.decodeIfPresent(EvidenceKind.self, forKey: .kind) ?? .user
        derived = try c.decodeIfPresent(Bool.self, forKey: .derived) ?? false
        stale = try c.decodeIfPresent(Bool.self, forKey: .stale) ?? false
        grown = try c.decodeIfPresent(Bool.self, forKey: .grown) ?? false
        span = try c.decodeIfPresent(SourceSpan.self, forKey: .span)
    }

    /// `[start, end)` when the server sent a washable pair, else nil.
    var range: Range<Int>? {
        if let span { return span.range }
        guard let start, let end, start >= 0, end > start else { return nil }
        return start..<end
    }
}

/// Round-4 C4 (D1) — the document's most recent agent turn's model and effort,
/// for the Reader's meta line. Both optional: capture may know neither.
struct EpisodeAgent: Codable, Hashable {
    let model: String?
    let effort: String?

    init(model: String? = nil, effort: String? = nil) {
        self.model = model
        self.effort = effort
    }

    enum CodingKeys: String, CodingKey { case model, effort }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        model = (try? c.decodeIfPresent(String.self, forKey: .model)) ?? nil
        effort = (try? c.decodeIfPresent(String.self, forKey: .effort)) ?? nil
    }
}

/// G162 — how a video-watch record says it was read. `basis` and `engine` are the agent's own word (R-VU2), absent
/// for a record made before Cicada asked; `fidelity` is derived on the server; `authorModel`/`authorEffort` are the
/// turn join for the `describes` claim this record backs — nil when no captured turn maps (the block then says the
/// model was not shared, never a guess). Every value decodes leniently.
struct EpisodeWatch: Codable, Hashable {
    let basis: VideoBasis?
    let engine: VideoEngine?
    let fidelity: VideoFidelity
    let authorModel: String?
    let authorEffort: String?

    init(basis: VideoBasis? = nil, engine: VideoEngine? = nil, fidelity: VideoFidelity = .approximate,
         authorModel: String? = nil, authorEffort: String? = nil) {
        self.basis = basis
        self.engine = engine
        self.fidelity = fidelity
        self.authorModel = authorModel
        self.authorEffort = authorEffort
    }

    enum CodingKeys: String, CodingKey { case basis, engine, fidelity, authorModel, authorEffort }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func word(_ key: CodingKeys) -> String? { (try? c.decodeIfPresent(String.self, forKey: key)) ?? nil }
        basis = word(.basis).flatMap(VideoBasis.init(rawValue:))
        engine = word(.engine).flatMap(VideoEngine.init(rawValue:))
        fidelity = word(.fidelity).flatMap(VideoFidelity.init(rawValue:)) ?? .approximate
        authorModel = word(.authorModel)
        authorEffort = word(.authorEffort)
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encodeIfPresent(basis?.rawValue, forKey: .basis)
        try c.encodeIfPresent(engine?.rawValue, forKey: .engine)
        try c.encode(fidelity.rawValue, forKey: .fidelity)
        try c.encodeIfPresent(authorModel, forKey: .authorModel)
        try c.encodeIfPresent(authorEffort, forKey: .authorEffort)
    }
}

/// Rulings 32, 57 — a conversation a hookless app's model relayed (the remote connector, or the desktop app's own
/// connection), until an export upgrades it: `app` is the connector catalog's id, `label` its name ("ChatGPT"), the person's own app. Both may be nil.
struct EpisodeRelay: Codable, Hashable {
    var app: String? = nil
    var label: String? = nil

    enum CodingKeys: String, CodingKey { case app, label }

    init(app: String? = nil, label: String? = nil) {
        self.app = app
        self.label = label
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        app = (try? c.decodeIfPresent(String.self, forKey: .app)) ?? nil
        label = (try? c.decodeIfPresent(String.self, forKey: .label)) ?? nil
    }
}

/// `EpisodeText` — a whole stored document for the Reader. `text` is capped
/// at 400,000 characters server-side (`truncated`, R-PB5); `length` and
/// `hash` always describe the WHOLE text. `conversationId` is the stamped
/// `session_id` or G20's `source_id`. `projectDir`/`resumable` are
/// deliberately absent — `GET /conversations/{id}` is the one place a
/// transcript is `isfile()`-d.
/// Owner 2026-11-23 — what changed in a WAITING episode since Sleep last read it (`episode_revision.since_read`):
/// `state` is "new", "updated" or "removed"; `changed` are `[start, end]` scalar offsets into the document's text;
/// `removed` the words an edit took out; `at` when it was last edited.
struct EpisodeChanges: Codable, Hashable {
    var state: String
    var changed: [[Int]] = []
    var removed: [String] = []
    var at: String? = nil

    init(state: String, changed: [[Int]] = [], removed: [String] = [], at: String? = nil) {
        self.state = state; self.changed = changed; self.removed = removed; self.at = at
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        state = (try? c.decodeIfPresent(String.self, forKey: .state)) ?? ""
        changed = (try? c.decodeIfPresent([[Int]].self, forKey: .changed)) ?? []
        removed = (try? c.decodeIfPresent([String].self, forKey: .removed)) ?? []
        at = (try? c.decodeIfPresent(String.self, forKey: .at)) ?? nil
    }
}

struct EpisodeText: Codable, Hashable {
    let episode: String
    let kind: String
    let text: String
    let length: Int
    let hash: String
    let truncated: Bool
    let title: String
    let timestamp: String?
    let harness: String?
    let origin: String?
    let conversationId: String?
    let captureKind: String?
    /// ROR-16 — what this source is (`source_spans.kind_of`); nil against an older backend, read as a conversation.
    var sourceKind: String? = nil
    let turns: [EpisodeTurn]
    let focus: EpisodeFocus?
    /// Round-4 C4 — nil against a backend before D1 and for a harness that never
    /// tells its model.
    let agent: EpisodeAgent?
    /// G162 — only on a video-watch record.
    let watch: EpisodeWatch?
    /// The episode's `source`. `page-read` is what an agent reported from a page: Cicada never had the page, so its
    /// quotes read "From the page, as <agent> read it" (G166, spec 8.5), never a bare "From the page".
    let source: String?
    /// G179: a message conversation's other side — the name its `assistant`/`speaker` turns carry ("Instinct").
    let correspondent: String?
    /// G181 phase 3 — the id of the person's device whose token posted this conversation; nil for a page and for what
    /// the server's own machine wrote.
    var device: String? = nil
    /// Ruling 32 — set while the episode is a relay no export has upgraded; nil against an older backend.
    var relay: EpisodeRelay? = nil
    /// Owner 2026-10-20 — a saved link's site key: the Reader's header wears that site's own mark, never the browser's.
    /// Nil for every other episode, for a page and from an older backend.
    var site: String? = nil
    /// 2026-10-20 — messages their senders unsent, by position; empty against an older backend.
    var unsent: [EpisodeUnsent] = []
    /// Ruling 39 — when Cicada received the episode, sent only when that is days after `timestamp` (the item's own
    /// date); nil when the two are the same day or two, for a page, for an episode from before the ruling and from an
    /// older backend.
    var receivedAt: String? = nil
    /// ROR-15 — Notes' own id for an Apple Note, so the note on screen can be drawn as Notes draws it; nil otherwise.
    var noteId: String? = nil
    /// A meeting transcript's header facts and where its summary is (`EpisodeMeeting`); nil for every other document
    /// and against an older backend.
    var meeting: EpisodeMeeting? = nil
    /// Owner 2026-11-23 — a waiting episode's state and what changed since Sleep read it; nil once read, for a page
    /// and from an older backend.
    var changes: EpisodeChanges? = nil
    /// G249 (owner 2026-11-30) — a saved link read as the post it is (`post_card.of`); nil for every other document
    /// and from an older backend, which the Reader draws as text.
    var post: EpisodePost? = nil
    /// notch_posts (2026-11-30) — when the person took the save off its site's list or out of their browser after
    /// saving it; nil while it is still saved and from a backend that does not send it.
    var unsavedAt: String? = nil

    var isPage: Bool { kind == "page" }
    var isPageRead: Bool { source == EvidenceSpeaker.pageReadSource }

    init(episode: String, kind: String = "episode", text: String, length: Int? = nil, hash: String = "",
         truncated: Bool = false, title: String = "", timestamp: String? = nil, harness: String? = nil,
         origin: String? = nil, conversationId: String? = nil, captureKind: String? = nil,
         turns: [EpisodeTurn] = [], focus: EpisodeFocus? = nil, agent: EpisodeAgent? = nil,
         watch: EpisodeWatch? = nil,
         source: String? = nil, correspondent: String? = nil) {
        self.source = source
        self.correspondent = correspondent
        self.episode = episode
        self.kind = kind
        self.text = text
        self.length = length ?? text.unicodeScalars.count
        self.hash = hash
        self.truncated = truncated
        self.title = title
        self.timestamp = timestamp
        self.harness = harness
        self.origin = origin
        self.conversationId = conversationId
        self.captureKind = captureKind
        self.turns = turns
        self.focus = focus
        self.agent = agent
        self.watch = watch
    }

    enum CodingKeys: String, CodingKey {
        case episode, kind, text, length, hash, truncated, title, timestamp, harness, origin
        case conversationId, captureKind, sourceKind, turns, focus, agent, watch, source, correspondent, device, relay, site, unsent
        case receivedAt, meeting, changes, post, unsavedAt
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        source = try? c.decodeIfPresent(String.self, forKey: .source)
        correspondent = try? c.decodeIfPresent(String.self, forKey: .correspondent)
        device = (try? c.decodeIfPresent(String.self, forKey: .device)) ?? nil
        relay = (try? c.decodeIfPresent(EpisodeRelay.self, forKey: .relay)) ?? nil
        site = (try? c.decodeIfPresent(String.self, forKey: .site)) ?? nil
        unsent = (try? c.decodeIfPresent([EpisodeUnsent].self, forKey: .unsent)) ?? []
        receivedAt = (try? c.decodeIfPresent(String.self, forKey: .receivedAt)) ?? nil
        meeting = (try? c.decodeIfPresent(EpisodeMeeting.self, forKey: .meeting)) ?? nil
        changes = (try? c.decodeIfPresent(EpisodeChanges.self, forKey: .changes)) ?? nil
        post = (try? c.decodeIfPresent(EpisodePost.self, forKey: .post)) ?? nil
        unsavedAt = (try? c.decodeIfPresent(String.self, forKey: .unsavedAt)) ?? nil
        episode = try c.decodeIfPresent(String.self, forKey: .episode) ?? ""
        kind = try c.decodeIfPresent(String.self, forKey: .kind) ?? "episode"
        text = try c.decodeIfPresent(String.self, forKey: .text) ?? ""
        length = try c.decodeIfPresent(Int.self, forKey: .length) ?? text.unicodeScalars.count
        hash = try c.decodeIfPresent(String.self, forKey: .hash) ?? ""
        truncated = try c.decodeIfPresent(Bool.self, forKey: .truncated) ?? false
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? ""
        timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp)
        harness = try c.decodeIfPresent(String.self, forKey: .harness)
        origin = try c.decodeIfPresent(String.self, forKey: .origin)
        conversationId = try c.decodeIfPresent(String.self, forKey: .conversationId)
        sourceKind = try c.decodeIfPresent(String.self, forKey: .sourceKind)
        captureKind = try c.decodeIfPresent(String.self, forKey: .captureKind)
        turns = try c.decodeIfPresent([EpisodeTurn].self, forKey: .turns) ?? []
        focus = try c.decodeIfPresent(EpisodeFocus.self, forKey: .focus)
        agent = (try? c.decodeIfPresent(EpisodeAgent.self, forKey: .agent)) ?? nil
        watch = (try? c.decodeIfPresent(EpisodeWatch.self, forKey: .watch)) ?? nil
    }
}
