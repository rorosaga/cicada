import AppKit
import SwiftUI
import CicadaUI

/// G155 — the Mail source's one line, pure (`MailReaderTests`). `RemindersRowText`'s rules: the time in full words, every
/// count through `UsageFormat.count`, the backend's own `lastError` over a stale success.
enum MailRowText {
    static func line(_ status: MailReader.Status, channel: SourceChannel?, now: Date,
                     locale: Locale = .autoupdatingCurrent) -> String {
        switch status {
        case .off, .idle: return ""
        case .syncing: return Copy.calendarSyncing
        case .denied: return Copy.mailDenied
        case .noAccounts: return Copy.mailNoAccounts
        case .noneOnMac: return Copy.mailNoneFound
        case .failed(let why): return why
        case .synced(let at, let threads):
            if let error = channel?.lastError, !error.isEmpty { return error }
            let relative = RelativeDateTimeFormatter()
            relative.unitsStyle = .full
            relative.dateTimeStyle = .named
            relative.locale = locale
            return Copy.mailSynced(relative.localizedString(for: at, relativeTo: now), threads: threads, locale: locale)
        }
    }

    static func isProblem(_ status: MailReader.Status, channel: SourceChannel?) -> Bool {
        switch status {
        case .failed: return true
        case .off, .idle, .syncing, .denied, .noAccounts, .noneOnMac: return false
        case .synced: return channel?.lastError?.isEmpty == false
        }
    }
}

/// G155 — Mail on the Sources page → This Mac: the accounts the person ticks, read by the APP through Mail's own AppleScript
/// (`MailReader`) only after Connect, one way. The standard source page draws its own connect area and footer; this is the
/// account picker beneath them — one tick per account, nothing pre-ticked, no paragraph.
struct MailRow: View {
    let channel: SourceChannel?
    private let reader = MailReader.shared

    /// System Settings → Privacy & Security → Automation.
    static let privacyURL = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation")!
    /// System Settings → Internet Accounts, where a Mail account (Gmail, Outlook, iCloud, any IMAP) is added.
    static let accountsURL = URL(string: "x-apple.systempreferences:com.apple.Internet-Accounts-Settings.extension")!

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            Text(Copy.mailAccountsHeader).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            ForEach(reader.available) { account in
                Toggle(isOn: Binding(get: { reader.ticked.contains(account.id) },
                                     set: { on in Task { await reader.setTicked(account.id, on) } })) {
                    Text(account.name).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                }
                .toggleStyle(.checkbox)
            }
            let line = MailRowText.line(reader.status, channel: channel, now: Date())
            if !line.isEmpty {
                Text(line)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(MailRowText.isProblem(reader.status, channel: channel)
                                     ? CicadaTheme.danger : CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .task { await reader.refreshAccounts() }
    }
}

/// G155 — the Mail page's connect area and footer (`RemindersSlot`'s shape): Connect asks macOS once; on, Refresh and
/// Disconnect.
struct MailSlot: View {
    let slot: SourceSlot
    private let reader = MailReader.shared

    var body: some View {
        switch slot {
        case .connect:
            switch reader.status {
            case .off:
                SourceConnectArea(primary: SourcePrimaryAction(title: Copy.Catalog.connectMail) {
                    Task { await reader.connect() }
                })
            case .denied:
                SourceConnectArea(primary: SourcePrimaryAction(title: Copy.openPrivacySettings) {
                    NSWorkspace.shared.open(MailRow.privacyURL)
                }, line: Copy.mailDenied, lineIsAttention: true)
            case .failed(let why):
                SourceConnectArea(line: why, lineIsAttention: true)
            case .noneOnMac:
                SourceConnectArea(primary: SourcePrimaryAction(title: Copy.mailOpenAccounts) {
                    NSWorkspace.shared.open(MailRow.accountsURL)
                }, line: Copy.mailNoneFound)
            case .noAccounts, .idle, .syncing, .synced:
                EmptyView()
            }
        case .footer:
            if reader.enabled, reader.status != .denied {
                SourcePageFooter(actions: [
                    .refresh(isDisabled: reader.status == .syncing || reader.ticked.isEmpty) {
                        Task { await reader.syncNow() }
                    },
                    .disconnect(Copy.mailTitle, message: Copy.mailStopDetail) { reader.disconnect() },
                ])
            }
        }
    }
}
