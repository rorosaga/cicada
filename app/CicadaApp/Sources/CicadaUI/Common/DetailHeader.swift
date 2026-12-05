import SwiftUI

/// §5.3 / DR-16 — a detail column's head: the thing's real mark (20 pt, DR-52), its title as the detail heading
/// (`displayFont(size: 22)`, DR-16's H1 role), one line saying what it is, and Close × — with "‹ N" first when DR-27 hid
/// the list. Sources' source and contributor columns share it, and so do the Backlog item, Settings' detail panes and —
/// since the consistency pass (2026-10-20) — Skills' and Looks' side columns, which had set their titles in the 17 pt
/// heading face beside a hand-placed ×. A thing with no mark of its own passes none (`DetailHeader(title:…)`).
public struct DetailHeader<Mark: View>: View {
    public init(title: String, blurb: String? = nil, backLabel: String? = nil, onShowList: @escaping () -> Void = {}, closeHelp: String, closeShortcut: KeyboardShortcut? = nil, onClose: @escaping () -> Void, action: AnyView? = nil, @ViewBuilder mark: @escaping () -> Mark) {
        self.title = title
        self.blurb = blurb
        self.backLabel = backLabel
        self.onShowList = onShowList
        self.closeHelp = closeHelp
        self.closeShortcut = closeShortcut
        self.onClose = onClose
        self.action = action
        self.mark = mark
    }

    public let title: String
    public var blurb: String? = nil
    public var backLabel: String? = nil
    public var onShowList: () -> Void = {}
    public let closeHelp: String
    public var closeShortcut: KeyboardShortcut? = nil
    public let onClose: () -> Void
    /// The page's one primary action, on the title row left of the ×, where the eye lands (a source page that is Off).
    public var action: AnyView? = nil
    @ViewBuilder public var mark: () -> Mark

    public var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            if let backLabel {
                TextButton(title: backLabel, help: Copy.Lists.showList, action: onShowList)
                    .padding(.leading, -CicadaTheme.scaled(10))
            }
            HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
                if Mark.self != EmptyView.self { mark().padding(.top, CicadaTheme.scaled(4)) }
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(3)) {
                    Text(title)
                        .font(CicadaTheme.displayFont(size: 22))
                        .tracking(CicadaTheme.displayTracking(size: 22))
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(2)
                        .accessibilityAddTraits(.isHeader)
                    if let blurb {
                        Text(blurb)
                            .font(CicadaTheme.bodyFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer(minLength: CicadaTheme.spacingSM)
                if let action { action.fixedSize() }
                IconButton(systemName: "xmark", help: closeHelp, shortcut: closeShortcut, action: onClose)
            }
        }
        .padding(.vertical, CicadaTheme.spacingMD)
    }
}

extension DetailHeader where Mark == EmptyView {
    public init(title: String, blurb: String? = nil, backLabel: String? = nil, onShowList: @escaping () -> Void = {},
         closeHelp: String, closeShortcut: KeyboardShortcut? = nil, onClose: @escaping () -> Void) {
        self.init(title: title, blurb: blurb, backLabel: backLabel, onShowList: onShowList, closeHelp: closeHelp,
                  closeShortcut: closeShortcut, onClose: onClose, mark: { EmptyView() })
    }
}
