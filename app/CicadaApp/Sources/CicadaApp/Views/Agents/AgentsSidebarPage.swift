import AppKit
import SwiftUI
import CicadaUI

/// The Agents page (ruling 36 D6, G217; ⌘9, appended so no shortcut moved — DR-22): everything that can read or write
/// the memory, by where it runs (owner 2026-12-21). *On your computers*: one row per provider umbrella from
/// `GET /providers` with the products seen here, when, and their conversations (`/agents/live`, polled every 3 s while
/// the page shows). *Over the internet*: the connected apps (`ConnectedAppsView`), which were in Settings → Devices.
/// *By token*: the agent tokens. Below them, what can be connected, then every other agent. An agent's row opens its detail
/// (DR-74): the products under the umbrella and how each connects, its chat export's import, whether its page edits
/// write at once or propose (G198's trust list), *Copy setup prompt*, how to disconnect it, and — for a harness with hooks — *Remembers
/// automatically*. *Add an agent token* (DR-75) makes a G213 token for a personal agent that cannot use MCP and shows
/// its one paragraph once. It replaced the Agents page; that page's anchors land here (`SettingsSection.retired`).
///
/// None of its reads is a Store domain: `/providers` is static per release (`ProviderDirectory`), `/agents/live` is a
/// live probe and agent tokens are machine-global — each kept in memory, said here (CLAUDE.md, Sync).
struct AgentsSidebarPage: View {
    @Environment(Store.self) private var store
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private var labelledSidebar: Bool { SidebarFold.shared.labelled }
    @State private var directory = ProviderDirectory.shared
    @State private var live: [AgentLiveRow] = []
    @State private var tokens: [AgentToken] = []
    @State private var selected: String?
    @State private var adding = false
    /// The connected apps' landings on this page. Kept past the page, so a landing already acted on is never repeated
    /// when the person comes back. Only that part of the page sees it: a pointer into Settings elsewhere on the page
    /// must open Settings.
    @MainActor private static let landing = SettingsFocus()

    private var umbrellas: [ProviderUmbrella] { directory.agents }
    private var open: ProviderUmbrella? { selected.flatMap { id in umbrellas.first { $0.id == id } } }

    var body: some View {
        ProgressiveColumns(panel: "agents", hasDetail: open != nil, hasTrailing: false,
                           navWidth: ShellMetrics.navWidth(labelled: labelledSidebar)) { _ in
            EyebrowRow(eyebrow: Copy.AgentsPage.title) {
                PageAddButton(title: Copy.AgentsPage.addToken) { adding = true }
            }
        } list: { plan in
            list(narrow: plan.listStyle != .wide)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        } detail: { plan in
            if let umbrella = open {
                AgentDetailColumn(umbrella: umbrella, summary: AgentSummary.local(umbrella, live: live,
                                                                                  sources: store.sourcesOverview.value ?? []),
                                  live: live,
                                  backLabel: plan.listHidden ? Copy.AgentsPage.back : nil,
                                  onClose: { selected = nil })
                    .id(umbrella.id)
                    .columnEdge()
            }
        } trailing: { _ in EmptyView() }
            .background(CicadaTheme.bgBase)
            .onAppear(perform: land)
            .onChange(of: router?.pendingConnectedApps) { _, _ in land() }
            .task { await directory.load() }
            .task { await pollLive() }
            .task { await loadTokens() }
            .onRailReselect(.agents, router: router) {
                router?.popToRoot(reduceMotion: reduceMotion) { selected = nil }
            }
            .sheet(isPresented: $adding) {
                AddAgentTokenSheet { adding = false; Task { await loadTokens() } }
            }
    }

    /// A link to the connected apps, from anywhere in the app: the group in view, and a provider's Connect sheet.
    private func land() {
        guard let row = router?.consumeConnectedApps() else { return }
        selected = nil
        Self.landing.land(on: row, announcing: Copy.ConnectApps.header, reduceMotion: reduceMotion)
    }

    /// What can reach the memory first, by where it runs; then what could. No row repeats its group's words, and a
    /// stale sighting is never listed as able to reach it (2026-12-01).
    private func list(narrow: Bool) -> some View {
        let now = Date()
        let sources = store.sourcesOverview.value ?? []
        let split = AgentSummary.split(umbrellas, live: live, sources: sources, now: now)
        let active = tokens.filter { $0.state == "active" }
        return SettingsScroll {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXL) {
                if !split.here.isEmpty {
                    AccessGroup(title: Copy.AgentsPage.here, symbol: "laptopcomputer", caption: Copy.AgentsPage.hereCaption) {
                        rows(split.here, now: now)
                    }
                }
                ConnectedAppsView(compact: narrow) {
                    if !active.isEmpty { tokenGroup(active) }
                }
                .environment(Self.landing)
                if !split.others.isEmpty {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                        SectionLabel(Copy.AgentsPage.others).padding(.horizontal, CicadaTheme.spacingXS)
                        rows(split.others, now: now)
                    }
                }
                // G92: *Let agents use your computer / browser*, the same choices as onboarding's; the agent browser's
                // card now sits under the browser's separate profile.
                // Beside an open agent the list is what to pick from: these settings would be cut to a few letters there.
                if open == nil {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                        SectionLabel(Copy.AgentHarness.sectionTitle).padding(.horizontal, CicadaTheme.spacingXS)
                        AgentHarnessChoices(place: .settings, permissionPlace: .settings)
                    }
                    VStack(alignment: .leading, spacing: 0) {
                        CommandLineToolSetting()
                        SettingsDivider()
                        AgentSkillSetting()
                    }
                    .settingsCardSurface()
                }
            }
            .environment(nil as SettingsFocus?)
            // The list starts under the eyebrow like every list page's (looks pass: a 40 pt top inset left a hole).
            .padding(narrow ? ListInsets.of(.triage)
                            : EdgeInsets(top: 0, leading: CicadaTheme.spacingGutter, bottom: CicadaTheme.spacingGutter,
                                         trailing: CicadaTheme.spacingGutter))
            .padding(.top, CicadaTheme.spacingSM)
            .frame(maxWidth: CicadaTheme.scaled(760), alignment: .leading)
        }
        .environment(Self.landing)
    }

    private func rows(_ rows: [AgentSummary.Row], now: Date) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.element.umbrella.id) { index, row in
                if index > 0 { SettingsDivider() }
                umbrellaRow(row.umbrella, line: row.summary.line(now: now, umbrella: row.umbrella.label))
            }
        }
        // The open row's fill keeps to the card's corners.
        .clipShape(CicadaTheme.shape(CicadaTheme.cornerRadius))
        .settingsCardSurface()
    }

    private func tokenGroup(_ tokens: [AgentToken]) -> some View {
        AccessGroup(title: Copy.AgentsPage.tokens, symbol: "key", caption: Copy.AgentsPage.tokensCaption) {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(tokens.enumerated()), id: \.element.id) { index, token in
                    if index > 0 { SettingsDivider() }
                    ConnectionLine(logo: nil, name: token.name, systemFallback: "key",
                                   detail: AgentSummary.tokenLine(token)) {
                        TextButton(title: Copy.AgentsPage.revoke, inline: true) {
                            Task {
                                try? await APIClient.shared.revokeAgentToken(token.id)
                                await loadTokens()
                            }
                        }
                        .accessibilityLabel("\(Copy.AgentsPage.revoke) \(token.name)")
                    }
                }
            }
            .settingsCardSurface()
        }
    }

    private func umbrellaRow(_ umbrella: ProviderUmbrella, line: String) -> some View {
        Button { selected = umbrella.id } label: {
            ConnectionLine(logo: umbrella.logo, name: umbrella.label, systemFallback: "sparkles",
                           detail: line.isEmpty ? nil : line, detailLines: 1) {
                // It opens: what it may do, its page edits and how to disconnect it.
                Image(systemName: "chevron.right")
                    .font(CicadaTheme.icon(.disclosure))
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
            }
                .background(selected == umbrella.id ? CicadaTheme.bgSelected : Color.clear)
                .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityAddTraits(selected == umbrella.id ? [.isSelected] : [])
    }

    private func pollLive() async {
        while !Task.isCancelled {
            if let answer = try? await APIClient.shared.fetchAgentLive() { live = answer.agents }
            try? await Task.sleep(for: .seconds(3))
        }
    }

    private func loadTokens() async {
        tokens = (try? await APIClient.shared.fetchAgentTokens()) ?? tokens
    }
}

/// What one umbrella's row says, pure (tested): any of its ways connected, the latest sighting, where it was seen,
/// and how many conversations its harnesses brought in.
struct AgentSummary: Equatable {
    /// The backend's own word: configured or seen at any time (`/agents/live`'s `connected`).
    var connected = false
    /// Its own config names Cicada right now (`/agents/live`'s `configured`).
    var configured = false
    /// The latest evidence it reached Cicada: a sighting, or a conversation it brought in.
    var lastSeen: Date?
    var conversations = 0
    /// The ways with current evidence on the person's computers, in the table's order.
    var hereIds: [String] = []
    var here: [String] = []

    /// How long a sighting alone keeps an agent Connected (2026-12-01: T3 Code's month-old hook sighting and an
    /// unnamed client read Connected forever). Past it the row says when it was last seen, under Not connected.
    static let currentFor: TimeInterval = 30 * 86_400

    static let otherId = "other"

    /// Connected only on current evidence: seen in the last few minutes, its config naming Cicada, or a sighting or
    /// captured conversation in the last `currentFor`. A month-old sighting or a past import is not a connection
    /// (owner 2026-12-01: "fix Connected states that aren't real"); the line still says when it was last seen.
    func presence(now: Date = Date()) -> Copy.Presence {
        if let lastSeen, now.timeIntervalSince(lastSeen) <= Copy.Presence.recentSeconds { return .connected }
        if configured { return .idle }
        if let lastSeen, now.timeIntervalSince(lastSeen) <= Self.currentFor { return .idle }
        return .notConnected
    }

    struct Row: Equatable {
        let umbrella: ProviderUmbrella
        let summary: AgentSummary
    }

    /// What a way uses to run on the person's own computers. A connector, an export or a texted chat is none of these.
    private static let localConnects: Set<String> = ["stdio", "hooks"]

    /// The umbrella as seen on the person's computers only: never a use through the connector (that connection has its
    /// own row), and never an import or a chat Cicada reads, which gives nobody access.
    static func local(_ umbrella: ProviderUmbrella, live: [AgentLiveRow], sources: [SourceOverview],
                      now: Date = Date()) -> AgentSummary {
        var out = AgentSummary()
        for way in umbrella.ways where !localConnects.isDisjoint(with: way.connects) {
            let row = live.first { $0.id == way.id }
            // An older backend sends no `lastLocalAt`: its latest sighting counts when it was not the connector's.
            let sighted = row.flatMap { $0.lastLocalAt ?? ($0.via == "remote" ? nil : $0.lastSeenAt) }
            // "Another agent" is no one in particular: only a tool call is its sighting (see `of`).
            var seen = (way.id == otherId ? sighted.flatMap { _ in row?.lastCalledAt } : sighted).flatMap(ISODate.parse)
            if way.connects.contains("hooks") {
                let mine = sources.filter { $0.harness == way.id || $0.id == way.id || $0.origins.contains(way.id) }
                out.conversations += mine.reduce(0) { $0 + $1.conversations }
                if let captured = mine.compactMap({ $0.lastActivityAt.flatMap(ISODate.parse) }).max(),
                   captured > (seen ?? .distantPast) { seen = captured }
            }
            let configured = row?.configured == true
            if let seen, seen > (out.lastSeen ?? .distantPast) { out.lastSeen = seen }
            guard configured || seen.map({ now.timeIntervalSince($0) <= currentFor }) == true else { continue }
            out.configured = out.configured || configured
            out.connected = true
            out.hereIds.append(way.id)
            out.here.append(way.label)
        }
        return out
    }

    /// The page's two lists of agents, in the table's order: on the person's computers now, and every other one. An
    /// agent that only connects over the internet and has its own row among the apps to connect is not said again.
    static func split(_ umbrellas: [ProviderUmbrella], live: [AgentLiveRow], sources: [SourceOverview],
                      now: Date) -> (here: [Row], others: [Row]) {
        let rows = umbrellas.map { Row(umbrella: $0, summary: local($0, live: live, sources: sources, now: now)) }
        let apps = Set(ConnectProvider.named.map(\.rawValue))
        return (rows.filter { !$0.summary.hereIds.isEmpty },
                rows.filter { row in
                    row.summary.hereIds.isEmpty
                        && !row.umbrella.ways.allSatisfy { way in
                            apps.contains(way.id) && localConnects.isDisjoint(with: way.connects)
                        }
                })
    }

    /// "Claude Code, Claude Desktop · 3 min ago · 12 conversations", or "last seen Oct 21 · …": each part only when
    /// known. Which products, never where: the group says that. A product named as its umbrella is not said twice.
    func line(now: Date, umbrella: String = "") -> String {
        var parts: [String] = []
        if here != [umbrella], !here.isEmpty { parts.append(here.joined(separator: ", ")) }
        if let lastSeen {
            // Within a day the time says more than the date.
            parts.append(now.timeIntervalSince(lastSeen) < 86_400 ? Copy.AgentsPage.seen(lastSeen, now: now)
                                                          : Copy.AgentsPage.lastSeen(lastSeen))
        }
        if conversations > 0 { parts.append(Copy.AgentsPage.conversations(conversations)) }
        return parts.joined(separator: " · ")
    }

    /// A product's own mark when the set has one under its logical name (`claude-code`, `codex` → OpenAI's), else none.
    static func mark(_ id: String) -> String? { LogoImage.exists(name: id) ? id : nil }

    static func tokenLine(_ token: AgentToken) -> String {
        // The connected apps' own words and order: "Search, read, record".
        let parts: [String] = [RemoteScope.short(token.scopes.compactMap(RemoteScope.init(rawValue:))),
                               token.lastUsedAt.flatMap(ISODate.parse).map { Copy.AgentsPage.seen($0) }
                                   ?? Copy.AgentsPage.neverUsed]
        return parts.filter { !$0.isEmpty }.joined(separator: " · ")
    }
}

/// The Products list of an umbrella's detail, pure (tested). A way that is two products (`remoteLabel`, ruling 39) is
/// two lines: the local app by its own name with how it connects here ("Claude Desktop · on this machine"), and the
/// remote surface by its name with the connector and the account's export ("claude.ai · from anywhere · by export") —
/// so the connector is never named after the Mac app.
enum AgentProducts {
    struct Line: Equatable, Identifiable {
        let id: String
        let wayId: String
        let name: String
        let connects: [String]
        /// The way's one honest sentence (`Way.note`): how it connects, or what it does not capture (G228's managed
        /// Codex sign-in). Drawn under its line; on the local line only, never repeated on a remote one.
        var note: String? = nil
    }

    static let remoteConnects: Set<String> = ["remote", "export"]

    /// The connect steps an umbrella's detail offers, pure (tested): each way's own pill, else the pills its setup ids
    /// name, in order and once each.
    static func entries(_ ways: [ProviderWay]) -> [AgentCatalogEntry] {
        var out: [AgentCatalogEntry] = []
        for way in ways {
            let found = AgentCatalog.entry(for: way.id).map { [$0] } ?? way.setup.compactMap { AgentCatalog.entry(for: $0) }
            for entry in found where !out.contains(where: { $0.id == entry.id }) { out.append(entry) }
        }
        return out
    }

    static func lines(_ ways: [ProviderWay]) -> [Line] {
        ways.flatMap { way -> [Line] in
            let note = way.note.flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 }
            guard let remote = way.remoteLabel, !remote.isEmpty else {
                return [Line(id: way.id, wayId: way.id, name: way.label, connects: way.connects, note: note)]
            }
            let here = way.connects.filter { !remoteConnects.contains($0) }
            let there = way.connects.filter { remoteConnects.contains($0) }
            var out: [Line] = []
            if !here.isEmpty { out.append(Line(id: way.id, wayId: way.id, name: way.label, connects: here, note: note)) }
            if !there.isEmpty { out.append(Line(id: "\(way.id)#remote", wayId: way.id, name: remote, connects: there)) }
            return out
        }
    }
}

/// How each product on this Mac stops reaching the memory, pure (tested). The person runs it: the app removes nothing
/// from another program's settings itself. The commands are `install.sh --uninstall`'s own for that one agent.
struct AgentStop: Equatable, Identifiable {
    let id: String
    let name: String
    let how: String
    var command: String? = nil

    static func steps(for ways: [ProviderWay], viaPlugin: Bool, runtime: CicadaRuntime,
                      home: String = NSHomeDirectory()) -> [AgentStop] {
        func line(_ argv: [String]) -> String { argv.map(quoted).joined(separator: " ") }
        func hooks(_ file: String) -> String { line(runtime.registryArgv + ["uninstall", "--settings", home + file]) }
        return ways.compactMap { way in
            let commands: [String]
            var byHand = false
            switch way.id {
            // A host drives the agents above; it has no connection of its own to end (G228).
            case "t3code": return nil
            case "claude-code":
                commands = viaPlugin ? ["claude plugin uninstall cicada@cicada"]
                                     : ["claude mcp remove cicada", hooks("/.claude/settings.json")]
            case "codex":
                commands = ["codex mcp remove cicada", hooks("/.codex/hooks.json"),
                            line(runtime.registryArgv + ["agents-md-uninstall", "--settings", home + "/.codex/AGENTS.md"])]
            case "antigravity":
                commands = [line(runtime.antigravityPluginArgv + ["uninstall"])]
            case "cursor":
                commands = [line(runtime.cursorRegistryArgv + ["uninstall", "--settings", home + "/.cursor/hooks.json"])]
                byHand = true
            case "gemini-cli":
                commands = [hooks("/.gemini/settings.json")]
                byHand = true
            default:
                commands = []
                byHand = true
            }
            let how = [byHand ? Copy.AgentsPage.disconnectByHand(way.label) : nil,
                       commands.isEmpty ? nil : (byHand ? Copy.AgentsPage.disconnectAlso : Copy.AgentsPage.disconnectRun)]
                .compactMap { $0 }.joined(separator: " ")
            return AgentStop(id: way.id, name: way.label, how: how,
                             command: commands.isEmpty ? nil : commands.joined(separator: "\n"))
        }
    }

    /// A word a shell reads as one: bare when it is plain, else single-quoted.
    private static func quoted(_ word: String) -> String {
        let plain = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "/._-@:=+"))
        if !word.isEmpty, word.unicodeScalars.allSatisfy(plain.contains) { return word }
        return "'" + word.replacingOccurrences(of: "'", with: "'\\''") + "'"
    }
}

/// One umbrella's detail (DR-74): its products and how each connects, its chat export, page edits, setup prompt.
private struct AgentDetailColumn: View {
    let umbrella: ProviderUmbrella
    let summary: AgentSummary
    let live: [AgentLiveRow]
    let backLabel: String?
    let onClose: () -> Void

    @Environment(IntakeRouter.self) private var intake: IntakeRouter?
    @Environment(AppRouter.self) private var router: AppRouter?
    @State private var editors = PageEditorsModel()
    @State private var copied = false
    /// The connect steps the old Agents settings page drew (Connect for me, Open in Cursor, the copied prompt, the commands),
    /// for the product chosen below (install.md and `make doctor` name them).
    @State private var setup = AgentsSetupModel()
    @State private var product: String?
    @State private var linkFor: RemoteApp?
    private let runtime = CicadaRuntime.current

    /// The catalog's pills this umbrella's products are (Claude Code, the Claude app …); for a product with no pill,
    /// the pills its setup ids name — Another agent for one that connects through the generic prompt, the agents a
    /// host app drives for T3 Code (G228: connecting Claude Code, Codex or Cursor is what connects its threads).
    private var entries: [AgentCatalogEntry] { AgentProducts.entries(umbrella.ways) }
    private var entry: AgentCatalogEntry? { entries.first { $0.id == product } ?? entries.first }

    private var setupHarness: String? { umbrella.ways.lazy.compactMap(\.setup.first).first }
    private var exportTile: AddSourceTile? {
        switch umbrella.id {
        case "anthropic": .claudeExport
        case "openai": .chatgptExport
        case "google": .geminiExport
        default: nil
        }
    }
    private var editorRows: [PageEditor] {
        let ids = Set(umbrella.ways.map(\.id) + umbrella.ways.flatMap(\.setup))
        return (editors.editors?.rows ?? []).filter { ids.contains($0.harness) }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                DetailHeader(title: umbrella.label, blurb: Optional(summary.line(now: Date(), umbrella: umbrella.label)).flatMap { $0.isEmpty ? nil : $0 }, backLabel: backLabel,
                             onShowList: onClose, closeHelp: Copy.Projects.closeHelp, onClose: onClose) {
                    LogoTile(logo: umbrella.logo, name: umbrella.label)
                }
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    SectionLabel(Copy.AgentsPage.products)
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(AgentProducts.lines(umbrella.ways).enumerated()), id: \.element.id) { index, line in
                            if index > 0 { SettingsDivider() }
                            ConnectionLine(logo: AgentSummary.mark(line.wayId), name: line.name, systemFallback: "terminal",
                                           detail: line.connects.compactMap(Copy.AgentsPage.connectsWord)
                                               .joined(separator: " · "),
                                           trailing: { EmptyView() },
                                           below: {
                                               // G228 follow-up: the way's own sentence in ConnectionLine's slot
                                               // under the row (G217's one line; DR-34), secondary ink.
                                               if let note = line.note {
                                                   Text(note)
                                                       .font(CicadaTheme.captionFont)
                                                       .foregroundStyle(CicadaTheme.textSecondary)
                                                       .fixedSize(horizontal: false, vertical: true)
                                               }
                                           })
                        }
                    }
                    .settingsCardSurface()
                }
                if !editorRows.isEmpty, let response = editors.editors {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                        SectionLabel(Copy.AgentsPage.trust)
                        VStack(alignment: .leading, spacing: 0) {
                            ForEach(editorRows) { agent in
                                ConnectionLine(logo: AgentSummary.mark(agent.harness), name: agent.label,
                                               systemFallback: "terminal") {
                                    Picker(Copy.AgentsPage.trust, selection: Binding(
                                        get: { response.isTrusted(agent.harness) },
                                        set: { on in Task { await editors.set(agent.harness, on: on) } })) {
                                        Text(Copy.AgentsPage.writesAtOnce).tag(true)
                                        Text(Copy.AgentsPage.proposes).tag(false)
                                    }
                                    .pickerStyle(.menu)
                                    .labelsHidden()
                                    .fixedSize()
                                    .disabled(editors.busy.contains(agent.harness))
                                }
                            }
                        }
                        .settingsCardSurface()
                    }
                }
                if let entry {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                        if entries.count > 1 {
                            Picker(Copy.AgentsPage.products, selection: Binding(get: { entry.id },
                                                                               set: { product = $0 })) {
                                ForEach(entries, id: \.id) { Text($0.name).tag($0.id) }
                            }
                            .pickerStyle(.segmented)
                            .labelsHidden()
                            .fixedSize()
                        }
                        AgentSetupSteps(
                            entry: entry,
                            steps: AgentSteps.steps(for: entry, setups: setup.setups,
                                                    wiring: setup.wiring?.agents.first { $0.id == entry.id },
                                                    live: live.first { $0.id == entry.id },
                                                    remoteReady: setup.remote?.enabled == true
                                                        && setup.remote?.effectiveUrl != nil),
                            header: AgentSteps.header(for: entry, wiring: setup.wiring?.agents.first { $0.id == entry.id }),
                            honesty: AgentSteps.honesty(for: entry),
                            connected: live.contains { $0.id == entry.id && $0.connected },
                            binaries: Set(setup.wiring?.agents.compactMap(\.binary) ?? []),
                            runtime: runtime,
                            memoryRoot: setup.memoryRoot,
                            deeplink: AgentSetupCatalog.all(runtime: runtime, memoryRoot: setup.memoryRoot)
                                .first { $0.id == entry.id }?.deeplink?.url,
                            onConnected: { Task { await setup.refreshWiring() } },
                            onOpenFromAnywhere: { router?.routeToConnectedApps() },
                            onCreateLink: { linkFor = $0 })
                    }
                    .padding(CicadaTheme.spacingMD)
                    .settingsCardSurface()
                    .task(id: entry.id) { await setup.select(entry) }
                }
                HStack(spacing: CicadaTheme.spacingSM) {
                    if entry == nil, let harness = setupHarness {
                        NeutralButton(title: copied ? Copy.AgentsPage.copied : Copy.AgentsPage.copyPrompt,
                                      systemImage: "doc.on.doc", size: .compact) { copySetup(harness) }
                    }
                    if let tile = exportTile {
                        // CIC8 (2026-10-29) — the one intake, over this page: this used to stage the tile for
                        // Sources, which had no entry for it, so the person landed on Sources with nothing open.
                        TextButton(title: Copy.AgentsPage.importExport) {
                            intake?.present(from: tile.chatVendor.map { .reminder($0) } ?? .menuBar)
                        }
                    }
                }
                if umbrella.ways.contains(where: { $0.connects.contains("hooks") }) {
                    AutoRecallGroup()
                }
                let stops = AgentStop.steps(for: umbrella.ways.filter { summary.hereIds.contains($0.id) },
                                            viaPlugin: setup.wiring?.agents.first { $0.id == "claude-code" }?.viaPlugin == true,
                                            runtime: runtime)
                if !stops.isEmpty {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                        SectionLabel(Copy.AgentsPage.disconnect)
                        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                            ForEach(stops) { stop in
                                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                                    Text(stop.name)
                                        .font(CicadaTheme.rowFont)
                                        .foregroundStyle(CicadaTheme.textPrimary)
                                    Text(stop.how)
                                        .font(CicadaTheme.captionFont)
                                        .foregroundStyle(CicadaTheme.textSecondary)
                                        .fixedSize(horizontal: false, vertical: true)
                                    if let command = stop.command { CommandBox(command: command) }
                                }
                            }
                        }
                        .padding(CicadaTheme.spacingMD)
                        .settingsCardSurface()
                    }
                }
            }
            .padding(.horizontal, CicadaTheme.spacingGutter)
            .padding(.bottom, CicadaTheme.spacingXL)
        }
        .task { await editors.load() }
        .task { await setup.load() }
        .sheet(item: $linkFor) { app in
            NewConnectorSheet(initialApp: app) { linkFor = nil }
        }
    }

    private func copySetup(_ harness: String) {
        Task { @MainActor in
            guard let setup = try? await APIClient.shared.fetchAgentSetup(harness: harness) else { return }
            AppPasteboard.copy(setup.prompt ?? setup.display.joined(separator: "\n"))
            copied = true
        }
    }
}

/// *Add an agent token* (G213): a name, then the one paragraph the agent needs — shown once, copied on a click.
struct AddAgentTokenSheet: View {
    var onClose: () -> Void
    @State private var name = ""
    @State private var created: AgentTokenCreated?
    @State private var busy = false
    @State private var problem: String?

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            Text(Copy.AgentsPage.addToken).font(CicadaTheme.titleFont).foregroundStyle(CicadaTheme.textPrimary)
            if let created {
                Text(Copy.AgentsPage.shownOnce)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                // The paragraph is something the person copies (DR-19): the one copy box.
                ScrollView { CommandBox(command: created.prompt) }
                    .frame(maxHeight: CicadaTheme.scaled(240))
                HStack {
                    Spacer()
                    NeutralButton(title: Copy.Devices.done, size: .compact) { onClose() }
                }
            } else {
                TextField("", text: $name)
                    .cicadaField(prompt: Copy.AgentsPage.tokenName, isEmpty: name.isEmpty)
                    .onSubmit(make)
                if let problem {
                    Text(problem).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
                }
                HStack(spacing: CicadaTheme.spacingSM) {
                    Spacer()
                    TextButton(title: Copy.DevicesPage.cancel) { onClose() }
                    NeutralButton(title: Copy.AgentsPage.make, size: .compact,
                                  isDisabled: busy || name.trimmingCharacters(in: .whitespaces).isEmpty, action: make)
                }
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(520))
        .background(CicadaTheme.background)
    }

    private func make() {
        let value = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty, !busy else { return }
        busy = true
        Task { @MainActor in
            defer { busy = false }
            do {
                created = try await APIClient.shared.createAgentToken(name: value)
            } catch {
                problem = ConnectionModelText.detail(error)?.text ?? error.localizedDescription
            }
        }
    }
}
