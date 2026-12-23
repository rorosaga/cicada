import SwiftUI
import CicadaUI

/// The `?` popover's replay row (G152: "replayable from … the `?` popover"). The closure is built by the button that
/// owns the popover, so the popover's content needs nothing from the environment.
struct TourReplayRow: View {
    let start: () -> Void

    var body: some View {
        HStack {
            TextButton(title: Copy.Tour.helpRow, action: start)
            Spacer(minLength: 0)
        }
        .padding(.horizontal, CicadaTheme.spacingSM)
        .padding(.bottom, CicadaTheme.spacingSM)
        .background(CicadaTheme.bgMenu)
    }
}
