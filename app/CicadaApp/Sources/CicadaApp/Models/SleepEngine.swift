import Foundation

/// Wire mirror of `api.models.schemas.SleepEngineCandidate` — one row of the
/// G122 Settings → Sleep picker's segmented control. Deliberately NOT a
/// reuse of `ConnectionStatus` (that model carries login/billing fields no
/// candidate needs) — a candidate only needs enough to render a segment and, once
/// selected, a model list. Since the 2026-09-28 ruling it may also carry one `usage`
/// caption source and the picker's per-model list prices (Sleep page only); both are
/// decoded leniently, so a malformed one never empties the picker. The *response's*
/// `candidates`/`preview` fields (below) need the extra decode tolerance a
/// cached-from-before-G122 payload requires.
struct SleepEngineCandidate: Codable, Identifiable, Hashable {
    let id: String
    let label: String
    let available: Bool
    let connected: Bool
    let models: [String]
    let detail: String?
    /// R-AG12 — what a tap writes when it is not the card's own id: the OpenRouter card is `byok`
    /// under the hood. Absent (an older backend, or any other card) → `nil`, and the id is the
    /// mode; read only through `EngineWrite.mode(of:)`.
    var mode: String? = nil
    /// 2026-09-28 — a plan's window state or a key card's model price; absent on an older backend.
    var usage: SleepEngineUsage? = nil
    /// Model id → list price per million tokens, a parallel map so `models` keeps its type.
    var modelPrices: [String: SleepEngineModelPrice] = [:]
    /// G49/G50 (2026-10-28) — the card says what it is, so a new engine renders without a release of its own. All
    /// absent on an older backend, where `EngineOption`'s id tables keep answering exactly as before.
    /// `"auto" | "plan" | "key" | "local"`.
    var kind: String? = nil
    /// The engine label a run on this card reports (`claude-cli`, `cursor-cli` …): a preview maps back to its card.
    var engine: String? = nil
    /// The bundled logo's name (`cursor`, `opencode`, `grok`).
    var mark: String? = nil
    /// How the engine is paid for when a metered path is possible, in words, shown before it is chosen.
    var billingNote: String? = nil
    /// A saved model the tool no longer offers, in words.
    var modelNote: String? = nil
    /// The exact command the person runs to sign in to the tool.
    var signIn: String? = nil
    /// ROR-52 — `available` is false, yet the tool's app (or an old copy of the tool) is here: "Not ready", never
    /// "Not installed". Absent on an older backend.
    var notReady: Bool = false
    /// The one line to run when that isn't a sign-in (installing the tool the app doesn't carry).
    var nextCommand: String? = nil
    /// Engine picker v2 (ruling 48 part 11) — `models` described by the backend's catalogue (`model_catalogue`): each
    /// model's family, newest first, its source and age, "New". Absent on an older backend: the list is then `models`.
    var catalogue: ModelCatalogue? = nil

    /// The command a card draws for this tool's next step: installing what's missing, else signing in.
    var stepCommand: String? { nextCommand ?? (available && !connected ? signIn : nil) }
}

/// Wire mirror of `api.models.schemas.ModelCatalogue`: one card's model list as its own harness reported it.
struct ModelCatalogue: Codable, Hashable {
    struct Model: Codable, Hashable {
        let id: String
        let source: String
        var asOf: String? = nil
        var family: String = ""
        var familyLabel: String = ""
        var firstSeen: String? = nil
        var new: Bool = false
        var resolvesTo: String? = nil
        /// Ruling 46a — how a model the tool bills outside the plan is billed (a third-party model in Cursor), said
        /// before it is chosen; nil for a model the plan covers.
        var billingNote: String? = nil

        init(id: String, source: String, asOf: String? = nil, family: String = "", familyLabel: String = "",
             firstSeen: String? = nil, new: Bool = false, resolvesTo: String? = nil, billingNote: String? = nil) {
            self.id = id
            self.source = source
            self.asOf = asOf
            self.family = family
            self.familyLabel = familyLabel
            self.firstSeen = firstSeen
            self.new = new
            self.resolvesTo = resolvesTo
            self.billingNote = billingNote
        }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = try c.decode(String.self, forKey: .id)
            source = (try? c.decodeIfPresent(String.self, forKey: .source)) ?? "harness"
            asOf = (try? c.decodeIfPresent(String.self, forKey: .asOf)) ?? nil
            family = (try? c.decodeIfPresent(String.self, forKey: .family)) ?? ""
            familyLabel = (try? c.decodeIfPresent(String.self, forKey: .familyLabel)) ?? ""
            firstSeen = (try? c.decodeIfPresent(String.self, forKey: .firstSeen)) ?? nil
            new = (try? c.decodeIfPresent(Bool.self, forKey: .new)) ?? false
            resolvesTo = (try? c.decodeIfPresent(String.self, forKey: .resolvesTo)) ?? nil
            billingNote = (try? c.decodeIfPresent(String.self, forKey: .billingNote)) ?? nil
        }
    }

    let engine: String
    var asOf: String? = nil
    let source: String
    var drift: String? = nil
    var models: [Model] = []

    init(engine: String, asOf: String? = nil, source: String, drift: String? = nil, models: [Model] = []) {
        self.engine = engine
        self.asOf = asOf
        self.source = source
        self.drift = drift
        self.models = models
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        engine = (try? c.decodeIfPresent(String.self, forKey: .engine)) ?? ""
        asOf = (try? c.decodeIfPresent(String.self, forKey: .asOf)) ?? nil
        source = (try? c.decodeIfPresent(String.self, forKey: .source)) ?? ""
        drift = (try? c.decodeIfPresent(String.self, forKey: .drift)) ?? nil
        models = (try? c.decodeIfPresent([Model].self, forKey: .models)) ?? []
    }
}

extension SleepEngineCandidate {
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        label = try c.decode(String.self, forKey: .label)
        available = try c.decode(Bool.self, forKey: .available)
        connected = try c.decode(Bool.self, forKey: .connected)
        models = try c.decode([String].self, forKey: .models)
        detail = try c.decodeIfPresent(String.self, forKey: .detail)
        mode = try c.decodeIfPresent(String.self, forKey: .mode)
        usage = (try? c.decodeIfPresent(SleepEngineUsage.self, forKey: .usage)) ?? nil
        modelPrices = ((try? c.decodeIfPresent([String: SleepEngineModelPrice].self, forKey: .modelPrices)) ?? nil) ?? [:]
        kind = (try? c.decodeIfPresent(String.self, forKey: .kind)) ?? nil
        engine = (try? c.decodeIfPresent(String.self, forKey: .engine)) ?? nil
        mark = (try? c.decodeIfPresent(String.self, forKey: .mark)) ?? nil
        billingNote = (try? c.decodeIfPresent(String.self, forKey: .billingNote)) ?? nil
        modelNote = (try? c.decodeIfPresent(String.self, forKey: .modelNote)) ?? nil
        signIn = (try? c.decodeIfPresent(String.self, forKey: .signIn)) ?? nil
        notReady = ((try? c.decodeIfPresent(Bool.self, forKey: .notReady)) ?? nil) ?? false
        nextCommand = (try? c.decodeIfPresent(String.self, forKey: .nextCommand)) ?? nil
        catalogue = (try? c.decodeIfPresent(ModelCatalogue.self, forKey: .catalogue)) ?? nil
    }
}

/// R-AG11 — one row of the API-key card's provider picker, from `GET /sleep/engine`.
/// Names and ids only: `hasKey` is presence, never a value.
struct SleepEngineProvider: Codable, Hashable, Identifiable {
    let id: String
    let label: String
    let connectionId: String
    var hasKey: Bool = false
    let defaultModel: String
    let keyUrl: String
}

/// What the NEXT cycle would actually run on, for one trigger source
/// (`manual` or `scheduled`). `engine` is an `ENGINE_LABELS` id
/// (`claude-cli|codex-cli|ollama|litellm`) — `Copy.engineLabel(_:)` turns it into the
/// word the rest of the app already uses.
struct SleepEnginePreview: Codable, Hashable {
    let engine: String
    let model: String
    let why: String
    /// Sleep page v5 — how a run on this engine is billed, from the engine id alone and never a provider name:
    /// `plan` (a plan you signed in to), `charged` (per use, on a key), `local` (this Mac) or `unknown`. A
    /// scheduled preview is never `plan` (ruling 4). `nil` on an older backend.
    var billing: String? = nil
}

/// Both previews, always both — ruling 4 (a scheduled cycle never spends
/// plan quota) is made VISIBLE here rather than hidden: `EngineChooser` renders
/// `manual` and `scheduled` side by side so a prefs-chosen "agent" that
/// silently degrades on the nightly schedule is obvious, never a surprise.
struct SleepEnginePreviews: Codable, Hashable {
    let manual: SleepEnginePreview
    let scheduled: SleepEnginePreview
}

/// Wire mirror of `SleepEngineResponse` — the full GET/PUT `/sleep/engine`
/// body. `candidates`/`preview` decode tolerantly (defaulting to `[]`/`nil`)
/// so a payload cached on disk from before this feature shipped — the Sleep
/// settings page can render from a stale local cache before the first
/// network round-trip — still decodes instead of crashing the card.
struct SleepEngineResponse: Codable, Hashable {
    /// `CICADA_LLM_MODE` in the backend's environment outranks the stored choice (`source == "env"`): a
    /// card or a menu row would write and change nothing, so every surface says so and chooses nothing.
    var isPinnedByEnvironment: Bool { source == "env" }

    let mode: String
    let model: String
    let disambiguationModel: String
    let source: String
    let candidates: [SleepEngineCandidate]
    let preview: SleepEnginePreviews?
    /// R-E13 — the Settings → Sleep "Keep going on extra usage" switch;
    /// absent on an older backend → false (off is the safe default: a Claude
    /// plan cycle stops at the included usage rather than billing past it).
    let allowOverage: Bool
    /// R-AG12 — the CARD the current choice belongs to (`openrouter` for a `byok` mode with an
    /// `openrouter/` model, else the mode). Absent or malformed on an older backend → `mode`,
    /// which is exactly what the card row highlighted before OpenRouter existed.
    let selected: String
    /// R-AG12 / R-AG14 — the key provider the chosen card reads through, when it reads through one.
    let provider: String?
    /// R-AG11 — the API-key card's provider picker; one malformed row empties the list rather
    /// than failing the whole card.
    let providers: [SleepEngineProvider]
    /// Sleep page v5 — "Leave room in my plan": the line, its choices, whether it applies to the engine a run you
    /// start would use, and which windows the last run could enforce. `nil` on an older backend.
    var reserve: SleepReserveStatus? = nil
    /// ROR-102: the spending limit, for a run you start that is charged per use. `nil` on an older backend.
    var spend: SleepSpendStatus? = nil
    /// G237: the Labs switch *Half-price Sleep*. `nil` on an older backend.
    var batchApi: SleepBatchApiStatus? = nil
    /// A run of this bank is reading on the engine it resolved at its start or Continue, which is not what the
    /// choice above resolves to now — the change applies from the next start or Continue. Absent on an older
    /// backend → false.
    var runKeepsEngine: Bool = false
    /// Ruling 36 D1: the day the one-time step kept this person's local model as their choice (Auto no longer reaches
    /// one), while it still is. Settings → Sleep says so in one line. Absent on an older backend → nil.
    var autoLocalKeptOn: String? = nil
    /// 2026-12-05 (G237): the credential the Anthropic API engine uses, the person's choice: `key` (and on an older
    /// backend) or `signin`, their own sign-in. Settings → Sleep marks the matching row as in use.
    var anthropicCredential: String = "key"

    enum CodingKeys: String, CodingKey {
        case mode, model, disambiguationModel, source, candidates, preview, allowOverage
        case selected, provider, providers, reserve, spend, batchApi, runKeepsEngine, autoLocalKeptOn, anthropicCredential
    }

    init(
        mode: String, model: String, disambiguationModel: String, source: String,
        candidates: [SleepEngineCandidate], preview: SleepEnginePreviews?,
        allowOverage: Bool = false, selected: String? = nil, provider: String? = nil,
        providers: [SleepEngineProvider] = []
    ) {
        self.mode = mode
        self.model = model
        self.disambiguationModel = disambiguationModel
        self.source = source
        self.candidates = candidates
        self.preview = preview
        self.allowOverage = allowOverage
        self.selected = selected ?? mode
        self.provider = provider
        self.providers = providers
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        mode = try c.decode(String.self, forKey: .mode)
        model = try c.decode(String.self, forKey: .model)
        disambiguationModel = try c.decode(String.self, forKey: .disambiguationModel)
        source = try c.decode(String.self, forKey: .source)
        // `decodeIfPresent` returns `[T]??` (present-but-null vs. absent) —
        // both collapse to `[]` here, and `try?` covers a malformed value.
        candidates = ((try? c.decodeIfPresent([SleepEngineCandidate].self, forKey: .candidates)) ?? nil) ?? []
        preview = (try? c.decodeIfPresent(SleepEnginePreviews.self, forKey: .preview)) ?? nil
        allowOverage = ((try? c.decodeIfPresent(Bool.self, forKey: .allowOverage)) ?? nil) ?? false
        let decodedSelected = ((try? c.decodeIfPresent(String.self, forKey: .selected)) ?? nil) ?? ""
        selected = decodedSelected.isEmpty ? mode : decodedSelected
        provider = (try? c.decodeIfPresent(String.self, forKey: .provider)) ?? nil
        providers = ((try? c.decodeIfPresent([SleepEngineProvider].self, forKey: .providers)) ?? nil) ?? []
        reserve = (try? c.decodeIfPresent(SleepReserveStatus.self, forKey: .reserve)) ?? nil
        spend = (try? c.decodeIfPresent(SleepSpendStatus.self, forKey: .spend)) ?? nil
        batchApi = (try? c.decodeIfPresent(SleepBatchApiStatus.self, forKey: .batchApi)) ?? nil
        runKeepsEngine = ((try? c.decodeIfPresent(Bool.self, forKey: .runKeepsEngine)) ?? nil) ?? false
        autoLocalKeptOn = (try? c.decodeIfPresent(String.self, forKey: .autoLocalKeptOn)) ?? nil
        anthropicCredential = ((try? c.decodeIfPresent(String.self, forKey: .anthropicCredential)) ?? nil) ?? "key"
    }
}

/// The Ollama "local" candidate's setup ladder, as a pure function of the
/// candidate the backend already probed — no view, no network of its own.
/// Mirrors the `OllamaAdapter.status()` split the backend already computes:
/// `available` = the server is reachable, `connected` = the configured
/// model is actually pulled.
enum OllamaGuideState: Equatable {
    case notInstalled
    case notRunning
    case noModel
    case ready

    static func from(candidate: SleepEngineCandidate) -> OllamaGuideState {
        guard candidate.available else { return .notInstalled }
        guard candidate.connected else { return .notRunning }
        guard !candidate.models.isEmpty else { return .noModel }
        return .ready
    }

    /// The one shell command that fixes the CURRENT state — `nil` once
    /// `.ready`, since there is nothing left to guide the reader toward.
    var command: String? {
        switch self {
        case .notInstalled: "brew install ollama"
        case .notRunning: "ollama serve"
        case .noModel: "ollama pull llama3.1"
        case .ready: nil
        }
    }
}
