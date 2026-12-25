import SwiftUI
import CicadaUI

/// G132 slice "bring-in" 4 (design 3; DR-77): the Sleep page's History, above the consolidations: one row per memory
/// brought into this one, the person's picture and the sentence, with Undo while its 30 days last. Undo asks once,
/// then runs on the server; the row says so and is read again when it ends.
struct BringInHistoryRows: View {
    var api: APIClient = .shared
    /// Renders seed the rows.
    var initial: [BringInHistoryRow]? = nil

    @State private var rows: [BringInHistoryRow]
    @State private var confirming: BringInHistoryRow?
    @State private var undoing: String?
    @State private var problem: String?

    init(api: APIClient = .shared, initial: [BringInHistoryRow]? = nil) {
        self.api = api; self.initial = initial
        _rows = State(initialValue: initial ?? [])
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            ForEach(rows) { row in line(row) }
            if let problem {
                Text(problem)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
                    .padding(.horizontal, CicadaTheme.scaled(10))
            }
        }
        // Its gap to what follows is its own, so nothing brought in leaves no hole.
        .padding(.bottom, rows.isEmpty && problem == nil ? 0 : CicadaTheme.spacingCard)
        .task {
            if let initial { rows = initial; return }
            await load()
        }
        .confirmationDialog(confirming?.isFile == true ? Copy.MemoryFile.undoTitle(confirming?.name ?? "") : Copy.BringIn.undoTitle(confirming?.name ?? ""),
                            isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } }),
                            titleVisibility: .visible) {
            Button(Copy.BringIn.undo, role: .destructive) {
                if let row = confirming { Task { await undo(row) } }
                confirming = nil
            }
            Button(Copy.BringIn.cancel, role: .cancel) { confirming = nil }
        } message: {
            Text(confirming?.isFile == true ? Copy.MemoryFile.undoMessage : Copy.BringIn.undoMessage(confirming?.name ?? ""))
        }
    }

    @ViewBuilder private func line(_ row: BringInHistoryRow) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ContributorAvatar(author: "user", kind: "user", provider: nil, size: CicadaTheme.scaled(20))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(Self.title(row))
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                if let detail = Self.detail(row, undoing: undoing == row.id) {
                    Text(detail)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                }
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            if undoing == row.id {
                ProgressView().controlSize(.small)
            } else if row.canUndo() {
                NeutralButton(title: Copy.BringIn.undo, size: .compact) { confirming = row }
                    .accessibilityIdentifier("sleep.bringIn.undo")
            }
        }
        .padding(.horizontal, CicadaTheme.scaled(10))
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine))
        .accessibilityElement(children: .combine)
    }

    static func title(_ row: BringInHistoryRow) -> String {
        let undone = row.state == "undone"
        if row.isFile { return undone ? Copy.MemoryFile.rowUndone(row.name) : row.received == true ? Copy.Share.row(row.name) : Copy.MemoryFile.row(row.name) }
        return undone ? Copy.BringIn.rowUndone(row.name) : Copy.BringIn.row(row.name)
    }

    static func detail(_ row: BringInHistoryRow, undoing: Bool, now: Date = DayWords.today) -> String? {
        if undoing { return row.isFile ? Copy.MemoryFile.undoing(row.name) : Copy.BringIn.undoing(row.name) }
        if row.state == "undone" { return row.sourceRestored == false ? Copy.BringIn.notReached(row.name) : nil }
        guard row.canUndo(now: now), let until = row.undoUntil else { return nil }
        let day = DayWords.day(Date(timeIntervalSince1970: until), .long, now: now)
        return Copy.BringIn.undoUntil(day)
    }

    private func load() async {
        rows = (try? await api.fetchBringInHistory()) ?? rows
    }

    private func undo(_ row: BringInHistoryRow) async {
        undoing = row.id
        problem = nil
        defer { undoing = nil }
        do {
            _ = try await api.undoBringIn(id: row.mergeId)
            while true {
                let job = try await api.fetchBringInJob()
                if job.kind == "undo", job.running != true {
                    if job.state == "failed" { problem = job.detail }
                    break
                }
                try await Task.sleep(for: .milliseconds(1500))
            }
        } catch {
            problem = BringInModel.sentence(error)
        }
        await load()
    }
}
