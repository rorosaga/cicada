import SwiftUI
import CicadaUI

/// 2026-11-30 (G212) — the Devices detail's light and API keys (the setup groups are `MachineSetupSections`).
///
/// The light has four looks and the words always say which (`.help`, VoiceOver, the detail's first line): green dot,
/// amber dot, grey dot, and — while a computer reconnects — an amber ring half filled (DR-9: a ring, no shadow; DR-61:
/// never the accent; never motion, so nothing here needs Reduce Motion). Nothing under Views/Sleep reaches `APIClient`:
/// every press goes through `SleepViewModel`.
struct MachineLight: View {
    let light: MachinesStrip.Light

    var body: some View {
        let side = CicadaTheme.scaled(7)
        Group {
            if light == .reconnecting {
                Circle()
                    .strokeBorder(MachineChip.lightColor(light), lineWidth: 1)
                    .overlay(alignment: .leading) {
                        Rectangle().fill(MachineChip.lightColor(light)).frame(width: side / 2)
                    }
                    .clipShape(Circle())
            } else {
                Circle().fill(MachineChip.lightColor(light))
            }
        }
        .frame(width: side, height: side)
        .accessibilityHidden(true)
    }
}

/// A machine's API keys: one line per provider saying which key it uses, never a key. On another computer's detail the
/// main machine may add, replace or remove one (master token only); on a copy's own detail the person decides whether
/// the main machine may. A phone has none.
struct MachineKeysPanel: View {
    let machine: MachineStatus
    let machines: [MachineStatus]
    let vm: SleepViewModel
    let openKeysSettings: () -> Void

    private enum Editor: Equatable { case none, add, replace(String) }
    @State private var editor: Editor = .none
    @State private var removing: String?

    var body: some View {
        if !machine.isPhone, !machine.revoked, let keys = machine.keys {
            let access = MachinesStrip.keyActions(machine, in: machines)
            let name = MachinesStrip.displayName(machine)
            let isServer = machine.role == "server"
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                Text(Copy.Machines.keysHeading)
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .accessibilityAddTraits(.isHeader)
                if keys.items.isEmpty { quiet(Copy.Machines.keyNone) }
                ForEach(keys.items) { item in row(item, access: access, name: name) }
                ForEach(MachinesStrip.refusedLines(keys, labels: labels), id: \.self) { quiet($0) }
                    .task { await vm.loadKeyProviders() }   // the brand names, not only once Add a key opened
                if access == .selfManaged { quiet(Copy.Machines.manageOwn(name)) }
                if isServer {
                    TextButton(title: Copy.Machines.openPlansAndKeys, help: Copy.Machines.plansAndKeysHelp, inline: true,
                               flushLeading: true, action: openKeysSettings)
                }
                if access == .available {
                    if editor == .add {
                        KeyEditor(machine: machine, machines: machines, vm: vm, provider: nil) { editor = .none }
                    } else {
                        TextButton(title: Copy.Machines.addKey, help: Copy.Machines.addKeyHelp, inline: true,
                                   flushLeading: true) { editor = .add; removing = nil }
                    }
                }
            }
        }
    }

    private var labels: [String: String] { Dictionary(vm.keyProviders.map { ($0.id, $0.label) }, uniquingKeysWith: { a, _ in a }) }

    private func row(_ item: MachineKeyItem, access: MachinesStrip.KeyActions, name: String) -> some View {
        let slot = "\(machine.id)|\(item.provider)"
        return VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Text(MachinesStrip.keyLine(item, machine: machine, in: machines))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                if access == .available, item.waiting == nil, !vm.keysBusy.contains(slot) {
                    TextButton(title: Copy.Machines.replaceKey, inline: true) { editor = .replace(item.provider); removing = nil }
                    TextButton(title: Copy.Machines.removeKey, inline: true) { removing = item.provider; editor = .none }
                }
            }
            if removing == item.provider {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Text(Copy.Machines.removeKeyAsk(item.label, name))
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                    TextButton(title: Copy.Machines.removeKey, inline: true) {
                        removing = nil
                        Task { await vm.removeKey(machine, provider: item.provider) }
                    }
                    TextButton(title: Copy.Machines.cancel, inline: true) { removing = nil }
                }
            }
            if editor == .replace(item.provider) {
                KeyEditor(machine: machine, machines: machines, vm: vm, provider: item.provider) { editor = .none }
            }
            if let problem = vm.keyProblems[slot] { quiet(problem) }
        }
    }

    private func quiet(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.metaFont)
            .foregroundStyle(CicadaTheme.textTertiary)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// Choose a provider (when adding), then "Use <main>'s key" (only when the main machine holds one for it) or paste
/// another into a secure field. The pasted key is sent once and cleared; it is never echoed, stored or logged.
private struct KeyEditor: View {
    let machine: MachineStatus
    let machines: [MachineStatus]
    let vm: SleepViewModel
    /// nil: adding, the person chooses; set: replacing that provider.
    let provider: String?
    let done: () -> Void

    @State private var chosen = ""
    @State private var pasting = false
    @State private var key = ""

    private var main: MachineStatus? { machines.first { MachinesStrip.isHome($0, in: machines) } }
    private var current: String { provider ?? chosen }
    private var mainHas: Bool { main?.keys?.items.contains { $0.provider == current } ?? false }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            if provider == nil {
                Picker(Copy.Machines.provider, selection: $chosen) {
                    Text(Copy.Machines.provider).tag("")
                    ForEach(vm.keyProviders) { Text($0.label).tag($0.id) }
                }
                .labelsHidden()
                .pickerStyle(.menu)
            }
            if !current.isEmpty {
                HStack(spacing: CicadaTheme.spacingSM) {
                    if mainHas {
                        let mainName = main.map(MachinesStrip.displayName) ?? Copy.Machines.mainFallback
                        NeutralButton(title: Copy.Machines.useMainKey(mainName), size: .compact) {
                            let provider = current
                            Task { await vm.setKey(machine, provider: provider, useMain: true) }
                            done()
                        }
                    }
                    if !pasting {
                        NeutralButton(title: Copy.Machines.pasteAnother, size: .compact) { pasting = true }
                    }
                }
                if pasting {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        SecureField("", text: $key)
                            .textFieldStyle(.plain)
                            .cicadaField(prompt: Copy.Machines.pasteField, isEmpty: key.isEmpty)
                            .onSubmit(send)
                        NeutralButton(title: Copy.Machines.sendKey, size: .compact,
                                      isDisabled: key.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                                      help: Copy.Machines.sendKeyHelp, action: send)
                    }
                }
            }
            TextButton(title: Copy.Machines.cancel, inline: true, flushLeading: true) { key = ""; done() }
        }
        .task { await vm.loadKeyProviders() }
    }

    private func send() {
        let value = key.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty, !current.isEmpty else { return }
        let provider = current
        key = ""   // cleared before the request leaves: the field never holds it past the press
        Task { await vm.setKey(machine, provider: provider, useMain: false, key: value) }
        done()
    }
}

/// On a copy's own detail: "<main> may manage my keys" (`GET`/`PUT /sync/keys-managed`).
struct KeysManagedSwitch: View {
    let machine: MachineStatus
    let machines: [MachineStatus]
    let vm: SleepViewModel

    var body: some View {
        if machine.current, !machine.isPhone, !MachinesStrip.isHome(machine, in: machines) {
            let main = machines.first { MachinesStrip.isHome($0, in: machines) }.map(MachinesStrip.displayName)
                ?? Copy.Machines.mainFallback
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Toggle(Copy.Machines.mayManage(main), isOn: Binding(
                    get: { vm.keysManaged ?? true },
                    set: { on in Task { await vm.setKeysManaged(on) } }))
                    .toggleStyle(.switch)
                    .controlSize(.small)
                    .font(CicadaTheme.metaFont)
                    .disabled(vm.keysManaged == nil)
                if let problem = vm.keysManagedProblem {
                    Text(problem).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .task { await vm.loadKeysManaged() }
        }
    }
}
