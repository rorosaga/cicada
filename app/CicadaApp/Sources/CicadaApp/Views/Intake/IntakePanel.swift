import AppKit
import SwiftUI
import UniformTypeIdentifiers
import CicadaUI

/// Track I T5 (design §5.2) — the one intake panel. One component, many hosts:
/// the window overlay, each `+` chat tile, the `+` root's drop zone (and, in part
/// b, the Welcome and Home). It renders the router's `phase` and owns no import
/// logic, so a Dock drop and a `+` tile cannot behave differently.
struct IntakePanel: View {
    /// nil: every vendor (the overlay, the `+` root); set: one tile's vendor.
    var vendor: ChatVendor? = nil
    /// Where this panel's own drops and file picks say they came from.
    var origin: IntakeOrigin
    /// The `+` root: the drop zone alone, no "how to get it".
    var compact = false
    /// 2026-11-04 (owner: "the logos of AI companies instead of the logo of Spotify and the icon of a file") — on a
    /// source's own page, that source's mark (an `OriginIconography` key) on a file glyph, one line, and the export's
    /// where-from as the zone's hover; never the chat vendors' marks.
    var mark: String? = nil
    /// The zone's hover on a source's page: where that export comes from.
    var how: String? = nil

    @Environment(IntakeRouter.self) private var intake
    @Environment(BanksViewModel.self) private var banksVM
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var dropTargeted = false
    @State private var filter = ""
    /// The new memory's name as typed — a draft only. Whether the panel is
    /// creating one is the ROUTER's `target`, never local state: a panel-held
    /// flag survived Cancel and a fresh drop (`accept` resets the target to
    /// `.active`), so the picker read "New memory" while the import went to the
    /// active bank — G87's one lie (Track I final review, finding 3).
    @State private var newMemoryName = ""

    private var vendors: [ChatVendor] { vendor.map { [$0] } ?? ChatVendor.allCases }
    /// CIC8 (2026-10-29) — a panel drawn inside a page (a Sources entry's detail) is a door, not a host: what its drop
    /// or pick starts runs in the window overlay the router raises, so the page keeps its idle panel, offers no Cancel
    /// of its own and takes no Return from the page around it.
    private var inline: Bool { if case .emptyState = origin { true } else { false } }
    /// A panel shows the router's phase only when it is the host that phase belongs to.
    private var phase: IntakePhase { !inline && intake.host == origin.host ? intake.phase : .idle }

    var body: some View {
        Group {
            switch phase {
            case .idle: idle
            case .reading(let names): reading(names)
            case .preview(let preview): self.preview(preview)
            case .importing(let progress): importing(progress)
            case .done(let outcome): IntakeDoneCard(outcome: outcome) { intake.finish() }
            case .failed(let reason): failed(reason)
            }
        }
        .animation(CicadaMotion.morph(reduceMotion: reduceMotion), value: phase)
    }

    // MARK: Idle

    private var idle: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            dropZone
            if !compact {
                Text(Copy.intakeNoExportYet).font(CicadaTheme.headingFont).foregroundStyle(CicadaTheme.textPrimary)
                ForEach(vendors) { ExportAskRow(vendor: $0, startsOpen: vendor != nil) }
            }
            // The overlay's idle state needs its own way out for the keyboard and
            // VoiceOver (design I9); in the `+` sheet the sheet's back control is it.
            if origin.host == .overlay && !inline {
                HStack {
                    Spacer()
                    Button(Copy.intakeCancel) { intake.dismiss() }
                        .buttonStyle(.cicadaPlain)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .keyboardShortcut(.cancelAction)
                }
            }
        }
    }

    private var dropZone: some View {
        VStack(spacing: CicadaTheme.spacingSM) {
            if let mark {
                SourceWayIcon(icon: .file(mark), points: 28)
                Text(Copy.SourceLayout.dropExport).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary)
            } else {
                HStack(spacing: CicadaTheme.spacingSM) {
                    ForEach(vendors) { VendorMark(vendor: $0, size: CicadaTheme.scaled(28)) }
                }
                Text(Copy.intakeDropTitle).font(CicadaTheme.headingFont).foregroundStyle(CicadaTheme.textPrimary)
                Text(Copy.intakeDropSubtitle).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
                    .multilineTextAlignment(.center)
            }
            Button(mark == nil ? Copy.intakeChooseFile : Copy.SourceLayout.chooseFile) { chooseFile() }
                .buttonStyle(.bordered)
                // Overlay only: in the `+` sheet a default action here would take
                // Return away from the tile grid's own Enter-opens-tile (R10).
                .keyboardShortcut(origin.host == .overlay && !inline ? KeyboardShortcut.defaultAction : nil)
        }
        .frame(maxWidth: .infinity)
        .padding(mark == nil ? CicadaTheme.spacingLG : CicadaTheme.spacingMD)
        .help(how ?? "")
        .background(dropTargeted ? CicadaTheme.meadowWash.opacity(0.4) : CicadaTheme.surface,
                    in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .overlay(CicadaTheme.shape(CicadaTheme.cornerRadius)
            .strokeBorder(dropTargeted ? CicadaTheme.meadow : CicadaTheme.border,
                          style: StrokeStyle(lineWidth: dropTargeted ? 2 : 1, dash: [6, 4])))
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: dropTargeted)
        .onDrop(of: [.fileURL], isTargeted: $dropTargeted) { providers in
            IntakeDrop.load(providers) { intake.accept(urls: $0, from: origin) }
            return true
        }
    }

    private func chooseFile() {
        let urls = IntakePicker.choose()
        guard !urls.isEmpty else { return }
        intake.accept(urls: urls, from: origin)
    }

    // MARK: Reading / importing / failed

    private func reading(_ names: [String]) -> some View {
        VStack(spacing: CicadaTheme.spacingMD) {
            BookwormView(state: .reading, pointSize: 48)
            Text(Copy.intakeReading(names)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
            bigFile
            Button(Copy.intakeCancel) { intake.cancel() }.buttonStyle(.bordered).keyboardShortcut(.cancelAction)
        }
        .frame(maxWidth: .infinity)
    }

    private func importing(_ progress: IntakeProgress) -> some View {
        VStack(spacing: CicadaTheme.spacingMD) {
            BookwormView(state: .reading, pointSize: 48)
            Text(IntakeSummary.importingLine(progress, vendor: intake.previewVendor))
                .font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
            if let staged = progress.staged {
                ProgressView(value: Double(staged), total: Double(max(progress.total, 1)))
                    .frame(maxWidth: CicadaTheme.scaled(280))
            } else {
                bigFile
            }
        }
        .frame(maxWidth: .infinity)
    }

    /// One line under the wait for a big file (`IntakeFailureWords.bigFileBytes`).
    @ViewBuilder private var bigFile: some View {
        if let note = intake.bigFileNote {
            Text(note).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textTertiary)
        }
    }

    private func failed(_ reason: String) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(reason).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.danger)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button(Copy.intakeChooseAnother) { chooseFile() }.buttonStyle(.bordered)
                Spacer()
                Button(Copy.intakeCancel) { intake.cancel() }.buttonStyle(.cicadaPlain)
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
        }
        .onAppear { AccessibilityNotification.Announcement(reason).post() }
    }

    // MARK: Preview

    private func preview(_ p: IntakePreview) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(spacing: CicadaTheme.spacingSM) {
                VendorMark(origin: p.origin, size: CicadaTheme.scaled(32)).markHover()
                VStack(alignment: .leading, spacing: 2) {
                    Text(IntakeSummary.previewTitle(p)).font(CicadaTheme.titleFont)
                        .foregroundStyle(CicadaTheme.textPrimary).accessibilityAddTraits(.isHeader)
                    Text(IntakeSummary.countsLine(p)).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
                }
            }
            if !p.chatFiles.isEmpty {
                Text(IntakeSummary.previewDelta(p.delta)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
            }
            if p.offersChoice {
                ExportChoiceView(preview: p) { intake.updatePreview($0) }
            } else if !p.titles.isEmpty { titleList(p) }
            ForEach(Array(p.skipped.enumerated()), id: \.offset) { _, s in
                Text(Copy.intakeSkipped(s.name, s.reason)).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            ForEach(p.warnings, id: \.self) {
                Text($0).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            // `/sources/upload` has no bank parameter, so a drop that mixes saved
            // content in would split across memories behind the picker's back —
            // offer Into only when everything in the drop can follow it.
            if !p.chatFiles.isEmpty && p.savedFiles.isEmpty { intoPicker }
            // G71 (2026-10-16): a Takeout (or TikTok) export's watch history — off by default; on, it comes in as one
            // entry per day of what was watched, never as saved links.
            if p.offersHistory || intake.includeHistory { historySwitch(p) }
            if p.importCount == 0 {
                Text(Copy.intakeNothingNewLine).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
            }
            HStack {
                Spacer()
                Button(Copy.intakeCancel) { intake.cancel() }.buttonStyle(.cicadaPlain)
                    .foregroundStyle(CicadaTheme.textSecondary).keyboardShortcut(.cancelAction)
                MeadowPill(title: p.importCount == 0 ? Copy.intakeNothingNew : Copy.intakeImportButton(p.importCount)) {
                    intake.confirm(createBank: { name in await banksVM.create(name: name) })
                }
                .disabled(p.importCount == 0 || newBankName.map { $0.trimmingCharacters(in: .whitespaces).isEmpty } == true)
            }
        }
    }

    private func historySwitch(_ p: IntakePreview) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Toggle(Copy.importIncludeHistory, isOn: Binding(get: { intake.includeHistory },
                                                            set: { intake.setIncludeHistory($0) }))
                .toggleStyle(.switch)
                .controlSize(.mini)
                .font(CicadaTheme.bodyFont)
            Text(IntakeSummary.historyLine(p, included: intake.includeHistory))
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func titleList(_ p: IntakePreview) -> some View {
        let shown = filter.isEmpty ? p.titles : p.titles.filter { $0.title.localizedCaseInsensitiveContains(filter) }
        return VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            HStack {
                TextField(Copy.intakeFilterPlaceholder, text: $filter)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityLabel(Copy.intakeFilterLabel)
                Text(IntakeSummary.filterCount(shown: shown.count, total: p.titles.count))
                    .font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(shown.enumerated()), id: \.offset) { _, t in
                        HStack {
                            Text(t.title).font(CicadaTheme.bodyFont).lineLimit(1)
                            Spacer()
                            if let day = DayWords.day(iso: t.date) { Text(day).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textTertiary) }
                        }
                    }
                }
            }
            .frame(maxHeight: CicadaTheme.scaled(200))
            if p.titlesTruncated {
                Text(Copy.intakeTitlesCapped(IntakePreview.maxTitles)).font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
        }
    }

    /// Into (G87): this memory, another, or a new one — the upload overlay's
    /// project mode, absorbed.
    private var intoPicker: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Text(Copy.intakeInto).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
            Picker(Copy.intakeInto, selection: Binding(
                get: { creatingNew ? "__new__" : (targetSlug ?? banksVM.activeName ?? "") },
                set: { value in
                    if value == "__new__" {
                        intake.retarget(.newBank(newMemoryName))
                    } else {
                        intake.retarget(value == banksVM.activeName ? .active : .bank(value))
                    }
                })) {
                ForEach(banksVM.banks) { bank in
                    Text(bank.name == banksVM.activeName ? "\(bank.name) \(Copy.intakeActiveSuffix)" : bank.name).tag(bank.name)
                }
                Divider()
                Text(Copy.intakeNewMemory).tag("__new__")
            }
            .labelsHidden()
            .pickerStyle(.menu)
            if creatingNew {
                TextField(Copy.intakeNewMemoryPlaceholder, text: $newMemoryName)
                    .textFieldStyle(.roundedBorder)
                    .onChange(of: newMemoryName) { _, name in
                        if creatingNew { intake.retarget(.newBank(name)) }
                    }
            }
        }
        .task { await banksVM.load() }
        // A target that stops being a new memory (Cancel, a new drop) drops
        // the draft too, so the next "New memory" starts empty.
        .onChange(of: intake.target) { _, target in
            if case .newBank = target { return }
            newMemoryName = ""
        }
    }

    private var targetSlug: String? {
        if case .bank(let slug) = intake.target { return slug }
        return nil
    }

    /// The name the router will create, when its target is a new memory.
    private var newBankName: String? {
        if case .newBank(let name) = intake.target { return name }
        return nil
    }

    private var creatingNew: Bool { newBankName != nil }
}
