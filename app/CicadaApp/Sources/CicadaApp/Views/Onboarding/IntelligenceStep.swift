import SwiftUI
import CicadaUI

/// Onboarding v2, step 2 (ruling 36 D1, G217, G50): who reads the memory. With a plan signed in, Auto already uses it —
/// said once with what runs ("Using your Claude plan" · "Cicada runs your own Claude Code."), and *Use an API key
/// instead* opens the same paste → Verify rows Settings → Sleep draws (`IntelligenceRow`). With nothing that can
/// read, the plans and the keys show side by side, equal options. A local model is never offered here (D1). The step
/// writes only on a click inside a row (Sign in, Verify, Use) — Continue and Skip change nothing, so an untouched
/// step keeps the configured engine (R-OB5's rule, kept). DR-5 (no accent but the frame's one primary), DR-11, DR-37,
/// DR-40, DR-52 (each provider in its own mark, `LogoTile`).
struct IntelligenceStep: View {
    /// Off under the agents step's one line, which already says what this is.
    var showsHeadline = true
    @Environment(Store.self) private var store
    @Environment(SleepEngineViewModel.self) private var engineVM
    @Environment(ConnectionsViewModel.self) private var connectionsVM
    @State private var directory = ProviderDirectory.shared
    @State private var showsKeys = false

    private var state: IntelligenceStepState { IntelligenceStepState.of(engineVM.response) }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            if showsHeadline { OnboardingHeadline(title: Copy.intelTitle, subline: Copy.intelSubline) }
            switch state {
            case let .plan(line, runs, mark):
                // The plan Auto already uses and the key that could read instead are two equal rows, one chosen
                // (ROR-118); a key row opens the keys beneath, and nothing is chosen until one is verified.
                choice(selected: true, logo: mark, title: line, detail: runs) { showsKeys = false }
                choice(selected: false, logo: nil, title: Copy.intelUseKey, detail: nil, symbol: "key") { showsKeys.toggle() }
                if showsKeys { group(Copy.Intelligence.keys, kind: "key") }
            case let .chosen(title, line, mark):
                choice(selected: true, logo: mark, title: title, detail: line) { showsKeys = false }
                choice(selected: false, logo: nil, title: Copy.intelUsePlan, detail: nil, symbol: "sparkles") { showsKeys.toggle() }
                if showsKeys { group(Copy.Intelligence.plans, kind: "plan") }
            case .nothing:
                Text(Copy.intelNothing)
                    .font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                group(Copy.Intelligence.plans, kind: "plan")
                group(Copy.Intelligence.keys, kind: "key")
            }
        }
        .task {
            await directory.load()
            await engineVM.load()
        }
        // A sign-in or a verified key lands in /connections; the engine's answer follows it.
        .onChange(of: store.connections.value?.map(\.connected)) { _, _ in Task { await engineVM.load() } }
        // Back from Terminal with the tool installed: the row says so without leaving the step.
        .refreshesMissingTools()
    }

    private func choice(selected: Bool, logo: String?, title: String, detail: String?, symbol: String = "sparkles",
                        action: @escaping () -> Void) -> some View {
        OnboardingChoice(selected: selected, action: action) { indicator in
            OnboardingRowLine(logo: logo, name: title, systemFallback: symbol, prominentGlyph: logo == nil,
                              detail: detail) { indicator }
        }
    }

    /// Settings → Sleep's own rows for one kind — never the local row (D1: local is never pitched).
    @ViewBuilder
    private func group(_ header: String, kind: String) -> some View {
        let items = directory.intelligence.filter { pair in
            kind == "plan" ? pair.item.kind == "plan"
                : pair.item.kind == "key" && IntelligenceStepState.featuredKeys.contains(pair.item.connection)
        }
        if !items.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                SectionLabel(header).padding(.horizontal, CicadaTheme.spacingXS)
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(items.enumerated()), id: \.element.item.id) { index, pair in
                        if index > 0 { SettingsDivider() }
                        let id = ProviderDirectory.connectionId(pair.item.connection)
                        IntelligenceRow(umbrella: pair.umbrella, item: pair.item,
                                        connection: (store.connections.value ?? []).first { $0.id == id },
                                        inUse: inUse == id,
                                        canChoose: engineVM.response?.isPinnedByEnvironment == false,
                                        onUse: { use(pair.item) })
                    }
                }
                .settingsCardSurface()
                if kind == "key" {
                    OnboardingPointerLine(lead: Copy.intelMoreKeys, section: .sleep,
                                          label: Copy.intelMoreKeysWhere)
                        .padding(.horizontal, CicadaTheme.spacingXS)
                }
            }
        }
    }

    private var inUse: String? {
        guard let response = engineVM.response, response.selected != "auto" else { return nil }
        return IntelligenceView.connection(forCard: response.selected, provider: response.provider,
                                           anthropicCredential: response.anthropicCredential)
    }

    private func use(_ item: ProviderIntelligence) {
        guard let response = engineVM.response else { return }
        let write = IntelligenceView.write(using: item, response: response)
        let credential = IntelligenceView.anthropicCredential(using: item)
        guard write != nil || credential != nil else { return }
        Task {
            // The credential first, so the engine never runs a moment on the one not chosen.
            if let credential, !(await connectionsVM.setAnthropicCredential(credential)) { return }
            if let write { await engineVM.apply(write) } else { await engineVM.load() }
        }
    }
}
