import AppKit
import SwiftUI
import CicadaUI

/// Ruling 51g (G132, owner 2026-12-04: "i think we should go with tailscale as default"), laid out after Rex's own
/// Settings > Server > Tailscale (owner 2026-12-05: "exactly as seamless as Rex"): one *Tailscale* card, in Rex's order.
/// The account (who signed in, Sign In… or Sign Out…), *Serve over Tailscale* (the switch: off keeps the sign-in),
/// *Limit access to your Tailscale account* (always on here: the node admits only the person's own untagged devices),
/// *Control Server*, then *Preferred Hostname*. The address and its Pair button sit above, on the devices card, as Rex's
/// Remote Address does. `GET /devices/tailnet` is not a Store domain: read on appear, every 2 s while a sign-in or a
/// certificate is pending, else every 30 s. `more` ends the card (the Tailscale app's fallback).
struct TailnetSection<More: View>: View {
    /// Whether Cicada's node serves this Mac now; the page shows the Tailscale app's guided step only when it does not.
    @Binding var serving: Bool
    /// Whether this install has a node at all (`missing` and `disabled` do not).
    @Binding var available: Bool
    /// The HTTPS address the node serves, for the Remote Address row.
    @Binding var address: String?
    @ViewBuilder var more: () -> More

    @State private var node: TailnetNode?
    @State private var busy = false
    @State private var problem: String?
    @State private var confirmSignOut = false
    /// The sign-in page opened by this Connect, so a later poll never opens it a second time.
    @State private var openedAuth: String?
    @State private var hostname = ""
    /// The name a save is sending now: Return and then leaving the field ask for the same save once.
    @State private var savingHostname: String?
    @FocusState private var editingHostname: Bool

    var body: some View {
        if let node, TailnetText.shows(node) {
            SettingsGroupCard(header: Copy.DevicesPage.Tailnet.title) {
                accountRow(node)
                SettingsDivider()
                row(Copy.DevicesPage.Tailnet.serveTitle, detail: Copy.DevicesPage.Tailnet.serveDetail) {
                    Toggle(Copy.DevicesPage.Tailnet.serveTitle, isOn: Binding(
                        get: { node.on }, set: { on in Task { await act(on ? .on : .off) } }))
                        .toggleStyle(.switch)
                        .controlSize(.mini)
                        .labelsHidden()
                        .disabled(busy)
                        .accessibilityIdentifier("devices.tailnet.serve")
                } below: {
                    serveNote(node)
                }
                SettingsDivider()
                row(Copy.DevicesPage.Tailnet.limitTitle, detail: Copy.DevicesPage.Tailnet.limitDetail(node.login)) {
                    value(Copy.DevicesPage.Tailnet.alwaysOn)
                }
                SettingsDivider()
                row(Copy.DevicesPage.Tailnet.controlTitle) { value(TailnetText.controlName(node)) }
                SettingsDivider()
                row(Copy.DevicesPage.Tailnet.hostnameTitle, detail: Copy.DevicesPage.Tailnet.hostnameDetail) {
                    TextField(Copy.DevicesPage.Tailnet.hostnameLabel, text: $hostname)
                        .textFieldStyle(.roundedBorder)
                        .font(CicadaTheme.bodyFont)
                        .labelsHidden()
                        .frame(width: CicadaTheme.scaled(200))
                        .focused($editingHostname)
                        .onSubmit { Task { await saveHostname() } }
                        .disabled(busy)
                        .accessibilityIdentifier("devices.tailnet.hostname")
                }
                if let problem {
                    Text(problem)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.danger)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, CicadaTheme.spacingMD)
                        .padding(.bottom, CicadaTheme.spacingSM)
                }
                more()
            }
            .settingsRow(.tailscale)
            .accessibilityIdentifier("devices.tailnet")
            .confirmationDialog(Copy.DevicesPage.Tailnet.signOutTitle, isPresented: $confirmSignOut,
                                titleVisibility: .visible) {
                Button(Copy.DevicesPage.Tailnet.signOut, role: .destructive) { Task { await act(.logout) } }
                Button(Copy.DevicesPage.Tailnet.cancel, role: .cancel) {}
            } message: {
                Text(Copy.DevicesPage.Tailnet.signOutMessage)
            }
            .onChange(of: editingHostname) { _, editing in
                if !editing { Task { await saveHostname() } }
            }
            .task(id: TailnetText.pollSeconds(node)) { await poll() }
        } else {
            Color.clear.frame(height: 0).task { await load() }
        }
    }

    /// Rex's first row: Tailscale's mark, who is signed in, and the one account action.
    private func accountRow(_ node: TailnetNode) -> some View {
        let account = TailnetText.account(node)
        return ConnectionLine(logo: "tailscale", name: account.title, detail: account.detail) {
            switch account.action {
            case .signIn:
                PrimaryActionButton(title: busy ? Copy.DevicesPage.Tailnet.connecting
                                                : Copy.DevicesPage.Tailnet.signInButton) {
                    Task { await act(.on) }
                }
                .disabled(busy)
                .accessibilityIdentifier("devices.tailnet.connect")
            case .reopen:
                if let auth = node.authUrl.flatMap(URL.init(string:)) {
                    NeutralButton(title: Copy.DevicesPage.Tailnet.reopenButton, size: .compact) {
                        NSWorkspace.shared.open(auth)
                    }
                    .accessibilityIdentifier("devices.tailnet.reopen")
                }
                NeutralButton(title: Copy.DevicesPage.Tailnet.cancel, size: .compact) { Task { await act(.off) } }
                    .accessibilityIdentifier("devices.tailnet.cancel")
            case .wait:
                ProgressView().controlSize(.small)
                NeutralButton(title: Copy.DevicesPage.Tailnet.cancel, size: .compact) { Task { await act(.off) } }
                    .accessibilityIdentifier("devices.tailnet.cancel")
            case .signOut:
                NeutralButton(title: Copy.DevicesPage.Tailnet.signOutButton, size: .compact) { confirmSignOut = true }
                    .disabled(busy)
                    .accessibilityIdentifier("devices.tailnet.signOut")
            }
        } below: {
            EmptyView()
        }
    }

    /// What the switch is waiting on, under it: HTTPS off for the tailnet (one button), or the first certificate.
    @ViewBuilder private func serveNote(_ node: TailnetNode) -> some View {
        switch TailnetText.step(node) {
        case .https:
            HStack(spacing: CicadaTheme.spacingSM) {
                caption(Copy.DevicesPage.Tailnet.httpsNeeded)
                Spacer(minLength: CicadaTheme.spacingSM)
                NeutralButton(title: Copy.DevicesPage.Tailnet.openDNS, size: .compact) {
                    NSWorkspace.shared.open(Copy.DevicesPage.Tailnet.dnsURL)
                }
                .accessibilityIdentifier("devices.tailnet.dns")
            }
        case .wait where node.state == "running":
            caption(TailnetText.certificateNote(node)).help(node.httpsError ?? "")
        default:
            EmptyView()
        }
    }

    /// A row in Settings' own shape (`SettingsRow`'s type and spacing), without a search anchor of its own: the card
    /// is the anchor.
    private func row<Control: View, Below: View>(_ title: String, detail: String? = nil,
                                                 @ViewBuilder control: () -> Control,
                                                 @ViewBuilder below: () -> Below) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(title)
                        .font(CicadaTheme.font(size: 15, weight: .medium))
                        .foregroundStyle(CicadaTheme.textPrimary)
                    if let detail {
                        Text(detail)
                            .font(CicadaTheme.metaFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer(minLength: CicadaTheme.scaled(16))
                control()
            }
            below()
        }
        .padding(.vertical, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
        .padding(.horizontal, CicadaTheme.spacingMD)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func row<Control: View>(_ title: String, detail: String? = nil,
                                    @ViewBuilder control: () -> Control) -> some View {
        row(title, detail: detail, control: control, below: { EmptyView() })
    }

    private func value(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.bodyFont)
            .foregroundStyle(CicadaTheme.textTertiary)
    }

    private func caption(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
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
        address = serving ? answer.url : nil
        available = !["missing", "disabled"].contains(answer.state)
        if !editingHostname { hostname = answer.hostname ?? "" }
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
            problem = TailnetText.failure(action, error)
        }
    }

    /// Rex saves the name when the field is left or Return is pressed; nothing changed, nothing sent.
    private func saveHostname() async {
        let wanted = TailnetText.cleanHostname(hostname)
        guard let node, wanted != (node.hostname ?? ""), wanted != savingHostname else { return }
        savingHostname = wanted
        busy = true
        problem = nil
        defer { busy = false; savingHostname = nil }
        do {
            apply(try await APIClient.shared.tailnetHostname(wanted))
        } catch {
            hostname = node.hostname ?? ""
            problem = TailnetText.failure(nil, error)
        }
    }
}

/// The card's words and its one next step, pure (tested).
enum TailnetText {
    enum Step: Equatable { case connect, signIn, https, ready, wait, none }
    enum AccountAction: Equatable { case signIn, reopen, wait, signOut }

    /// `missing` and `disabled` draw no card of their own: the Tailscale app's guided step is the page's whole answer.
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

    /// Running, with no address yet: the first certificate on its way, or one that failed and is tried again (the node
    /// answers `pending` with the reason; `off` stays the tailnet's own MagicDNS and HTTPS switches).
    static func certificateNote(_ node: TailnetNode) -> String {
        (node.httpsError ?? "").isEmpty
            ? Copy.DevicesPage.Tailnet.gettingCertificate : Copy.DevicesPage.Tailnet.certificateFailed
    }

    static func on(_ node: TailnetNode) -> Bool { step(node) == .ready }

    /// Rex's account row: signed in (with or without serving), signing in, or not signed in.
    static func account(_ node: TailnetNode) -> (title: String, detail: String, action: AccountAction) {
        let signedIn = node.login.map { !$0.isEmpty } ?? false
        switch step(node) {
        case .signIn:
            return (Copy.DevicesPage.Tailnet.signingInTitle, Copy.DevicesPage.Tailnet.finishSignIn, .reopen)
        case .wait where node.state != "running":
            return (Copy.DevicesPage.Tailnet.signingInTitle, Copy.DevicesPage.Tailnet.preparing, .wait)
        default:
            guard signedIn, let login = node.login else {
                return (Copy.DevicesPage.Tailnet.title, Copy.DevicesPage.Tailnet.signedOutDetail, .signIn)
            }
            return (Copy.DevicesPage.Tailnet.signedInTitle, Copy.DevicesPage.Tailnet.signedInAs(login), .signOut)
        }
    }

    /// *Control Server*: Tailscale's own, or the host of the one the person named.
    static func controlName(_ node: TailnetNode) -> String {
        node.controlUrl.flatMap(URL.init(string:))?.host ?? Copy.DevicesPage.Tailnet.controlDefault
    }

    /// What the field sends: trimmed, lower case (the backend checks the rest and answers a sentence).
    static func cleanHostname(_ raw: String) -> String {
        raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    }

    /// What went wrong, in two parts: the step (`nil` is the hostname), then the backend's own sentence, else why
    /// there is none.
    static func failure(_ action: TailnetAction?, _ error: Error) -> String {
        let step = switch action {
        case .on: Copy.DevicesPage.Tailnet.failedOn
        case .off: Copy.DevicesPage.Tailnet.failedOff
        case .logout: Copy.DevicesPage.Tailnet.failedSignOut
        case nil: Copy.DevicesPage.Tailnet.failedHostname
        }
        let why: String
        if let detail = ConnectionModelText.detail(error) {
            why = detail.text.flatMap { $0.isEmpty ? nil : $0 } ?? Copy.DevicesPage.Tailnet.serverError(detail.code)
        } else {
            why = Copy.DevicesPage.Tailnet.noAnswer
        }
        return "\(step) \(why)"
    }

    /// Quick while something is about to change (a sign-in, a certificate), slow once it settled.
    static func pollSeconds(_ node: TailnetNode) -> Int {
        switch step(node) {
        case .signIn, .wait, .https: 2
        default: 30
        }
    }
}
