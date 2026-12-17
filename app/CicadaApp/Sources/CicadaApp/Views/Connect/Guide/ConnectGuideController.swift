import AppKit
import SwiftUI
import CicadaUI

/// The guide that walks the person through connecting a provider on its own page (owner 2026-12-02: "walk the user
/// through maybe with some onboarding assistant type like hoff, with windows and a cursor floating"). Its approach is
/// hoff-harness's (MIT, the owner's own): a second cursor that glides to the real control, a ring around it and a
/// bubble that says what to do. Built into Cicada, so nothing else need be installed.
///
/// It never clicks, types or takes focus: the cursor and the ring let every click through, and the bubble is a
/// non-activating panel with Next and Close. It reads the provider's page only while that page is in front, through
/// the Accessibility permission (`GuideTargetFinder`). Without it, or when a label has moved, the bubble alone sits at
/// the page's top corner with the same words. A later step found on the page moves the guide there by itself; the
/// guide steps back once the sign-in waits for its code (the Connect sheet stops it).
@MainActor @Observable
final class ConnectGuideController {
    static let shared = ConnectGuideController()

    private(set) var provider: ConnectProvider?
    private(set) var stepID: Int?
    private(set) var running = false
    /// What the guide is doing when it is not pointing, said in the sheet.
    private(set) var note: String?

    @ObservationIgnored private var loop: Task<Void, Never>?
    @ObservationIgnored private var steps: [ConnectGuideStep] = []
    @ObservationIgnored private var index = 0
    @ObservationIgnored private lazy var overlay = GuideOverlay(
        onNext: { [weak self] in self?.next() },
        onClose: { [weak self] in self?.stop() })

    /// How often the page is read while the guide runs, and for how long at most.
    static let readInterval: Duration = .milliseconds(700)
    static let maxRun: TimeInterval = 600

    func start(_ provider: ConnectProvider, afterOpening: Bool = false) {
        stop()
        let onPage = ConnectGuide.steps(for: provider).filter { $0.kind == .onPage }
        guard !onPage.isEmpty, !provider.hosts.isEmpty else { return }
        self.provider = provider
        steps = onPage
        index = 0
        stepID = onPage[0].id
        running = true
        note = nil
        loop = Task { [weak self] in await self?.run(waitForPage: afterOpening) }
    }

    func stop() {
        loop?.cancel()
        loop = nil
        if running { overlay.hide() }
        running = false
        provider = nil
        stepID = nil
        note = nil
    }

    func next() {
        guard running else { return }
        if index + 1 < steps.count {
            index += 1
            stepID = steps[index].id
        } else {
            stop()
        }
    }

    private func run(waitForPage: Bool) async {
        let until = Date().addingTimeInterval(Self.maxRun)
        if waitForPage { try? await Task.sleep(for: .seconds(1)) }
        while !Task.isCancelled, Date() < until, let provider {
            let hosts = provider.hosts + [GuideTargetFinder.verifyHost].compactMap { $0 }
            let total = steps.count
            if !GuideTargetFinder.allowed {
                note = nil
                overlay.say(step: steps[index], number: index + 1, of: total, provider: provider, near: nil)
            } else if let page = await Task.detached(operation: { GuideTargetFinder.read(hosts: hosts) }).value {
                guard !Task.isCancelled else { return }
                index = Self.furthest(steps: steps, from: index, nodes: page.nodes)
                stepID = steps[index].id
                let primary = NSScreen.screens.first?.frame.height ?? 0
                if let hit = GuideMatch.best(for: steps[index].targets, in: page.nodes) {
                    note = nil
                    overlay.point(at: GuideMatch.appKitFrame(hit.node.frame, primaryHeight: primary),
                                  step: steps[index], number: index + 1, of: total, provider: provider)
                } else {
                    note = Copy.ConnectApps.Guide.lookingFor
                    overlay.say(step: steps[index], number: index + 1, of: total, provider: provider,
                                near: GuideMatch.appKitFrame(page.window, primaryHeight: primary))
                }
            } else {
                // The provider's page is not in front (Cicada is, or another tab): out of the way until it is.
                note = nil
                overlay.hide()
            }
            try? await Task.sleep(for: Self.readInterval)
        }
        if !Task.isCancelled { stop() }
    }

    /// The step to show: the latest from `index` on whose most specific label is on the page (the person went ahead),
    /// else `index`. Never back: a label that is on every page (a plain "Add") cannot pull the guide back.
    nonisolated static func furthest(steps: [ConnectGuideStep], from index: Int, nodes: [GuideNode]) -> Int {
        guard index < steps.count else { return index }
        for i in stride(from: steps.count - 1, to: index, by: -1) {
            if let first = steps[i].targets.first, GuideMatch.best(for: [first], in: nodes) != nil { return i }
        }
        return index
    }
}

/// The three floating panels: a cursor and a ring that never take a click, and a bubble that takes only its own.
@MainActor
final class GuideOverlay {
    private let state = GuideBubbleState()
    private var cursor: NSPanel?
    private var ring: NSPanel?
    private var bubble: NSPanel?
    private let onNext: () -> Void
    private let onClose: () -> Void

    static let cursorSize = CGSize(width: 32, height: 32)
    static let bubbleWidth: CGFloat = 300

    init(onNext: @escaping () -> Void, onClose: @escaping () -> Void) {
        self.onNext = onNext
        self.onClose = onClose
    }

    private var reduceMotion: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }

    func point(at target: CGRect, step: ConnectGuideStep, number: Int, of total: Int, provider: ConnectProvider) {
        update(step: step, number: number, of: total, provider: provider)
        // The tip rests on the control's lower half, so the arrow leaves its words readable.
        let tip = CGPoint(x: target.minX + min(target.width * 0.7, max(target.width / 2, 28)), y: target.midY - target.height * 0.25)
        let cursorFrame = CGRect(x: tip.x - 3, y: tip.y - Self.cursorSize.height + 3,
                                 width: Self.cursorSize.width, height: Self.cursorSize.height)
        move(panel: cursorPanel(), to: cursorFrame)
        move(panel: ringPanel(), to: target.insetBy(dx: -5, dy: -5))
        placeBubble(beside: target)
    }

    /// The bubble alone, at the top right of the page's window (or of the screen), the cursor put away.
    func say(step: ConnectGuideStep, number: Int, of total: Int, provider: ConnectProvider, near window: CGRect?) {
        update(step: step, number: number, of: total, provider: provider)
        cursor?.orderOut(nil)
        ring?.orderOut(nil)
        let screen = NSScreen.main?.visibleFrame ?? .zero
        let area = window ?? screen
        placeBubble(below: CGPoint(x: area.maxX - Self.bubbleWidth - 24, y: area.maxY - 72))
    }

    func hide() {
        cursor?.orderOut(nil)
        ring?.orderOut(nil)
        bubble?.orderOut(nil)
    }

    private func update(step: ConnectGuideStep, number: Int, of total: Int, provider: ConnectProvider) {
        state.text = step.text
        state.progress = Copy.ConnectApps.Guide.step(number, of: total)
        state.app = provider.app
        state.isLast = number == total
    }

    /// To the right of the control, its top level with the control's, so it never covers the page's next button; below
    /// the control when the right has no room.
    private func placeBubble(beside target: CGRect) {
        let size = bubblePanel().contentView?.fittingSize ?? CGSize(width: Self.bubbleWidth, height: 120)
        let screen = NSScreen.screens.first(where: { $0.frame.intersects(target) })?.visibleFrame ?? NSScreen.main?.visibleFrame
        let right = CGPoint(x: target.maxX + 24, y: target.maxY + 8)
        if let screen, right.x + size.width <= screen.maxX - 8 {
            placeBubble(below: right)
        } else {
            placeBubble(below: CGPoint(x: target.minX, y: target.minY - 16))
        }
    }

    private func placeBubble(below point: CGPoint) {
        let panel = bubblePanel()
        let size = panel.contentView?.fittingSize ?? CGSize(width: Self.bubbleWidth, height: 120)
        var frame = CGRect(x: point.x, y: point.y - size.height, width: size.width, height: size.height)
        if let screen = NSScreen.screens.first(where: { $0.frame.contains(point) })?.visibleFrame ?? NSScreen.main?.visibleFrame {
            frame.origin.x = min(max(frame.minX, screen.minX + 8), screen.maxX - frame.width - 8)
            frame.origin.y = min(max(frame.minY, screen.minY + 8), screen.maxY - frame.height - 8)
        }
        move(panel: panel, to: frame)
    }

    private func move(panel: NSPanel, to frame: CGRect) {
        let wasVisible = panel.isVisible
        if !wasVisible || reduceMotion {
            panel.setFrame(frame, display: true)
        } else {
            NSAnimationContext.runAnimationGroup { context in
                context.duration = CicadaMotion.guideGlideDuration
                context.timingFunction = CAMediaTimingFunction(controlPoints: 0.23, 1, 0.32, 1)
                panel.animator().setFrame(frame, display: true)
            }
        }
        if !wasVisible { AppScreen.orderFront(panel) }
    }

    private func makePanel(clickThrough: Bool, content: some View) -> NSPanel {
        let panel = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered,
                            defer: true)
        panel.isFloatingPanel = true
        panel.level = .floating
        panel.backgroundColor = .clear
        panel.isOpaque = false
        panel.hasShadow = false
        panel.hidesOnDeactivate = false
        panel.becomesKeyOnlyIfNeeded = true
        panel.ignoresMouseEvents = clickThrough
        panel.isReleasedWhenClosed = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .transient, .ignoresCycle]
        panel.contentView = NSHostingView(rootView: content)
        return panel
    }

    private func cursorPanel() -> NSPanel {
        if let cursor { return cursor }
        let made = makePanel(clickThrough: true, content: GuideCursor())
        cursor = made
        return made
    }

    private func ringPanel() -> NSPanel {
        if let ring { return ring }
        let made = makePanel(clickThrough: true, content: GuideRing())
        ring = made
        return made
    }

    private func bubblePanel() -> NSPanel {
        if let bubble { return bubble }
        let made = makePanel(clickThrough: false,
                             content: GuideBubble(state: state, onNext: onNext, onClose: onClose)
                                 .frame(width: Self.bubbleWidth))
        bubble = made
        return made
    }
}

@MainActor @Observable
final class GuideBubbleState {
    var text = ""
    var progress = ""
    var app: RemoteApp = .other
    var isLast = false
}

/// The bubble: which step, what to do, Next and Close. A floating surface (DR-10), both appearances.
struct GuideBubble: View {
    let state: GuideBubbleState
    let onNext: () -> Void
    let onClose: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.spacingSM) {
                OriginMark(origin: OriginIconography.cicada, size: CicadaTheme.scaled(16))
                Text(state.progress)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                Spacer(minLength: 0)
                IconButton(systemName: "xmark", help: Copy.ConnectApps.Guide.close,
                           accessibilityLabel: Copy.ConnectApps.Guide.close, action: onClose)
            }
            Text(state.text)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
            if !state.isLast {
                HStack {
                    Spacer()
                    NeutralButton(title: Copy.ConnectApps.Guide.next, size: .compact, action: onNext)
                }
            }
        }
        .padding(CicadaTheme.spacingMD)
        .floatingSurface(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .padding(CicadaTheme.spacingSM)
    }
}

/// The second cursor: an arrow in the accent with a white edge, so it reads on any page without a shadow (DR-10).
struct GuideCursor: View {
    var body: some View {
        GuideArrow()
            .fill(CicadaTheme.accent)
            .overlay(GuideArrow().stroke(CicadaTheme.onAccent, lineWidth: 1.5))
            .frame(width: GuideOverlay.cursorSize.width * 0.62, height: GuideOverlay.cursorSize.height * 0.86)
            .padding(2)
            .frame(width: GuideOverlay.cursorSize.width, height: GuideOverlay.cursorSize.height, alignment: .topLeading)
            .accessibilityHidden(true)
    }
}

/// The classic pointer's outline, tip at the top left.
struct GuideArrow: Shape {
    func path(in r: CGRect) -> Path {
        var p = Path()
        p.move(to: CGPoint(x: r.minX, y: r.minY))
        p.addLine(to: CGPoint(x: r.minX, y: r.maxY * 0.82))
        p.addLine(to: CGPoint(x: r.minX + r.width * 0.28, y: r.maxY * 0.62))
        p.addLine(to: CGPoint(x: r.minX + r.width * 0.5, y: r.maxY))
        p.addLine(to: CGPoint(x: r.minX + r.width * 0.68, y: r.maxY * 0.92))
        p.addLine(to: CGPoint(x: r.minX + r.width * 0.46, y: r.maxY * 0.56))
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY * 0.56))
        p.closeSubpath()
        return p
    }
}

/// The ring around the control the bubble names.
struct GuideRing: View {
    var body: some View {
        CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
            .strokeBorder(CicadaTheme.accent.opacity(0.85), lineWidth: 2)
            .accessibilityHidden(true)
    }
}
