import SwiftUI

/// The Sleep page's Devices row (owner 2026-11-30, modelled on the Devices row in the Claude iOS app): a "Devices"
/// heading with a + at its right, and below it one chip per machine — a laptop or phone glyph, a 7 pt light, its name,
/// the word "main" on the machine that runs consolidation, and what waits from it in tertiary tabular digits. Always
/// drawn once the machines are known, even for one machine, because the + needs a home.
///
/// A click opens the machine's detail (`MachineDetailView`: its version against the main machine's, a one-press Update
/// when it is behind, when it last synced, and "Show its queue"). The page is narrowed to a machine from there, and the
/// chip of the machine it is narrowed to wears the selected-row fill and the strong ring, never the accent. The light is
/// never alone: `.help` and the VoiceOver label say it in words (`MachinesStrip.help`).
struct MachineChipsView: View {
    let machines: [MachineStatus]
    let selected: String?
    /// Whether this computer is the main machine (it holds the master token): only then the + pairs and Update asks.
    let canManage: Bool
    let add: () -> Void
    let select: (MachineStatus?) -> Void
    let update: (MachineStatus) -> Void
    let updateProblems: [String: String]
    let updatePressed: Set<String>
    /// 2026-11-30 — the detail's setup panel and keys press through the page's view model, never `APIClient`.
    let vm: SleepViewModel
    let openGitHub: () -> Void
    let openKeysSettings: () -> Void
    /// D1 — drawn in Settings → Devices: the page's own title names them and its *Pair a device* adds one, so the row
    /// has no heading and no add of its own.
    var inSettings = false

    @State private var open: String?
    /// The machine whose Details sheet is open (2026-12-01: everything the popover leaves out, each thing once).
    @State private var details: String?

    var body: some View {
        if !machines.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                if !inSettings {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Text(Copy.Machines.devices)
                        .font(CicadaTheme.metaMediumFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .accessibilityAddTraits(.isHeader)
                    Spacer(minLength: 0)
                    if canManage {
                        // DR-75: a page adds through one labelled button, never a bare +.
                        PageAddButton(title: Copy.Machines.addDevice, help: Copy.Machines.addDeviceHelp, action: add)
                    }
                }
                }
                // Names first; when the row cannot hold them (a narrow column, many machines) lights and counts, the
                // selected chip and the main one keeping their words — every chip's name is in its `.help` and its
                // VoiceOver label.
                ViewThatFits(in: .horizontal) {
                    row(compact: false)
                    row(compact: true)
                }
                .accessibilityElement(children: .contain)
                .accessibilityLabel(Copy.Machines.chipsLabel)
            }
            .sheet(isPresented: Binding(get: { details != nil }, set: { if !$0 { details = nil } })) {
                if let machine = machines.first(where: { $0.id == details }) {
                    MachineDetailSheet(machine: machine, machines: machines, vm: vm,
                                       openGitHub: { details = nil; openGitHub() },
                                       openKeysSettings: { details = nil; openKeysSettings() },
                                       close: { details = nil })
                }
            }
        }
    }

    private func row(compact: Bool) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ForEach(machines) { machine in
                MachineChip(machine: machine, machines: machines, isSelected: selected == machine.id,
                            compact: compact && selected != machine.id) {
                    open = open == machine.id ? nil : machine.id
                }
                .popover(isPresented: Binding(get: { open == machine.id },
                                              set: { if !$0, open == machine.id { open = nil } }),
                         arrowEdge: .bottom) {
                    MachineDetailView(
                        machine: machine, machines: machines, canManage: canManage,
                        filtered: selected == machine.id,
                        updating: updatePressed.contains(machine.id), problem: updateProblems[machine.id],
                        update: { update(machine) },
                        showQueue: { select(selected == machine.id ? nil : machine); open = nil },
                        openGitHub: { open = nil; openGitHub() },
                        openDetails: {
                            open = nil
                            // After the popover has gone, so the sheet takes the window's keyboard.
                            DispatchQueue.main.async { details = machine.id }
                        })
                        .frame(width: CicadaTheme.scaled(320), alignment: .leading)
                }
            }
        }
    }
}

struct MachineChip: View {
    let machine: MachineStatus
    let machines: [MachineStatus]
    let isSelected: Bool
    var compact = false
    let action: () -> Void

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static func lightColor(_ light: MachinesStrip.Light) -> Color {
        switch light {
        case .ok: CicadaTheme.success
        case .attention: CicadaTheme.warning
        case .quiet: CicadaTheme.textTertiary
        case .reconnecting: CicadaTheme.warning
        }
    }

    /// A laptop for a computer and the server, a phone for a capture device (`kind == "capture"`).
    static func glyph(_ machine: MachineStatus) -> String { machine.isPhone ? "iphone" : "laptopcomputer" }

    var body: some View {
        let help = MachinesStrip.help(machine, in: machines)
        let isMain = MachinesStrip.isHome(machine, in: machines)
        HStack(spacing: CicadaTheme.scaled(6)) {
            Button(action: action) {
                HStack(spacing: CicadaTheme.scaled(6)) {
                    Image(systemName: Self.glyph(machine))
                        .font(CicadaTheme.font(size: 11, weight: .medium))
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .accessibilityHidden(true)
                    MachineLight(light: MachinesStrip.light(machine))
                    // The main chip keeps its word when the row goes compact and may drop the name.
                    if !compact {
                        Text(MachinesStrip.displayName(machine))
                            .font(CicadaTheme.metaMediumFont)
                            .foregroundStyle(isSelected || hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                            .lineLimit(1)
                            .truncationMode(.tail)
                            .frame(maxWidth: CicadaTheme.scaled(150))
                            .fixedSize(horizontal: true, vertical: false)
                    }
                    if isMain { MainTag() }
                    if let count = MachinesStrip.chipCount(machine) {
                        Text(UsageFormat.count(count))
                            .font(CicadaTheme.metaFont)
                            .monospacedDigit()
                            .foregroundStyle(CicadaTheme.textTertiary)
                    }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.cicadaPlain)
            .help(isSelected ? "\(help). \(Copy.Machines.showEveryMachine)" : help)
            .accessibilityLabel(isSelected ? Copy.Machines.chipSelected(help) : help)
            .accessibilityHint(Copy.Machines.detailLabel(MachinesStrip.displayName(machine)))
            .accessibilityAddTraits(isSelected ? .isSelected : [])
            // G243, Caffeinate: the page's one mug, at the main chip's trailing edge (it hides where it does not apply).
            if isMain { CaffeinateButton(compact: true) }
        }
        .padding(.horizontal, CicadaTheme.scaled(9))
        .frame(height: CicadaTheme.scaled(26))
        .softCard(shape: .block, inset: .none, hovering: hovering, selected: isSelected)
        .onHover { hovering = $0 }
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
        // The mug is not drawn until its status is known, and SwiftUI never runs a task on a view that draws nothing,
        // so the chip that always exists reads it, and again each minute while the page is shown (the hold starts
        // and ends on its own).
        .task(id: isMain) {
            guard isMain else { return }
            while !Task.isCancelled {
                await CaffeinateModel.shared.load()
                try? await Task.sleep(for: .seconds(60))
            }
        }
    }
}

/// The pill on the main machine's chip and in its popover (owner 2026-12-01: "a proper 'Main' pill" — it was a
/// hairline ring around a tertiary "main"). The app's word label (`Tag`, DR-44): a capsule of the selected-row fill,
/// secondary ink, never the accent. The chip's `.help` and VoiceOver label say "the main machine" in words.
struct MainTag: View {
    var body: some View {
        Tag(text: Copy.Machines.mainTag)
            .fixedSize()
            .accessibilityHidden(true)
    }
}

/// What a click on a chip opens (owner 2026-12-01: "keep it minimal, only what matters"): the name and the Main pill,
/// one status line (with Update while the computer is behind), Caffeinate's line only while it matters, Show its queue,
/// one line of what works, one line per thing that does not (its command shown once, on Set up), and Details… for
/// the rest (`MachineDetailSheet`). Plain lines, no cards (DR-37, DR-59).
struct MachineDetailView: View {
    let machine: MachineStatus
    let machines: [MachineStatus]
    let canManage: Bool
    let filtered: Bool
    let updating: Bool
    let problem: String?
    let update: () -> Void
    let showQueue: () -> Void
    let openGitHub: () -> Void
    let openDetails: () -> Void

    @State private var showingFix: String?

    var body: some View {
        let action = MachinesStrip.updateAction(machine, in: machines)
        let problems = MachinesStrip.setupProblems(machine)
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Image(systemName: MachineChip.glyph(machine))
                    .font(CicadaTheme.font(size: 12, weight: .medium))
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
                Text(MachinesStrip.displayName(machine))
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                if MachinesStrip.isHome(machine, in: machines) { MainTag() }
            }
            HStack(spacing: CicadaTheme.scaled(6)) {
                MachineLight(light: MachinesStrip.light(machine))
                line(MachinesStrip.statusLine(machine, in: machines), primary: true)
                Spacer(minLength: 0)
                if action == .updating || updating {
                    Text(Copy.Machines.updating)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .help(Copy.Machines.updatingHelp)
                } else if action == .available {
                    NeutralButton(title: Copy.Machines.updateButton, size: .compact,
                                  help: Copy.Machines.updateButtonHelp, action: update)
                }
            }
            if let problem { line(problem) }
            if let awake = MachinesStrip.awakeLine(machine, in: machines) {
                HStack(spacing: CicadaTheme.scaled(6)) {
                    Image(systemName: "mug")
                        .font(CicadaTheme.font(size: 10, weight: .medium))
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .accessibilityHidden(true)
                    line(awake)
                }
            }
            if machines.count > 1, machine.queue > 0 || filtered {
                TextButton(title: filtered ? Copy.Machines.showEveryMachine : Copy.Machines.showQueue,
                           help: filtered ? Copy.Machines.showEveryMachine : Copy.Machines.showQueueHelp,
                           inline: true, flushLeading: true, action: showQueue)
            }
            if !machine.isPhone, !machine.revoked {
                if let summary = MachinesStrip.setupSummary(machine) { line(summary) }
                ForEach(problems) { problemRow($0) }
            }
            TextButton(title: Copy.Machines.details, help: Copy.Machines.detailsHelp, inline: true,
                       flushLeading: true, action: openDetails)
        }
        .padding(CicadaTheme.spacingMD)
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder
    private func problemRow(_ problem: MachinesStrip.SetupProblem) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
            HStack(spacing: CicadaTheme.scaled(6)) {
                Text(problem.text)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                if !problem.commands.isEmpty {
                    TextButton(title: showingFix == problem.id ? Copy.Machines.hide : Copy.Machines.setUp,
                               help: Copy.Machines.setUpHelp, inline: true) {
                        showingFix = showingFix == problem.id ? nil : problem.id
                    }
                } else if problem.opensGitHub, MachinesStrip.isMainHere(machines) {
                    TextButton(title: Copy.Machines.connect, help: Copy.Machines.connectHelp, inline: true,
                               action: openGitHub)
                }
            }
            if showingFix == problem.id {
                line(Copy.Machines.runOn(MachinesStrip.displayName(machine)))
                ForEach(problem.commands, id: \.self) { CommandBox(command: $0) }
            }
        }
    }

    private func line(_ text: String, primary: Bool = false) -> some View {
        Text(text)
            .font(CicadaTheme.metaFont)
            .foregroundStyle(primary ? CicadaTheme.textSecondary : CicadaTheme.textTertiary)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// How a waiting card names the machine it came from (`MachinesStrip.originName`): set once on the Sleep page (the Queue's list and the room's pile popover) while no
/// machine is the filter and there are two or more, read by `EpisodeCard` for its meta line; nothing by default.
private struct EpisodeMachineNameKey: EnvironmentKey {
    static let defaultValue: (EpisodeQueueItem) -> String? = { _ in nil }
}

extension EnvironmentValues {
    var episodeMachineName: (EpisodeQueueItem) -> String? {
        get { self[EpisodeMachineNameKey.self] }
        set { self[EpisodeMachineNameKey.self] = newValue }
    }
}
