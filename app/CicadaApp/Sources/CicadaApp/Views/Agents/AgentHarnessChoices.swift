import AppKit
import SwiftUI
import CicadaUI

/// The choices' live state: `GET /agents/harness` read on show, and again after a click and when an install job ends.
@MainActor
@Observable
final class AgentHarnessModel {
    var status = AgentHarnessStatus()
    private(set) var loaded = false
    /// A choice whose click is in flight, or whose install job runs.
    private(set) var busy: AgentHarnessKind?
    private(set) var problem: [AgentHarnessKind: String] = [:]

    @ObservationIgnored var load: () async throws -> AgentHarnessStatus = { try await APIClient.shared.fetchAgentHarness() }
    @ObservationIgnored var change: (AgentHarnessKind, Bool) async throws -> AgentHarnessStatus = {
        try await APIClient.shared.setAgentHarness($0, on: $1)
    }
    @ObservationIgnored var changeProfile: (AgentBrowserProfile) async throws -> AgentHarnessStatus = {
        try await APIClient.shared.setAgentBrowserProfile($0)
    }
    @ObservationIgnored var job: (String) async throws -> SkillJob = { try await APIClient.shared.skillJob($0) }

    init() {}

    func refresh() async {
        if let answer = try? await load() { status = answer }
        loaded = true
    }

    /// The person's click: the switch moves at once (the click is the change), the backend records it and installs or
    /// takes out the harness's skill; a job is followed to its end.
    func set(_ kind: AgentHarnessKind, on: Bool) async {
        guard busy == nil else { return }
        busy = kind
        problem[kind] = nil
        if kind == .computer { status.computer.on = on } else { status.browser.on = on }
        do {
            let answer = try await change(kind, on)
            status = answer
            if let started = answer.job { await follow(started.id, kind) }
        } catch {
            problem[kind] = error.localizedDescription
            await refresh()
        }
        busy = nil
        if kind == .computer, on { AgentHarnessHost.shared.nudge() }
    }

    func setProfile(_ profile: AgentBrowserProfile) async {
        status.browser.profile = profile
        if let answer = try? await changeProfile(profile) { status = answer }
    }

    private func follow(_ id: String, _ kind: AgentHarnessKind) async {
        while !Task.isCancelled {
            guard let now = try? await job(id) else { break }
            if !now.running {
                if now.state == "failed" { problem[kind] = now.message ?? "" }
                break
            }
            try? await Task.sleep(for: .seconds(1))
        }
        await refresh()
    }
}

/// G92 (owner 2026-12-05): *Let agents use your computer* and *Let agents use your browser*, two plain choices, both off
/// until the person turns them on. Turning one on walks through only the permissions it needs, each one row with a
/// live check and one button that opens the exact System Settings list or prompt (the shared `PermissionList`, so
/// nothing is asked before the row's own click); each row says what agents can do with it. Turning one off asks once,
/// saying what stops working. The browser offers its two profiles (owner ruling 2026-12-05): a separate profile kept for
/// agents (the default, the agent browser) or full access to the person's own Chrome, whose one step is Chrome's own
/// remote-debugging switch. Under the choices, two small cards with the GitHub mark (the bundled one, never fetched)
/// open each harness's repository on the person's click; in Settings they also say what is installed.
///
/// One view for onboarding's Agents step, Settings > Agents and the Sources browser's profile line.
/// DR-5 (one neutral button per row), DR-9/DR-10 (ringed cards), DR-39 (only what is on unfolds), DR-40, DR-52 (the
/// bundled brand mark), DR-59 (calm, no "!"), DR-60 (a key never animates: the reveal is the person's pointer only),
/// DR-66 (Reduce Motion fades).
struct AgentHarnessChoices: View {
    enum Place { case onboarding, settings }

    let place: Place
    /// Where a relaunch the drag helper needs brings the person back.
    let permissionPlace: PermissionPlace
    @State private var model: AgentHarnessModel
    @State private var confirmingOff: AgentHarnessKind?

    init(place: Place, permissionPlace: PermissionPlace, model: AgentHarnessModel? = nil) {
        self.place = place
        self.permissionPlace = permissionPlace
        _model = State(initialValue: model ?? AgentHarnessModel())
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(AgentHarnessKind.allCases.enumerated()), id: \.element) { index, kind in
                    if index > 0 { SettingsDivider() }
                    choice(kind)
                }
            }
            .settingsCardSurface()
            HStack(spacing: CicadaTheme.spacingSM) {
                ForEach(AgentHarnessKind.allCases) { kind in
                    AgentHarnessRepoCard(kind: kind, card: model.status.choice(kind).card,
                                         showsVersion: place == .settings)
                }
            }
        }
        .task { await model.refresh() }
        .confirmationDialog(confirmingOff.map(Copy.AgentHarness.offTitle) ?? "",
                            isPresented: Binding(get: { confirmingOff != nil }, set: { if !$0 { confirmingOff = nil } }),
                            presenting: confirmingOff) { kind in
            Button(Copy.AgentHarness.turnOff, role: .destructive) { Task { await model.set(kind, on: false) } }
            Button(Copy.cancelAction, role: .cancel) {}
        } message: { kind in
            Text(Copy.AgentHarness.stops(kind))
        }
    }

    // MARK: One choice

    private func choice(_ kind: AgentHarnessKind) -> some View {
        let state = model.status.choice(kind)
        let steps = AgentHarnessRules.steps(kind, on: state.on, profile: model.status.profile)
        return OnboardingRowLine(logo: nil, name: Copy.AgentHarness.title(kind),
                                 systemFallback: kind == .computer ? "desktopcomputer" : "safari",
                                 detail: Copy.AgentHarness.line(kind), detailLines: 2) {
            Toggle(Copy.AgentHarness.title(kind), isOn: Binding(get: { state.on }, set: { on in
                if on { Task { await model.set(kind, on: true) } } else { confirmingOff = kind }
            }))
            .toggleStyle(.switch)
            .labelsHidden()
            .disabled(!model.loaded || model.busy != nil)
        } below: {
            if state.on || model.busy == kind || model.problem[kind] != nil {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    if model.busy == kind { caption(Copy.AgentHarness.installing) }
                    if let why = model.problem[kind] { caption(Copy.AgentHarness.failed(why)) }
                    if state.on {
                        if kind == .browser { profilePicker }
                        walkThrough(kind, steps)
                    }
                }
                .padding(.leading, LogoTile.tileSide(.roomy) + CicadaTheme.spacingMD)
                .disclosureReveal()
            }
        }
    }

    @ViewBuilder
    private func walkThrough(_ kind: AgentHarnessKind, _ steps: [AgentHarnessStep]) -> some View {
        let permissions = AgentHarnessRules.permissions(steps)
        if !permissions.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                PermissionList(permissions: permissions, place: permissionPlace,
                               detail: Copy.AgentHarness.permissionLine)
                    .settingsCardSurface()
                caption(Copy.AgentHarness.grantedTo)
            }
        }
        if steps.contains(.chromeDebugging) {
            ChromeDebuggingRow().settingsCardSurface()
        }
        // The separate profile's own browser: the Agents page's card, the same one (sign-ins, Open, its switch).
        if kind == .browser, model.status.profile == .separate, place == .settings {
            AgentBrowserCard().settingsCardSurface()
        }
    }

    private var profilePicker: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            AgentBrowserProfilePicker(model: model)
        }
    }

    private func caption(_ text: String) -> some View {
        Text(text).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// The browser's two profiles (owner ruling 2026-12-05), with the chosen one's line: in the choice above, and again
/// beside a browser synced in Sources.
struct AgentBrowserProfilePicker: View {
    let model: AgentHarnessModel

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            PillPicker(title: Copy.AgentHarness.profileTitle,
                       selection: Binding(get: { model.status.profile },
                                          set: { value in Task { await model.setProfile(value) } }),
                       options: [PillOption(value: AgentBrowserProfile.separate, label: Copy.AgentHarness.separate),
                                 PillOption(value: .own, label: Copy.AgentHarness.own)],
                       compact: true)
            Text(Copy.AgentHarness.profileLine(model.status.profile))
                .font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
        }
    }
}

/// The own profile's one step: Chrome's remote-debugging switch, checked live by whether Chrome's port file exists
/// (never read), opened in Chrome on the person's click.
struct ChromeDebuggingRow: View {
    var isOn: () -> Bool = { AgentHarnessRules.chromeDebuggingOn() }
    @State private var on: Bool?

    var body: some View {
        ConnectionLine(logo: nil, name: Copy.AgentHarness.debuggingName, bundleId: MacPermission.chromeBundleId,
                       systemFallback: "safari", detail: Copy.AgentHarness.debuggingLine,
                       status: on == true ? (Copy.MacPermissions.allowed, true) : nil, detailLines: 2) {
            if on == false {
                NeutralButton(title: Copy.AgentHarness.debuggingOpen, size: .compact) { open() }
                    .help(Copy.AgentHarness.debuggingHelp)
            }
        }
        .task {
            while !Task.isCancelled {
                on = isOn()
                try? await Task.sleep(for: .seconds(CicadaTiming.permissionRowsPoll))
            }
        }
    }

    private func open() {
        guard let page = AgentHarnessRules.chromeDebuggingPage,
              let chrome = NSWorkspace.shared.urlForApplication(withBundleIdentifier: MacPermission.chromeBundleId)
        else { return }
        NSWorkspace.shared.open([page], withApplicationAt: chrome, configuration: NSWorkspace.OpenConfiguration())
    }
}

/// A small card with the bundled GitHub mark: the repository's name and one plain line, opened in the person's browser
/// on their click only. In Settings it also says what is installed.
struct AgentHarnessRepoCard: View {
    let kind: AgentHarnessKind
    let card: AgentHarnessStatus.Card
    var showsVersion = false
    @State private var hovering = false

    var body: some View {
        Button {
            if let link = card.link { NSWorkspace.shared.open(link) }
        } label: {
            HStack(spacing: CicadaTheme.spacingSM) {
                LogoTile(logo: "github", name: "GitHub", density: .dense)
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                    Text(card.name).font(CicadaTheme.metaMediumFont).foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(1)
                    Text(Copy.AgentHarness.cardLine(kind)).font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textSecondary).lineLimit(1)
                    if showsVersion, let line = AgentHarnessRules.installedLine(card) {
                        Text(line).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
                    }
                }
                Spacer(minLength: 0)
            }
            .padding(CicadaTheme.spacingSM)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                .fill(hovering ? CicadaTheme.bgSelected : CicadaTheme.bgFocus))
            .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .disabled(card.link == nil)
        .onHover { hovering = $0 }
        .help(Copy.AgentHarness.cardHelp)
        .accessibilityLabel(card.name)
        .accessibilityHint(Copy.AgentHarness.cardHelp)
    }
}

/// While *Let agents use your computer* is on, Cicada keeps the computer harness's helper started as its own child, so
/// the Accessibility, Screen Recording and Automation the person gave Cicada are the ones every agent's call runs with
/// (macOS gives a grant to the app that started the helper, which otherwise is each agent's own terminal). One quiet
/// `doctor` call (it asks nothing and shows nothing) at launch, on the person's turn-on and every ten minutes, under the
/// helper's fifteen-minute idle exit. A Mac without the harness, or with the choice off, runs nothing.
@MainActor
final class AgentHarnessHost {
    static let shared = AgentHarnessHost()
    static let interval: Duration = .seconds(600)
    private var loop: Task<Void, Never>?

    func start() {
        guard loop == nil else { return }
        loop = Task { [weak self] in
            while !Task.isCancelled {
                await self?.keepUp()
                try? await Task.sleep(for: Self.interval)
            }
        }
    }

    func nudge() { Task { await keepUp() } }

    nonisolated static func executable(home: URL = AgentHarnessRules.home) -> URL? {
        let candidates = [home.appendingPathComponent(".local/bin/macos-harness"),
                          URL(fileURLWithPath: "/opt/homebrew/bin/macos-harness"),
                          URL(fileURLWithPath: "/usr/local/bin/macos-harness")]
        return candidates.first { FileManager.default.isExecutableFile(atPath: $0.path) }
    }

    private func keepUp() async {
        guard let status = try? await APIClient.shared.fetchAgentHarness(), status.computer.on,
              let binary = Self.executable() else { return }
        _ = await ChildProcess.run(binary, arguments: ["doctor", "--json"], timeout: 15)
    }
}

/// Chrome's source page, once Chrome is synced (owner ruling 2026-12-05: the profile choice is offered "when syncing the
/// browser or/and in onboarding"): *Let agents use your browser* as one switch, and while it is on, its two profiles.
/// The same model and the same turn-off question as Settings > Agents.
struct AgentBrowserSourceOffer: View {
    @State private var model = AgentHarnessModel()
    @State private var confirmingOff = false

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.spacingSM) {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(Copy.AgentHarness.title(.browser)).font(CicadaTheme.metaMediumFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                    Text(Copy.AgentHarness.line(.browser)).font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                }
                Spacer(minLength: CicadaTheme.spacingSM)
                Toggle(Copy.AgentHarness.title(.browser), isOn: Binding(get: { model.status.browser.on }, set: { on in
                    if on { Task { await model.set(.browser, on: true) } } else { confirmingOff = true }
                }))
                .toggleStyle(.switch).controlSize(.small).labelsHidden()
                .disabled(!model.loaded || model.busy != nil)
            }
            if model.status.browser.on { AgentBrowserProfilePicker(model: model) }
        }
        .padding(CicadaTheme.spacingMD)
        .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(CicadaTheme.bgSelected))
        .task { await model.refresh() }
        .confirmationDialog(Copy.AgentHarness.offTitle(.browser), isPresented: $confirmingOff) {
            Button(Copy.AgentHarness.turnOff, role: .destructive) { Task { await model.set(.browser, on: false) } }
            Button(Copy.cancelAction, role: .cancel) {}
        } message: {
            Text(Copy.AgentHarness.stops(.browser))
        }
    }
}
