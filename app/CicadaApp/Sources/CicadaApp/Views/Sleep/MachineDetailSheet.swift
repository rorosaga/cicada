import SwiftUI
import CicadaUI

/// 2026-12-01 (owner: "everything else goes behind one Details…") — a machine's whole detail, grouped, each thing
/// listed once: Status (version, how it compares with the main machine, its updater, when it synced, Caffeinate),
/// Plans, API keys (each key's last four, add / replace / remove), Agents (one command, once, for every app it sets up),
/// GitHub, and This computer's switches. Nothing the old popover held is dropped. DR-37 (states in words), DR-40/41
/// (one neutral button, quiet text buttons), DR-9 (no shadow), DR-44 (the Main pill).
struct MachineDetailSheet: View {
    let machine: MachineStatus
    let machines: [MachineStatus]
    let vm: SleepViewModel
    let openGitHub: () -> Void
    let openKeysSettings: () -> Void
    let close: () -> Void

    var body: some View {
        let name = MachinesStrip.displayName(machine)
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Image(systemName: MachineChip.glyph(machine))
                    .font(CicadaTheme.font(size: 14, weight: .medium))
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
                Text(name)
                    .font(CicadaTheme.titleFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                if MachinesStrip.isHome(machine, in: machines) { MainTag() }
                Spacer(minLength: 0)
            }
            .padding([.horizontal, .top], CicadaTheme.spacingXL)
            .padding(.bottom, CicadaTheme.spacingMD)

            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                    statusSection
                    if !machine.isPhone, !machine.revoked {
                        MachineSetupSections(machine: machine, machines: machines, vm: vm, openGitHub: openGitHub) {
                            MachineKeysPanel(machine: machine, machines: machines, vm: vm,
                                             openKeysSettings: openKeysSettings)
                        }
                    }
                    thisComputer
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, CicadaTheme.spacingXL)
                .padding(.bottom, CicadaTheme.spacingLG)
            }

            HStack {
                Spacer()
                NeutralButton(title: Copy.Machines.done, action: close)
                    .keyboardShortcut(.defaultAction)
            }
            .padding(CicadaTheme.spacingLG)
        }
        .frame(width: CicadaTheme.scaled(440))
        .frame(minHeight: CicadaTheme.scaled(320), maxHeight: CicadaTheme.scaled(620))
        .background(CicadaTheme.background)
    }

    private var statusSection: some View {
        let detail = MachinesStrip.detail(machine, in: machines)
        return section(Copy.Machines.sectionStatus) {
            HStack(spacing: CicadaTheme.scaled(6)) {
                MachineLight(light: MachinesStrip.light(machine))
                line(MachinesStrip.statusLine(machine, in: machines), primary: true)
            }
            if let version = machine.build?.version { line(Copy.Machines.version(version, commit: nil)) }
            else if let fallback = detail.version { line(fallback) }
            if let compare = MachinesStrip.compareLine(machine, in: machines) ?? detail.compare { line(compare) }
            if let updater = detail.updater { line(updater) }
            if let synced = detail.synced { line(synced) }
            if let awake = MachinesStrip.awakeLine(machine, in: machines) { line(awake) }
            if let commit = MachinesStrip.shortCommit(machine.build?.commit) {
                line(Copy.Machines.commitLine(commit)).textSelection(.enabled)
            }
        }
    }

    @ViewBuilder
    private var thisComputer: some View {
        if machine.current, !machine.isPhone {
            section(Copy.Machines.sectionThisComputer) {
                KeysManagedSwitch(machine: machine, machines: machines, vm: vm)
                TestsAllowedSwitch(machine: machine)
            }
        }
    }

    private func section<Content: View>(_ title: String, @ViewBuilder _ content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            SheetSectionTitle(title)
            content()
        }
    }

    private func line(_ text: String, primary: Bool = false) -> some View {
        Text(text)
            .font(CicadaTheme.metaFont)
            .foregroundStyle(primary ? CicadaTheme.textSecondary : CicadaTheme.textTertiary)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// A Details section's heading, in the same face the keys panel uses for its own.
struct SheetSectionTitle: View {
    let title: String
    init(_ title: String) { self.title = title }

    var body: some View {
        Text(title)
            .font(CicadaTheme.metaMediumFont)
            .foregroundStyle(CicadaTheme.textSecondary)
            .accessibilityAddTraits(.isHeader)
    }
}

/// Plans, Agents and GitHub, each item once with its state in words. A group's fixes that are commands are shown
/// once at the group's end ("Run this on saga-01" and each distinct command), never under every item; GitHub's fix
/// is the main machine's Connect. Check again and when it last checked close the block.
struct MachineSetupSections<Keys: View>: View {
    let machine: MachineStatus
    let machines: [MachineStatus]
    let vm: SleepViewModel
    let openGitHub: () -> Void
    /// The API keys, drawn right after Plans (both are how this machine reaches a model).
    @ViewBuilder let keys: () -> Keys

    var body: some View {
        let canCheck = MachinesStrip.canCheckSetup(machine, in: machines)
        let checking = vm.setupChecking.contains(machine.id) || machine.setup?.checkRequestedAt != nil
        if machine.setup == nil, !canCheck {
            keys()
        } else {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                if let setup = machine.setup {
                    let groups = MachinesStrip.detailGroups(machine)
                    let plans = groups.filter { $0.title == Copy.Machines.setupPlans }
                    ForEach(plans, id: \.title) { groupView($0) }
                    keys()
                    ForEach(groups.filter { $0.title != Copy.Machines.setupPlans }, id: \.title) { groupView($0) }
                    VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                        if let checked = MachinesStrip.checkedLine(setup) { quiet(checked) }
                        checkAgain(canCheck: canCheck, checking: checking)
                    }
                } else {
                    keys()
                    VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                        quiet(Copy.Machines.setupNotSaid)
                        checkAgain(canCheck: canCheck, checking: checking)
                    }
                }
                if let problem = vm.setupProblems[machine.id] { quiet(problem) }
            }
        }
    }

    private func groupView(_ group: (title: String, items: [MachineSetupItem])) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            SheetSectionTitle(group.title)
            ForEach(group.items) { itemRow($0) }
            fixes(group.items)
        }
    }

    @ViewBuilder
    private func checkAgain(canCheck: Bool, checking: Bool) -> some View {
        if canCheck {
            if checking {
                quiet(Copy.Machines.checking)
            } else {
                TextButton(title: Copy.Machines.checkAgain, help: Copy.Machines.checkAgainHelp, inline: true,
                           flushLeading: true) { Task { await vm.checkSetup(machine) } }
            }
        }
    }

    private func itemRow(_ item: MachineSetupItem) -> some View {
        let state = MachinesStrip.setupState(item)
        let ok = state == .ok || state == .throughMain
        return HStack(spacing: CicadaTheme.scaled(6)) {
            Text("\(item.label) · \(MachinesStrip.setupWords(item, machine: machine, in: machines))")
                .font(CicadaTheme.metaFont)
                .foregroundStyle(ok ? CicadaTheme.textTertiary : CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if !ok, item.fix?.kind == "open", item.fix?.target == "settings.github", MachinesStrip.isMainHere(machines) {
                TextButton(title: Copy.Machines.connect, help: Copy.Machines.connectHelp, inline: true, action: openGitHub)
            }
        }
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private func fixes(_ items: [MachineSetupItem]) -> some View {
        let commands = MachinesStrip.distinctCommands(items)
        if !commands.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                quiet(Copy.Machines.runOn(MachinesStrip.displayName(machine)))
                ForEach(commands, id: \.self) { CommandBox(command: $0) }
            }
            .padding(.top, CicadaTheme.scaled(2))
        }
    }

    private func quiet(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.metaFont)
            .foregroundStyle(CicadaTheme.textTertiary)
            .fixedSize(horizontal: false, vertical: true)
    }
}
