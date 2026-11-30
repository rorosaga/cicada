import SwiftUI

/// ROR-162 (G250) — the Agents page's *Browser for agents*: a Chrome of its own, on its own profile and loopback port,
/// that agents drive without Chrome's "Allow remote debugging?" sheet. One neutral button opens it (DR-40), its state in
/// words beside the title, the switch that makes agents use it by default, the plain warning that any program on this
/// Mac can drive it, then the sites agents read, each with *Sign in*, which opens that site's sign-in page in it, and
/// *Signed in* once its session cookie exists in that profile (`AgentBrowserSessions`: names and domains, never a value).
///
/// Opening runs the launcher as the app's own child on the person's click (`CicadaRuntime.agentBrowserArgv`) — the
/// backend never starts a browser. The status is `GET /agents/browser` (asks the port, nothing else), polled while the
/// card shows; not a Store domain, held here.
struct AgentBrowserCard: View {
    /// The status read; injected by the render test, `GET /agents/browser` otherwise.
    var load: () async throws -> AgentBrowserStatus = { try await APIClient.shared.fetchAgentBrowser() }
    @State private var status = AgentBrowserStatus()
    @State private var loaded = false
    @State private var busy: String?
    @State private var problem: String?
    @State private var signedIn: Set<String> = []

    var body: some View {
        SettingsRow(.agentBrowser, title: Copy.AgentBrowser.title, detail: detail) {
            NeutralButton(title: busy == "" ? Copy.AgentBrowser.opening : Copy.AgentBrowser.open, size: .compact,
                          isDisabled: busy != nil) { launch(nil) }
        } below: {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                caption(Copy.AgentBrowser.anyProgram)
                if let problem { caption(Copy.AgentBrowser.failed(problem)) }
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
                if loaded {
                    SectionLabel(Copy.AgentBrowser.sitesLabel)
                    if status.sites.isEmpty {
                        caption(Copy.AgentBrowser.noSites)
                    } else {
                        VStack(alignment: .leading, spacing: 0) {
                            ForEach(status.sites) { site in
                                HStack(spacing: CicadaTheme.spacingSM) {
                                    Text(site.name)
                                        .font(CicadaTheme.metaFont)
                                        .foregroundStyle(CicadaTheme.textPrimary)
                                    Spacer(minLength: CicadaTheme.spacingSM)
                                    if signedIn.contains(site.site) {
                                        Text(Copy.AgentBrowser.signedIn)
                                            .font(CicadaTheme.captionFont)
                                            .foregroundStyle(CicadaTheme.textTertiary)
                                    }
                                    TextButton(title: signedIn.contains(site.site) ? Copy.AgentBrowser.open
                                                                                    : Copy.AgentBrowser.signIn,
                                               inline: true) { launch(site) }
                                        .disabled(busy != nil)
                                }
                                .padding(.vertical, CicadaTheme.spacingXS)
                            }
                        }
                    }
                }
            }
        }
        .task { await poll() }
    }

    private var detail: String {
        status.running ? Copy.AgentBrowser.running : status.setUp ? Copy.AgentBrowser.stopped : Copy.AgentBrowser.notSetUp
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
            try? await Task.sleep(for: .seconds(4))
        }
    }

    private func refresh() async {
        if let answer = try? await load() {
            status = answer
            loaded = true
            let profile = CicadaRuntime.current.cicadaHome.appendingPathComponent("agent-chrome")
            let sites = answer.sites
            signedIn = answer.setUp ? await Task.detached { AgentBrowserSessions.signedIn(profile: profile, sites: sites) }.value
                                    : []
        }
    }

    /// Runs the launcher (and a site's sign-in page) as the app's own child; `busy` is the site, or "" for Open.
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
            }
            busy = nil
            await refresh()
        }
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
