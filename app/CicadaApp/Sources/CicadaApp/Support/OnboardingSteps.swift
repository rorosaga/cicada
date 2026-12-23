import Foundation
import CicadaUI

// Onboarding v2 (G217, G92, ruling 36; 2026-10-22) — what each working step shows, decided purely so the views are
// renderers and the rules are tested without a window (`OnboardingStepsTests`).

// MARK: Intelligence

/// Step 2's headline (ruling 36 D1): a signed-in plan pre-selected and said in words with what runs; a chosen engine by
/// its own words; or nothing yet, which shows the plans and the keys side by side as equal options.
enum IntelligenceStepState: Equatable {
    /// The person's plan reads, said once (ruling 39, 2026-10-24: "avoid repetition"): the plan by name ("Using your
    /// Claude plan") and the harness Cicada runs on its limits ("Cicada runs your own Claude Code.").
    case plan(line: String, runs: String, mark: String)
    /// Something else reads (a key the person chose, a stored non-Auto choice): `EngineHeadline`'s own words.
    case chosen(title: String, line: String, mark: String)
    /// No engine can read yet.
    case nothing

    /// The keys onboarding offers (the person's likely providers, one router); every other key waits in Settings →
    /// Sleep, one link away, so the step stays a choice rather than a catalogue.
    static let featuredKeys: Set<String> = ["byok-anthropic", "byok-openai", "byok-gemini", "byok-openrouter"]

    static func of(_ response: SleepEngineResponse?) -> IntelligenceStepState {
        guard let response else { return .nothing }
        let headline = EngineHeadline.of(response)
        if headline.needsSignIn { return .nothing }
        if headline.isAuto, let engine = response.preview?.manual.engine, ScheduleHonesty.planEngines.contains(engine) {
            return plan(response, card: engine == "claude-cli" ? "agent" : "codex")
        }
        // A plan chosen outright (or fixed by the environment) reads the same way: it is still the person's plan.
        if ["agent", "codex"].contains(response.selected) { return plan(response, card: response.selected) }
        return .chosen(title: headline.title, line: headline.line, mark: EngineStepMark.logo(headline.mark))
    }

    private static func plan(_ response: SleepEngineResponse, card: String) -> IntelligenceStepState {
        let claude = card == "agent"
        let label = response.candidates.first { $0.id == card }?.label
            ?? Copy.engineLabel(claude ? "claude-cli" : "codex-cli")
        return .plan(line: Copy.intelUsing(label), runs: Copy.intelRuns(claude ? "Claude Code" : "Codex"),
                     mark: claude ? "claude" : "openai")
    }
}

/// `EngineHeadline.mark` names an engine card; the logo set names the umbrella.
enum EngineStepMark {
    static func logo(_ card: String) -> String {
        switch card {
        case "agent": "claude"
        case "codex": "openai"
        case "openrouter": "openrouter"
        default: card
        }
    }
}

// MARK: Agents

/// What one agent's row offers, in the order Settings' own steps would (`AgentQuickSetup.actions`, `AgentSteps`).
enum AgentRowAction: Equatable {
    /// Already calling Cicada.
    case none
    /// Connect for me: the wire's commands plus Remembers automatically's (R-OB12), shown before the click that runs
    /// them (spec decision 14).
    case connect([AgentWiringStep])
    /// The Claude app: the config merge Settings' *Set up Claude* runs.
    case setUpClaude
    /// Cursor: the app's own catalog link.
    case openCursor
    /// Anything else: the setup prompt the agent carries out itself.
    case copy(String)
    /// Its setup has not arrived yet.
    case preparing
}

/// One product found on this Mac (Claude Code, the Claude app, Codex …): what Settings would offer it.
struct AgentStepRow: Identifiable, Equatable {
    let entry: AgentCatalogEntry
    let connected: Bool
    let action: AgentRowAction
    /// The product's name as its umbrella lists it ("Claude Code", "Claude Desktop"), else the catalog's.
    var name: String
    /// Seen only through the remote connector (claude.ai with no Claude Desktop on this Mac): named by the way's
    /// `remoteLabel`, never after the Mac app (ruling 39).
    var viaRemote = false
    var id: String { entry.id }

    init(entry: AgentCatalogEntry, connected: Bool, action: AgentRowAction, name: String? = nil, viaRemote: Bool = false) {
        self.entry = entry; self.connected = connected; self.action = action; self.name = name ?? entry.name
        self.viaRemote = viaRemote
    }
}

enum AgentStepRows {
    /// The agents found on this machine — the backend's wiring says a harness is installed (config detection), the
    /// Claude app is on this Mac, or `/agents/live` already saw it call — in catalog order. Cloud agents and "another
    /// agent" are not rows here: the step's own two rows below the list cover them.
    static func rows(wiring: AgentWiringResponse?, live: [String: AgentLiveRow], setups: [String: AgentSetupPrompt],
                     claudeAppInstalled: Bool) -> [AgentStepRow] {
        AgentCatalog.all.compactMap { entry -> AgentStepRow? in
            let row = wiring?.agents.first { $0.id == entry.id }
            let connected = live[entry.id]?.connected == true
            switch entry.kind {
            case .remote, .anyAgent: return nil
            case .claude:
                guard claudeAppInstalled || connected else { return nil }
                return AgentStepRow(entry: entry, connected: connected, action: connected ? .none : .setUpClaude,
                                    viaRemote: !claudeAppInstalled)
            case .prompt, .deeplink:
                guard row?.installed == true || connected else { return nil }
                return AgentStepRow(entry: entry, connected: connected,
                                    action: connected ? .none : action(for: entry, wiring: row, setups: setups))
            }
        }
    }

    /// The vendor's mark for a product: Claude Code and the Claude app draw Anthropic's, Codex and ChatGPT OpenAI's,
    /// Gemini CLI Gemini's; everything else is its own vendor already.
    static func umbrellaLogo(_ id: String) -> String? {
        switch id {
        case "claude-code", "claude": "claude"
        case "codex", "chatgpt": "openai"
        case "gemini-cli": "gemini"
        default: AgentCatalog.entry(for: id)?.mark
        }
    }

    static func action(for entry: AgentCatalogEntry, wiring: AgentWiring?,
                       setups: [String: AgentSetupPrompt]) -> AgentRowAction {
        let setup = entry.setupHarnesses.first.flatMap { setups[$0] }
        let quick = AgentQuickSetup.actions(catalogId: entry.id, setup: setup, wiring: wiring)
        for action in quick {
            if case .connectForMe(let steps) = action { return .connect(steps + AgentSteps.recallSteps(for: wiring)) }
        }
        if quick.contains(.openCursor) { return .openCursor }
        for action in quick {
            if case .copyPrompt(let text) = action { return .copy(text) }
        }
        return .preparing
    }

    /// The row's dot and word: green once Cicada saw it call; Waiting after this step connected it; Not connected before.
    static func status(_ row: AgentStepRow, started: Bool) -> (word: String, on: Bool) {
        if row.connected { return (Copy.Status.connected, true) }
        return (started ? Copy.Status.waiting : Copy.Status.notConnected, false)
    }
}

// MARK: What came in

/// Leaving onboarding reads once now when the person brought something in and an engine can read it (owner 2026-10-22):
/// a run they started, so ruling 4's scheduled gate does not apply.
enum FirstRead {
    static func readsNow(_ snapshots: [SetupRowSnapshot], _ response: SleepEngineResponse?) -> Bool {
        brought(snapshots) && canReadNow(response)
    }

    /// A dropped export that is arriving or arrived.
    static func brought(_ snapshots: [SetupRowSnapshot]) -> Bool {
        snapshots.contains { $0.phase == .comingIn || $0.phase == .done }
    }

    /// An engine a run the person starts can read with (the manual preview names one).
    static func canReadNow(_ response: SleepEngineResponse?) -> Bool {
        guard let engine = response?.preview?.manual.engine else { return false }
        return !["none", "auto", ""].contains(engine)
    }
}
