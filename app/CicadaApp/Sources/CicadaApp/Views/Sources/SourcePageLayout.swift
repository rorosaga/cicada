import SwiftUI
import CicadaUI

// The standard source page (owner 2026-11-04: "we should standardize the layout for all the sources pages"; "so much
// text"). Every source's detail column is drawn by `SourcePageLayout`, four slots top to bottom:
//
//   1. **Header** — the source's real mark, its name and ONE status line (`SourceStatusLine`). Nothing else.
//   2. **Connect area** (`SourceConnectArea`) — the state the source is in (`SourceConnectState`): not connected,
//      connecting, connected, needs attention. Each state is one primary action and at most one short line. Several
//      ways in are a small set of option rows (`SourceWayIn`), each with its own icon and a switch or a button: the
//      official account, "Read through your browser". A connected source with nothing to choose draws no connect area
//      at all. (G245: no "Import a file" way on any source page — a file comes in by the window's drop, ⇧⌘I, the
//      palette, Home, the Agents page and onboarding.)
//   3. **Content** — the source's own sections (`SourceSection`): GitHub's "Your repositories" and "Starred", YouTube's
//      lists, a chat source's chats, a saved source's saves.
//   4. **Footer** (`SourcePageFooter`) — Refresh and Disconnect as quiet text buttons, last.
//
// No "Settings" heading, no paragraph anywhere. Applies DR-5 (one primary per surface), DR-9 (rings, no shadow),
// DR-20/DR-47 (section labels), DR-34 (row heights from tokens), DR-37 (a card holds a group), DR-38 (said once),
// DR-40 (four buttons), DR-52 (real marks), DR-53 (icons), DR-59 (one line), DR-74 (the head), DR-81 (no folds);
// DESIGN_RULES §9 2026-11-04.

/// Where a source's connection is — what the connect area draws.
enum SourceConnectState: Equatable {
    /// Nothing reads yet: one primary to start.
    case notConnected
    /// A sign-in or a read under way, waiting on the person or the service (a code to enter, a first read).
    case connecting
    /// On: the area draws only the ways the person may still change (a switch), else nothing.
    case connected
    /// On, but something needs the person (a lapsed sign-in, a missing permission, an install step).
    case needsAttention

    /// The state the page's status implies, for sources with no flow of their own.
    static func of(_ status: SourcePageStatus) -> SourceConnectState {
        switch status {
        case .connected, .checked: .connected
        case .browser(let read): read.state == .signedOut || read.state == .couldntRead ? .needsAttention : .connected
        case .syncing: .connecting
        case .needsYou: .needsAttention
        case .off, .notInstalled, .notReading: .notConnected
        }
    }
}

/// The page's one primary rides the head (macOS detail panes put their main action on the title row, right-aligned):
/// `SourcePageLayout` sets this environment so a `SourceConnectArea` inside it hands its primary up instead of drawing it
/// under the Reads block, and draws only what is left (its line and ways).
private struct SourceHeaderHostsPrimaryKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    var sourceHeaderHostsPrimary: Bool {
        get { self[SourceHeaderHostsPrimaryKey.self] }
        set { self[SourceHeaderHostsPrimaryKey.self] = newValue }
    }
}

/// *Check now* (the Reads block) and *Refresh* (the footer) read the same source the same way, so a page that shows Check
/// now says it once: its footer leaves Refresh out and keeps the quiet Disconnect (`SourceCatalogDetail` sets this).
private struct SourceChecksFromReadsKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    var sourceChecksFromReads: Bool {
        get { self[SourceChecksFromReadsKey.self] }
        set { self[SourceChecksFromReadsKey.self] = newValue }
    }
}

/// What the area hands up: equal while the words, glyph and enabled state are, so the head redraws only on a change.
struct SourceHeadPrimary: Equatable {
    var title: String
    var systemImage: String?
    var help: String?
    var isDisabled: Bool
    var action: () -> Void
    static func == (a: SourceHeadPrimary, b: SourceHeadPrimary) -> Bool {
        a.title == b.title && a.systemImage == b.systemImage && a.help == b.help && a.isDisabled == b.isDisabled
    }
}

struct SourceHeadPrimaryKey: PreferenceKey {
    static var defaultValue: SourceHeadPrimary? { nil }
    static func reduce(value: inout SourceHeadPrimary?, nextValue: () -> SourceHeadPrimary?) {
        value = value ?? nextValue()
    }
}

/// The connect area's one primary action (DR-5, DR-40: at most one per surface).
struct SourcePrimaryAction {
    let title: String
    var systemImage: String? = nil
    var help: String? = nil
    var isDisabled = false
    let action: () -> Void
}

/// One way in to a source: an icon, a name, and a switch or a button.
struct SourceWayIn: Identifiable {
    enum Icon: Equatable {
        /// The source's own mark (an `OriginIconography` key) — the official account connection.
        case mark(String)
        /// An SF Symbol (the browser reader's globe).
        case symbol(String)
        /// The source's own mark on a file — the window's intake panel's icon (`IntakePanel`); no source page uses it.
        case file(String)
    }

    enum Control {
        /// A switch, its value and what flipping it does.
        case toggle(Bool, (Bool) -> Void)
        /// A neutral button's words and its action.
        case button(String, () -> Void)
    }

    let id: String
    let icon: Icon
    let title: String
    let control: Control
    var help: String? = nil
    var isDisabled = false

    /// "Read through your browser" — the browser-harness agent's per-site switch.
    static func browser(on: Bool, help: String? = nil, set: @escaping (Bool) -> Void) -> SourceWayIn {
        SourceWayIn(id: "browser", icon: .symbol("globe"), title: Copy.SourceLayout.readInBrowser,
                    control: .toggle(on, set), help: help ?? Copy.SourceLayout.readInBrowserHelp)
    }
}

/// A footer action: Refresh, Disconnect — quiet text buttons; a destructive one asks first.
struct SourceFooterAction: Identifiable {
    let id: String
    let title: String
    var help: String? = nil
    var isDisabled = false
    /// Set for a destructive action: the confirmation's title, its destructive button's words, and one line.
    var confirm: (title: String, button: String, message: String?)? = nil
    let action: () -> Void

    static func refresh(isDisabled: Bool = false, action: @escaping () -> Void) -> SourceFooterAction {
        SourceFooterAction(id: "refresh", title: Copy.SourceLayout.refresh, help: Copy.SourceLayout.refreshHelp,
                           isDisabled: isDisabled, action: action)
    }

    static func disconnect(_ source: String, message: String? = nil, isDisabled: Bool = false,
                           action: @escaping () -> Void) -> SourceFooterAction {
        SourceFooterAction(id: "disconnect", title: Copy.SourceLayout.disconnect, isDisabled: isDisabled,
                           confirm: (Copy.SourceLayout.disconnectTitle(source), Copy.SourceLayout.disconnect,
                                     message ?? Copy.SourceLayout.disconnectKeeps),
                           action: action)
    }
}

// MARK: - The layout

/// The one source page. The header is drawn from `title`, `origin` and `status`; the three slots are the caller's.
/// `drilled` replaces the connect area, the content and the footer with one list opened in the column's place
/// (DR-81's "All N", a chat's conversations), "‹ <source>" and Esc returning.
struct SourcePageLayout<Connect: View, Content: View, Footer: View>: View {
    let title: String
    /// The source's `OriginIconography` key — its real mark (DR-52).
    let origin: String
    let status: SourcePageStatus
    /// What the status words measure, on hover only (never a standing sentence).
    var statusHelp: String? = nil
    /// G245 (plan 3.2 item 1) — the head's one quiet line under the status: the account and how the source is read. The
    /// browser-reading facts are its hover, never a paragraph.
    var line: String? = nil
    var lineHelp: String? = nil
    var backLabel: String? = nil
    var onShowList: () -> Void = {}
    let onClose: () -> Void
    @ViewBuilder var connect: () -> Connect
    @ViewBuilder var content: () -> Content
    @ViewBuilder var footer: () -> Footer

    @State private var headPrimary: SourceHeadPrimary?

    /// The status line sits under the name: the mark tile (36) and the head's gap.
    static var statusIndent: CGFloat { CicadaTheme.scaled(36) + CicadaTheme.spacingMD }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 0) {
                DetailHeader(title: title, backLabel: backLabel, onShowList: onShowList,
                             closeHelp: Copy.Lists.closeSource,
                             closeShortcut: KeyboardShortcut("[", modifiers: .command), onClose: onClose,
                             action: headPrimary.map { primary in
                                 AnyView(PrimaryActionButton(title: primary.title, systemImage: primary.systemImage,
                                                             help: primary.help, large: true, action: primary.action)
                                     .disabled(primary.isDisabled))
                             }) {
                    SourceLogoTile(origin: origin)
                }
                SourceStatusLine(status: status, help: statusHelp)
                    .padding(.leading, Self.statusIndent)
                    .padding(.top, -CicadaTheme.spacingMD)
                if let line {
                    Text(line)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .padding(.leading, Self.statusIndent)
                        .help(lineHelp.map { "\(line). \($0)" } ?? line)
                }
            }
            .padding(.horizontal, CicadaTheme.spacingXL)
            .padding(.bottom, CicadaTheme.spacingLG)
            ScrollView {
                SpacedColumn(spacing: CicadaTheme.spacingXL) {
                    connect()
                    content()
                    footer()
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, CicadaTheme.spacingXL)
                .padding(.bottom, CicadaTheme.spacingXL)
            }
            .environment(\.sourceHeaderHostsPrimary, true)
            .onPreferenceChange(SourceHeadPrimaryKey.self) { headPrimary = $0 }
        }
        .frame(maxWidth: CicadaTheme.scaled(ColumnLayout.questionMaxWidth + 64), maxHeight: .infinity,
               alignment: .topLeading)
        .frame(maxWidth: .infinity, alignment: .top)
    }
}

// MARK: - The connect area

/// The connect area: one primary, at most one short line, then the ways in as option rows. `extra` holds a step's own
/// body when it has one (a code to enter, a phone number) between the line and the ways. Draws nothing when it has
/// nothing (DR-81).
struct SourceConnectArea<Extra: View>: View {
    var primary: SourcePrimaryAction? = nil
    /// One short line, in tertiary ink, never wrapped — its full words on hover.
    var line: String? = nil
    /// The line reads as the one thing to fix (a needs-attention state): warning ink (DR-7).
    var lineIsAttention = false
    var ways: [SourceWayIn] = []
    @ViewBuilder var extra: () -> Extra

    @Environment(\.sourceHeaderHostsPrimary) private var headHostsPrimary

    var body: some View {
        // On a source page the head draws the primary (see `sourceHeaderHostsPrimary`); elsewhere it stays under the line.
        let inlinePrimary = headHostsPrimary ? nil : primary
        Group {
            if inlinePrimary == nil, line == nil, ways.isEmpty, Extra.self == EmptyView.self {
                // Nothing to draw here (only a primary the head carries): a zero-size carrier keeps the preference alive,
                // and `SpacedColumn` gives it no gap.
                Color.clear.frame(width: 0, height: 0)
            } else {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                    if inlinePrimary != nil || line != nil {
                        HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
                            if let primary = inlinePrimary {
                                PrimaryActionButton(title: primary.title, systemImage: primary.systemImage,
                                                    action: primary.action)
                                    .disabled(primary.isDisabled)
                                    .help(primary.help ?? primary.title)
                                    .fixedSize()
                            }
                            if let line { SourceConnectLine(text: line, isAttention: lineIsAttention) }
                            Spacer(minLength: 0)
                        }
                    }
                    extra()
                    if !ways.isEmpty { SourceWaysList(ways: ways) }
                }
            }
        }
        .background(Color.clear.preference(key: SourceHeadPrimaryKey.self, value: headHostsPrimary ? primary.map {
            SourceHeadPrimary(title: $0.title, systemImage: $0.systemImage, help: $0.help, isDisabled: $0.isDisabled,
                              action: $0.action)
        } : nil))
    }
}

extension SourceConnectArea where Extra == EmptyView {
    init(primary: SourcePrimaryAction? = nil, line: String? = nil, lineIsAttention: Bool = false,
         ways: [SourceWayIn] = []) {
        self.init(primary: primary, line: line, lineIsAttention: lineIsAttention, ways: ways, extra: { EmptyView() })
    }
}

/// The connect area's one line: meta size, one line, the whole of it on hover (DR-59).
struct SourceConnectLine: View {
    let text: String
    var isAttention = false

    var body: some View {
        Text(text)
            .font(CicadaTheme.metaFont)
            .foregroundStyle(isAttention ? CicadaTheme.warning : CicadaTheme.textTertiary)
            .lineLimit(1)
            .truncationMode(.tail)
            .help(text)
    }
}

/// The ways in, one 36 pt option row each (DR-34), grouped on one ringed block (DR-9, DR-37: the block holds a group).
struct SourceWaysList: View {
    let ways: [SourceWayIn]

    var body: some View {
        VStack(spacing: 0) {
            ForEach(ways) { SourceWayRow(way: $0) }
        }
        .padding(.vertical, CicadaTheme.spacingXS)
        .glassCard(cornerRadius: CicadaTheme.cornerRadius)
        .frame(maxWidth: CicadaTheme.scaled(ColumnLayout.textMaxWidth), alignment: .leading)
    }
}

struct SourceWayRow: View {
    let way: SourceWayIn

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            SourceWayIcon(icon: way.icon)
            Text(way.title)
                .font(CicadaTheme.rowFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(1)
            Spacer(minLength: CicadaTheme.spacingSM)
            switch way.control {
            case .toggle(let on, let set):
                Toggle(isOn: Binding(get: { on }, set: set)) { EmptyView() }
                    .toggleStyle(.switch)
                    .controlSize(.mini)
                    .labelsHidden()
                    .disabled(way.isDisabled)
                    .accessibilityLabel(way.title)
            case .button(let title, let action):
                NeutralButton(title: title, size: .compact, isDisabled: way.isDisabled, help: way.help ?? way.title,
                              action: action)
                    .accessibilityLabel("\(way.title), \(title)")
            }
        }
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine))
        .padding(.horizontal, CicadaTheme.scaled(12))
        .help(way.help ?? way.title)
    }
}

/// A way's icon at the list glyph's size (DR-53): the source's real mark (DR-52), a symbol, or the source's mark on a
/// file (the intake panel's drop zone).
struct SourceWayIcon: View {
    let icon: SourceWayIn.Icon
    /// The icon's square in unscaled points: the list glyph's row size (16), larger in a drop zone.
    var points: CGFloat = 16

    var body: some View {
        let side = CicadaTheme.scaled(points)
        Group {
            switch icon {
            case .mark(let origin):
                OriginMark(origin: origin, size: side)
            case .symbol(let name):
                Image(systemName: name)
                    .font(CicadaTheme.icon(.list))
                    .foregroundStyle(CicadaTheme.textSecondary)
            case .file(let origin):
                ZStack(alignment: .bottomTrailing) {
                    Image(systemName: "doc")
                        .font(CicadaTheme.font(size: points * 0.9))
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .frame(width: side, height: side)
                    OriginMark(origin: origin, size: side * 0.62)
                        .offset(x: side * 0.2, y: side * 0.12)
                }
            }
        }
        .frame(width: side, height: side)
        .accessibilityHidden(true)
    }
}

// MARK: - Content

/// One of a source's own sections: its label (DR-47) with how many it holds as meta, then its rows. A section with
/// nothing in it is not drawn by its caller (DR-81).
struct SourceSection<Rows: View>: View {
    let title: String
    var count: String? = nil
    @ViewBuilder var rows: () -> Rows

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            HStack(spacing: CicadaTheme.spacingSM) {
                SectionLabel(title)
                if let count {
                    Text(count)
                        .font(CicadaTheme.metaFont)
                        .monospacedDigit()
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
                Spacer(minLength: 0)
            }
            .frame(minHeight: CicadaTheme.scaled(24), alignment: .leading)
            rows()
        }
    }
}

// MARK: - Footer

/// Refresh and Disconnect, quiet and last: one row of inline-size text buttons (DR-40) flush with the column's edge,
/// the same size and edge as a list's "All N"; a destructive one asks
/// first in a confirmation whose button carries the danger role. `note` is what the last action said, one line.
struct SourcePageFooter: View {
    var allActions: [SourceFooterAction]
    var note: String? = nil

    @State private var confirming: SourceFooterAction.ID?
    @Environment(\.sourceChecksFromReads) private var checksFromReads

    init(actions: [SourceFooterAction], note: String? = nil) {
        self.allActions = actions
        self.note = note
    }

    private var actions: [SourceFooterAction] {
        checksFromReads ? allActions.filter { $0.id != "refresh" } : allActions
    }

    var body: some View {
        if !actions.isEmpty || note != nil {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                if let note {
                    Text(note)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(2)
                        .help(note)
                }
                HStack(spacing: CicadaTheme.spacingXS) {
                    ForEach(actions) { item in
                        TextButton(title: item.title, help: item.help ?? item.title, inline: true) {
                            if item.confirm != nil { confirming = item.id } else { item.action() }
                        }
                        .disabled(item.isDisabled)
                        .opacity(item.isDisabled ? NeutralButton.disabledOpacity : 1)
                    }
                    Spacer(minLength: 0)
                }
                .padding(.leading, -TextButton.inset(inline: true))
            }
            .confirmationDialog(confirmed?.confirm?.title ?? "",
                                isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } }),
                                presenting: confirmed) { item in
                Button(item.confirm?.button ?? item.title, role: .destructive) { item.action() }
                Button(Copy.cancelAction, role: .cancel) {}
            } message: { item in
                if let message = item.confirm?.message { Text(message) }
            }
        }
    }

    private var confirmed: SourceFooterAction? { actions.first { $0.id == confirming } }
}


/// The page's column: children stacked from the leading edge with one gap between them, and **no gap for a child that
/// measures zero high** (a slot that has nothing to draw, or the carrier that hands the head its primary).
struct SpacedColumn: Layout {
    var spacing: CGFloat

    private func heights(_ subviews: Subviews, width: CGFloat?) -> [CGFloat] {
        subviews.map { $0.sizeThatFits(ProposedViewSize(width: width, height: nil)).height }
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let hs = heights(subviews, width: proposal.width)
        let shown = hs.filter { $0 > 0 }
        let width = subviews.map { $0.sizeThatFits(ProposedViewSize(width: proposal.width, height: nil)).width }.max() ?? 0
        return CGSize(width: proposal.width ?? width,
                      height: shown.reduce(0, +) + spacing * CGFloat(max(shown.count - 1, 0)))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var y = bounds.minY
        for subview in subviews {
            let size = subview.sizeThatFits(ProposedViewSize(width: bounds.width, height: nil))
            subview.place(at: CGPoint(x: bounds.minX, y: y), anchor: .topLeading,
                          proposal: ProposedViewSize(width: bounds.width, height: size.height))
            if size.height > 0 { y += size.height + spacing }
        }
    }
}
