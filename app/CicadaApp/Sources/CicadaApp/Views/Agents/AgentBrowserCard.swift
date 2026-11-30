import SwiftUI

/// ROR-162 (G250) — the Agents page's *Browser for agents*: a Chrome of its own, on its own profile and loopback port,
/// that agents drive without Chrome's "Allow remote debugging?" sheet. A short guided flow (owner 2026-12-01): its state
/// first, in one line with a dot; the plain warning that any program on this Mac can drive it; then the sites agents
/// read with a progress line ("2 of 6 signed in"), each with *Sign in*, which opens that site's sign-in page in a new
/// tab there and turns into *Signed in* on its own once that site's session cookie exists in that profile
/// (`AgentBrowserSessions`: names and domains, never a value); the switch last. One neutral button, *Open* (DR-40),
/// starts it or brings it to the front.
///
/// Opening runs the launcher as the app's own child on the person's click (`CicadaRuntime.agentBrowserArgv`) — the
/// backend never starts a browser. The status is `GET /agents/browser` (asks the port, nothing else), polled while the
/// card shows, faster while a sign-in is under way; not a Store domain, held here.
struct AgentBrowserCard: View {
    /// The status read; injected by the render test, `GET /agents/browser` otherwise.
    var load: () async throws -> AgentBrowserStatus = { try await APIClient.shared.fetchAgentBrowser() }
    /// Which sites have a session cookie; injected by the render test, the agent profile's own store otherwise.
    var sessions: (AgentBrowserStatus) async -> Set<String> = AgentBrowserCard.profileSessions
    @State private var status = AgentBrowserStatus()
    @State private var loaded = false
    @State private var busy: String?
    @State private var problem: String?
    @State private var signedIn: Set<String> = []
    /// Sites whose *Sign in* the person clicked and that are not signed in yet.
    @State private var waiting: Set<String> = []

    var body: some View {
        SettingsRow(.agentBrowser, title: Copy.AgentBrowser.title) {
            NeutralButton(title: busy == "" ? Copy.AgentBrowser.opening : Copy.AgentBrowser.open, size: .compact,
                          isDisabled: busy != nil) { launch(nil) }
        } below: {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    stateLine
                    caption(Copy.AgentBrowser.anyProgram)
                    if let problem { caption(Copy.AgentBrowser.failed(problem)) }
                }
                if loaded { siteList }
                if status.setUp {
                    Toggle(Copy.AgentBrowser.forAgents, isOn: Binding(get: { status.forAgents }, set: { on in
                        status.forAgents = on
                        Task {
                            if let answer = try? await APIClient.shared.setAgentBrowserForAgents(on) { status = answer }
                        }
                    }))
                    .toggleStyle(.switch)
                    .controlSize(.mini)
                    .font(CicadaTheme.captionFont)
                    .help(Copy.AgentBrowser.forAgentsHelp)
                }
            }
        }
        .task { await poll() }
    }

    /// "● Running — agents drive it …": the state first, in words and a dot.
    private var stateLine: some View {
        let (word, hint) = status.running ? (Copy.AgentBrowser.running, Copy.AgentBrowser.runningHint)
            : status.setUp ? (Copy.AgentBrowser.stopped, Copy.AgentBrowser.stoppedHint)
            : (Copy.AgentBrowser.notSetUp, Copy.AgentBrowser.notSetUpHint)
        return HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
            Circle()
                .fill(status.running ? CicadaTheme.success : CicadaTheme.textQuaternary)
                .frame(width: CicadaTheme.scaled(7), height: CicadaTheme.scaled(7))
                .alignmentGuide(.firstTextBaseline) { $0[VerticalAlignment.center] + CicadaTheme.scaled(4) }
            (Text(word).foregroundStyle(CicadaTheme.textPrimary).fontWeight(.medium)
                + Text("  " + hint).foregroundStyle(CicadaTheme.textSecondary))
                .font(CicadaTheme.metaFont)
                .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private var siteList: some View {
        let progress = AgentBrowserProgress(sites: status.sites, signedIn: signedIn)
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            HStack(alignment: .firstTextBaseline) {
                SectionLabel(Copy.AgentBrowser.sitesLabel)
                Spacer(minLength: CicadaTheme.spacingSM)
                if progress.total > 0 {
                    Text(Copy.AgentBrowser.progress(progress.done, of: progress.total))
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(progress.complete ? CicadaTheme.success : CicadaTheme.textTertiary)
                        .monospacedDigit()
                }
            }
            if progress.total > 0 { progressBar(progress) }
            if status.sites.isEmpty {
                caption(Copy.AgentBrowser.noSites)
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(status.sites) { site in siteRow(site) }
                }
            }
        }
    }

    private func progressBar(_ progress: AgentBrowserProgress) -> some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(CicadaTheme.borderLight)
                Capsule().fill(CicadaTheme.progressFill)
                    .frame(width: geo.size.width * CGFloat(progress.done) / CGFloat(max(progress.total, 1)))
            }
        }
        .frame(height: CicadaTheme.scaled(3))
        .accessibilityHidden(true)
    }

    private func siteRow(_ site: AgentBrowserStatus.Site) -> some View {
        let done = signedIn.contains(site.site)
        return HStack(spacing: CicadaTheme.spacingSM) {
            Text(site.name)
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textPrimary)
            Spacer(minLength: CicadaTheme.spacingSM)
            if done {
                HStack(spacing: CicadaTheme.spacingXS) {
                    Text(Copy.AgentBrowser.signedIn)
                    Image(systemName: "checkmark")
                }
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.success)
                // Lined up with the *Sign in* buttons around it: their inset and their height.
                .padding(.trailing, TextButton.inset(inline: true))
                .frame(height: CicadaTheme.scaled(22))
                .accessibilityElement(children: .combine)
            } else {
                if busy == site.site {
                    caption(Copy.AgentBrowser.opening)
                } else if waiting.contains(site.site) {
                    caption(Copy.AgentBrowser.waiting)
                } else if site.session == nil {
                    caption(Copy.AgentBrowser.unchecked)
                }
                TextButton(title: Copy.AgentBrowser.signIn, inline: true) { launch(site) }
                    .disabled(busy != nil)
            }
        }
        .padding(.vertical, CicadaTheme.spacingXS)
    }

    private func caption(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.textTertiary)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func poll() async {
        while !Task.isCancelled {
            await refresh()
            try? await Task.sleep(for: .seconds(waiting.isEmpty ? 4 : 2))
        }
    }

    private func refresh() async {
        if let answer = try? await load() {
            status = answer
            loaded = true
            signedIn = await sessions(answer)
            waiting.subtract(signedIn)
        }
    }

    static func profileSessions(_ status: AgentBrowserStatus) async -> Set<String> {
        guard status.setUp else { return [] }
        let profile = CicadaRuntime.current.cicadaHome.appendingPathComponent("agent-chrome")
        let sites = status.sites
        return await Task.detached { AgentBrowserSessions.signedIn(profile: profile, sites: sites) }.value
    }

    /// Runs the launcher (and a site's sign-in page) as the app's own child; `busy` is the site, or "" for Open. The
    /// launcher starts the browser, or brings the running one to the front (a new tab for a sign-in page).
    private func launch(_ site: AgentBrowserStatus.Site?) {
        let runtime = CicadaRuntime.current
        let argv = runtime.agentBrowserArgv + (site.map { [$0.signInUrl] } ?? [])
        guard let executable = argv.first else { return }
        busy = site?.site ?? ""
        problem = nil
        Task {
            var env = ProcessInfo.processInfo.environment
            env["CICADA_HOME"] = runtime.cicadaHome.path
            let out = await ChildProcess.run(URL(fileURLWithPath: executable), arguments: Array(argv.dropFirst()),
                                             environment: env, timeout: 40)
            if out.status != 0 || out.launchFailed || out.timedOut {
                problem = AgentBrowserLaunch.why(out)
            } else if let site {
                waiting.insert(site.site)
            }
            busy = nil
            await refresh()
        }
    }
}

/// The progress line's numbers, pure (tested): only sites Cicada can check count, so the line can reach "All".
struct AgentBrowserProgress: Equatable {
    let done: Int
    let total: Int
    var complete: Bool { total > 0 && done == total }

    init(sites: [AgentBrowserStatus.Site], signedIn: Set<String>) {
        let checkable = sites.filter { $0.session != nil }
        total = checkable.count
        done = checkable.filter { signedIn.contains($0.site) }.count
    }
}

/// The launcher's answer in words, pure (tested): its last line on failure, else a plain fallback.
enum AgentBrowserLaunch {
    static func why(_ out: ChildProcess.Output) -> String {
        if out.launchFailed { return "Cicada's launcher was not found" }
        if out.timedOut { return "it took too long" }
        return out.stderr.split(whereSeparator: \.isNewline).last.map(String.init) ?? ""
    }
}
