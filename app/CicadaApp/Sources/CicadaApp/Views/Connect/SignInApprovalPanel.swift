import SwiftUI
import CicadaUI

/// Ruling 32's one way a sign-in is approved, shared by Settings → Devices, the per-provider walkthrough and the
/// notch (owner 2026-12-02): the code from the person's own browser page in, the app that started it shown with its
/// mark and where it returns, what it may do and for how long, Approve, then a green check.
///
/// The code is pasted or typed here, never carried in by a click or a link. The panel finds the sign-in as soon as the
/// field holds a whole code (`RemoteSignInText.normalizedCode` forgives spaces, invisible characters, dashes, case,
/// width, and finds a code inside longer pasted text), so there is no Find button to press.
struct SignInApprovalPanel: View {
    enum Style { case settings, notch }

    /// The provider the person is connecting (a walkthrough, the notch). A code from another app still approves, with
    /// a line that says whose it is.
    var expected: RemoteApp? = nil
    var style: Style = .settings
    var initialCode: String = ""
    let onApproved: (RemoteConnector) -> Void
    /// Shown as Cancel in every state when set; without it Cancel appears only once a sign-in is found.
    var onCancel: (() -> Void)? = nil

    init(expected: RemoteApp? = nil, style: Style = .settings, initialCode: String = "",
         onApproved: @escaping (RemoteConnector) -> Void, onCancel: (() -> Void)? = nil) {
        self.expected = expected
        self.style = style
        self.initialCode = initialCode
        self.onApproved = onApproved
        self.onCancel = onCancel
        _typed = State(initialValue: initialCode)
    }

    /// A state drawn as is, for the offscreen render tests (`SignInApprovalRenderTests`): no lookup runs.
    init(rendering match: RemoteSignInMatch?, approved: RemoteConnector? = nil, expected: RemoteApp? = nil,
         style: Style = .settings) {
        self.init(expected: expected, style: style, initialCode: match == nil ? "" : "ABCD-EFGH", onApproved: { _ in })
        _match = State(initialValue: match)
        _matchedCode = State(initialValue: match == nil ? nil : "ABCD-EFGH")
        _scopes = State(initialValue: match?.initialScopes ?? RemoteScope.defaults)
        _approved = State(initialValue: approved)
        _checkShown = State(initialValue: approved != nil)
    }

    @State private var typed: String
    @State private var match: RemoteSignInMatch?
    @State private var matchedCode: String?
    @State private var scopes: Set<RemoteScope> = RemoteScope.defaults
    @State private var expiry: RemoteExpiry = .thirtyDays
    @State private var problem: String?
    @State private var busy = false
    @State private var approved: RemoteConnector?
    @State private var checkShown = false
    /// The app the person says this is, when nothing they started says it (`SignInApprovalText.names`).
    @State private var named: RemoteApp?
    @State private var replacing = false
    @FocusState private var fieldFocused: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorScheme) private var colorScheme

    private var ink: SignInApprovalInk { SignInApprovalInk(style: style) }
    private var whose: RemoteApp? { named ?? expected }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            if let approved {
                done(approved)
            } else if let match {
                details(match)
            } else {
                entry
            }
            if let problem {
                Text(problem)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .animation(CicadaMotion.standard(reduceMotion: reduceMotion), value: match?.ref)
        .animation(CicadaMotion.standard(reduceMotion: reduceMotion), value: approved?.id)
        .task(id: RemoteSignInText.normalizedCode(typed)) { await findWhenWhole() }
    }

    // MARK: - Entry

    private var entry: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.spacingSM) {
                TextField("", text: $typed, prompt: Text("ABCD-EFGH").foregroundStyle(ink.tertiary))
                    .textFieldStyle(.plain)
                    .font(CicadaTheme.font(size: style == .notch ? 20 : 22, weight: .semibold, design: .monospaced))
                    .foregroundStyle(ink.primary)
                    .focused($fieldFocused)
                    .padding(.horizontal, CicadaTheme.spacingMD)
                    .frame(height: CicadaTheme.scaled(style == .notch ? 40 : 44))
                    .background(ink.field, in: CicadaTheme.shape(CicadaTheme.scaled(10)))
                    .overlay(CicadaTheme.shape(CicadaTheme.scaled(10))
                        .strokeBorder(fieldFocused ? ink.focusRing : ink.ring, lineWidth: 1))
                    .frame(maxWidth: CicadaTheme.scaled(240))
                    .onSubmit { Task { await find() } }
                    .accessibilityLabel("Code from the sign-in page")
                if busy { ProgressView().controlSize(.small) }
                Spacer(minLength: 0)
                if let onCancel { cancelButton(onCancel) }
            }
            Text("Paste the code the sign-in page shows. Nothing connects without it.")
                .font(CicadaTheme.captionFont)
                .foregroundStyle(ink.tertiary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .onAppear { fieldFocused = true }
    }

    // MARK: - Found

    @ViewBuilder
    private func details(_ match: RemoteSignInMatch) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
            RemoteAppMark(app: SignInApprovalText.shownApp(expected: whose, found: match), size: CicadaTheme.scaled(36))
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(SignInApprovalText.shownTitle(expected: whose, found: match))
                    .font(CicadaTheme.bodyFont.weight(.semibold))
                    .foregroundStyle(ink.primary)
                    .lineLimit(2)
                Text(match.detail)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(ink.secondary)
            }
            Spacer(minLength: 0)
        }
        if let mismatch = SignInApprovalText.mismatch(expected: expected, found: match) {
            notice(mismatch)
        }
        if match.loopback {
            notice("Any program on that device could have started this. Approve only if it was you.")
        }
        if SignInApprovalText.asksWhose(expected: expected, found: match) { naming(match) }
        ScopeChips(selected: $scopes, ink: ink)
        if let line = SignInApprovalText.replaceLine(expected: whose, found: match) {
            Toggle(isOn: $replacing) {
                Text(line)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(ink.secondary)
            }
            .toggleStyle(.checkbox)
            .environment(\.colorScheme, style == .notch ? .dark : colorScheme)
        }
        HStack(spacing: CicadaTheme.spacingSM) {
            Picker("Expires", selection: $expiry) {
                ForEach(RemoteExpiry.allCases) { Text($0.title).tag($0) }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .fixedSize()
            .environment(\.colorScheme, style == .notch ? .dark : colorScheme)
            Spacer(minLength: 0)
            cancelButton { reset(); onCancel?() }
            approveButton
        }
        Text(RemoteScope.summary(scopes))
            .font(CicadaTheme.captionFont)
            .foregroundStyle(ink.tertiary)
            .fixedSize(horizontal: false, vertical: true)
    }

    /// Cicada cannot tell which app a registered sign-in is, and its return address proves nothing (security review of
    /// #359), so the person says: one tap gives it the app's mark, name and starting permissions.
    private func naming(_ match: RemoteSignInMatch) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text("Cicada can't tell which app this is. Approve only if you started it.")
                .font(CicadaTheme.captionFont)
                .foregroundStyle(ink.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: CicadaTheme.spacingXS) {
                Text("This is")
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(ink.tertiary)
                ForEach(SignInApprovalText.names) { app in
                    let on = named == app
                    Button {
                        named = on ? nil : app
                        replacing = false
                        scopes = SignInApprovalText.startingScopes(expected: named, found: match)
                    } label: {
                        HStack(spacing: CicadaTheme.scaled(5)) {
                            RemoteAppMark(app: app, size: CicadaTheme.scaled(16))
                            Text(app.name)
                                .font(CicadaTheme.captionFont.weight(.medium))
                                .foregroundStyle(on ? ink.primary : ink.secondary)
                        }
                        .padding(.horizontal, CicadaTheme.spacingSM)
                        .frame(height: CicadaTheme.scaled(26))
                        .background(CicadaTheme.shape(CicadaTheme.scaled(9)).fill(on ? ink.chipOn : Color.clear))
                        .overlay(CicadaTheme.shape(CicadaTheme.scaled(9)).strokeBorder(ink.ring, lineWidth: 1))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(on ? .isSelected : [])
                }
            }
        }
    }

    private func notice(_ text: String) -> some View {
        Label(text, systemImage: "exclamationmark.triangle.fill")
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.warning)
            .fixedSize(horizontal: false, vertical: true)
    }

    @ViewBuilder
    private var approveButton: some View {
        let disabled = scopes.isEmpty || busy
        if style == .notch {
            Button("Approve") { Task { await approve() } }
                .buttonStyle(.plain)
                .font(CicadaTheme.font(size: 13, weight: .semibold))
                .foregroundStyle(CicadaTheme.onAccent)
                .padding(.horizontal, CicadaTheme.spacingMD)
                .frame(height: CicadaTheme.scaled(28))
                .background(Capsule().fill(CicadaTheme.accent.opacity(disabled ? 0.4 : 1)))
                .disabled(disabled)
                .keyboardShortcut(.defaultAction)
        } else {
            PrimaryActionButton(title: "Approve") { Task { await approve() } }
                .disabled(disabled)
                .keyboardShortcut(.defaultAction)
        }
    }

    @ViewBuilder
    private func cancelButton(_ action: @escaping () -> Void) -> some View {
        if style == .notch {
            Button("Cancel", action: action)
                .buttonStyle(.plain)
                .font(CicadaTheme.font(size: 13, weight: .medium))
                .foregroundStyle(ink.secondary)
                .padding(.horizontal, CicadaTheme.spacingSM)
                .keyboardShortcut(.cancelAction)
        } else {
            TextButton(title: "Cancel", inline: true, action: action)
                .keyboardShortcut(.cancelAction)
        }
    }

    // MARK: - Approved

    private func done(_ connector: RemoteConnector) -> some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            ZStack {
                RemoteAppMark(app: connector.remoteApp, size: CicadaTheme.scaled(36))
                Image(systemName: "checkmark.circle.fill")
                    .font(CicadaTheme.font(size: 18, weight: .semibold))
                    .symbolRenderingMode(.palette)
                    .foregroundStyle(CicadaTheme.onFill, CicadaTheme.success)
                    .background(Circle().fill(ink.surface).padding(CicadaTheme.scaled(1)))
                    .offset(x: CicadaTheme.scaled(16), y: CicadaTheme.scaled(14))
                    .scaleEffect(checkShown ? 1 : 0.3)
                    .opacity(checkShown ? 1 : 0)
            }
            .frame(width: CicadaTheme.scaled(44), height: CicadaTheme.scaled(40), alignment: .leading)
            Text(SignInApprovalText.connected(connector))
                .font(CicadaTheme.bodyFont.weight(.semibold))
                .foregroundStyle(ink.primary)
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .combine)
        .onAppear {
            withAnimation(CicadaMotion.success(reduceMotion: reduceMotion)) { checkShown = true }
        }
    }

    // MARK: - Actions

    private func reset() {
        typed = ""
        match = nil
        matchedCode = nil
        problem = nil
        named = nil
        replacing = false
        fieldFocused = true
    }

    /// The field holds a whole code: find its sign-in after a short settle, so a pasted code needs no click and a
    /// typed one is not asked for at every key.
    private func findWhenWhole() async {
        guard let code = RemoteSignInText.normalizedCode(typed), code != matchedCode, match == nil else { return }
        try? await Task.sleep(for: .seconds(CicadaMotion.signInFindSettle))
        guard !Task.isCancelled else { return }
        await find()
    }

    private func find() async {
        guard let code = RemoteSignInText.normalizedCode(typed), !busy else { return }
        busy = true
        defer { busy = false }
        do {
            let found = try await APIClient.shared.matchRemoteSignIn(code: code)
            match = found
            matchedCode = code
            named = nil
            replacing = false
            scopes = SignInApprovalText.startingScopes(expected: expected, found: found)
            problem = nil
        } catch {
            match = nil
            matchedCode = code
            problem = "No sign-in is waiting with that code. Check it against the page, or start again from the app."
        }
    }

    private func approve() async {
        guard let code = matchedCode, !busy else { return }
        busy = true
        defer { busy = false }
        guard await AppLock.shared.confirm(Copy.AppLock.approveReason) else { return }
        do {
            let connector = try await APIClient.shared.approveRemoteSignIn(
                code: code, scopes: RemoteScope.allCases.filter(scopes.contains).map(\.rawValue),
                expiresInDays: expiry.days,
                app: match.flatMap { SignInApprovalText.personNamed(expected: whose, found: $0) },
                replaces: replacing ? match.map { SignInApprovalText.replaceable(expected: whose, found: $0).map(\.id) } ?? [] : [])
            approved = connector
            problem = nil
            try? await Task.sleep(for: .seconds(CicadaMotion.signInApprovedHold))
            onApproved(connector)
        } catch {
            problem = "Couldn't approve that sign-in: \(error.localizedDescription)"
        }
    }
}

/// What may this app do: one chip a scope, on or off, its detail as the help.
struct ScopeChips: View {
    @Binding var selected: Set<RemoteScope>
    let ink: SignInApprovalInk
    /// 9 of 24 pt, not a capsule: a corner of exactly half the height draws straight bars at both ends offscreen.
    private let chip = CicadaTheme.shape(CicadaTheme.scaled(9))

    var body: some View {
        FlowLayout(spacing: CicadaTheme.spacingXS) {
            ForEach(RemoteScope.allCases) { scope in
                let on = selected.contains(scope)
                Button {
                    if on { selected.remove(scope) } else { selected.insert(scope) }
                } label: {
                    HStack(spacing: CicadaTheme.scaled(4)) {
                        Image(systemName: on ? "checkmark" : "plus")
                            .font(CicadaTheme.font(size: 9, weight: .bold))
                        Text(scope.title)
                    }
                    .font(CicadaTheme.captionFont.weight(.medium))
                    .foregroundStyle(on ? ink.primary : ink.tertiary)
                    .padding(.horizontal, CicadaTheme.spacingSM)
                    .frame(height: CicadaTheme.scaled(24))
                    .background(chip.fill(on ? ink.chipOn : Color.clear))
                    .overlay(chip.strokeBorder(on ? ink.chipOnRing : ink.ring, lineWidth: 1))
                    .contentShape(chip)
                    .fixedSize()
                }
                .buttonStyle(.plain)
                .help(scope.detail)
                .accessibilityAddTraits(on ? .isSelected : [])
            }
        }
    }
}

/// The panel's colours: the app's ladder in Settings, the notch's fixed dark ladder on its black surface.
struct SignInApprovalInk {
    let style: SignInApprovalPanel.Style

    var primary: Color { style == .notch ? CicadaTheme.Notch.textPrimary : CicadaTheme.textPrimary }
    var secondary: Color { style == .notch ? CicadaTheme.Notch.textSecondary : CicadaTheme.textSecondary }
    var tertiary: Color { style == .notch ? CicadaTheme.Notch.textTertiary : CicadaTheme.textTertiary }
    var ring: Color { style == .notch ? CicadaTheme.Notch.chipRing : CicadaTheme.borderLight }
    var focusRing: Color { style == .notch ? CicadaTheme.Notch.chipSelectedRing : CicadaTheme.focusRing }
    var chipOn: Color { style == .notch ? CicadaTheme.Notch.chipSelected : CicadaTheme.bgSelected }
    var chipOnRing: Color { style == .notch ? CicadaTheme.Notch.chipSelectedRing : CicadaTheme.textTertiary }
    var field: Color { style == .notch ? CicadaTheme.Notch.field : CicadaTheme.surfaceElevated }
    var surface: Color { style == .notch ? CicadaTheme.Notch.surface : CicadaTheme.surface }
}

enum SignInApprovalText {
    /// The mark the found sign-in is drawn with: its own, verified app's, else the neutral one. A provider that signs
    /// in unverified (Gemini) may later be named by the walkthrough the person followed (connect_settings).
    static func shownApp(expected: RemoteApp?, found: RemoteSignInMatch) -> RemoteApp {
        personNamed(expected: expected, found: found) ?? found.remoteApp
    }

    static func shownTitle(expected: RemoteApp?, found: RemoteSignInMatch) -> String {
        personNamed(expected: expected, found: found)?.name ?? found.title()
    }

    /// The name the person gives an unverified sign-in by following one app's walkthrough: only Gemini, which signs in
    /// registered and publishes no identity (`oauth.PERSON_NAMES`). Never a verified app, whose own name stands, and
    /// never Claude or ChatGPT, which publish who they are (a registration claiming them is refused server-side).
    static func personNamed(expected: RemoteApp?, found: RemoteSignInMatch) -> RemoteApp? {
        (expected == .gemini || expected == .muse) && !found.verified ? expected : nil
    }

    /// The apps that sign in without saying who they are, which the person may name (`oauth.PERSON_NAMES`).
    static let names: [RemoteApp] = [.gemini, .muse]

    /// Whether the panel asks the person whose sign-in this is: unverified, not a program on a device, and no app they
    /// started already says it.
    static func asksWhose(expected: RemoteApp?, found: RemoteSignInMatch) -> Bool {
        !found.verified && !found.loopback && personNamed(expected: expected, found: found) == nil
    }

    /// The live connections of the app the person sees named that approving may end. Only once it is named: before
    /// that, "Muse, from 21 Dec" would be a hint about who is asking, drawn from an address anyone may use.
    static func replaceable(expected: RemoteApp?, found: RemoteSignInMatch) -> [RemoteSignInMatch.Earlier] {
        let app = shownApp(expected: expected, found: found)
        guard app != .other else { return [] }
        return (found.earlier ?? []).filter { $0.app == app.rawValue }
    }

    static func replaceLine(expected: RemoteApp?, found: RemoteSignInMatch) -> String? {
        let old = replaceable(expected: expected, found: found)
        let name = shownApp(expected: expected, found: found).name
        guard let first = old.first else { return nil }
        if old.count > 1 { return "Replace the \(old.count) earlier \(name) connections" }
        let day = RemoteConnectorText.date(first.createdAt).map { $0.formatted(.dateTime.month(.abbreviated).day()) }
        return day.map { "Replace the \(name) connection from \($0)" } ?? "Replace the earlier \(name) connection"
    }

    /// The grant the sign-in starts with: what the app asked for, else the defaults, except a sign-in the person has
    /// named Muse, which starts with `museDefaults` whatever it asked for (an unverified app's ask is only a wish).
    /// They change it either way before approving.
    static func startingScopes(expected: RemoteApp?, found: RemoteSignInMatch) -> Set<RemoteScope> {
        personNamed(expected: expected, found: found) == .muse ? RemoteScope.museDefaults : found.initialScopes
    }

    /// The walkthrough was for one app and the code belongs to another: say whose it is. Nothing for an unverified
    /// app (it is never named by its claim) or when no app was expected.
    static func mismatch(expected: RemoteApp?, found: RemoteSignInMatch) -> String? {
        guard let expected, expected != .other, found.verified else { return nil }
        let app = found.remoteApp
        guard app != .other, !same(app, expected) else { return nil }
        return "That code is from \(app.name), not \(expected.name)."
    }

    static func connected(_ connector: RemoteConnector) -> String {
        let app = connector.remoteApp
        return "\(app == .other ? connector.label : app.name) is connected"
    }

    /// Claude Code signs in through claude.ai too: either is "Claude" for a walkthrough's purposes.
    private static func same(_ a: RemoteApp, _ b: RemoteApp) -> Bool {
        let claude: Set<RemoteApp> = [.claude, .claudeCode]
        return a == b || (claude.contains(a) && claude.contains(b))
    }
}
