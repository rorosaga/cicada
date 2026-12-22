import SwiftUI
import CicadaUI

/// What one connected app may do, changed without connecting it again (owner 2026-12-21). Taking a permission away
/// saves at once; one it gains is asked about first, in words, and behind the app lock like an approval.
struct ConnectionPermissionsSheet: View {
    let connector: RemoteConnector
    let onChanged: (RemoteConnector) -> Void
    let close: () -> Void
    @State private var scopes: Set<RemoteScope>
    @State private var confirming = false
    @State private var busy = false
    @State private var saved = false
    @State private var copied = false
    @State private var problem: String?

    init(connector: RemoteConnector, saved: Bool = false, onChanged: @escaping (RemoteConnector) -> Void,
         close: @escaping () -> Void) {
        self.connector = connector
        self.onChanged = onChanged
        self.close = close
        _scopes = State(initialValue: Self.held(connector))
        _saved = State(initialValue: saved)
    }

    static func held(_ connector: RemoteConnector) -> Set<RemoteScope> {
        Set(connector.scopes.compactMap(RemoteScope.init(rawValue:)))
    }

    /// What the change gives the app that it does not have: empty when it only loses permissions.
    static func gains(_ connector: RemoteConnector, _ scopes: Set<RemoteScope>) -> [RemoteScope] {
        RemoteScope.allCases.filter { scopes.contains($0) && !held(connector).contains($0) }
    }

    private var name: String { connector.remoteApp == .other ? connector.label : connector.remoteApp.name }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(spacing: CicadaTheme.spacingMD) {
                RemoteAppMark(app: connector.remoteApp, size: CicadaTheme.scaled(36))
                Text(Copy.ConnectApps.permissionsTitle(name))
                    .font(CicadaTheme.font(size: 15, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
            }
            if saved {
                Text(Copy.ConnectApps.permissionsSaved(name))
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                Text(Copy.ConnectApps.listToolsAgain)
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .textSelection(.enabled)
                    .padding(CicadaTheme.spacingSM)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(CicadaTheme.bgSelected, in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            } else {
                ScopeChips(selected: $scopes, ink: SignInApprovalInk(style: .settings))
                Text(RemoteScope.summary(scopes))
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let problem {
                Text(problem)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: CicadaTheme.spacingSM) {
                Spacer()
                if saved {
                    NeutralButton(title: copied ? Copy.ConnectApps.copied : Copy.ConnectApps.copyAddress,
                                  size: .compact) {
                        AppPasteboard.copy(Copy.ConnectApps.listToolsAgain)
                        copied = true
                    }
                    PrimaryActionButton(title: Copy.ConnectApps.done) { close() }
                        .keyboardShortcut(.defaultAction)
                } else {
                    TextButton(title: Copy.ConnectApps.cancel, inline: true) { close() }
                        .keyboardShortcut(.cancelAction)
                    PrimaryActionButton(title: Copy.ConnectApps.save) {
                        if Self.gains(connector, scopes).isEmpty { Task { await save() } } else { confirming = true }
                    }
                    .disabled(busy || scopes.isEmpty || scopes == Self.held(connector))
                    .keyboardShortcut(.defaultAction)
                }
            }
            .pillButtons()
        }
        .padding(CicadaTheme.spacingLG)
        .frame(width: CicadaTheme.scaled(460))
        .background(CicadaTheme.background)
        .confirmationDialog(Copy.ConnectApps.giveMore(name), isPresented: $confirming, titleVisibility: .visible) {
            Button(Copy.ConnectApps.allow) { Task { await save() } }
        } message: {
            Text(Self.gains(connector, scopes).map(\.detail).joined(separator: "\n"))
        }
    }

    private func save() async {
        guard !busy else { return }
        busy = true
        defer { busy = false }
        let widen = !Self.gains(connector, scopes).isEmpty
        if widen {
            guard await AppLock.shared.confirm(Copy.AppLock.permissionsReason) else { return }
        }
        do {
            let changed = try await APIClient.shared.changeRemotePermissions(
                id: connector.id, scopes: RemoteScope.allCases.filter(scopes.contains).map(\.rawValue), widen: widen)
            problem = nil
            onChanged(changed)
            saved = true
        } catch {
            problem = Copy.ConnectApps.couldNotChange(ConnectionModelText.detail(error)?.text ?? error.localizedDescription)
        }
    }
}
