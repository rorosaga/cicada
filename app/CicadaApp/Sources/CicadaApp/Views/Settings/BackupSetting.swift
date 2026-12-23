import SwiftUI
import CicadaUI

/// G282 (owner 2026-12-14) — Settings → Devices' *Back up to another computer*: off, or one of the person's paired
/// computers that runs Cicada. That computer keeps dated versions and is the only one that can change them; this card
/// says when the last good one landed, asks for one now, and restores a chosen version as a new memory beside the one
/// open (never over it). Existing patterns only: Settings' row with its control and captions below, a menu picker as
/// the engine card's, text buttons for the acts (DR-40), a confirmation before a restore; copy in `Copy.Backup`.
struct BackupSetting: View {
    /// Owned and refreshed by the Devices page, as `MemoryCopySetting`'s model.
    @Bindable var model: BackupModel
    @Environment(Store.self) private var store
    @State private var confirming: BackupState.Version?

    var body: some View {
        if model.shown, let state = model.state {
            SettingsGroupCard {
                SettingsRow(.backupPlace, title: Copy.Backup.title,
                            detail: (state.candidates ?? []).isEmpty && !state.on ? Copy.Backup.noComputer
                                : Copy.Backup.detail) {
                    picker(state)
                } below: {
                    if state.on { below(state) }
                }
            }
            .confirmationDialog(confirmTitle, isPresented: Binding(get: { confirming != nil },
                                                                    set: { if !$0 { confirming = nil } })) {
                Button(Copy.Backup.restoreConfirm) {
                    if let version = confirming, let bank = current(state)?.0 {
                        Task { await model.restore(bank: bank, version: version.stamp) }
                    }
                    confirming = nil
                }
            } message: {
                Text(Copy.Backup.confirmDetail)
            }
        }
    }

    private var confirmTitle: String {
        guard let confirming else { return "" }
        return Copy.Backup.confirmTitle(store.bank, BackupModel.when(confirming.stamp))
    }

    private func current(_ state: BackupState) -> (String, [BackupState.Version])? {
        let serverId = store.banks.value?.banks.first { $0.name == store.bank }?.serverId
        return BackupModel.versions(state, bankId: serverId, bankName: store.bank)
    }

    private func picker(_ state: BackupState) -> some View {
        Picker(Copy.Backup.title, selection: Binding(get: { state.device ?? "" }, set: { id in
            Task { await model.choose(id.isEmpty ? nil : id) }
        })) {
            Text(Copy.Backup.off).tag("")
            ForEach(state.candidates ?? []) { computer in
                Text(computer.name).tag(computer.id)
            }
            if let device = state.device, !(state.candidates ?? []).contains(where: { $0.id == device }) {
                Text(state.deviceName ?? device).tag(device)
            }
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .fixedSize()
        .disabled(model.busy || ((state.candidates ?? []).isEmpty && !state.on))
        .accessibilityIdentifier("devices.backup.place")
    }

    @ViewBuilder private func below(_ state: BackupState) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            let versions = current(state)?.1 ?? []
            if let problem = state.problem {
                danger(DayWords.inText(problem)).accessibilityIdentifier("devices.backup.problem")
            }
            if let last = state.lastGood {
                caption(Copy.Backup.last(BackupModel.when(iso: last), versions: versions.count))
                    .accessibilityIdentifier("devices.backup.last")
            } else if state.problem == nil {
                caption(Copy.Backup.none)
            }
            ForEach(state.restores ?? []) { restore in
                restoreLine(restore)
            }
            HStack(spacing: CicadaTheme.spacingSM) {
                if state.nowAsked != nil {
                    caption(Copy.Backup.nowAsked)
                } else {
                    TextButton(title: Copy.Backup.now, inline: true, flushLeading: true) { Task { await model.now() } }
                        .disabled(model.busy)
                        .accessibilityIdentifier("devices.backup.now")
                }
                if !versions.isEmpty {
                    Menu(Copy.Backup.restore) {
                        ForEach(versions) { version in
                            Button(BackupModel.when(version.stamp)) { confirming = version }
                        }
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                    .help(Copy.Backup.restoreHelp)
                    .disabled(model.busy)
                    .accessibilityIdentifier("devices.backup.restore")
                }
                if model.busy { ProgressView().controlSize(.small) }
            }
            if let error = model.error { danger(error) }
        }
    }

    @ViewBuilder private func restoreLine(_ restore: BackupState.Restore) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            switch restore.state {
            case "ready":
                caption(Copy.Backup.restored(restore.memory ?? ""))
                if let name = restore.memory {
                    TextButton(title: Copy.Backup.open, inline: true) {
                        Task {
                            if await store.activateBank(name) { await model.dismiss(restore.id) }
                        }
                    }
                }
                TextButton(title: Copy.Backup.dismiss, inline: true) { Task { await model.dismiss(restore.id) } }
            case "failed":
                danger(restore.problem ?? Copy.Backup.failed)
                TextButton(title: Copy.Backup.dismiss, inline: true) { Task { await model.dismiss(restore.id) } }
            default:
                caption(Copy.Backup.restoring(BackupModel.when(restore.version)))
                ProgressView().controlSize(.small)
            }
        }
        .accessibilityIdentifier("devices.backup.restore.\(restore.id)")
    }

    private func caption(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func danger(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.danger)
            .fixedSize(horizontal: false, vertical: true)
    }
}
