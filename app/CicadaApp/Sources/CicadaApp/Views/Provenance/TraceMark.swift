import SwiftUI
import CicadaUI

/// G118 slice 3, the app half: the quiet mark on an agent's write saying who began the turn that made it: "You asked
/// for this", another agent or a script, done unasked, or not read yet. Text only, drawn like the evidence chip and
/// "Look up" beside it (one chip face in the footer, DR-57), with no icon of its own: the row already carries the
/// writer's mark (DR-52, DR-77) and the evidence chip the speaker's. An `asked` trace with the person's words is a
/// button that opens the Reader on them through `ProvenanceRouter` (keyboard opens in one frame, DR-60); hover is a
/// colour change, never a lift (DR-48). Nothing at all on a write with no trace.
struct TraceMark: View {
    let trace: WriteTrace?
    /// The page whose beliefs brought the person here, for the Reader's navigator.
    var subjectId: String? = nil

    @Environment(ProvenanceRouter.self) private var router: ProvenanceRouter?
    @State private var hovering = false

    var body: some View {
        if let trace, let label = TraceWords.label(trace) {
            if let target = TraceWords.target(trace, subjectId: subjectId), let router {
                Button { router.open(target) } label: { chip(label, lit: hovering) }
                    .buttonStyle(.cicadaPlain)
                    .onHover { hovering = $0 }
                    .help(TraceWords.help(trace))
                    .accessibilityLabel(label)
                    .accessibilityHint(TraceWords.help(trace))
            } else {
                chip(label, lit: false)
                    .help(TraceWords.help(trace))
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(label)
            }
        }
    }

    private func chip(_ label: String, lit: Bool) -> some View {
        Text(label)
            .font(CicadaTheme.font(size: 10, weight: .regular))
            .lineLimit(1)
            .foregroundStyle(lit ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(CicadaTheme.surfaceHover.opacity(0.6))
            .clipShape(Capsule())
            .contentShape(Capsule())
    }
}
