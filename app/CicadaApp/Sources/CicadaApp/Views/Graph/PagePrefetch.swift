import SwiftUI
import CicadaUI

/// Speed 2026-12-04 (owner: "make opening instant"): a row the pointer rests on starts reading its page through the
/// Store's memo, so the click that follows draws it whole. A sweep across a list reads nothing (`prefetchHoverDelay`),
/// and a page already held, or already being read, is not read again (`Store.prefetchEntity`).
struct PagePrefetch: ViewModifier {
    let id: String

    @Environment(Store.self) private var store: Store?
    @State private var dwell: Task<Void, Never>?

    func body(content: Content) -> some View {
        content.onHover { inside in
            dwell?.cancel()
            guard inside, let store, !id.isEmpty else { return }
            dwell = Task {
                try? await Task.sleep(for: .seconds(CicadaMotion.prefetchHoverDelay))
                if !Task.isCancelled { store.prefetchEntity(id) }
            }
        }
        .onDisappear { dwell?.cancel() }
    }
}

extension View {
    /// The one door for reading a page ahead when the pointer rests on its row.
    func prefetchesPage(_ id: String) -> some View { modifier(PagePrefetch(id: id)) }
}
