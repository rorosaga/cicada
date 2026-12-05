import SwiftUI
import CicadaUI

/// Onboarding, *Bring your memory* (owner 2026-12-01): the AI apps as tiles, then the one flow every host shares
/// (`MemoryImportFlow`: copy the prompt, open the app, paste its answer, see it, add it). A full chat export — what the
/// Sources step's Chat history tile took before — is the fold under it, *Advanced: import full chat history*: the
/// window's drop or the file panel, and the drawn walkthrough (ruling 58: one-time, nothing reminds). Nothing is read
/// before the person adds it.
struct MemoryStep: View {
    let model: MemoryImportModel
    /// Every dropped export's phase (`SetupProgress`), for the fold's one word.
    let droppedPhases: [SetupRowPhase]
    /// A file hovers the window, its one drop target.
    let dropTargeted: Bool
    let onSeeHow: (ChatVendor) -> Void

    @Environment(IntakeRouter.self) private var intake
    /// DR-39 — each viewer's choice is remembered.
    @AppStorage("cicada.onboarding.fullHistory") private var advancedOpen = false

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            OnboardingHeadline(title: Copy.MemoryImport.title, subline: Copy.MemoryImport.onboardingSubline)
            MemoryImportFlow(model: model)
            advanced
        }
    }

    private var advanced: some View {
        let open = advancedOpen || dropTargeted || !droppedPhases.isEmpty
        return VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            DisclosureHeader(title: Copy.MemoryImport.advanced, summary: Copy.MemoryImport.advancedSummary,
                             isOpen: open) { advancedOpen = !open }
            if open {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        NeutralButton(title: Copy.MemoryImport.chooseExport, systemImage: "square.and.arrow.down",
                                      size: .compact) { SourcesStep.chooseFile(intake) }
                        TextButton(title: Copy.sourcesHowToExport, inline: true) { onSeeHow(.claude) }
                        Spacer(minLength: 0)
                        let status = SourceTiles.chatsStatus(phases: droppedPhases)
                        StatusWord(word: status.word, tone: dropTargeted ? .on : status.tone)
                    }
                    if let error = intake.welcomeDropError {
                        Text(error).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .disclosureReveal()
            }
        }
    }
}
