import SwiftUI
import CicadaUI

/// G76 (2026-12-05) — the Agents page's *Agent skill* row, beside the Command-line tool row: which agents have
/// Cicada's skill, in words, and one neutral Set up button only while a click would change something (DR-40). The
/// skill's text and where it goes are the `cicada skill` command's; this row only reads its report and runs `setup`.
struct AgentSkillRow: View {
    let state: AgentSkillState
    let working: Bool
    let onSetUp: () -> Void

    var body: some View {
        SettingsRow(.agentSkillSetup, title: Copy.agentSkillTitle, detail: Copy.agentSkillDetail(state)) {
            if case .report(let report) = state, report.canSetUp {
                NeutralButton(title: Copy.agentSkillSetUp, size: .compact, isDisabled: working,
                              help: Copy.agentSkillSetUpHelp) { onSetUp() }
            }
        }
    }
}

/// The row with this Mac's answer, read on each visit and again after the click.
struct AgentSkillSetting: View {
    @State private var state: AgentSkillState = .loading
    @State private var working = false

    var body: some View {
        AgentSkillRow(state: state, working: working) {
            working = true
            Task {
                let done = await AgentSkill.run("setup")
                if case .failed = done { state = done } else { state = await AgentSkill.run("status") }
                working = false
            }
        }
        .task { state = await AgentSkill.run("status") }
    }
}
