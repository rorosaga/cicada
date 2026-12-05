import SwiftUI
import CicadaUI

/// G251 (owner 2026-11-30) — the lengths a chat may be followed for, as a small popover: Today, 1 week, 1 month, Always,
/// and "Until…" opening a date (a real date picker here: the Inbox and the Sources page are ordinary windows). Shared by
/// the Inbox card's Follow button and the Followed list's Extend. A pick answers `choose(length, day)`; the day is only
/// there for "Until…". Plain: no price, no provider.
struct ChatFollowLengthMenu: View {
    /// The date step's button: "Follow until then", "Extend until then".
    let confirmTitle: String
    let choose: (ChatFollowLength, Date?) -> Void

    @State private var picking = false
    @State private var day = ChatFollowLength.defaultPick()

    static let width: CGFloat = 220

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            if picking {
                Text(Copy.ChatFollowAsk.untilTitle)
                    .font(CicadaTheme.metaMediumFont).foregroundStyle(CicadaTheme.textPrimary)
                DatePicker("", selection: $day, in: ChatFollowLength.earliestPick()..., displayedComponents: .date)
                    .datePickerStyle(.graphical)
                    .labelsHidden()
                HStack(spacing: CicadaTheme.spacingSM) {
                    TextButton(title: Copy.ChatFollowAsk.back) { picking = false }
                    Spacer(minLength: 0)
                    NeutralButton(title: confirmTitle, size: .compact) { choose(.until, day) }
                }
            } else {
                ForEach(ChatFollowLength.choices, id: \.self) { length in
                    TextButton(title: length.label, flushLeading: true) {
                        if length == .until { picking = true } else { choose(length, nil) }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
        .padding(CicadaTheme.spacingMD)
        .frame(width: CicadaTheme.scaled(Self.width), alignment: .leading)
    }
}

/// A button that opens `ChatFollowLengthMenu` under it.
struct ChatFollowLengthButton: View {
    let title: String
    let confirmTitle: String
    var isDisabled = false
    var quiet = false
    var help: String? = nil
    let choose: (ChatFollowLength, Date?) -> Void

    @State private var open = false

    var body: some View {
        NeutralButton(title: title, trailingSystemImage: "chevron.down", size: .compact, isDisabled: isDisabled,
                      help: help, quiet: quiet) { open.toggle() }
            .popover(isPresented: $open, arrowEdge: .bottom) {
                ChatFollowLengthMenu(confirmTitle: confirmTitle) { length, day in
                    open = false
                    choose(length, day)
                }
            }
    }
}
