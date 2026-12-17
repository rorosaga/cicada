import SwiftUI
import CicadaUI

/// Sleep page v5 (A5), redrawn 2026-12-01 (owner: "the reading options UI in the sleep page is shit … look like a
/// newer macOS app"): a compact sheet in the shape of a current macOS confirm sheet. Top to bottom: the title and ONE
/// line of what will happen; one grouped card of controls — the engine (the engine menu itself, the person's own
/// choice), *Save progress every* only when more than one save could happen, and *Continue by itself when my plan
/// resets* on a plan (ruling 15, off); at most one quiet line on cost or a scheduled run on another engine
/// (`ReadingOptionsCost`); then Cancel and the one primary.
///
/// Said once, so not here: how a drain saves (the save interval is the control), the plan reserve (the engine menu is
/// its home, ruling 12), the per-call note, and the × beside Cancel. **Never here** (owner, 2026-09-30): no "Read
/// faster" row, no "At once", no reading-model choice, no "Stop after the first batch", no engine advice and no list of
/// sites. Every control writes through `PUT /sleep/run-options` on change; a run snapshots them when it starts.
struct ReadingOptionsSheet: View {
    static let width: CGFloat = 460

    @Environment(SleepViewModel.self) private var sleepVM
    @Environment(SleepEngineViewModel.self) private var engineVM

    /// What a Consolidate would read now (waiting minus parked).
    let waiting: Int
    let onClose: () -> Void
    let onConsolidate: () -> Void

    private var options: SleepRunOptions { sleepVM.runOptions ?? SleepRunOptions(batchSize: sleepVM.batchSize) }
    private var preview: SleepEnginePreviews? {
        SleepEnginePreviewSource.current(chooser: engineVM.response, page: sleepVM.enginePreview)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                Text(Copy.SleepV5.optionsTitle)
                    .font(CicadaTheme.headingFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Text(Copy.SleepV5.optionsIntro(waiting: waiting))
                    .font(CicadaTheme.bodyFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                controls
                if let cost = ReadingOptionsCost.line(manual: preview?.manual, scheduled: preview?.scheduled,
                                                      scheduleOn: sleepVM.schedule.enabled) {
                    Text(cost)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, CicadaTheme.spacingMD)
                }
                if sleepVM.runOptionsWriteFailed {
                    Text(Copy.SleepV5.optionsWriteFailed)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .padding(.horizontal, CicadaTheme.spacingMD)
                }
            }

            HStack(spacing: CicadaTheme.spacingSM) {
                Spacer(minLength: 0)
                NeutralButton(title: Copy.SleepV5.cancel, action: onClose)
                    .keyboardShortcut(.cancelAction)
                PrimaryActionButton(title: Copy.consolidateNow, systemImage: "moon.fill", action: onConsolidate)
                    .controlSize(.large)
                    .disabled(waiting == 0)
                    .keyboardShortcut(.defaultAction)
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(Self.width), alignment: .leading)
        .background(CicadaTheme.bgBase)
        .task { await sleepVM.loadRunOptions() }
    }

    /// One grouped card, rows split by hairlines inset to the text (the System Settings shape).
    private var controls: some View {
        let continueCaption = ContinueAfterResetRow.caption(for: preview?.manual)
        let showsBatch = Self.showsBatchSize(waiting: waiting, choices: options.batchSizeChoices)
        return VStack(alignment: .leading, spacing: 0) {
            row(title: Copy.SleepV5.runsOn) { EngineQuickMenuButton(size: .compact) }
            if showsBatch {
                Divider()
                row(title: Copy.SleepV5.saveProgressEvery) {
                    // R-HS10's precedent: a native menu picker.
                    Picker(Copy.SleepV5.saveProgressEvery, selection: Binding(
                        get: { options.batchSize },
                        set: { size in sleepVM.bankTask { await sleepVM.updateRunOptions(.batchSize(size)) } })) {
                        ForEach(options.batchSizeChoices, id: \.self) { Text(Copy.SleepV5.everyN($0)).tag($0) }
                    }
                    .labelsHidden()
                    .pickerStyle(.menu)
                    .fixedSize()
                }
            }
            if let continueCaption {
                Divider()
                row(title: Copy.SleepV5.continueAfterReset, caption: continueCaption) {
                    Toggle(Copy.SleepV5.continueAfterReset, isOn: Binding(
                        get: { options.continueAfterReset },
                        set: { on in sleepVM.bankTask { await sleepVM.updateRunOptions(.continueAfterReset(on)) } }))
                        .labelsHidden()
                        .toggleStyle(.switch)
                        .controlSize(.small)
                }
            }
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .background(CicadaTheme.settingsCardFill, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
    }

    /// *Save progress every* matters only when a run could save more than once: with no more waiting than the
    /// smallest interval, every choice saves once, so the row says nothing a person could act on.
    static func showsBatchSize(waiting: Int, choices: [Int]) -> Bool {
        guard let smallest = choices.min() else { return false }
        return waiting > smallest
    }

    /// How many saves a run of `waiting` makes at this size.
    static func saves(waiting: Int, batchSize: Int) -> Int {
        guard batchSize > 0 else { return 0 }
        return (waiting + batchSize - 1) / batchSize
    }

    private func row<Trailing: View>(title: String, caption: String? = nil,
                                     @ViewBuilder trailing: () -> Trailing) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(title)
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                if let caption {
                    Text(caption)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: CicadaTheme.spacingMD)
            trailing()
        }
        .padding(.vertical, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine))
    }
}

/// The sheet's one line on what a run costs, said once and briefly (owner 2026-12-01): a metered key is charged per
/// use up to the person's spending limit, and a scheduled run on ANOTHER engine than this one is named (ruling 4 made
/// visible). A plan or this Mac says nothing: the engine's own label already says it. No figure (ruling 12: prices
/// live in the engine menu and a run's detail). Pure, so `SleepV5Tests` holds it.
enum ReadingOptionsCost {
    static func line(manual: SleepEnginePreview?, scheduled: SleepEnginePreview?, scheduleOn: Bool) -> String? {
        var parts: [String] = []
        if manual?.billing == "charged" { parts.append(Copy.SleepV5.chargedPerUse) }
        if scheduleOn, let scheduled, scheduled.engine != manual?.engine {
            parts.append(Copy.SleepV5.scheduledOn(engine: Copy.engineLabel(scheduled.engine),
                                                  charged: scheduled.billing == "charged"
                                                      && manual?.billing != "charged"))
        }
        return parts.isEmpty ? nil : parts.joined(separator: " ")
    }
}

/// Whether Reading options shows "Continue by itself when my plan resets", and with which caption (TODO ruling 15).
/// Only a run on a plan pauses at a plan's window, so the row shows only for a plan engine; a plan whose windows the
/// backend cannot classify (`sleep_autocontinue.blocked_reason` → `unknown_limit`) gets a caption that says so.
/// Pure, so `SleepV5Tests` holds it.
enum ContinueAfterResetRow {
    /// The engines whose limit windows `agent_engine.limit_kind_of` recognises.
    static let armableEngines: Set<String> = ["claude-cli"]

    static func caption(for manual: SleepEnginePreview?) -> String? {
        guard let manual, manual.billing == "plan" else { return nil }
        return armableEngines.contains(manual.engine)
            ? Copy.SleepV5.continueAfterResetCaption : Copy.SleepV5.continueAfterResetUnavailableCaption
    }
}
