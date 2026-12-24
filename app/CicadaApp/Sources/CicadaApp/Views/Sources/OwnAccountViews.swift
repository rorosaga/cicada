import AppKit
import SwiftUI
import CicadaUI

// G291 (ruling 123, owner 2026-12-22: "at least know from what account it came, and showcase it with the latest pfp of
// that account"): the person's own accounts on one source. With one account nothing is drawn that was not there before:
// its picture stands where the plain person glyph stood beside its name. From two up they are text tabs with their
// pictures (DR-45), a save's tile wears the small picture of the account it came from, and the source's card shows them
// overlapping. An account with no picture is its name beside the plain glyph, never a letter (DR-52).

/// One account's picture as its page last showed it (Cicada's own copy, `GET /sources/accounts/picture`), else the glyph.
struct OwnAccountPicture: View {
    let account: OwnAccount
    var side: CGFloat = 16

    @Environment(Store.self) private var store: Store?
    @State private var image: NSImage?

    var body: some View {
        let s = CicadaTheme.scaled(side)
        ZStack {
            if let image {
                Image(nsImage: image).resizable().interpolation(.high).scaledToFill()
                    .frame(width: s, height: s).clipShape(Circle())
            } else {
                Image(systemName: "person.crop.circle.fill")
                    .resizable().scaledToFit()
                    .symbolRenderingMode(.hierarchical)
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
        }
        .frame(width: s, height: s)
        .accessibilityHidden(true)
        .task(id: "\(store?.bank ?? "")|\(account.picturePath ?? "")") {
            guard let path = account.picturePath else { image = nil; return }
            image = await SourcePictureStore.shared.image(path: path, bank: store?.bank ?? "")
        }
    }
}

/// The accounts as text tabs, All first. Past the width they wrap onto the next line and never fold into a menu: the names
/// and pictures are what the row is for (found with five in the built app, where the menu hid every one).
struct OwnAccountTabs: View {
    let accounts: [OwnAccount]
    /// The handle chosen; nil is every account.
    @Binding var selection: String?

    var body: some View {
        let tabs = [TextTab<String>(id: nil, label: Copy.Accounts.all)] + accounts.map {
            TextTab<String>(id: $0.handle, label: $0.name, count: $0.count, mark: AnyView(OwnAccountPicture(account: $0)))
        }
        let chosen = Binding<String?>(get: { selection }, set: { next in
            Instant.run { selection = next }   // a tab switch is instant (DR-61)
        })
        FlowLayout(spacing: CicadaTheme.scaled(2)) {
            ForEach(Array(tabs.enumerated()), id: \.offset) { _, tab in TextTabs(tabs: [tab], selection: chosen) }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.Accounts.label)
    }
}

/// Up to three accounts overlapping, then how many more: beside a source's name on the Sources page.
struct OwnAccountFaces: View {
    let accounts: [OwnAccount]
    var side: CGFloat = 18
    var ground: Color = CicadaTheme.bgBase
    /// Whether these name themselves on hover. Not where they stand on something whose own hover does.
    var tells = true

    var body: some View {
        let shown = Array(accounts.prefix(SourceFaceStack.maxShown))
        HStack(spacing: -CicadaTheme.scaled(side) * 0.3) {
            ForEach(Array(shown.enumerated()), id: \.element.handle) { index, account in
                OwnAccountPicture(account: account, side: side)
                    .padding(CicadaTheme.scaled(1.5))
                    .background(ground, in: Circle())
                    .zIndex(Double(shown.count - index))
            }
            if accounts.count > shown.count {
                Text(Copy.facesMore(accounts.count - shown.count))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .padding(.leading, CicadaTheme.scaled(side) * 0.3 + CicadaTheme.scaled(4))
            }
        }
        .help(tells ? accounts.map(\.name).joined(separator: "\n") : "")
        .accessibilityHidden(true)   // the card's own label says them
    }
}
