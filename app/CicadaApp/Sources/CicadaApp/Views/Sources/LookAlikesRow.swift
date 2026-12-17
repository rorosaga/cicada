import SwiftUI
import CicadaUI

/// G260 S3 — the Look-alikes row on a save's card (Sources › Saved first): the saves from any source whose picture
/// (else words) is like this one's, as small tiles; a click opens that save's card in the same column.
///
/// Applies DR-9 (rings, never borders: each tile's resting ring, the strong ring on hover), DR-5 (no accent: nothing
/// here is the page's primary action), DR-11 (no rule above the row; the card's own spacing separates it), DR-38 (the
/// basis is said once, beside the title, never per tile), DR-48 (keyboard focus is the system's). Quiet when there is
/// nothing alike: the row is not drawn at all, so a lone save's card is unchanged.
struct LookAlikesRow: View {
    let entityId: String
    let open: (String) -> Void
    var api: any LookAlikesAPI = APIClient.shared

    @State private var found: LookAlikes?

    var body: some View {
        Group {
            if let found, found.basis != nil, !found.items.isEmpty {
                LookAlikesGrid(found: found, open: open)
            }
        }
        .task(id: entityId) {
            found = nil
            found = try? await api.fetchLookAlikes(of: entityId)
        }
    }
}

/// The row as drawn: the title and the basis, then up to eight tiles, four to a line.
struct LookAlikesGrid: View {
    let found: LookAlikes
    let open: (String) -> Void

    private let columns = Array(repeating: GridItem(.flexible(), spacing: CicadaTheme.spacingSM), count: 4)

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                Text(Copy.LookAlikes.title)
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                Text(found.basis == .words ? Copy.LookAlikes.byWords : Copy.LookAlikes.byPicture)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .help(found.basis == .words ? Copy.LookAlikes.byWordsHelp : Copy.LookAlikes.byPictureHelp)
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            LazyVGrid(columns: columns, alignment: .leading, spacing: CicadaTheme.spacingSM) {
                ForEach(found.items.prefix(LookAlikes.shown)) { item in
                    LookAlikeTile(item: item) { open(item.id) }
                }
            }
        }
    }
}

struct LookAlikeTile: View {
    let item: LookAlike
    let open: () -> Void

    @State private var hovering = false

    var body: some View {
        let shape = CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
        Button(action: open) {
            Color.clear
                .aspectRatio(SavedLayout.tileAspect, contentMode: .fit)
                .overlay {
                    StoredPreview(path: item.picture) {
                        ZStack {
                            CicadaTheme.surfaceHover
                            // No picture of its own (a save matched by words): its site's mark, as the grid's tiles do.
                            if let site = item.site { SiteIcon(site: site, label: item.title, savedItem: item.id) }
                        }
                    }
                }
                .clipShape(shape)
                .overlay { shape.strokeBorder(CicadaTheme.ring(hovering ? .strong : .resting), lineWidth: 1) }
                .contentShape(shape)
        }
        .buttonStyle(.cicadaPlain)
        .onHover { hovering = $0 }
        .help([item.title, item.site].compactMap { $0 }.joined(separator: " · "))
        .accessibilityLabel(Copy.LookAlikes.open([item.title, item.site].compactMap { $0 }.joined(separator: ", ")))
    }
}
