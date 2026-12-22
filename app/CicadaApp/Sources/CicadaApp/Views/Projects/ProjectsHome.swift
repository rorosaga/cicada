import SwiftUI
import CicadaUI

/// What the list says before it has rows to draw, in precedence order (DR-43, DR-50).
enum ProjectsListState: Equatable {
    case loading, failed(String), empty, noMatch, list

    /// None of the person's own yet draws no words (owner 2026-11-04); New project is the way in.
    static func of(phase: ProjectsCache.Phase, hasList: Bool, rows: Int, shown: Int) -> ProjectsListState {
        if !hasList {
            if case .failed(let message) = phase { return .failed(message) }
            return .loading
        }
        if rows == 0 { return .empty }
        return shown == 0 ? .noMatch : .list
    }
}

/// The projects (ruling 119): a row reads as its project does, its name, the newest line of its work, what is next. The
/// ones in motion get the room; quiet and finished ones take a line each. Nothing here folds.
struct ProjectsHome: View {
    let shelves: ProjectShelves
    let state: ProjectsListState
    let today: ISODay
    let query: String
    let width: CGFloat
    /// The row the arrow keys are on.
    let cursor: String?
    @Binding var shelf: ProjectsShelf?
    let isNew: (ProjectRow) -> Bool
    let open: (String) -> Void
    let retry: () -> Void

    @Environment(Store.self) private var store

    private var narrow: Bool { width < CicadaTheme.scaled(760) }
    private var gutter: CGFloat { CicadaTheme.scaled(width < CicadaTheme.scaled(600) ? ColumnLayout.gutterNarrow : ColumnLayout.gutterWide) }
    private var inset: CGFloat { CicadaTheme.scaled(18) }
    private var nameWidth: CGFloat { max(CicadaTheme.scaled(210), (width - 2 * gutter) * 0.23) }
    private var nextWidth: CGFloat { CicadaTheme.scaled(210) }

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    switch state {
                    case .loading: ListSkeleton(message: Copy.Projects.gathering)
                    case .failed(let message): ListErrorCard(title: Copy.Projects.loadFailedTitle, message: message, retry: retry)
                    case .empty: EmptyView()
                    case .noMatch:
                        Text(Copy.Projects.noMatch(query.trimmingCharacters(in: .whitespaces)))
                            .font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                    case .list:
                        moving(shelves.shown(.moving, chosen: shelf))
                        lines(Copy.ProjectPages.quiet, .quiet)
                        lines(Copy.ProjectPages.finished, .finished)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, gutter).padding(.bottom, CicadaTheme.scaled(72))
            }
            .onChange(of: cursor) { _, id in
                if let id { Instant.run { proxy.scrollTo(id) } }
            }
        }
    }

    private func columns<A: View, B: View, C: View>(_ a: A, _ b: B, _ c: C) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.scaled(32)) {
            a.frame(width: nameWidth, alignment: .leading)
            b.frame(maxWidth: .infinity, alignment: .leading)
            c.frame(width: nextWidth, alignment: .leading)
        }
    }

    // MARK: - In motion

    @ViewBuilder
    private func moving(_ rows: [ProjectRow]) -> some View {
        if !rows.isEmpty {
            if !narrow {
                columns(Color.clear.frame(height: 1), Text(Copy.ProjectPages.last), Text(Copy.ProjectPages.next))
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .padding(.horizontal, inset).padding(.bottom, CicadaTheme.scaled(6))
                    .accessibilityHidden(true)
            }
            VStack(spacing: 0) {
                ForEach(rows) { row in
                    if row.id != rows.first?.id { SoftGroupDivider() }
                    button(row, tall: true) {
                        if narrow {
                            VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) { name(row); last(row); nextLine(row) }
                        } else {
                            columns(name(row), last(row), next(row))
                        }
                    }
                }
            }
            .softCardGroup()
        }
    }

    private func name(_ row: ProjectRow) -> some View {
        Text(row.name).font(CicadaTheme.font(size: 15, weight: .semibold)).foregroundStyle(CicadaTheme.textPrimary)
            .lineLimit(2).multilineTextAlignment(.leading)
    }

    private func words(_ row: ProjectRow) -> String { ProjectsModel.sentence(row, today: today, links: store.links) }

    private func last(_ row: ProjectRow) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
            if !words(row).isEmpty {
                Text(words(row)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(2).multilineTextAlignment(.leading)
            }
            if let day = ISODay(row.last?.day) {
                Text(RelativeDay.phrase(day, today: today)).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .help(RelativeDay.full(day))
            } else if let began = ISODay(row.created) {
                Text(Copy.ProjectPages.started(ProjectWhen.inSentence(began, today: today)))
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
        }
    }

    @ViewBuilder
    private func next(_ row: ProjectRow) -> some View {
        if let goal = ProjectsModel.next(row, today: today) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                if let name = goal.name {
                    Text(name).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(2).multilineTextAlignment(.leading)
                }
                if let due = goal.due {
                    Text(due).font(CicadaTheme.metaFont).foregroundStyle(goal.late ? CicadaTheme.warning : CicadaTheme.textTertiary)
                }
            }
        } else {
            Color.clear.frame(height: 1)
        }
    }

    /// A narrow row has no column to say which is which, so the goal says it is next.
    @ViewBuilder
    private func nextLine(_ row: ProjectRow) -> some View {
        if let goal = ProjectsModel.next(row, today: today) {
            Text(Copy.ProjectPages.nextIs([goal.name, goal.due].compactMap { $0 }.joined(separator: ", ")))
                .font(CicadaTheme.metaFont).foregroundStyle(goal.late ? CicadaTheme.warning : CicadaTheme.textSecondary)
                .lineLimit(2).multilineTextAlignment(.leading)
        }
    }

    // MARK: - Quiet and finished

    @ViewBuilder
    private func lines(_ title: String, _ kind: ProjectsShelf) -> some View {
        let rows = shelves.shown(kind, chosen: shelf)
        if !rows.isEmpty {
            HStack(alignment: .firstTextBaseline) {
                Text(title).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary).accessibilityAddTraits(.isHeader)
                Spacer(minLength: CicadaTheme.spacingSM)
                if rows.count < shelves[kind].count {
                    TextButton(title: Copy.ProjectPages.allOf(shelves[kind].count), inline: true) { Instant.run { shelf = kind } }
                }
            }
            .padding(.horizontal, inset).padding(.top, CicadaTheme.scaled(shelf == nil ? 28 : 4)).padding(.bottom, CicadaTheme.scaled(4))
            ForEach(rows) { row in
                button(row, tall: false) { line(row, finished: kind == .finished) }
            }
        }
    }

    @ViewBuilder
    private func line(_ row: ProjectRow, finished: Bool) -> some View {
        let day = ISODay(finished ? row.finishedOn : row.last?.day ?? row.lastMomentDay)
        let title = Text(row.name).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
        let said = Text(finished ? ProjectsModel.oneLine(row) ?? words(row) : words(row))
            .font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary).lineLimit(1)
        let when = Text(day.map { RelativeDay.absolute($0, today: today) } ?? "")
            .font(CicadaTheme.metaFont).monospacedDigit().foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
        if narrow {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingMD) {
                title.layoutPriority(1)
                said.frame(maxWidth: .infinity, alignment: .leading)
                when.layoutPriority(1)
            }
        } else {
            columns(title, said, when)
        }
    }

    private func button<Content: View>(_ row: ProjectRow, tall: Bool, @ViewBuilder _ content: () -> Content) -> some View {
        let new = isNew(row)
        return ProjectHomeRow(isNew: new, selected: cursor == row.id, inset: inset, tall: tall,
                              label: ProjectsModel.accessibilityLabel(row, today: today, links: store.links, isNew: new),
                              action: { open(row.id) }, content: content())
            .id(row.id)
    }
}

/// One row of the list. The dot is the page's one sign that something came in since the person last looked.
private struct ProjectHomeRow<Content: View>: View {
    let isNew: Bool
    let selected: Bool
    let inset: CGFloat
    let tall: Bool
    let label: String
    let action: () -> Void
    let content: Content
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            content
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, inset).padding(.vertical, CicadaTheme.scaled(tall ? 14 : 8))
                .overlay(alignment: .topLeading) {
                    if isNew {
                        NewDot().offset(x: (inset - NewDot.size) / 2, y: CicadaTheme.scaled(tall ? 20 : 14))
                            .help(Copy.ProjectPages.newMark)
                    }
                }
                .background(selected ? CicadaTheme.bgSelected : hovering ? CicadaTheme.bgHover : .clear,
                            in: CicadaTheme.shape(tall ? 0 : CicadaTheme.cornerRadiusSmall))
                .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .onHover { hovering = $0 }
        .accessibilityLabel(label)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }
}
