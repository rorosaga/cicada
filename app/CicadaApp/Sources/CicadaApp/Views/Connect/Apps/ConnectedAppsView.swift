import AppKit
import SwiftUI
import CicadaUI

/// The Agents page's connected apps (owner 2026-12-02: "separate claude from chatgpt connection, and make it so that
/// maybe that connecting to external service menu is dynamic, so i can select the provider (custom can be an option)";
/// 2026-12-21: "it seems kind of weird for it to be in devices", so they left Settings → Devices). First what reaches
/// the memory over the internet now, one row per connection: whose servers, what it may do, when it last did, and
/// Permissions and Revoke. Then `between` (the page's agent tokens, which also reach it), then the apps to connect, the
/// code box, and the public address, in full only when there is something to do about it. A deep link to
/// `SettingsRowID.connectApp(_:)` opens that provider's sheet.
struct ConnectedAppsView<Between: View>: View {
    /// Beside an open detail the list is narrow: a row's actions fold into one menu.
    var compact = false
    @ViewBuilder var between: () -> Between
    @State private var model = RemoteConnectModel.shared
    @State private var connecting: ConnectProvider?
    @State private var pendingRevoke: RemoteConnector?
    @State private var changing: RemoteConnector?
    @State private var showNewLink = false
    @State private var showOwnAddress = false
    @State private var ownAddress = ""
    @State private var confirmTurnOff = false
    @State private var confirmFunnelOff = false
    @State private var copied = false
    @Environment(\.settingsViewportHeight) private var viewportHeight
    @Environment(SettingsFocus.self) private var focus: SettingsFocus?
    @State private var onScreen = false
    @State private var probedOnScreen = false

    /// The landing a sheet was already opened for, so coming back to the page does not open it again.
    @MainActor private static var handledLanding: Int? {
        get { ConnectedAppsLanding.handled }
        set { ConnectedAppsLanding.handled = newValue }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            liveGroup
            between()
            connectCard
            addressCard
            ForEach([model.switchNote, model.problem].compactMap { $0 }, id: \.self) { note in
                Text(note)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(note == model.problem ? CicadaTheme.danger : CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .task { await model.refresh(probe: false); await probeIfShown() }
        .onGeometryChange(for: Bool.self) { proxy in
            let frame = proxy.frame(in: .named(SettingsScrollSpace.viewport))
            return viewportHeight > 0 && frame.minY < viewportHeight && frame.maxY > 0
        } action: { shown in
            onScreen = shown
            Task { await probeIfShown() }
        }
        .task(id: model.status?.enabled ?? false) { await model.poll(fast: false) }
        .onChange(of: focus?.landedNonce, initial: true) { _, nonce in
            // A deep link to a provider's row (the notch's Yes, a search hit) opens its sheet, once per landing.
            guard let nonce, nonce != Self.handledLanding, let provider = focus?.landed?.connectProvider else { return }
            Self.handledLanding = nonce
            if !provider.isConnected(in: model.connectors) { connecting = provider }
        }
        .sheet(item: $connecting) { provider in
            ConnectAppSheet(provider: provider) { connecting = nil }
        }
        .sheet(item: $changing) { connector in
            ConnectionPermissionsSheet(connector: connector,
                                       onChanged: { _ in Task { await model.refreshConnectors() } },
                                       close: { changing = nil })
        }
        .sheet(isPresented: $showNewLink) {
            NewConnectorSheet(initialApp: .other) {
                showNewLink = false
                Task { await model.refreshConnectors() }
            }
        }
        .sheet(item: $model.rotated) { created in
            ShownOnceView(created: created) { model.rotated = nil }
                .frame(width: CicadaTheme.scaled(560), height: CicadaTheme.scaled(600))
                .background(CicadaTheme.background)
        }
        .confirmationDialog(Copy.ConnectApps.revokeQuestion(pendingRevoke?.label ?? ""),
                            isPresented: Binding(get: { pendingRevoke != nil }, set: { if !$0 { pendingRevoke = nil } }),
                            titleVisibility: .visible) {
            Button(Copy.ConnectApps.revoke, role: .destructive) {
                if let target = pendingRevoke { Task { await model.revoke(target) } }
                pendingRevoke = nil
            }
        } message: {
            Text(Copy.ConnectApps.revokeMessage)
        }
        .confirmationDialog(Copy.RemoteConnect.turnOffTitle, isPresented: $confirmTurnOff, titleVisibility: .visible) {
            Button(Copy.RemoteConnect.turnOff, role: .destructive) { Task { await model.setEnabled(false) } }
        } message: {
            Text(Copy.RemoteConnect.turnOffMessage)
        }
        .confirmationDialog(Copy.remoteFunnelOffTitle, isPresented: $confirmFunnelOff, titleVisibility: .visible) {
            Button(Copy.remoteFunnelOff, role: .destructive) { Task { await model.runFunnel("off", shown: nil) } }
        } message: {
            Text(Copy.remoteFunnelWillRun(model.funnel?.stopCommand ?? ""))
        }
    }

    // MARK: Apps

    /// What reaches the memory over the internet now. Every live connection has a row, whatever its app (0.9.2 left
    /// Muse without one); one that was revoked or ran out has none, for it reaches nothing.
    private var liveGroup: some View {
        let live = ConnectProvider.live(in: model.connectors)
        return AccessGroup(title: Copy.AgentsPage.away, symbol: "cloud",
                           caption: live.isEmpty ? Copy.AgentsPage.awayNone : Copy.AgentsPage.awayCaption) {
            if !live.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(live.enumerated()), id: \.element.connector.id) { index, item in
                        if index > 0 { SettingsDivider() }
                        liveRow(item.provider, item.connector, siblings: live.filter { $0.provider == item.provider }.count)
                    }
                }
                .settingsCardSurface()
            }
        }
        .settingsRow(.fromAnywhere)
    }

    @ViewBuilder
    private func liveRow(_ provider: ConnectProvider, _ connector: RemoteConnector, siblings: Int) -> some View {
        // A second connection of one app (a second account, say) is told apart by its label and the day it was added.
        let named = provider != .custom
        let first = provider.connections(in: model.connectors).first?.id == connector.id
        let title = named && (first || connector.label == provider.name) ? provider.name : connector.label
        let row = ConnectionRow(app: connector.remoteApp, title: title, company: provider.company,
                             access: RemoteScope.short(connector.grantedScopes),
                             detail: (named && siblings > 1 ? ConnectionRow.added(connector) + " · " : "")
                                 + ConnectionRow.usage(connector, rowName: named ? provider.name : nil),
                             connected: true, compact: compact,
                             onPermissions: { changing = connector },
                             onRotate: connector.signedIn || model.serverURL == nil
                                ? nil : { Task { await model.rotate(connector) } },
                             onRevoke: { pendingRevoke = connector })
        if named && first { row.settingsRow(.connectApp(provider)) } else { row }
    }

    /// The apps not connected yet, any other app, and the code box.
    private var connectCard: some View {
        SettingsGroupCard(header: Copy.ConnectApps.connectApp) {
            ForEach(ConnectProvider.named.filter { !$0.isConnected(in: model.connectors) }) { provider in
                ConnectionRow(app: provider.app, title: provider.name, company: provider.company,
                              detail: connectDetail(provider), onConnect: { connecting = provider })
                    .settingsRow(.connectApp(provider))
                SettingsDivider()
            }
            ConnectionRow(app: .other, title: Copy.ConnectApps.another, detail: Copy.ConnectApps.anotherDetail,
                          onConnect: { connecting = .custom })
                .settingsRow(.connectApp(.custom))
            SettingsDivider()
            enterCode
        }
    }

    private func connectDetail(_ provider: ConnectProvider) -> String? {
        if let ended = provider.expired(in: model.connectors) {
            return Copy.ConnectApps.expired(ended.formatted(.dateTime.month(.abbreviated).day()))
        }
        return provider == .gemini ? Copy.ConnectApps.geminiWhere : nil
    }

    /// The page's "Nothing opened?" line points here (`signin_page.wait_page`).
    private var enterCode: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            Image(systemName: "key")
                .font(CicadaTheme.font(size: 14, weight: .medium))
                .foregroundStyle(CicadaTheme.textSecondary)
                .frame(width: CicadaTheme.scaled(28), height: CicadaTheme.scaled(28))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(Copy.ConnectApps.enterCode)
                    .font(CicadaTheme.font(size: 15, weight: .medium))
                    .foregroundStyle(CicadaTheme.textPrimary)
                Text(Copy.ConnectApps.enterCodeDetail)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            Spacer(minLength: CicadaTheme.spacingMD)
            NeutralButton(title: Copy.ConnectApps.enter, size: .compact) { SignInPromptCenter.shared.open() }
                .accessibilityIdentifier("connect.enterCode")
        }
        .padding(.vertical, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
        .padding(.horizontal, CicadaTheme.spacingMD)
        .accessibilityElement(children: .contain)
    }

    // MARK: The public address

    @ViewBuilder
    private var addressCard: some View {
        let anyConnection = model.connectors.contains(where: \.isActive)
        SettingsGroupCard {
            if let url = model.serverURL, model.ready {
                SettingsRow(.remoteReach, title: Copy.ConnectApps.address) {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        NeutralButton(title: copied ? Copy.ConnectApps.copied : Copy.ConnectApps.copyAddress,
                                      size: .compact) { copy(url) }
                            .accessibilityIdentifier("remote.connect.copy")
                        moreMenu
                    }
                } below: {
                    Text(url)
                        .font(CicadaTheme.monoFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .textSelection(.enabled)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
            } else if anyConnection || model.status?.enabled == true || model.status?.publicBaseUrl != nil {
                // Set up once, not reachable now: what to do about it, in place.
                SettingsRow(.remoteReach, title: Copy.ConnectApps.address) {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        StatusDot(word: Copy.ConnectApps.addressOff, on: false)
                        moreMenu
                    }
                } below: {
                    ReachStepsView(model: model)
                }
            } else {
                SettingsRow(.remoteReach, title: Copy.ConnectApps.address, detail: Copy.ConnectApps.addressNotSetUp) {
                    moreMenu
                }
            }
            if model.needsExposureNote {
                SettingsDivider()
                ExposureNote(model: model, confirmFunnelOff: $confirmFunnelOff)
                    .padding(CicadaTheme.spacingMD)
            }
            if showOwnAddress {
                SettingsDivider()
                HStack(spacing: CicadaTheme.spacingSM) {
                    TextField("https://…", text: $ownAddress)
                        .textFieldStyle(.roundedBorder)
                        .font(CicadaTheme.monoFont)
                        .onSubmit { Task { await saveOwnAddress() } }
                    NeutralButton(title: Copy.ConnectApps.save, size: .compact) { Task { await saveOwnAddress() } }
                        .disabled(ownAddress.trimmingCharacters(in: .whitespaces).isEmpty)
                    if model.status?.publicBaseUrl != nil {
                        TextButton(title: Copy.ConnectApps.clear, inline: true) {
                            Task { ownAddress = ""; await model.saveOwnAddress("") }
                        }
                    }
                }
                .padding(CicadaTheme.spacingMD)
            }
        }
    }

    private var moreMenu: some View {
        Menu {
            Button(Copy.ConnectApps.ownAddress) {
                ownAddress = model.status?.publicBaseUrl ?? ""
                showOwnAddress.toggle()
            }
            .accessibilityIdentifier("remote.ownAddress")
            if model.serverURL != nil {
                Button(Copy.ConnectApps.link) { showNewLink = true }
                    .accessibilityIdentifier("remote.newConnector")
            }
            if model.status?.enabled == true {
                Divider()
                Button(Copy.RemoteConnect.turnOff, role: .destructive) { confirmTurnOff = true }
                    .disabled(model.switching)
                    .accessibilityIdentifier("remote.turnOff")
            }
        } label: {
            Image(systemName: "ellipsis")
                .font(CicadaTheme.icon(.inline))
                .frame(width: CicadaTheme.scaled(28), height: CicadaTheme.scaled(28))
                .contentShape(Rectangle())
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .help(Copy.ConnectApps.more)
        .accessibilityLabel(Copy.ConnectApps.more)
    }

    // MARK: Actions

    private func saveOwnAddress() async {
        if await model.saveOwnAddress(ownAddress) { showOwnAddress = false }
    }

    private func probeIfShown() async {
        guard onScreen, !probedOnScreen, model.status?.enabled == true else { return }
        probedOnScreen = true
        await model.refresh(probe: true)
    }

    private func copy(_ text: String) {
        AppPasteboard.copy(text)
        copied = true
        Task {
            try? await Task.sleep(for: .seconds(2))
            copied = false
        }
    }
}

/// The landing a sheet was opened for, outside the generic view, which can hold no static of its own.
@MainActor enum ConnectedAppsLanding {
    static var handled: Int?
}

/// One group of the Agents page's access list: where these run, and in one line what that means for the memory.
struct AccessGroup<Content: View>: View {
    let title: String
    let symbol: String
    let caption: String
    @ViewBuilder var content: () -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Image(systemName: symbol)
                        .font(CicadaTheme.font(size: 13, weight: .medium))
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .accessibilityHidden(true)
                    Text(title)
                        .font(CicadaTheme.font(size: 15, weight: .semibold))
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .accessibilityAddTraits(.isHeader)
                }
                Text(caption)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, CicadaTheme.spacingXS)
            content()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// One connection, or one app to connect: its mark, its name and whose servers it runs on, what it may do, when it last
/// did, and the one thing to do.
struct ConnectionRow: View {
    let app: RemoteApp
    let title: String
    var company: String? = nil
    var access: String? = nil
    var detail: String? = nil
    var connected = false
    var compact = false
    var onConnect: (() -> Void)? = nil
    var onPermissions: (() -> Void)? = nil
    var onRotate: (() -> Void)? = nil
    var onRevoke: (() -> Void)? = nil
    @State private var hovering = false

    /// When it was added, to tell two connections of one app apart ("Added Dec 2").
    static func added(_ c: RemoteConnector) -> String {
        guard let date = RemoteConnectorText.date(c.createdAt) else { return "" }
        return Copy.ConnectApps.added(date.formatted(.dateTime.month(.abbreviated).day()))
    }

    static func usage(_ c: RemoteConnector, rowName: String? = nil) -> String {
        "\(RemoteConnectorText.lastUsed(c, rowName: rowName)) · \(RemoteConnectorText.expiry(c))"
    }

    var body: some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
            RemoteAppMark(app: app, size: CicadaTheme.scaled(28))
                .overlay(alignment: .bottomTrailing) {
                    if connected {
                        Circle()
                            .fill(CicadaTheme.success)
                            .frame(width: CicadaTheme.scaled(9), height: CicadaTheme.scaled(9))
                            .overlay(Circle().stroke(CicadaTheme.settingsCardFill, lineWidth: CicadaTheme.scaled(2)))
                            .offset(x: CicadaTheme.scaled(2), y: CicadaTheme.scaled(2))
                            .accessibilityHidden(true)
                    }
                }
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingXS) {
                    Text(title)
                        .font(CicadaTheme.font(size: 15, weight: .medium))
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(1)
                    if let company {
                        Text(company)
                            .font(CicadaTheme.metaFont)
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .lineLimit(1)
                    }
                }
                if let access, !access.isEmpty {
                    Text(access)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .lineLimit(2)
                }
                if let detail, !detail.isEmpty {
                    Text(detail)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(2)
                }
            }
            Spacer(minLength: CicadaTheme.spacingMD)
            if compact, onRevoke != nil {
                actionsMenu
            } else {
                actions
            }
            if let onConnect {
                NeutralButton(title: Copy.ConnectApps.connect, size: .compact, action: onConnect)
                    .accessibilityLabel("\(Copy.ConnectApps.connect) \(title)")
                    .accessibilityIdentifier("connect.\(app.rawValue)")
            }
        }
        .padding(.vertical, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
        .padding(.horizontal, CicadaTheme.spacingMD)
        .contentShape(Rectangle())
        .onHover { hovering = $0 }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(connected ? Copy.ConnectApps.connected(title) : title)
    }

    @ViewBuilder private var actions: some View {
        if let onPermissions {
            TextButton(title: Copy.ConnectApps.permissions, inline: true, action: onPermissions)
                .accessibilityIdentifier("connect.permissions.\(app.rawValue)")
        }
        if let onRotate {
            TextButton(title: "Rotate", help: "Make a new link. The old one stops working", inline: true,
                       action: onRotate)
        }
        if let onRevoke {
            NeutralButton(title: Copy.ConnectApps.revoke, size: .compact, quiet: !hovering, action: onRevoke)
                .foregroundStyle(CicadaTheme.danger)
        }
    }

    private var actionsMenu: some View {
        Menu {
            if let onPermissions { Button(Copy.ConnectApps.permissions, action: onPermissions) }
            if let onRotate { Button("Rotate", action: onRotate) }
            if let onRevoke { Button(Copy.ConnectApps.revoke, role: .destructive, action: onRevoke) }
        } label: {
            Image(systemName: "ellipsis")
                .font(CicadaTheme.icon(.inline))
                .frame(width: CicadaTheme.scaled(28), height: CicadaTheme.scaled(28))
                .contentShape(Rectangle())
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .help(Copy.ConnectApps.more)
        .accessibilityLabel("\(Copy.ConnectApps.more), \(title)")
    }
}

/// What answers on the address with the connector down, and every other public mapping: in sight with its off.
struct ExposureNote: View {
    let model: RemoteConnectModel
    @Binding var confirmFunnelOff: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            if model.funnel?.otherProgram == true || model.status?.enabled != true,
               model.funnel?.isOpen == true || model.funnel?.step == "terminal" {
                line(model.funnel?.message ?? Copy.remoteFunnelLine,
                     tint: model.funnel?.otherProgram == true ? CicadaTheme.danger : CicadaTheme.warning)
                if model.funnel?.stopCommand != nil {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        TextButton(title: Copy.remoteFunnelOff, inline: true) { confirmFunnelOff = true }
                            .disabled(model.funnelRunning)
                            .accessibilityIdentifier("remote.funnel.off")
                        if model.funnelRunning { ProgressView().controlSize(.small) }
                    }
                }
            }
            ForEach(model.funnel?.others ?? []) { other in
                line(other.message, tint: other.kind == "api" ? CicadaTheme.danger : CicadaTheme.warning)
                if let command = other.command { CommandBox(command: command) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func line(_ text: String, tint: Color) -> some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
            Image(systemName: "exclamationmark.circle.fill").foregroundStyle(tint)
            Text(text)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
    }
}
