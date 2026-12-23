import SwiftUI
import CicadaUI

/// Ruling 48 (8) — the worm's head as Cicada's face where it asks: beside a question under an answer and in the notch's
/// panels (owner 2026-10-28: "the questioning head moving"). The menu bar's own 18 × 18 sprite, its frames played from
/// the sheet on the shared sprite clock (ruling 18 — the sheet's timings, inside `CicadaMotion`'s sprite caps): asking
/// is *curious* (the question mark), a noted answer is *happy*. The code-drawn badge and stage dots of the menu bar are
/// left off — this is a face, not a count. A mood change swaps the clip in one frame, never through `withAnimation`
/// (DR-60); Reduce Motion and Low Power hold the clip's key frame (`SpriteLayerView`, DR-66). DR-13 is unchanged: a
/// face beside its words, never art behind data.
struct WormFace: View {
    /// Asking, or pleased once an answer is noted.
    enum Mood: CaseIterable { case asking, pleased }

    let mood: Mood
    var size: CGFloat = 32

    @AppStorage(MascotPreference.defaultsKey) private var mascotRaw = MascotRegistry.bookworm.id

    static func tag(_ mood: Mood) -> String {
        switch mood {
        case .asking: "curious"
        case .pleased: "happy"
        }
    }

    var body: some View {
        let sheet = SpriteSheets.sheet(named: MascotRegistry.resolve(mascotRaw).menuBarSheet)
        let canvas = sheet?.frameSize ?? BookwormArt.smallFrame
        let scale = max(1, (CicadaTheme.scaled(size) / canvas.height).rounded())
        SpriteLayerView(clip: sheet?.clip(Self.tag(mood)) ?? sheet?.clip("awake"), sheet: sheet, pixelScale: scale,
                        canvasSize: canvas)
            .frame(width: canvas.width * scale, height: canvas.height * scale)
            .accessibilityHidden(true)
    }
}
