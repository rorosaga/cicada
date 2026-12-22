import AppKit
import SwiftUI
import CicadaUI

/// G251 — the live presenter of the follow offer: the notch's own window (`NotchPanelHost`, never key, never taking
/// the keyboard), hosting `ChatFollowOfferPanelView`.
@MainActor
final class ChatFollowOfferPanelController: ChatFollowOfferPresenting {
    private let host = NotchPanelHost()

    func show(_ center: ChatFollowOfferCenter) {
        host.show { ChatFollowOfferPanelView(center: center, notch: $0) }
    }

    func hide() { host.hide() }

    /// The window on screen now (nil once it has shrunk back): the tests drive the real one.
    var window: NSWindow? { host.window }

    /// SwiftUI lays the new line out on the next turn; the window follows it, and once more when the spring settles.
    func refit() {
        DispatchQueue.main.async { [host] in host.refit() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { [host] in host.refit() }
    }
}

/// G251 — the offer itself, in the connect offer's frame (DESIGN_RULES §9 2026-11-03): the notch's shape growing on its
/// spring (only fading under Reduce Motion, DR-66), notch black with the notch's text ladder, the worm beside the
/// question. The question is the stored title and sentence, the answers the server's own options (Yes the one filled
/// capsule, the rest quieter by ink). The bar along the bottom edge is its patience (owner 2026-11-25); the pointer
/// resting on it holds it; a click elsewhere never closes it; after an answer the ring closes into a check, briefly.
struct ChatFollowOfferPanelView: View {
    let center: ChatFollowOfferCenter
    let notch: SaveWhyNotchModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static let width: CGFloat = SaveWhyPanelView.width

    var body: some View {
        if let state = center.state {
            let progress: CGFloat = reduceMotion || notch.grown ? 1 : 0
            let shape = SaveWhyNotchShape(progress: progress, collapsed: notch.collapsed)
            card(state)
                .padding(.top, notch.band)
                .padding(.horizontal, SaveWhyNotch.ear)
                .opacity(notch.grown ? 1 : 0)
                .background(CicadaTheme.Notch.surface)
                .overlay(alignment: .bottom) {
                    NotchCountdownBar(from: state.countdownFrom, length: ChatFollowOfferPolicy.timeout)
                        .padding(.horizontal, SaveWhyNotch.ear)
                        .opacity(notch.grown ? 1 : 0)
                }
                .clipShape(shape)
                .overlay {
                    shape.stroke(CicadaTheme.Notch.edge, lineWidth: 1)
                        .mask(LinearGradient(stops: [.init(color: .clear, location: 0),
                                                     .init(color: .black, location: 0.45)],
                                             startPoint: .top, endPoint: .bottom))
                        .opacity(notch.grown ? 1 : 0)
                }
                .animation(notch.grown ? CicadaMotion.notchGrow(reduceMotion: reduceMotion)
                                       : CicadaMotion.notchShrink(reduceMotion: reduceMotion), value: notch.grown)
                // The pointer resting on it holds it; leaving starts its patience again.
                .onHover { center.input(.hover($0)) }
                .accessibilityElement(children: .contain)
                .accessibilityLabel(state.item.title)
        }
    }

    private func card(_ state: ChatFollowOfferState) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
                ChatFollowAvatar(name: state.item.name, origin: state.item.origin, image: center.avatar,
                                 answered: Self.shows(.check, state))
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingXS) {
                        Text(Self.title(state))
                            .font(CicadaTheme.font(size: 13, weight: .semibold))
                            .foregroundStyle(CicadaTheme.Notch.textPrimary)
                            .lineLimit(2)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                        if state.hasButtons, !state.item.details.isEmpty { detailsButton(state) }
                    }
                    Text(Self.line(state))
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.Notch.textTertiary)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    if state.detailsOpen, state.hasButtons {
                        Text(state.item.details)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.Notch.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.top, CicadaTheme.scaled(2))
                    }
                }
            }
            answers(state)
                // Once answered the buttons have nothing left to do; they keep their place so the card does not jump.
                .opacity(state.hasButtons ? 1 : 0)
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.top, CicadaTheme.spacingSM)
        .padding(.bottom, CicadaTheme.spacingMD)
        .frame(width: Self.width, alignment: .leading)
        .allowsHitTesting(state.hasButtons)
    }

    /// The "?": what is behind the question (what is read, for how long, when it stops). Opening it holds the timer.
    private func detailsButton(_ state: ChatFollowOfferState) -> some View {
        Button { center.input(.details(!state.detailsOpen)) } label: {
            Image(systemName: state.detailsOpen ? "questionmark.circle.fill" : "questionmark.circle")
                .font(CicadaTheme.icon(.inline))
                .foregroundStyle(state.detailsOpen ? CicadaTheme.Notch.textSecondary : CicadaTheme.Notch.textTertiary)
                .frame(width: CicadaTheme.scaled(22), height: CicadaTheme.scaled(22))
                .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityLabel(Copy.ChatFollowAsk.detailsHelp)
    }

    /// What the card asks now. The question: Never and Not now, quiet, and the Follow, filled, last (Telegram's reads
    /// "Follow, they agreed"). Follow opens the lengths — Today, 1 week, 1 month, Always, Until… — one pill each, and
    /// "Until…" a day to step to; a long name may not fit one row, then the Follow is a row of its own above.
    @ViewBuilder
    private func answers(_ state: ChatFollowOfferState) -> some View {
        switch state.step {
        case .question: questionButtons(state)
        case .lengths: lengthButtons(state)
        case .date: dateButtons(state)
        }
    }

    private func questionButtons(_ state: ChatFollowOfferState) -> some View {
        let item = state.item
        let follow = pill(item.yesLabel, tone: CicadaTheme.Notch.textPrimary, filled: true) {
            if item.hasLengths { center.input(.step(.lengths)) } else { center.input(.answer("yes")) }
        }
        let others = item.immediate.filter { $0.key != "yes" }.reversed().map { other in
            pill(other.label, tone: other.key == "never" ? CicadaTheme.Notch.textTertiary : CicadaTheme.Notch.textSecondary,
                 filled: false) { center.input(.answer(other.key)) }
        }
        return ViewThatFits(in: .horizontal) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Spacer(minLength: 0)
                ForEach(Array(others.enumerated()), id: \.offset) { $0.element }
                follow
            }
            VStack(alignment: .trailing, spacing: CicadaTheme.scaled(2)) {
                follow
                HStack(spacing: CicadaTheme.spacingSM) {
                    Spacer(minLength: 0)
                    ForEach(Array(others.enumerated()), id: \.offset) { $0.element }
                }
            }
        }
    }

    private func lengthButtons(_ state: ChatFollowOfferState) -> some View {
        HStack(spacing: CicadaTheme.scaled(2)) {
            pill(Copy.ChatFollowAsk.back, tone: CicadaTheme.Notch.textTertiary, filled: false, compact: true) {
                center.input(.step(.question))
            }
            Spacer(minLength: 0)
            ForEach(state.item.lengths, id: \.self) { length in
                pill(length.label, tone: CicadaTheme.Notch.textPrimary, filled: false, compact: true) {
                    if length == .until {
                        center.input(.step(.date))
                    } else {
                        center.input(.answer(length.rawValue, until: length.endTime()))
                    }
                }
            }
        }
    }

    private func dateButtons(_ state: ChatFollowOfferState) -> some View {
        HStack(spacing: CicadaTheme.scaled(2)) {
            pill(Copy.ChatFollowAsk.back, tone: CicadaTheme.Notch.textTertiary, filled: false, compact: true) {
                center.input(.step(.lengths))
            }
            Spacer(minLength: 0)
            stepper("minus", Copy.ChatFollowAsk.earlierDay) { center.input(.moveDay(-1)) }
            Text(state.day.formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day()))
                .font(CicadaTheme.font(size: Self.answerFont, weight: .medium))
                .foregroundStyle(CicadaTheme.Notch.textPrimary)
                .monospacedDigit()
                .frame(minWidth: CicadaTheme.scaled(104))
            stepper("plus", Copy.ChatFollowAsk.laterDay) { center.input(.moveDay(1)) }
            pill(Copy.ChatFollowAsk.confirmUntil, tone: CicadaTheme.Notch.textPrimary, filled: true) {
                center.input(.answer("until", until: ChatFollowLength.until.endTime(picked: state.day)))
            }
        }
    }

    private func stepper(_ symbol: String, _ label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(CicadaTheme.icon(.inline))
                .foregroundStyle(CicadaTheme.Notch.textSecondary)
                .frame(width: CicadaTheme.scaled(30), height: CicadaTheme.scaled(30))
                .background(Circle().fill(CicadaTheme.Notch.chipSelected))
                .contentShape(Circle())
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityLabel(label)
    }

    static let answerFont = ConnectSuggestPanelView.answerFont

    enum Mark { case check, note }

    /// The ring and the check show once the answer has gone through.
    static func shows(_ mark: Mark, _ state: ChatFollowOfferState) -> Bool {
        switch mark {
        case .check: state.went == true
        case .note: state.went == false
        }
    }

    static func title(_ state: ChatFollowOfferState) -> String {
        switch state.went {
        case nil: state.chosen == nil ? state.item.title : Copy.ChatFollowAsk.working
        case true?: Copy.ChatFollowAsk.notedTitle
        case false?: Copy.ChatFollowAsk.failedTitle
        }
    }

    static func line(_ state: ChatFollowOfferState) -> String {
        switch state.went {
        case true?: return Copy.ChatFollowAsk.notedLine(state.chosen ?? "")
        case false?: return Copy.ChatFollowAsk.failedLine
        case nil:
            if state.chosen != nil { return "" }
            return state.step == .question ? state.item.question : Copy.ChatFollowAsk.followFor
        }
    }

    /// One answer: the row's size and the connect offer's look (Follow the notch's one filled capsule, the rest words,
    /// quieter by ink alone). `compact` is a length's pill, a little narrower so five fit a row.
    private func pill(_ title: String, tone: Color, filled: Bool, compact: Bool = false,
                      action: @escaping () -> Void) -> some View {
        let insets = ConnectSuggestPanelView.answerInsets
        let side = compact ? insets.leading * 0.6 : (filled ? insets.leading + 4 : insets.leading)
        return Button(action: action) {
            Text(title)
                .font(CicadaTheme.font(size: ConnectSuggestPanelView.answerFont, weight: filled ? .semibold : .medium))
                .foregroundStyle(tone)
                .lineLimit(1)
                .fixedSize()
                .padding(.vertical, CicadaTheme.scaled(insets.top))
                .padding(.horizontal, CicadaTheme.scaled(side))
                .background(Capsule().fill(filled ? CicadaTheme.Notch.chipSelected : Color.clear))
                .overlay(Capsule().strokeBorder(filled ? CicadaTheme.Notch.chipSelectedRing : Color.clear, lineWidth: 1))
                .contentShape(Capsule())
        }
        .buttonStyle(.cicadaPlain)
    }
}

/// G251 — who the question is about, as the notch draws it: the chat's or the person's picture when this Mac holds one,
/// else their initials on a plain disc (never a type glyph, owner 2026-10-28), with the chat service's own logo as a
/// badge in the corner (`SaveWhySourceMark.image`: the installed app's icon, else the bundled logo, else nothing). After
/// an answer the ring closes around it and a check shows (owner 2026-11-25). It reads no `Store`: the picture is given.
struct ChatFollowAvatar: View {
    let name: String
    let origin: String
    let image: NSImage?
    var answered = false

    static let points: CGFloat = 40
    static let badgePoints: CGFloat = 18

    var body: some View {
        let size = CicadaTheme.scaled(Self.points)
        ZStack(alignment: .bottomTrailing) {
            face(size)
                .frame(width: size, height: size)
                .clipShape(Circle())
                .overlay { if answered { ConnectedRing() } }
            // The check takes the badge's corner once the answer went through.
            if !answered {
                badge.offset(x: CicadaTheme.scaled(4), y: CicadaTheme.scaled(4))
            }
        }
        .padding(.trailing, CicadaTheme.scaled(4))
        .padding(.bottom, CicadaTheme.scaled(4))
        .accessibilityHidden(true)
    }

    @ViewBuilder
    private func face(_ size: CGFloat) -> some View {
        if let image {
            Image(nsImage: image).resizable().interpolation(.high).scaledToFill()
        } else {
            Text(Self.initials(name))
                .font(CicadaTheme.font(size: 15, weight: .medium))
                .foregroundStyle(CicadaTheme.Notch.textSecondary)
                .frame(width: size, height: size)
                .background(CicadaTheme.Notch.chipSelected)
        }
    }

    @ViewBuilder
    private var badge: some View {
        let mark = CicadaTheme.scaled(Self.badgePoints)
        if let logo = SaveWhySourceMark.image(for: origin, size: mark) {
            Image(nsImage: logo)
                .resizable().interpolation(.high).scaledToFit()
                .frame(width: mark, height: mark)
                .clipShape(CicadaTheme.shape(mark * 0.22))
                // A ring in the notch's own black, so the mark sits cut into the picture rather than on it.
                .overlay(CicadaTheme.shape(mark * 0.22).strokeBorder(CicadaTheme.Notch.surface, lineWidth: 1.5))
        }
    }

    /// The person's initials (`EntityPictureLayout`'s one rule), "?" never: an empty name draws nothing.
    static func initials(_ name: String) -> String {
        if case .initials(let text) = EntityPictureLayout.fallback(.person, name: name, chosenInitials: false) { return text }
        return ""
    }
}
