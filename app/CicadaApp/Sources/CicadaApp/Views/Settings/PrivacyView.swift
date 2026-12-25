import AppKit
import SwiftUI
import UniformTypeIdentifiers   // `UTType.zip` for the save panel
import CicadaUI

/// Settings → Privacy & data (G139, design §2.2): where the memory lives, its
/// banks and how to take one away or put one in the trash (R-O18…R-O20), what
/// Cicada asks for online with a switch for each (`OutboundGroup`), the usage ledger, keys,
/// access from other apps, and the transcript rail stated as a fact. Every line is in words: no file path and no
/// environment variable is shown (settings defaults, owner 2026-10-22) — a switch the setup holds off says so, and the
/// docs say where to change it.
///
/// It exports and deletes; it never switches (R-O18). Switch, new, copy and
/// rename stay in the command bar's `BankSwitcher`, whose switch reloads the
/// graph through a main-window object — a second switcher here would be the
/// bank split-brain class.
struct PrivacyView: View {
    @Environment(Store.self) private var store
    @Environment(ConnectionsViewModel.self) private var connectionsVM
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(AppLock.self) private var appLock: AppLock?
    @State private var memoryRoot: String?
    @State private var remoteLine: String?
    @State private var pendingDelete: MemoryBank?
    @State private var pendingExport: MemoryBank?
    @State private var chosenExport: (() -> Void)?
    @State private var confirmRemoveKeys = false
    @State private var exporting: String?
    @State private var exportNote: String?
    @State private var deleteProblem: String?
    /// Ruling 43: nil until the backend says (no guess); the switch is disabled meanwhile.
    @State private var agentNotes: Bool?
    @State private var agentNotesProblem: String?
    /// G281: nil until the backend says, and from one that has no such route: the row is then not there.
    @State private var seal: SealedKeysState?
    @State private var sealProblem: String?
    @State private var sealing = false
    @State private var outbound: OutboundModel
    /// G283: nil until the backend says, and on a device whose memory lives elsewhere: the row is then not there.
    @State private var training: TrainingRecordState?
    @State private var trainingProblem: String?
    @State private var confirmDeleteTraining = false

    /// A test or a render passes its own switches; Settings uses the live ones.
    @MainActor
    init(outbound: OutboundModel? = nil) { _outbound = State(initialValue: outbound ?? OutboundModel()) }

    private var banks: [MemoryBank] { store.banks.value?.banks ?? [] }
    /// The active bank and the one that IS the memory folder are never
    /// offered; the backend 409s on both anyway (R-O18).
    private var deletable: [MemoryBank] { banks.filter { !$0.active && !$0.legacy } }
    private var keyed: [ConnectionStatus] { (store.connections.value ?? []).filter { $0.isKeyBased && $0.connected } }

    var body: some View {
        SettingsPage(section: .privacy) {
            SettingsGroupCard {
                // G275: the switch moves only once macOS has said yes, either way.
                SettingsRow(.appLock, title: Copy.AppLock.settingTitle,
                            detail: appLock?.problem ?? Copy.AppLock.settingDetail) {
                    Toggle(Copy.AppLock.settingTitle, isOn: Binding(
                        get: { appLock?.isOn ?? false },
                        set: { on in Task { await appLock?.setOn(on) } }))
                        .toggleStyle(.switch)
                        .controlSize(.mini)
                        .labelsHidden()
                        .disabled(appLock == nil || appLock?.isAsking == true)
                }
            }
            SettingsGroupCard {
                // Settings defaults (owner 2026-10-22): the folder in words; Show in Finder is the way to it, never a path.
                SettingsRow(.memoryLocation, title: Copy.memoryLocationTitle) {
                    Button(Copy.showInFinder) {
                        if let root = memoryRoot { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: root)]) }
                    }
                    .disabled(memoryRoot == nil)
                }
                SettingsDivider()
                SettingsRow(.banks, title: Copy.banksTitle) { EmptyView() } below: {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                        ForEach(banks) { bank in
                            HStack(spacing: CicadaTheme.spacingSM) {
                                Text(bank.name).font(CicadaTheme.bodyFont)
                                if bank.active {
                                    // A status is a dot and one word, never the accent (DR-5: not a badge; looks pass).
                                    StatusDot(word: Copy.bankActive, on: true)
                                }
                                Spacer()
                                Text(Copy.bankCounts(entities: bank.entityCount, episodes: bank.episodeCount))
                                    .font(CicadaTheme.captionFont)
                                    .foregroundStyle(CicadaTheme.textTertiary)
                            }
                        }
                    }
                }
                SettingsDivider()
                SettingsRow(.bankExport, title: Copy.bankExportTitle, detail: exporting ?? exportNote) {
                    Menu(Copy.exportMenu) {
                        ForEach(banks) { bank in Button(bank.name) { pendingExport = bank } }
                    }
                    .fixedSize()
                    .disabled(exporting != nil || banks.isEmpty)
                }
                SettingsDivider()
                SettingsRow(.memoryFile, title: Copy.MemoryFile.rowTitle) {
                    Button(Copy.MemoryFile.choose) { MemoryFileCenter.shared.choose() }
                }
                SettingsDivider()
                SettingsRow(.bankDelete, title: Copy.bankDeleteTitle, detail: deleteProblem) {
                    Menu(Copy.deleteMenu) {
                        ForEach(deletable) { bank in Button(bank.name, role: .destructive) { pendingDelete = bank } }
                    }
                    .fixedSize()
                    .disabled(deletable.isEmpty)
                }
                SettingsDivider()
                // Ruling 98: conversations the person deleted wait here for a while, and can be put back.
                SettingsRow(.recentlyDeleted, title: Copy.RecentlyDeleted.settingsTitle,
                            detail: Copy.RecentlyDeleted.settingsDetail) {
                    Button(Copy.RecentlyDeleted.open) { router?.routeToPage(.recentlyDeleted) }
                }
            }
            // D6: Search & memory's one row — search runs on this Mac, and the sharper-model download.
            SearchFilesView()
            // Ruling 84 (2026-11-26): the folders Cicada's own agent may read — its own group, the person's switches.
            AgentReadFoldersGroup()
            // Owner 2026-11-03: one live row per macOS permission.
            SettingsGroupCard {
                SettingsRow(.permissions, title: Copy.MacPermissions.settingsTitle) { EmptyView() } below: {
                    MacPermissionsRows(place: .settings)
                }
            }
            OutboundGroup(model: outbound)
            SettingsGroupCard {
                usageRow
                SettingsDivider()
                SettingsRow(.credentials, title: Copy.credentialsTitle) {
                    Button(Copy.removeAllKeys, role: .destructive) { confirmRemoveKeys = true }
                        .disabled(keyed.isEmpty)
                }
                // Only where this computer can do it (a Mac with a Secure Enclave), or where it is already on.
                if let seal, seal.available || seal.on {
                    SettingsDivider()
                    SettingsRow(.sealKeys, title: Copy.SealedKeys.title,
                                detail: sealProblem ?? Copy.SealedKeys.detail(seal)) {
                        Toggle(Copy.SealedKeys.title, isOn: Binding(get: { seal.on }, set: { on in saveSeal(on) }))
                            .toggleStyle(.switch)
                            .controlSize(.mini)
                            .labelsHidden()
                            .disabled(sealing)
                    }
                }
                SettingsDivider()
                SettingsRow(.remoteAccess, title: Copy.remoteAccessTitle) {
                    SettingsInlineLink(section: .devices, row: .fromAnywhere, label: remoteLine ?? Copy.fromAnywhere)
                }
                SettingsDivider()
                SettingsRow(.transcripts, title: Copy.transcriptsTitle, detail: Copy.transcriptsShort)
                SettingsDivider()
                SettingsRow(.agentNotes, title: Copy.agentNotesTitle, detail: agentNotesProblem ?? Copy.agentNotesShort) {
                    Toggle(Copy.agentNotesTitle, isOn: Binding(
                        get: { agentNotes ?? true },
                        set: { on in saveAgentNotes(on) }))
                        .toggleStyle(.switch)
                        .controlSize(.mini)
                        .labelsHidden()
                        .disabled(agentNotes == nil)
                }
                if let training {
                    SettingsDivider()
                    SettingsRow(.trainingRecord, title: Copy.TrainingRecord.title,
                                detail: trainingProblem ?? Copy.TrainingRecord.detail(training)) {
                        HStack(spacing: CicadaTheme.spacingSM) {
                            if training.records > 0 {
                                Button(Copy.TrainingRecord.delete, role: .destructive) { confirmDeleteTraining = true }
                            }
                            Toggle(Copy.TrainingRecord.title, isOn: Binding(
                                get: { training.on },
                                set: { on in saveTraining { try await APIClient.shared.setTrainingRecord(on: on) } }))
                                .toggleStyle(.switch)
                                .controlSize(.mini)
                                .labelsHidden()
                        }
                    }
                    .confirmationDialog(Copy.TrainingRecord.confirmTitle, isPresented: $confirmDeleteTraining) {
                        Button(Copy.TrainingRecord.confirm, role: .destructive) {
                            saveTraining { try await APIClient.shared.deleteTrainingRecord() }
                        }
                    } message: {
                        Text(Copy.TrainingRecord.confirmBody)
                    }
                }
            }
        }
        .task { await load() }
        // The save panel waits until the sheet has gone: it is modal, and would hold the closing sheet on screen.
        .sheet(item: $pendingExport, onDismiss: { let go = chosenExport; chosenExport = nil; go?() }) { bank in
            ExportSheet(bank: bank, onCancel: { pendingExport = nil }, onExport: { ask in
                chosenExport = { export(bank, ask) }
                pendingExport = nil
            }, onPair: {
                chosenExport = { router?.openSettings(.devices) }
                pendingExport = nil
            }, candidates: bank.active ? ProjectAttachModel.candidates(nodes: store.graph.value?.nodes ?? [], media: []) : [])
        }
        .sheet(item: $pendingDelete) { bank in
            BankDeleteSheet(bank: bank) { pendingDelete = nil } onDelete: { trash(bank) }
        }
        .confirmationDialog(Copy.removeAllKeys, isPresented: $confirmRemoveKeys) {
            Button(Copy.removeAllKeys, role: .destructive) {
                let ids = keyed.map(\.id)
                Task { for id in ids { await connectionsVM.removeKey(id) } }
            }
        } message: {
            Text(keyed.map(\.label).joined(separator: ", "))
        }
    }

    /// The usage ledger asks nobody, so it sits apart from the online group and Turn all off never touches it.
    private var usageRow: some View {
        let held = outbound[OutboundSwitch.ID.usage]
        return SettingsRow(.telemetry, title: Copy.Outbound.usage,
                           detail: held?.fixed == true ? Copy.Outbound.fixed : Copy.Outbound.usageDetail) {
            if held?.fixed == true { SettingsHelpLink(url: Copy.SettingsHelp.usageLedger) }
            OutboundToggle(title: Copy.Outbound.usage, isOn: Binding(
                get: { held?.on ?? false },
                set: { on in Task { await outbound.set([OutboundSwitch.ID.usage: on]) } }))
                .disabled(held == nil || held?.fixed == true || outbound.saving)
        }
    }

    private func load() async {
        await outbound.load()
        await store.refresh([.status, .banks])
        memoryRoot = (try? await APIClient.shared.fetchHealth())?.memoryRoot
        agentNotes = (try? await APIClient.shared.fetchAgentMemorySettings())?.enabled
        seal = try? await APIClient.shared.fetchSealedKeys()
        training = try? await APIClient.shared.fetchTrainingRecord()
        if let remote = try? await APIClient.shared.fetchRemoteStatus() {
            if remote.enabled {
                let live = (try? await APIClient.shared.fetchRemoteConnectors())?.filter(\.isActive).count ?? 0
                remoteLine = Copy.remoteOn(live)
            } else {
                remoteLine = Copy.remoteOff
            }
        }
    }

    /// Optimistic, rolled back on a refusal (a demo memory answers 409), which is then said in the row.
    private func saveAgentNotes(_ on: Bool) {
        let before = agentNotes
        agentNotes = on
        Task { @MainActor in
            do {
                agentNotes = try await APIClient.shared.saveAgentMemorySettings(enabled: on).enabled
                agentNotesProblem = nil
            } catch {
                agentNotes = before
                agentNotesProblem = AddSourceSheet.friendlyError(error)
            }
        }
    }

    /// The switch and the delete, both shown as the backend answers them.
    private func saveTraining(_ change: @escaping () async throws -> TrainingRecordState) {
        Task { @MainActor in
            do {
                training = try await change()
                trainingProblem = nil
            } catch {
                trainingProblem = AddSourceSheet.friendlyError(error)
            }
        }
    }

    /// Never optimistic: the switch moves once the keys are sealed, opened again and compared (about a second).
    private func saveSeal(_ on: Bool) {
        sealing = true
        Task { @MainActor in
            defer { sealing = false }
            do {
                seal = try await APIClient.shared.setSealedKeys(on: on)
                sealProblem = nil
                await store.refresh([.connections])
            } catch {
                sealProblem = AddSourceSheet.friendlyError(error)
            }
        }
    }

    /// R-O20: choose where it goes first, so a cancel costs nothing. Ruling 111d: with a password, the same zip sealed.
    private func export(_ bank: MemoryBank, _ ask: ExportAsk) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = ask.fileName(bank.name)
        panel.allowedContentTypes = [UTType(filenameExtension: (ask.fileName(bank.name) as NSString).pathExtension) ?? .data]
        guard panel.runModal() == .OK, let destination = panel.url else { return }
        Task { @MainActor in
            guard await AppLock.shared.confirm(Copy.AppLock.exportReason) else { return }
            exporting = Copy.exportingBank(bank.name)
            exportNote = nil
            defer { exporting = nil }
            do {
                let tmp = switch ask {
                case .copyToKeep(let history, let password):
                    try await APIClient.shared.exportBank(name: bank.name, history: history, password: password)
                case .myOtherMac(let password, let numbers, let recentlyDeleted):
                    try await APIClient.shared.exportForMyMac(name: bank.name, password: password, numbers: numbers,
                                                              recentlyDeleted: recentlyDeleted)
                }
                // The save panel already asked "Replace?" for an existing file.
                if FileManager.default.fileExists(atPath: destination.path) { try FileManager.default.removeItem(at: destination) }
                try FileManager.default.moveItem(at: tmp, to: destination)
                exportNote = Copy.exportedBank(bank.name)
                NSWorkspace.shared.activateFileViewerSelecting([destination])
            } catch {
                exportNote = AddSourceSheet.friendlyError(error)
            }
        }
    }

    private func trash(_ bank: MemoryBank) {
        pendingDelete = nil
        Task { @MainActor in
            guard await AppLock.shared.confirm(Copy.AppLock.deleteReason) else { return }
            do {
                _ = try await APIClient.shared.deleteBank(name: bank.name)
                deleteProblem = nil
            } catch {
                deleteProblem = AddSourceSheet.friendlyError(error)
            }
            await store.refresh([.banks])
        }
    }
}

/// Type the bank's name to confirm (design §2.5): the button stays disabled
/// until it matches, and the sheet says exactly what happens.
private struct BankDeleteSheet: View {
    let bank: MemoryBank
    let onCancel: () -> Void
    let onDelete: () -> Void
    @State private var typed = ""

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.bankDeleteSheetTitle(bank.name)).font(CicadaTheme.headingFont)
            Text(Copy.bankDeleteSheetBody(bank.name))
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            TextField(Copy.bankDeleteTypeToConfirm(bank.name), text: $typed).textFieldStyle(.roundedBorder)
            HStack {
                Spacer()
                Button(Copy.cancelAction, role: .cancel, action: onCancel).keyboardShortcut(.cancelAction)
                Button(Copy.deleteAction, role: .destructive, action: onDelete)
                    .disabled(typed.trimmingCharacters(in: .whitespaces) != bank.name)
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(420))
    }
}
