import SwiftUI
import CicadaUI

/// DR-81: at most this many rows in a section of a project's page before "All N". Work goes past it (ruling 119).
enum ProjectOpen { static let cap = 5 }

/// Add a page (decision 10): the same picker New project uses (owner 2026-11-04) — one search over the pages already in
/// memory, kind tabs, each row its picture and its source's mark; one tap adds (DR-42). Nothing new is made here — a
/// name that matches no page says so (promotion stays Sleep's rule). A repository becomes one of the project's
/// repositories on the server (ruling 53).
struct AddProjectPageSheet: View {
    let candidates: [ProjectAttachCandidate]
    let submit: (ProjectAttachCandidate) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.ProjectsOpen.addPageTitle).font(CicadaTheme.displayFont(size: 22))
                .tracking(CicadaTheme.displayTracking(size: 22)).foregroundStyle(CicadaTheme.textPrimary)
            ProjectPagePicker(candidates: candidates, picked: [], pick: { c in
                submit(c)
                dismiss()
            }, autofocus: true)
            HStack { Spacer(); NeutralButton(title: Copy.ProjectsMine.cancel, shortcut: .cancelAction) { dismiss() } }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(480))
        .background(CicadaTheme.bgBase)
    }
}

/// A pending Add or "Not part of it", painted over the timeline until the server's answer holds it (ruling 45's paint
/// rule): a removal leaves the list, an Add makes the person's tie (a proposal they took, or a new row by its name).
enum ProjectPagesPaint {
    static func apply(_ t: ProjectTimeline, entity: String, name: String?, type: String?, remove: Bool) -> ProjectTimeline {
        var t = t
        let before = t.pages.first { $0.id == entity }
        if remove {
            guard let before else { return t }
            t.pages.removeAll { $0.id == entity }
            t.pagesTotal = max(0, t.pagesTotal - 1)
            t.pageCounts[before.tie] = max(0, (t.pageCounts[before.tie] ?? 0) - 1)
            return t
        }
        if let before {
            guard before.tie != "user" else { return t }
            t.pageCounts[before.tie] = max(0, (t.pageCounts[before.tie] ?? 0) - 1)
            t.pages.removeAll { $0.id == entity }
            var row = before
            row.tie = "user"
            row.by = "user"
            t.pages.insert(row, at: t.pages.firstIndex { $0.tie != "proposed" } ?? t.pages.count)
        } else {
            t.pages.insert(ProjectPageRow(id: entity, name: name ?? entity, type: type, tie: "user", by: "user"),
                           at: t.pages.firstIndex { $0.tie != "proposed" } ?? t.pages.count)
            t.pagesTotal += 1
        }
        t.pageCounts["user", default: 0] += 1
        return t
    }
}
