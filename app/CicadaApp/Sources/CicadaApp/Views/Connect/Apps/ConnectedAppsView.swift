import AppKit
import SwiftUI
import CicadaUI

/// Settings → Devices → Connected apps (owner 2026-12-02: "separate claude from chatgpt connection, and make it so
/// that maybe that connecting to external service menu is dynamic, so i can select the provider (custom can be an
/// option)"). One row per provider, each with its own state: connected (when it was last used, when it expires,
/// Revoke) or a Connect button that opens the Connect sheet on that provider. Any other app is a row of its own, and
/// one more row connects another. The public address the apps reach is its own quiet card below, shown in full only
/// when there is something to do about it. A deep link to `SettingsRowID.connectApp(_:)` opens that provider's sheet.
struct ConnectedAppsView: View {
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
    @MainActor private static var handledLanding: Int?

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            appsCard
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

    private var appsCard: some View {
        let custom = ConnectProvider.custom.connections(in: model.connectors)
        let past = model.connectors.filter { !$0.isActive }
        return SettingsGroupCard(header: Copy.ConnectApps.header) {
            ForEach(Array(ConnectProvider.named.enumerated()), id: \.element) { index, provider in
                if index > 0 { SettingsDivider() }
                providerRows(provider)
            }
            ForEach(custom) { connector in
                SettingsDivider()
                ConnectionRow(app: connector.remoteApp, title: connector.label,
                              detail: ConnectionRow.usage(connector),
                              onPermissions: { changing = connector },
                              onRotate: connector.signedIn || model.serverURL == nil
                                ? nil : { Task { await model.rotate(connector) } },
                              onRevoke: { pendingRevoke = connector })
            }
            SettingsDivider()
            ConnectionRow(app: .other, title: Copy.ConnectApps.another, detail: Copy.ConnectApps.anotherDetail,
                          onConnect: { connecting = .custom })
                .settingsRow(.connectApp(.custom))
            SettingsDivider()
            enterCode
            if !past.isEmpty {
                SettingsDivider()
                DisclosureGroup(Copy.ConnectApps.past(past.count)) {
                    ForEach(past) { connector in
                        ConnectionRow(app: connector.remoteApp, title: connector.label,
                                      detail: RemoteConnectorText.expiry(connector))
                            .opacity(0.6)
                    }
                }
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .padding(CicadaTheme.spacingMD)
            }
        }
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

    @ViewBuilder
    private func providerRows(_ provider: ConnectProvider) -> some View {
        let live = provider.connections(in: model.connectors)
        if live.isEmpty {
            ConnectionRow(app: provider.app, title: provider.name,
                          detail: provider == .gemini ? Copy.ConnectApps.geminiWhere : nil,
                          onConnect: { connecting = provider })
                .settingsRow(.connectApp(provider))
        } else {
            VStack(spacing: 0) {
                ForEach(Array(live.enumerated()), id: \.element.id) { index, connector in
                    if index > 0 { SettingsDivider() }
                    // A second connection of one app (a second account, say) is told apart by its label.
                    ConnectionRow(app: provider.app,
                                  title: index == 0 || connector.label == provider.name ? provider.name : connector.label,
                                  detail: (live.count > 1 ? ConnectionRow.added(connector) + " · " : "")
                                      + ConnectionRow.usage(connector, rowName: provider.name),
                                  connected: true,
                                  onPermissions: { changing = connector },
                                  onRevoke: { pendingRevoke = connector })
                }
            }
            .settingsRow(.connectApp(provider))
        }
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

/// One connection, or one app to connect: its mark, its name, one quiet line, and the one thing to do.
struct ConnectionRow: View {
    let app: RemoteApp
    let title: String
    var detail: String? = nil
    var connected = false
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
                Text(title)
                    .font(CicadaTheme.font(size: 15, weight: .medium))
                    .foregroundStyle(CicadaTheme.textPrimary)
                if let detail, !detail.isEmpty {
                    Text(detail)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(2)
                }
            }
            Spacer(minLength: CicadaTheme.spacingMD)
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
            if let onConnect {
                NeutralButton(title: Copy.ConnectApps.connect, size: .compact, action: onConnect)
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
