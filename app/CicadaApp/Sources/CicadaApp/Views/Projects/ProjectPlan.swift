import Foundation

/// R-PP22: a project's goals in order, and which can be marked done (R-PJ4, R-PJ11).
enum ProjectPlan {
    struct Row: Identifiable, Equatable {
        let milestone: ProjectMilestone
        let state: ProjectState.MilestoneState
        var id: String { milestone.slug }
    }

    /// By target (a done one by its target too, so it keeps its place in the plan), undated last.
    static func rows(_ milestones: [ProjectMilestone], today: ISODay) -> [Row] {
        milestones
            .map { Row(milestone: $0, state: ProjectState.milestoneState($0, today: today)) }
            .sorted { a, b in
                (a.milestone.target ?? a.milestone.doneOn ?? "~", a.milestone.slug)
                    < (b.milestone.target ?? b.milestone.doneOn ?? "~", b.milestone.slug)
            }
    }

    /// Mark done answers a planned, overdue or undated milestone, and a closed `due` nobody said anything about.
    static func canMarkDone(_ row: Row) -> Bool {
        !isPending(row.milestone) && row.milestone.source != "expectedEnd"
            && ["upcoming", "overdue", "someday", "passed-no-word"].contains(row.state.state)
    }

    /// An optimistic row (Task 5) has no slot on the server yet: nothing may act on it until the answer lands.
    static func isPending(_ m: ProjectMilestone) -> Bool { m.slug.hasPrefix("pending-") }
}
