import SwiftUI
import CicadaUI

/// A year at a glance over Past sleeps (owner 2026-12-22: "a git contribution like graph where at a glance i could see in
/// the year what days stuff was captured and from where, and if sleep ran that day"): the sources as a row that narrows the
/// squares to one of them, a square a day (`DaySquare`), and under them the day that was picked.
struct SleepYearView: View {
    let model: SleepYearModel
    let width: CGFloat
    var today: ISODay = .today()
    /// A day was opened: the page brings the squares and the day under them into view.
    var onOpen: () -> Void = {}

    @FocusState private var focused: Bool

    /// The pitch at full width; a narrow page shrinks the squares, never the year.
    private static let gap: CGFloat = 0.2
    private static var nameColumn: CGFloat { CicadaTheme.scaled(34) }

    var body: some View {
        if let year = model.years[model.span] {
            let sources = SleepYearSource.grouped(year.sources)
            let source = sources.first { $0.label == model.source }
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(10)) {
                SleepYearSources(sources: sources, selected: source) { label in Instant.run { model.source = label } }
                grid(SleepYearGrid.make(year, span: model.span, origins: source?.origins, today: today))
                HStack(spacing: CicadaTheme.scaled(4)) {
                    spans(year)
                    Spacer(minLength: CicadaTheme.spacingMD)
                    legend
                }
            }
        } else if model.yearFailed {
            Text(Copy.SleepYear.yearUnavailable).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
        } else {
            Color.clear.frame(height: CicadaTheme.scaled(190))
        }
    }

    private func grid(_ grid: SleepYearGrid) -> some View {
        let pitch = min((width - Self.nameColumn) / CGFloat(max(grid.columns, 53)), CicadaTheme.scaled(18))
        let side = pitch * (1 - Self.gap)
        let top = CicadaTheme.scaled(20)
        return ZStack(alignment: .topLeading) {
            Group {
                ForEach(grid.months) { Text($0.text).offset(x: Self.nameColumn + CGFloat($0.column) * pitch) }
                ForEach(grid.weekdays) { day in
                    Text(day.text).frame(height: side).offset(y: top + CGFloat(day.column) * pitch)
                }
            }
            .font(CicadaTheme.font(size: 11.5)).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1).fixedSize()
            .accessibilityHidden(true)
            ForEach(grid.squares) { square in
                SleepYearSquare(square: square, side: side, pitch: pitch, isPicked: square.day == model.picked,
                                isToday: square.day == today) {
                    let opens = model.picked == nil
                    Instant.run { model.pick(square.day) }
                    if opens { onOpen() }
                }
                    .offset(x: Self.nameColumn + CGFloat(square.column) * pitch, y: top + CGFloat(square.row) * pitch)
            }
        }
        .frame(maxWidth: .infinity, minHeight: top + 7 * pitch, maxHeight: top + 7 * pitch, alignment: .topLeading)
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onMoveCommand { direction in
            let by = switch direction { case .left: -7; case .right: 7; case .up: -1; case .down: 1; @unknown default: 0 }
            Instant.run { model.step(by, today: today) }
        }
        .onExitCommand { Instant.run { model.pick(nil) } }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.SleepYear.days)
        .accessibilityHint(Copy.SleepYear.keysHint)
    }

    private func name(_ span: SleepYearSpan) -> String {
        switch span {
        case .lastTwelve: Copy.SleepYear.lastTwelve
        case .year(let y): String(y)
        }
    }

    @ViewBuilder
    private func spans(_ year: SleepDays) -> some View {
        let choices = SleepYearSpan.choices(first: ISODay(year.first), today: today)
        if choices.count > 2 {
            Menu {
                ForEach(choices, id: \.self) { span in
                    Button(name(span)) { Instant.run { model.span = span; model.pick(nil) } }
                }
            } label: {
                Text(name(model.span)).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
        }
    }

    private var legend: some View {
        let side = CicadaTheme.scaled(12)
        return HStack(spacing: CicadaTheme.scaled(4)) {
            Text(Copy.SleepYear.less)
            ForEach(0..<5, id: \.self) { DaySquare(level: $0, side: side) }
            Text(Copy.SleepYear.more)
            DaySquare(level: 2, slept: true, side: side).padding(.leading, CicadaTheme.scaled(14))
            Text(Copy.SleepYear.sleepRan)
        }
        .font(CicadaTheme.font(size: 11.5)).foregroundStyle(CicadaTheme.textTertiary)
        .accessibilityHidden(true)
    }
}

private struct SleepYearSquare: View {
    let square: SleepYearGrid.Square
    let side: CGFloat
    let pitch: CGFloat
    let isPicked: Bool
    let isToday: Bool
    let pick: () -> Void

    var body: some View {
        Button(action: pick) {
            DaySquare(level: square.level, slept: square.slept, side: side)
                .overlay {
                    if isPicked || isToday {
                        CicadaTheme.shape(side * 0.4)
                            .strokeBorder(isPicked ? CicadaTheme.textPrimary : CicadaTheme.accent, lineWidth: CicadaTheme.scaled(1.5))
                            .padding(-CicadaTheme.scaled(2.5))
                    }
                }
                // The gap belongs to the square before it: a pointer between two never falls through.
                .frame(width: pitch, height: pitch, alignment: .topLeading)
                .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .help(square.spoken)
        .accessibilityLabel(square.spoken)
        .accessibilityAddTraits(isPicked ? [.isSelected] : [])
    }
}

/// "All", then the sources that brought the most, each its mark and name; the ones that do not fit are in the menu, and one
/// picked there stands in the row while it is picked.
private struct SleepYearSources: View {
    let sources: [SleepYearSource]
    let selected: SleepYearSource?
    let select: (String?) -> Void

    var body: some View {
        // As many as the row holds, measured, never guessed.
        ViewThatFits(in: .horizontal) {
            ForEach((2...9).reversed(), id: \.self) { row($0) }
        }
        .padding(.leading, -CicadaTheme.scaled(8))
    }

    private func row(_ places: Int) -> some View {
        let first = Array(sources.prefix(places))
        let shown = selected.map { first.contains($0) ? first : Array(first.dropLast()) + [$0] } ?? first
        let rest = sources.filter { !shown.contains($0) }
        return HStack(spacing: CicadaTheme.scaled(2)) {
            SleepYearChip(origin: nil, title: Copy.SleepYear.all, isOn: selected == nil) { select(nil) }
            ForEach(shown) { source in
                SleepYearChip(origin: source.origins.first, title: source.label, isOn: source == selected) {
                    select(source == selected ? nil : source.label)
                }
            }
            if !rest.isEmpty {
                Menu {
                    ForEach(rest) { source in Button(source.label) { select(source.label) } }
                } label: {
                    Image(systemName: "ellipsis").font(CicadaTheme.icon(.inline)).foregroundStyle(CicadaTheme.textTertiary)
                }
                .menuStyle(.borderlessButton)
                .menuIndicator(.hidden)
                .fixedSize()
                .padding(.horizontal, CicadaTheme.scaled(6))
                .help(Copy.SleepYear.otherSources)
                .accessibilityLabel(Copy.SleepYear.otherSources)
            }
        }
    }
}

private struct SleepYearChip: View {
    let origin: String?
    let title: String
    let isOn: Bool
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            HStack(spacing: CicadaTheme.scaled(6)) {
                if let origin { StudyListCard.mark(origin, size: CicadaTheme.scaled(16)) }
                Text(title).font(CicadaTheme.metaMediumFont).lineLimit(1)
                    .foregroundStyle(isOn ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
            }
            .fixedSize()
            .padding(.horizontal, CicadaTheme.scaled(8))
            .frame(height: CicadaTheme.scaled(28))
            .rowHoverFill(hovering: hovering, selected: isOn)
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .onHover { hovering = $0 }
        .accessibilityAddTraits(isOn ? [.isSelected] : [])
    }
}

/// The picked day: what came in by source, each opening to its conversations and saves, beside the consolidations of that
/// day (the cards Past sleeps draws, every page inside) and what they cost.
struct SleepYearDay<Cards: View>: View {
    let model: SleepYearModel
    let day: ISODay
    let width: CGFloat
    var today: ISODay = .today()
    @ViewBuilder let cards: ([SleepHistoryEntry]) -> Cards

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(spacing: CicadaTheme.spacingXS) {
                Text(RelativeDay.heading(day, today: today)).font(CicadaTheme.displayFont(size: 20)).tracking(CicadaTheme.displayTracking(size: 20))
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: CicadaTheme.spacingSM)
                IconButton(systemName: "chevron.left", help: Copy.SleepYear.previousDay) { Instant.run { model.step(-1, today: today) } }
                IconButton(systemName: "chevron.right", help: Copy.SleepYear.nextDay) { Instant.run { model.step(1, today: today) } }
                    .disabled(day >= today)
                IconButton(systemName: "xmark", help: Copy.SleepYear.everySleep) { Instant.run { model.pick(nil) } }
            }
            if let read = model.days[day.description] {
                if width >= CicadaTheme.scaled(760) {
                    HStack(alignment: .top, spacing: CicadaTheme.scaled(36)) {
                        cameIn(read).frame(width: width * 0.36)
                        slept(read)
                    }
                } else {
                    cameIn(read)
                    slept(read)
                }
            } else if model.failed.contains(day.description) {
                quiet(Copy.SleepYear.unavailable)
            } else {
                quiet(Copy.RunCard.loading)
            }
        }
        .task(id: day) { await model.loadDay(day) }
    }

    private func quiet(_ words: String) -> some View {
        Text(words).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func heading(_ title: String, _ trailing: String?) -> some View {
        HStack {
            Text(title).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary).accessibilityAddTraits(.isHeader)
            Spacer(minLength: CicadaTheme.spacingSM)
            if let trailing {
                Text(trailing).font(CicadaTheme.metaFont).monospacedDigit().foregroundStyle(CicadaTheme.textSecondary)
            }
        }
    }

    private func cameIn(_ read: SleepDay) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
            heading(Copy.SleepYear.cameIn, read.count > 0 ? UsageFormat.count(read.count) : nil)
            if read.count == 0 { quiet(Copy.SleepYear.nothingCameIn) }
            ForEach(SleepYearSource.grouped(read.sources)) { source in
                let open = model.openSource == source.id
                SleepYearSourceRow(source: source, isOpen: open) {
                    Instant.run { model.openSource = open ? nil : source.id }
                    if !open { Task { await model.loadItems(day, source) } }
                }
                if open { items(source) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func items(_ source: SleepYearSource) -> some View {
        let held = model.items[.init(day: day.description, source: source.id)] ?? []
        if held.isEmpty { quiet(Copy.RunCard.loading) }
        ForEach(held) { EpisodeCard(item: $0, showsState: false) }
        if !held.isEmpty, held.count < source.count {
            TextButton(title: Copy.SleepYear.showMore(source.count - held.count), inline: true) {
                Task { await model.loadItems(day, source) }
            }
        }
    }

    private func slept(_ read: SleepDay) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            heading(Copy.SleepYear.sleep, Copy.SleepYear.cost(read.cost, slept: !read.history.isEmpty))
                .help(Copy.SleepYear.costHelp(read.history))
            if !read.history.isEmpty {
                cards(read.history)
            } else if !read.known {
                quiet(Copy.SleepYear.notKnown(began: DayWords.day(iso: read.began)))
            } else if read.cost != nil {
                quiet(Copy.SleepYear.savedNothing)
            } else {
                quiet(day == today ? Copy.SleepYear.notYet : Copy.SleepYear.didNotRun)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private struct SleepYearSourceRow: View {
    let source: SleepYearSource
    let isOpen: Bool
    let toggle: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: toggle) {
            HStack(spacing: CicadaTheme.scaled(10)) {
                StudyListCard.mark(source.origins[0], size: CicadaTheme.scaled(20))
                Text(source.label).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                Spacer(minLength: CicadaTheme.spacingSM)
                Text(UsageFormat.count(source.count)).font(CicadaTheme.bodyFont).monospacedDigit()
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
            .padding(.horizontal, CicadaTheme.scaled(8))
            .frame(height: CicadaTheme.scaled(RowMetrics.oneLine))
            .rowHoverFill(hovering: hovering, selected: isOpen)
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .padding(.horizontal, -CicadaTheme.scaled(8))
        .onHover { hovering = $0 }
        .accessibilityValue(isOpen ? Copy.Lists.expanded : Copy.Lists.collapsed)
    }
}
