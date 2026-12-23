import SwiftUI
import CicadaUI

/// G181 phase 3 — Settings → Devices' *Where your memory lives* (on General until the settings audit, 2026-10-22):
/// This Mac or A server (address + this device's token).
///
/// A change is checked against the server before anything is written (`ServerProbe`: `/healthz` says it is Cicada,
/// `/devices` with the token says the token is good and names this device), then saved to `$CICADA_HOME/api_base` and
/// `device_token` (0600) and used when Cicada opens again — the Store, its cache, the event stream and the readers
/// switch together (`ServerConnection`). Choosing This Mac again removes only the address. DR-40: neutral buttons and
/// text buttons; DR-41: Restart waits while Sleep runs (a backend this app spawned would stop with it); DR-19: the
/// commands a person runs on the server are shown as commands.
struct MemoryHomeSetting: View {
    @State private var model = ConnectionSettingsModel()
    @State private var replacingToken = false
    @Environment(Store.self) private var store

    var body: some View {
        // D6 word budget: the choice explains itself on This Mac; only the server form needs its sentence.
        SettingsRow(.memoryHome, title: Copy.Devices.modeTitle,
                    detail: model.choice == .thisMac ? nil : Copy.Devices.serverDetail) {
            PillPicker(title: Copy.Devices.modeTitle, selection: $model.choice,
                       options: ConnectionSettingsModel.Choice.allCases.map { PillOption(value: $0, label: $0.label) })
                .disabled(model.lockedByEnvironment)
        } below: {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                if model.lockedByEnvironment {
                    caption(Copy.Devices.environmentSet)
                    // Settings defaults pass 2 (#405 review): where the pin is undone — the docs page, never the variable.
                    SettingsHelpLink(url: Copy.SettingsHelp.serverFixed)
                        .font(CicadaTheme.captionFont)
                } else if model.choice == .server {
                    serverForm
                } else if model.saved.isServer {
                    NeutralButton(title: Copy.Devices.useThisMac, size: .compact) { model.useThisMac() }
                }
                if let pending = model.pendingLine { restartLine(pending) }
            }
        }
    }

    @ViewBuilder private var serverForm: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            Text(Copy.Devices.addressTitle).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
            TextField(Copy.Devices.addressPlaceholder, text: $model.address)
                .textFieldStyle(.roundedBorder)
                .font(CicadaTheme.bodyFont)
                .help(Copy.Devices.addressHelp)
        }
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            Text(Copy.Devices.tokenTitle).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
            if model.tokenSaved && !replacingToken {
                HStack(spacing: CicadaTheme.spacingSM) {
                    caption(Copy.Devices.tokenSaved)
                    TextButton(title: Copy.Devices.tokenReplace, inline: true) { replacingToken = true }
                }
            } else {
                SecureField(Copy.Devices.tokenPlaceholder, text: $model.token)
                    .textFieldStyle(.roundedBorder)
                    .font(CicadaTheme.bodyFont)
            }
            caption(Copy.Devices.tokenHelp)
        }
        HStack(spacing: CicadaTheme.spacingSM) {
            NeutralButton(title: Copy.Devices.check, size: .compact,
                          isDisabled: model.checking || model.address.trimmingCharacters(in: .whitespaces).isEmpty) {
                Task {
                    await model.checkAndUse()
                    if case .ok? = model.result { replacingToken = false }
                }
            }
            if model.checking {
                ProgressView().controlSize(.small)
                caption(Copy.Devices.checking)
            }
        }
        if let result = model.result {
            if case .ok(let name) = result {
                caption(Copy.Devices.checkedOK(model.saved.host ?? "", device: name))
            } else {
                Text(result.message)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func restartLine(_ pending: String) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            HStack(spacing: CicadaTheme.spacingSM) {
                caption(pending)
                Spacer(minLength: CicadaTheme.spacingSM)
                if AppRelaunch.canRelaunch {
                    let sleeping = ProjectWriteGate.sleepRunning(store.status.value)
                    NeutralButton(title: Copy.Devices.restart, size: .compact, isDisabled: sleeping,
                                  help: Copy.Devices.restartHelp, disabledHelp: Copy.backgroundWaitForSleep) {
                        guard !ProjectWriteGate.sleepRunning(store.status.value) else { return }
                        AppRelaunch.relaunch()
                    }
                }
            }
            if !AppRelaunch.canRelaunch { caption(Copy.Devices.restartByHand) }
            caption(Copy.Devices.agentsFollow)
        }
    }

    private func caption(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}


/// Settings → Devices (G181 phase 3, G212, ruling 36 D6): each machine by its own name — the server by its Computer
/// Name, never "this Mac" (owner, 2026-10-22) — with a dot and one word, how it connects (this machine, Tailscale,
/// SSH, local network), when it was last seen and how many of its conversations wait for Sleep, and Revoke. *Pair a
/// device* shows a one-time code as a QR drawn here (`PairDeviceSheet`). Where the memory lives (This Mac or a server)
/// closes the page, with a pointer to the connected apps, on the Agents page since 2026-12-21. `GET /devices/status` is not a
/// Store domain (it changes by the minute): read on appear and every 30 s while the page is open, kept in memory.
struct DevicesSettingsView: View {
    @State private var model = DevicesPageModel(api: APIClient.shared, connection: APIClient.shared.connection,
                                                directory: DeviceDirectory.shared)
    /// The last list this app read, kept in this app's defaults (per-viewer chrome, never the bank), so the page opens
    /// on its machines at once and never on a blank while `/devices/status` answers: a backend busy with the app's
    /// first minute took 100 s to, 2026-12-04. The next read replaces it within the same open.
    static let lastRowsKey = "cicada.devices.lastRows"
    @MainActor static var lastRows: [DeviceStatusRow] {
        get {
            guard let data = UserDefaults.standard.data(forKey: lastRowsKey) else { return [] }
            return (try? JSONDecoder().decode([DeviceStatusRow].self, from: data)) ?? []
        }
        set { UserDefaults.standard.set(try? JSONEncoder().encode(newValue), forKey: lastRowsKey) }
    }
    @State private var rows: [DeviceStatusRow] = DevicesSettingsView.lastRows
    /// The row whose Edit sheet is open.
    @State private var editing: DeviceStatusRow?
    /// Said under the rows when a save the page already showed was refused (and the row put back).
    @State private var saveProblem: String?
    @State private var removeAfterSheet: DeviceStatusRow?
    /// G132 bring-in: the Edit sheet's "Bring In…" opens the review once that sheet has gone.
    @State private var bringInAfterSheet: DeviceStatusRow?
    @State private var bringingIn: DeviceStatusRow?
    /// The computer just paired holds a memory of its own: offered once, under the devices.
    @State private var offered: BringInOffer?
    @State private var pairing = false
    @State private var pendingRevoke: DeviceStatusRow?
    /// The device the pairing sheet just paired, so an older row of the same name can be offered for revoking.
    @State private var justPaired: String?
    /// The two G132 cards' models, read with the page (on appear and every 30 s), so a card shows once its read lands.
    @State private var copyModel = MemoryCopyModel()
    /// G282: the backup card's state, refreshed with the page.
    @State private var backupModel = BackupModel()
    /// Ruling 51g: Cicada's own Tailscale node serves this Mac; while it does, the Tailscale app's step stays folded.
    @State private var tailnetServing = false
    @State private var tailnetAvailable = true
    @State private var showAppStep = false
    @State private var tailnetAddress: String?
    @State private var copiedAddress = false
    @State private var relayModel = RelayModel()

    var body: some View {
        SettingsPage(section: .devices) {
            SettingsGroupCard {
                TimelineView(.everyMinute) { context in
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(rows.enumerated()), id: \.element.id) { index, row in
                            if index > 0 { SettingsDivider() }
                            // Owner 2026-12-04 (Rex's Remote Hosts rows): the machine's own picture, its name, how and
                            // when, its dot, and an (i) that opens its Edit sheet; Revoke lives in that sheet now.
                            // Owner 2026-12-14: a device not heard from for days (never a server) offers Remove here,
                            // one click before the same confirmation, so an old pairing is never a hunt through (i).
                            ConnectionLine(logo: nil, name: row.name, systemFallback: Self.symbol(row),
                                           detail: Self.detail(row, now: context.date),
                                           status: (Self.presence(row, now: context.date).word,
                                                    Self.presence(row, now: context.date).on),
                                           statusRing: Self.presence(row, now: context.date) == .recent) {
                                if model.canManage {
                                    if !row.isServer, row.deviceId != nil, Self.presence(row, now: context.date) == .away {
                                        TextButton(title: Copy.DevicesPage.removeStale, inline: true) { pendingRevoke = row }
                                            .accessibilityIdentifier("devices.removeStale.\(row.id)")
                                    }
                                    IconButton(systemName: "info.circle", help: Copy.DeviceEdit.edit(row.name)) {
                                        editing = row
                                    }
                                    .accessibilityIdentifier("devices.edit.\(row.id)")
                                }
                            }
                        }
                        if let saveProblem {
                            Text(saveProblem)
                                .font(CicadaTheme.captionFont)
                                .foregroundStyle(CicadaTheme.danger)
                                .padding(.horizontal, CicadaTheme.spacingMD)
                                .padding(.bottom, CicadaTheme.spacingSM)
                        }
                    }
                }
                if model.canManage, let twin = Self.olderTwins(rows, newDeviceId: justPaired).first {
                    // Review 2026-10-29: the same phone paired again leaves its old row (its old token) behind; offer to
                    // revoke it, behind the same confirmation as any Revoke. An offer only — nothing is revoked here.
                    SettingsDivider()
                    HStack(spacing: CicadaTheme.spacingSM) {
                        Text(Copy.DevicesPage.olderTwin(twin.name))
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                        Spacer(minLength: CicadaTheme.spacingSM)
                        TextButton(title: Copy.DevicesPage.revokeOlder, inline: true) { pendingRevoke = twin }
                            .accessibilityIdentifier("devices.revokeOlder")
                    }
                    .padding(CicadaTheme.spacingMD)
                }
                if model.canManage, let offered, let row = rows.first(where: { $0.deviceId == justPaired }) {
                    // G132 bring-in (design 3, "from the pairing step"): its memory can come into this one.
                    SettingsDivider()
                    BringInOfferRow(name: row.name, conversations: offered.conversations) { bringingIn = row }
                }
                if model.canManage {
                    if LocalNetworkStep.rowShown() {
                        // A skipped or refused first-share step: the same row, so the answer can still be given.
                        SettingsDivider()
                        PermissionList(permissions: [.localNetwork], place: .settings)
                    }
                    // Owner 2026-12-05 (Rex's Remote Address): where the person's devices reach this Mac, copied in one
                    // click, beside the Pair button (the bookworm QR).
                    SettingsDivider()
                    remoteAddressRow
                }
            }
            .settingsRow(.devicesList)
            if model.canManage {
                // Ruling 51g: Cicada's own Tailscale connection, the card after Rex's. The person's own Tailscale app is
                // the fallback: its own card when this install has no node, else one click away inside this one.
                TailnetSection(serving: $tailnetServing, available: $tailnetAvailable, address: $tailnetAddress) {
                    if showAppStep {
                        SettingsDivider()
                        DeviceReachSection()
                    } else if !tailnetServing {
                        SettingsDivider()
                        HStack {
                            TextButton(title: Copy.DevicesPage.Tailnet.useApp, inline: true, flushLeading: true) {
                                showAppStep = true
                            }
                            .accessibilityIdentifier("devices.tailnet.useApp")
                            Spacer()
                        }
                        .padding(CicadaTheme.spacingMD)
                    }
                }
                if !tailnetAvailable {
                    SettingsGroupCard(header: Copy.DevicesPage.Tailnet.title) { DeviceReachSection() }
                }
            }
            SettingsGroupCard {
                MemoryHomeSetting()
                if let line = model.connectionLine {
                    SettingsDivider()
                    SettingsRow(.devicesConnection, title: line, detail: model.connection.invalidReason) {
                        EmptyView()
                    } below: {
                        connectionStatus
                    }
                }
                // G92, ruling 51h: counting interest before anything is built. Only the home has a memory to back up,
                // and only a release with an address has somewhere for the person's own mail to go.
                if model.canManage, let mail = BackupInterest.mailURL(email: ProblemReport.reportEmail()) {
                    SettingsDivider()
                    SettingsRow(.offMacBackup, title: Copy.OffMacBackup.title, detail: Copy.OffMacBackup.detail) {
                        NeutralButton(title: Copy.OffMacBackup.tellMe, size: .compact, help: Copy.OffMacBackup.tellMeHelp) {
                            NSWorkspace.shared.open(mail)
                        }
                        .accessibilityIdentifier("devices.backup.tellMe")
                    }
                }
            }
            // Owner 2026-12-21: the apps moved beside the agents; this page keeps the person's own machines and phones.
            // Above the backup and Advanced, so a person who looks for them here sees it without scrolling.
            SettingsGroupCard {
                SettingsRow(.fromAnywhere, title: Copy.DevicesPage.apps) {
                    SettingsInlineLink(section: .devices, row: .fromAnywhere, label: Copy.AgentsPage.title)
                }
            }
            // G282: dated versions on another of the person's own computers.
            BackupSetting(model: backupModel)
            // G132 phase 1: share this memory with the person's other computers, or keep a full copy of another's here.
            MemoryCopySetting(model: copyModel)
            KeptMemoryRow()
            // G132 phase 3b: the relay (off by default) — pair a computer through it, or join one with a code. Ruling
            // 51f, owner D9: under Advanced, never a default.
            RelaySection(model: relayModel, canManage: model.canManage)
        }
        .task {
            await refresh()
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(30))
                if Task.isCancelled { break }
                await refresh()
            }
        }
        .task(id: justPaired) { await askTheNewComputer() }
        // The confirmation opens once the sheet has gone: one presented over a closing sheet can be dropped.
        .sheet(item: $editing, onDismiss: {
            if let row = removeAfterSheet { removeAfterSheet = nil; pendingRevoke = row }
            if let row = bringInAfterSheet { bringInAfterSheet = nil; bringingIn = row }
        }) { row in
            DeviceEditSheet(row: row, canRemove: row.deviceId != nil && !row.current && !row.isServer,
                            onSave: { name, icon in
                                editing = nil
                                save(row, name: name, icon: icon)
                            },
                            onRemove: {
                                removeAfterSheet = row
                                editing = nil
                            },
                            onCancel: { editing = nil },
                            onBringIn: Self.mayBringIn(row, canManage: model.canManage) ? {
                                bringInAfterSheet = row
                                editing = nil
                            } : nil,
                            askOffer: { await Self.offer(row) })
        }
        .sheet(item: $bringingIn) { row in
            BringInSheet(model: BringInModel(device: row.deviceId ?? "", name: row.name)) {
                bringingIn = nil
                offered = nil
                Task { await refresh() }
            }
        }
        .sheet(isPresented: $pairing) {
            PairDeviceSheet { paired in pairing = false; justPaired = paired; Task { await refresh() } }
        }
        .confirmationDialog(Copy.Devices.revokeTitle(pendingRevoke?.name ?? ""),
                            isPresented: Binding(get: { pendingRevoke != nil }, set: { if !$0 { pendingRevoke = nil } }),
                            titleVisibility: .visible) {
            Button(Copy.Devices.revoke, role: .destructive) {
                if let id = pendingRevoke?.deviceId {
                    Task { _ = try? await APIClient.shared.revokeDevice(id: id); await refresh() }
                }
                pendingRevoke = nil
            }
            Button(Copy.Devices.cancel, role: .cancel) { pendingRevoke = nil }
        } message: {
            Text(Copy.Devices.revokeMessage)
        }
    }

    static func offer(_ row: DeviceStatusRow) async -> BringInOffer? {
        guard let id = row.deviceId, mayBringIn(row, canManage: true) else { return nil }
        return try? await APIClient.shared.fetchBringInOffer(device: id)
    }

    /// A computer just paired starts again and copies this memory first, so it is asked until it answers (two minutes
    /// at most). Nothing shows unless it holds a memory of its own.
    private func askTheNewComputer() async {
        offered = nil
        guard justPaired != nil else { return }
        for _ in 0..<40 where !Task.isCancelled {
            if let row = rows.first(where: { $0.deviceId == justPaired }) {
                guard Self.mayBringIn(row, canManage: model.canManage) else { return }
                if let answer = await Self.offer(row), answer.answered {
                    if answer.isReady { offered = answer }
                    return
                }
            }
            try? await Task.sleep(for: .seconds(3))
        }
    }

    private func refresh() async {
        await model.refresh()
        await copyModel.refresh()
        await backupModel.refresh()
        await relayModel.refresh()
        if let answer = try? await APIClient.shared.fetchDeviceStatus() {
            rows = answer.devices.map { row in
                var row = row
                // The server names itself by its Computer Name; an older backend's blank name falls back to this
                // machine's own, never to "this Mac".
                if row.name.isEmpty, row.isServer { row.name = Host.current().localizedName ?? row.name }
                return row
            }
            Self.lastRows = rows
        }
    }

    /// Rex's Remote Address row: the node's HTTPS address (or why there is none yet), Copy, and Pair.
    private var remoteAddressRow: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            // The address is the node's own on the tailnet: Tailscale's mark, its light or dark variant by theme.
            LogoTile(logo: "tailscale", name: Copy.DevicesPage.Tailnet.title)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(Copy.DevicesPage.Tailnet.addressTitle)
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                Text(tailnetAddress ?? Copy.DevicesPage.Tailnet.addressNone)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .textSelection(.enabled)
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            if let address = tailnetAddress {
                IconButton(systemName: copiedAddress ? "checkmark" : "doc.on.doc",
                           help: Copy.DevicesPage.Tailnet.copyAddress) {
                    AppPasteboard.board.clearContents()
                    AppPasteboard.board.setString(address, forType: .string)
                    copiedAddress = true
                    Task { try? await Task.sleep(for: .seconds(1.5)); copiedAddress = false }
                }
                .accessibilityIdentifier("devices.address.copy")
            }
            NeutralButton(title: Copy.DevicesPage.Tailnet.pairButton, systemImage: "qrcode", size: .compact) {
                pairing = true
            }
            .help(Copy.DevicesPage.Tailnet.pairHelp)
            .accessibilityIdentifier("devices.pair")
        }
        .padding(CicadaTheme.spacingMD)
    }

    /// The Edit sheet's Save: the row changes now and the server is told behind it; a refusal puts the row back and
    /// says so under the list (no spinner, the way Rex's sheet closes).
    private func save(_ row: DeviceStatusRow, name: String, icon: DeviceIcon) {
        let before = rows
        rows = Self.relabeled(rows, id: row.id, name: name, icon: icon)
        Self.lastRows = rows
        saveProblem = nil
        Task {
            do {
                _ = try await APIClient.shared.relabelDevice(id: row.deviceId, name: name, icon: icon.rawValue)
            } catch {
                rows = before
                Self.lastRows = before
                saveProblem = Copy.DeviceEdit.couldNotSave(name)
            }
        }
    }

    /// The list with one row's name and picture changed, the rest untouched.
    static func relabeled(_ rows: [DeviceStatusRow], id: String, name: String, icon: DeviceIcon) -> [DeviceStatusRow] {
        rows.map { row in
            guard row.id == id else { return row }
            var row = row
            row.name = name
            row.icon = icon.rawValue
            return row
        }
    }

    /// The active rows that share the just-paired device's name (case and spaces aside), the new one excluded — the
    /// same phone paired again; never the server row. Empty when nothing was just paired.
    static func olderTwins(_ rows: [DeviceStatusRow], newDeviceId: String?) -> [DeviceStatusRow] {
        guard let newDeviceId, let fresh = rows.first(where: { $0.deviceId == newDeviceId }) else { return [] }
        let key = { (name: String) in name.split(whereSeparator: \.isWhitespace).joined(separator: " ").lowercased() }
        return rows.filter { !$0.isServer && $0.deviceId != nil && $0.deviceId != newDeviceId && key($0.name) == key(fresh.name) }
    }

    /// The row's picture: the one the person picked in its Edit sheet, else the backend's default (`DeviceIcon.of`).
    /// G132 bring-in: another computer (never this one, the server's own row, or a phone), from the home only.
    static func mayBringIn(_ row: DeviceStatusRow, canManage: Bool) -> Bool {
        canManage && row.deviceId != nil && !row.current && !row.isServer && row.kind == "full"
    }

    static func symbol(_ row: DeviceStatusRow) -> String { DeviceIcon.of(row).symbol }

    /// What the dot says (owner 2026-12-14: an old pairing of a deleted app read the same green as a Mac connected now):
    /// the backend's own *connected* is `connected`; a device heard from within `Copy.DevicesPage.recentDays` days is
    /// `recent` (a hollow green dot); one heard from longer ago is `away` (grey); one never heard from is `never` (grey).
    enum DevicePresence: Equatable {
        case connected, recent, away, never

        var on: Bool { self == .connected || self == .recent }
        /// The dot's hover and VoiceOver words (never printed: the row's detail says when).
        var word: String {
            switch self {
            case .connected: Copy.DevicesPage.connectedNow
            case .recent: Copy.DevicesPage.seenRecently
            case .away: Copy.DevicesPage.notSeenForDays
            case .never: Copy.DevicesPage.neverSeen
            }
        }
    }

    static func presence(_ row: DeviceStatusRow, now: Date) -> DevicePresence {
        if row.connected { return .connected }
        guard let seen = row.lastSeenAt.flatMap(ISODate.parse) else { return .never }
        let window = TimeInterval(Copy.DevicesPage.recentDays) * 86_400
        return now.timeIntervalSince(seen) <= window ? .recent : .away
    }

    /// "Tailscale · 3 min ago · 2 waiting", or "… · last seen Oct 21" — how, when, and what waits; each part only
    /// when known.
    static func detail(_ row: DeviceStatusRow, now: Date) -> String {
        var parts: [String] = []
        if let how = ConnectionModelText.how(row.how) { parts.append(how) }
        if !row.isServer, let seen = row.lastSeenAt.flatMap(ISODate.parse) {
            parts.append(row.connected ? Copy.AgentsPage.seen(seen, now: now) : Copy.AgentsPage.lastSeen(seen))
        }
        if row.queue > 0 { parts.append(Copy.DevicesPage.waiting(row.queue)) }
        // 2026-10-29: what the device may do and whether its token needs its own key — only when the backend says.
        if row.lapsed == true {
            parts.append(Copy.DevicesPage.lapsed)
        } else if row.kind == "capture", row.keyBound == false {
            parts.append(Copy.DevicesPage.sendsOnly)
        } else if !row.isServer {
            switch row.kind {
            case "capture": parts.append(Copy.DevicesPage.captureOnly)
            case "full": parts.append(Copy.DevicesPage.fullAccess)
            default: break
            }
            if let bound = row.keyBound {
                if bound, let since = row.keyBoundAt.flatMap(ISODate.parse) {
                    parts.append(Copy.DevicesPage.keyBoundSince(since))
                } else {
                    parts.append(bound ? Copy.DevicesPage.keyBound : Copy.DevicesPage.notKeyBound)
                }
            }
        }
        return parts.joined(separator: " · ")
    }

    private var connectionStatus: some View {
        TimelineView(.everyMinute) { context in
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                if let line = model.statusLine(at: context.date) {
                    Text(line)
                        .font(CicadaTheme.captionFont.monospacedDigit())
                        .foregroundStyle(model.reachable == false ? CicadaTheme.danger : CicadaTheme.textSecondary)
                }
                if model.waiting > 0 {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        Text(Copy.Devices.waiting(model.waiting))
                            .font(CicadaTheme.captionFont.monospacedDigit())
                            .foregroundStyle(CicadaTheme.textSecondary)
                        TextButton(title: Copy.Devices.sendNow, inline: true) {
                            Task { await model.sendNow() }
                        }
                    }
                }
                if model.waitingElsewhere > 0 {
                    Text(Copy.Devices.waitingElsewhere(model.waitingElsewhere))
                        .font(CicadaTheme.captionFont.monospacedDigit())
                        .foregroundStyle(CicadaTheme.textSecondary)
                }
            }
        }
    }
}
