import SwiftUI

/// Ruling 51g (G132, owner 2026-12-04: "i think we should go with tailscale as default"): Settings → Devices' row for
/// Cicada's own Tailscale connection, after Rex's. One click: *Connect* starts the node and opens Tailscale's sign-in in
/// the browser; the row waits, then says where the person's devices reach this Mac. When the tailnet has HTTPS off, one
/// button opens Tailscale's DNS settings. *Turn off* keeps the sign-in; *Sign out* asks first. `GET /devices/tailnet`
/// is not a Store domain: read on appear, every 2 s while a sign-in or a certificate is pending, else every 30 s.
struct TailnetSection: View {
    /// Whether Cicada's node serves this Mac now; the page shows the Tailscale app's guided step only when it does not.
    @Binding var serving: Bool
    /// Whether this install has a node at all (`missing` and `disabled` do not).
    @Binding var available: Bool

    @State private var node: TailnetNode?
    @State private var busy = false
    @State private var problem: String?
    @State private var confirmSignOut = false
    /// The sign-in page opened by this Connect, so a later poll never opens it a second time.
    @State private var openedAuth: String?

    var body: some View {
        if let node, TailnetText.shows(node) {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Text(Copy.DevicesPage.Tailnet.title)
                        .font(CicadaTheme.rowFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                    Spacer(minLength: CicadaTheme.spacingSM)
                    StatusDot(word: TailnetText.word(node), on: TailnetText.on(node))
                }
                ForEach(TailnetText.lines(node), id: \.self) { caption($0) }
                actions(node)
                if let problem {
                    Text(problem)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.danger)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(CicadaTheme.spacingMD)
            .accessibilityIdentifier("devices.tailnet")
            .confirmationDialog(Copy.DevicesPage.Tailnet.signOutTitle, isPresented: $confirmSignOut,
                                titleVisibility: .visible) {
                Button(Copy.DevicesPage.Tailnet.signOut, role: .destructive) { Task { await act(.logout) } }
                Button(Copy.DevicesPage.Tailnet.cancel, role: .cancel) {}
            } message: {
                Text(Copy.DevicesPage.Tailnet.signOutMessage)
            }
            .task(id: TailnetText.pollSeconds(node)) { await poll() }
        } else {
            Color.clear.frame(height: 0).task { await load() }
        }
    }

    @ViewBuilder private func actions(_ node: TailnetNode) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            switch TailnetText.step(node) {
            case .connect:
                PrimaryActionButton(title: busy ? Copy.DevicesPage.Tailnet.connecting : Copy.DevicesPage.Tailnet.connect) {
                    Task { await act(.on) }
                }
                .disabled(busy)
                .accessibilityIdentifier("devices.tailnet.connect")
            case .signIn:
                if let auth = node.authUrl.flatMap(URL.init(string:)) {
                    NeutralButton(title: Copy.DevicesPage.Tailnet.reopen, size: .compact) { NSWorkspace.shared.open(auth) }
                        .accessibilityIdentifier("devices.tailnet.reopen")
                }
                TextButton(title: Copy.DevicesPage.Tailnet.cancel, inline: true) { Task { await act(.off) } }
                    .accessibilityIdentifier("devices.tailnet.cancel")
            case .https:
                NeutralButton(title: Copy.DevicesPage.Tailnet.openDNS, size: .compact) {
                    NSWorkspace.shared.open(Copy.DevicesPage.Tailnet.dnsURL)
                }
                .accessibilityIdentifier("devices.tailnet.dns")
                TextButton(title: Copy.DevicesPage.Tailnet.turnOff, inline: true) { Task { await act(.off) } }
            case .ready:
                TextButton(title: Copy.DevicesPage.Tailnet.turnOff, inline: true, flushLeading: true) {
                    Task { await act(.off) }
                }
                .accessibilityIdentifier("devices.tailnet.off")
                TextButton(title: Copy.DevicesPage.Tailnet.signOut, inline: true) { confirmSignOut = true }
                    .accessibilityIdentifier("devices.tailnet.signOut")
            case .wait:
                ProgressView().controlSize(.small)
                TextButton(title: Copy.DevicesPage.Tailnet.cancel, inline: true) { Task { await act(.off) } }
            case .none:
                EmptyView()
            }
            if busy { ProgressView().controlSize(.small) }
        }
    }

    private func caption(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .textSelection(.enabled)
    }

    private func load() async {
        guard let answer = try? await APIClient.shared.fetchTailnet() else {
            available = false
            return
        }
        apply(answer)
    }

    private func apply(_ answer: TailnetNode) {
        node = answer
        serving = TailnetText.step(answer) == .ready
        available = !["missing", "disabled"].contains(answer.state)
        // One click: the sign-in this Connect asked for opens by itself, once.
        if busy || openedAuth != nil, answer.state == "needs_login", let raw = answer.authUrl, raw != openedAuth,
           let url = URL(string: raw), url.scheme == "https" {
            openedAuth = raw
            NSWorkspace.shared.open(url)
        }
        if answer.state == "running" { openedAuth = nil }
    }

    private func poll() async {
        while !Task.isCancelled {
            let seconds = node.map(TailnetText.pollSeconds) ?? 30
            try? await Task.sleep(for: .seconds(seconds))
            if Task.isCancelled { break }
            await load()
        }
    }

    private func act(_ action: TailnetAction) async {
        busy = true
        problem = nil
        if action == .on { openedAuth = "" }
        defer { busy = false }
        do {
            apply(try await APIClient.shared.tailnet(action))
            if action != .on { openedAuth = nil }
        } catch {
            problem = ConnectionModelText.detail(error)?.text ?? Copy.DevicesPage.Tailnet.failed
        }
    }
}

/// The row's words and its one next step, pure (tested).
enum TailnetText {
    enum Step: Equatable { case connect, signIn, https, ready, wait, none }

    /// `missing` and `disabled` draw no row of their own: the Tailscale app's guided step is the page's whole answer.
    static func shows(_ node: TailnetNode) -> Bool { !["missing", "disabled"].contains(node.state) }

    static func step(_ node: TailnetNode) -> Step {
        switch node.state {
        case "off": return .connect
        case "needs_login": return node.authUrl == nil ? .wait : .signIn
        case "starting": return node.on ? .wait : .connect
        case "running":
            if node.https == "available", node.url != nil { return .ready }
            return node.https == "off" ? .https : .wait
        default: return .none
        }
    }

    static func word(_ node: TailnetNode) -> String {
        switch step(node) {
        case .ready: Copy.Status.connected
        case .signIn: Copy.DevicesPage.Tailnet.signIn
        case .wait, .https: Copy.DevicesPage.Tailnet.starting
        case .connect, .none: Copy.Status.off
        }
    }

    static func on(_ node: TailnetNode) -> Bool { step(node) == .ready }

    static func lines(_ node: TailnetNode) -> [String] {
        switch step(node) {
        case .connect: return [Copy.DevicesPage.Tailnet.intro]
        case .signIn: return [Copy.DevicesPage.Tailnet.finishSignIn]
        case .https: return [Copy.DevicesPage.Tailnet.httpsNeeded]
        case .wait:
            return [node.state == "running" ? Copy.DevicesPage.Tailnet.gettingCertificate
                                            : Copy.DevicesPage.Tailnet.preparing]
        case .ready:
            var out = [Copy.DevicesPage.Tailnet.reachedAt(node.dnsName ?? host(node.url) ?? "")]
            if let login = node.login, !login.isEmpty { out.append(Copy.DevicesPage.Tailnet.signedInAs(login)) }
            return out
        case .none: return []
        }
    }

    /// Quick while something is about to change (a sign-in, a certificate), slow once it settled.
    static func pollSeconds(_ node: TailnetNode) -> Int {
        switch step(node) {
        case .signIn, .wait, .https: 2
        default: 30
        }
    }

    private static func host(_ raw: String?) -> String? { raw.flatMap(URL.init(string:))?.host }
}
