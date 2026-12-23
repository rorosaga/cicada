import SwiftUI
import CicadaUI

/// The one card on Home after onboarding (`HomeStart`). An unread import can be asked about at once: Ask searches what
/// waits to be read too, so the first useful answer needs no Sleep.
struct HomeStartCard: View {
    let start: HomeStart
    let canAnswer: Bool
    let questions: [String]
    @Bindable var model: MemoryImportModel
    let onAsk: (String) -> Void
    let onHide: () -> Void

    private var asks: Bool { !questions.isEmpty && (start == .ask || !model.addedEpisodes.isEmpty) }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack {
                Text(asks ? Copy.FirstMinutes.askTitle : Copy.FirstMinutes.startTitle)
                    .font(CicadaTheme.font(size: 15, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Spacer()
                TextButton(title: Copy.FirstMinutes.hide, action: onHide)
            }
            if asks {
                if canAnswer {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                        ForEach(questions, id: \.self) { question in
                            NeutralButton(title: question) { onAsk(question) }
                        }
                    }
                } else {
                    SettingsSectionLink(section: .sleep, label: Copy.FirstMinutes.askWho)
                }
            }
            // The import's own Undo stays under the questions until the card goes.
            if start == .bring || !model.addedEpisodes.isEmpty { MemoryImportFlow(model: model) }
        }
        .padding(CicadaTheme.spacingMD)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glassCard()
    }
}
