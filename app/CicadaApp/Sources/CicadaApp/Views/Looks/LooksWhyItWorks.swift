import SwiftUI
import CicadaUI

/// G196 (owner 2026-12-05) — why a saved look works, in one block of the look's sheet: what it does to someone
/// looking, the moves that do it (each with how this look does it), why they work, what it says, and who read it.
/// Pure over its reading, and one component on purpose: the save-reason work may replace or extend it.
/// DR ids: DR-2 (hierarchy from the four text steps), DR-16 (named type tokens), DR-44 (a move is a `Tag`), DR-47 (the
/// sheet's `SectionLabel`). Drawn only once a reading exists: no empty block.
struct LooksWhyItWorks: View {
    let reading: DesignReading

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text(reading.aim)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
            if !reading.moves.isEmpty {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    ForEach(reading.moves, id: \.self) { move in
                        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                            Tag(text: move.name)
                            if !move.how.isEmpty {
                                Text(move.how)
                                    .font(CicadaTheme.metaFont)
                                    .foregroundStyle(CicadaTheme.textSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
            }
            if !reading.why.isEmpty {
                Text(Copy.Looks.why(reading.why))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !reading.says.isEmpty {
                Text(Copy.Looks.says(reading.says))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !reading.byline.isEmpty {
                Text(reading.byline)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
        }
        .textSelection(.enabled)
    }
}
