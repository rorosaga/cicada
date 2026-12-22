import AppKit
import SwiftUI
import CicadaUI

/// A panel that never activates the app: it floats over the browser (full screen included) and takes the keyboard
/// only once the person clicks into it — then Esc closes it.
///
/// G191 live: "only once the person clicks into it" is enforced here, not hoped for. `canBecomeKey` is false until a
/// mouse-down lands in this panel, so no app activation, window cycling or stray key can make it key and type into
/// it or press a chip (the measured "Something else…" that opened by itself).
final class SaveWhyNSPanel: NSPanel {
    var onEscape: (() -> Void)?
    /// Whether the person has clicked inside this panel since it showed.
    private(set) var clickedInside = false

    override var canBecomeKey: Bool { clickedInside }

    /// The person asked for this panel to type in it (a link they pressed, a Settings button): it takes the keyboard
    /// as a click inside would. Never for a panel that shows by itself.
    func takeKeyboard() {
        clickedInside = true
        makeKey()
    }

    /// 2026-10-19 — a click inside is about to take the keyboard (AppKit makes a clicked panel key): the controller
    /// remembers which app had it first, to give it back.
    var onTakingKey: (() -> Void)?

    /// G191 v7 — the card's height from the window's top: the window is taller than the card (it never resizes while
    /// the field grows), and the band below the card is clear. 0 until the view has laid out.
    var cardHeight: CGFloat = 0
    /// A click in that clear band: leaving, as a click anywhere else is. (macOS usually passes a click on a fully
    /// transparent pixel to the window beneath; when it does not, this keeps the band from swallowing it silently.)
    var onClickBelowCard: (() -> Void)?
    /// Owner 2026-11-25 — a click anywhere on the card: the person is in the panel, so no timer runs.
    var onClickInside: (() -> Void)?

    override func sendEvent(_ event: NSEvent) {
        if Self.isPersonsClick(event.type) {
            if Self.isBelowCard(event.locationInWindow, windowHeight: frame.height, cardHeight: cardHeight) {
                onClickBelowCard?()
                return
            }
            clickedInside = true
            if !isKeyWindow { onTakingKey?() }
            onClickInside?()
        }
        super.sendEvent(event)
    }

    /// Whether a point (window coordinates, origin bottom-left) lies in the clear band under the card.
    static func isBelowCard(_ point: CGPoint, windowHeight: CGFloat, cardHeight: CGFloat) -> Bool {
        cardHeight > 0 && point.y < windowHeight - cardHeight - 1
    }

    static func isPersonsClick(_ type: NSEvent.EventType) -> Bool {
        type == .leftMouseDown || type == .rightMouseDown || type == .otherMouseDown
    }
    override var canBecomeMain: Bool { false }
    override func cancelOperation(_ sender: Any?) { onEscape?() }
    /// AppKit keeps windows under the menu bar; this one is the notch growing, so its top is the screen's edge.
    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect { frameRect }
}

/// G191 v2 — what the controller and the view share: whether the shape is grown, and the notch it grows from.
@MainActor
@Observable
final class SaveWhyNotchModel {
    var grown = false
    var collapsed = SaveWhyNotch.collapsed(notch: nil)
    var band = SaveWhyNotch.fallbackMenuBar
}

/// G191 — the live presenter: one `NSPanel` hosting `SaveWhyPanelView`, shown with `orderFrontRegardless` (never
/// `makeKey`), so the browser keeps focus and keyboard until the person clicks the panel's field. The window sits over the
/// menu bar with its top on the screen's top edge (`SaveWhyNotch.frame`); the view grows the notch's shape inside it.
@MainActor
final class SaveWhyPanelController: SaveWhyPresenting {
    private var panel: SaveWhyNSPanel?
    private var monitors: [Any] = []
    private let focus = SaveWhyFocus()
    /// One per showing, so a panel still shrinking away never re-grows with the next.
    private var notch = SaveWhyNotchModel()
    /// Where the open panel was placed, so a resize keeps its top on the screen's edge under the same notch.
    private var placedOn: (screen: CGRect, notch: CGRect?)?
    /// The open panel — for tests (losing the keyboard to another app's window never closes it).
    var window: SaveWhyNSPanel? { panel }
    /// The app that held the keyboard when the person clicked into the field (the browser), to hand it back on close.
    private(set) var returnTo: pid_t?
    /// The frontmost app other than Cicada (the browser: the panel never activates Cicada). Injected in tests.
    var frontmostPID: () -> pid_t? = {
        guard let app = NSWorkspace.shared.frontmostApplication,
              app.processIdentifier != ProcessInfo.processInfo.processIdentifier else { return nil }
        return app.processIdentifier
    }
    /// Gives the keyboard back to that app's own key window. Cicada is not the active app (the panel is
    /// non-activating), so it yields first, as macOS 14's cooperative activation asks. Injected in tests.
    var giveBack: (pid_t) -> Void = { pid in
        guard let app = NSRunningApplication(processIdentifier: pid) else { return }
        NSApp.yieldActivation(to: app)
        app.activate(from: .current, options: [])
    }

    private var reduceMotion: Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }

    /// Above the menu bar and its status items (the panel covers the bar around the notch while it shows), below
    /// menus, so an open menu still draws over it.
    static let level = NSWindow.Level(rawValue: NSWindow.Level.mainMenu.rawValue + 3)

    func show(_ center: SaveWhyCenter) {
        hideNow()
        let panel = SaveWhyNSPanel(contentRect: .zero, styleMask: [.nonactivatingPanel, .borderless],
                                   backing: .buffered, defer: false)
        panel.isFloatingPanel = true
        panel.level = Self.level
        panel.hidesOnDeactivate = false
        panel.becomesKeyOnlyIfNeeded = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false   // depth is a ring, not a shadow (direction D)
        // Notch-black in both appearances: AppKit's own controls (the text field) draw dark on it too.
        panel.appearance = NSAppearance(named: .darkAqua)
        panel.onEscape = { [weak center] in center?.send(.escape) }
        panel.onTakingKey = { [weak self] in
            guard let self else { return }
            self.returnTo = self.frontmostPID() ?? self.returnTo
        }
        panel.onClickInside = { [weak center] in center?.input(.touch) }
        panel.onClickBelowCard = { [weak center] in
            let primary = NSScreen.screens.first?.frame.height ?? 0
            center?.click(at: BookmarkBubblePolicy.windowListPoint(NSEvent.mouseLocation, primaryHeight: primary))
        }

        // G191 live: the screen the bookmark was made on — the browser's front window, else the front app's — and
        // `NSScreen.main` only when neither is known (`SaveWhyScreen`). The notch is that screen's own.
        let screen = SaveWhyScreen.live(channel: center.state?.channel)
        let screenFrame = screen?.frame ?? CGRect(x: 0, y: 0, width: 1440, height: 900)
        let visible = screen?.visibleFrame ?? CGRect(x: 0, y: 0, width: 1440, height: 876)
        let notchRect = SaveWhyNotch.notchRect(screen: screenFrame, topLeft: screen?.auxiliaryTopLeftArea,
                                               topRight: screen?.auxiliaryTopRightArea,
                                               topInset: screen?.safeAreaInsets.top ?? 0)
        let notch = SaveWhyNotchModel()
        self.notch = notch
        notch.collapsed = SaveWhyNotch.collapsed(notch: notchRect)
        notch.band = SaveWhyNotch.band(screen: screenFrame, visible: visible, notch: notchRect)
        placedOn = (screenFrame, notchRect)

        let host = NSHostingView(rootView: SaveWhyPanelView(center: center, focus: focus, notch: notch,
                                                            onFieldClick: { [weak self, weak center] in
            center?.input(.engage)
            self?.focusText()
        }, clickedInside: { [weak panel] in panel?.clickedInside == true },
           onCardHeight: { [weak panel] height in panel?.cardHeight = height }))
        panel.contentView = host
        // G191 v7: the window is as tall as the card can grow (the field at its cap, two rows of suggestions), clear
        // below the card, so it never resizes while the person writes; the card's own shape grows inside it.
        var size = host.fittingSize
        size.height += SaveWhyField.growthReserve
        panel.setFrame(SaveWhyNotch.frame(screen: screenFrame, notch: notchRect, size: size), display: false)
        AppScreen.orderFront(panel)
        self.panel = panel
        // Next turn of the run loop, so the view has drawn the shape at rest and the spring has a start to leave.
        DispatchQueue.main.async { [notch] in notch.grown = true }
        // A click anywhere else — another app (global) or another of Cicada's windows (local) — is the person leaving
        // (it never closes the panel at once, owner 2026-11-25: `SaveWhyPanelState`); a click inside Chrome's own
        // bookmark bubble is not (2026-10-19: the person is working there), unless it closed it. Nothing else is:
        // losing the keyboard to another app's window (a dictation tool's overlay) changes nothing.
        if let global = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown], handler: {
            [weak center] _ in
            let location = NSEvent.mouseLocation
            let primary = NSScreen.screens.first?.frame.height ?? 0
            Task { @MainActor in
                center?.click(at: BookmarkBubblePolicy.windowListPoint(location, primaryHeight: primary))
            }
        }) { monitors.append(global) }
        if let local = NSEvent.addLocalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown], handler: {
            [weak center, weak panel] event in
            if event.window !== panel { Task { @MainActor in center?.input(.clickOutside) } }
            return event
        }) { monitors.append(local) }
    }

    func hide() { hide(returnFocus: false) }

    /// Close. 2026-10-19: when the panel held the keyboard (the person clicked into the field) and they did not leave
    /// by clicking somewhere else, the keyboard goes back to the browser's window at once — not to another of Cicada's
    /// windows, and not left nowhere while the shape shrinks.
    func hide(returnFocus: Bool) {
        guard let panel else { return }
        let held = panel.isKeyWindow
        if held, returnFocus, let returnTo { giveBack(returnTo) }
        returnTo = nil
        removeMonitors()
        self.panel = nil
        // Back into the notch, then gone.
        notch.grown = false
        DispatchQueue.main.asyncAfter(deadline: .now() + CicadaMotion.notchShrinkLength(reduceMotion: reduceMotion)) {
            panel.orderOut(nil)
        }
    }

    /// A click in the field (G191 v3: the field is always there, so the window never resizes for it): the panel takes
    /// the keyboard — it may, the click was inside it — and the field the focus.
    ///
    /// 2026-10-19 (owner: dictation "went away" / landed elsewhere): the panel becomes the **key window** while Cicada
    /// stays inactive — a non-activating panel that may become key once clicked — so the browser stays the active app,
    /// no other Cicada window comes forward, and typed or dictated text (a keystroke, a paste, or an inserter that asks
    /// Accessibility for the focused element) lands in the field. The app it took the keyboard from is remembered and
    /// gets it back on Save, Return or Esc (`hide(returnFocus:)`).
    func focusText() {
        guard let panel, panel.clickedInside else { return }
        if !panel.isKeyWindow { returnTo = frontmostPID() ?? returnTo }
        panel.makeKey()
        focus.request()
    }

    private func hideNow() {
        returnTo = nil
        removeMonitors()
        panel?.orderOut(nil)
        panel = nil
    }

    private func removeMonitors() {
        monitors.forEach(NSEvent.removeMonitor)
        monitors.removeAll()
    }
}

/// Asks the text field for focus from AppKit (the field exists only once "Something else…" is tapped).
@MainActor
@Observable
final class SaveWhyFocus {
    private(set) var ticket = 0
    func request() { ticket &+= 1 }
}

/// G191 — the panel itself: the bookworm, the question, the page it is about, the reasons as toggles, the words and
/// Save. v2 (owner 2026-10-14): the notch growing — notch-black in both appearances, the top band empty for the notch,
/// one hairline sheen on the grown edge, a ring-free outline (DESIGN_RULES §9, 2026-10-14). v3 (owner 2026-10-15):
/// any number of reasons, drawn as toggles; the field always there; Save or Return confirms; and nothing in it
/// changes size as it fills — the field, the footer and every chip's check slot are there from the first frame, so
/// the shape grows once and never jumps.
struct SaveWhyPanelView: View {
    let center: SaveWhyCenter
    let focus: SaveWhyFocus
    let notch: SaveWhyNotchModel
    /// A click in the field: make the panel key so the words go there.
    var onFieldClick: () -> Void = {}
    /// Whether the person has clicked inside the panel. Found 2026-11-26 on the installed app: the field takes
    /// SwiftUI's focus by itself as soon as the panel is on screen, with no click and without the panel being key,
    /// and that was sent as the person clicking into it — so the untouched question's timer stopped at once, its bar
    /// never drew, and the panel never left on its own. Focus counts as being in the field only after a real click.
    var clickedInside: () -> Bool = { true }
    /// G191 v7 — the card's laid-out height, so the window knows where its clear band starts.
    var onCardHeight: (CGFloat) -> Void = { _ in }
    @FocusState private var textFocused: Bool
    @State private var draft = ""
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// Wide enough for the four reasons on one line at 1× (owner 2026-10-19: "The four options could all fit on a
    /// single line"); a larger text size wraps them (`SaveWhyChipRows`).
    static let width: CGFloat = 468
    /// The card's inner width: what the chips have.
    static var contentWidth: CGFloat { width - 2 * CicadaTheme.spacingMD }
    /// The bookworm's room-art size (64 × 48 at 1×, the sheet's own frame timings).
    static let mascotPoints: CGFloat = 48
    /// The small head's size in a notch panel: the 18 × 18 sprite at 2×.
    static let headPoints: CGFloat = 36

    /// Top-aligned in a window taller than the card (`SaveWhyField.growthReserve`), so the card grows downward.
    var body: some View {
        panel.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
    }

    @ViewBuilder private var panel: some View {
        if let state = center.state {
            // Under Reduce Motion the shape is drawn grown and only fades (DR-66); otherwise it grows and shrinks.
            let progress: CGFloat = reduceMotion || notch.grown ? 1 : 0
            let shape = SaveWhyNotchShape(progress: progress, collapsed: notch.collapsed)
            card(state)
                .padding(.top, notch.band)
                .padding(.horizontal, SaveWhyNotch.ear)
                .opacity(notch.grown ? 1 : 0)
                .background(CicadaTheme.Notch.surface)
                // The untouched question's patience, drawn: it leaves when the bar has filled (owner 2026-11-25). Under
                // the card's own clip, so the bar follows the notch's sides and its rounded bottom corners.
                .overlay(alignment: .bottom) {
                    NotchCountdownBar(from: center.countdown?.from, length: center.countdown?.length ?? 0)
                        .padding(.horizontal, SaveWhyNotch.ear)
                        .opacity(notch.grown ? 1 : 0)
                }
                .clipShape(shape)
                .overlay {
                    // The sheen: a hairline on the grown edge, faded out across the band so the screen's top edge
                    // never shows a line.
                    shape.stroke(CicadaTheme.Notch.edge, lineWidth: 1)
                        .mask(LinearGradient(stops: [.init(color: .clear, location: 0),
                                                     .init(color: .black, location: 0.45)],
                                             startPoint: .top, endPoint: .bottom))
                        .opacity(notch.grown ? 1 : 0)
                }
                .animation(notch.grown ? CicadaMotion.notchGrow(reduceMotion: reduceMotion)
                                       : CicadaMotion.notchShrink(reduceMotion: reduceMotion), value: notch.grown)
                // G191 v7: the card — and the notch's shape with it — grows with the field and makes room for the
                // suggestions; both in one frame under Reduce Motion (height is movement, DR-66).
                // The field sizes itself to its own laid-out words (owner 2026-11-23: "still has some weird cutoff");
                // what changes its height is what is written, so the growth eases on that.
                .animation(CicadaMotion.fieldGrow(reduceMotion: reduceMotion), value: draft)
                .animation(CicadaMotion.suggestGrow(reduceMotion: reduceMotion), value: center.suggestions)
                .animation(CicadaMotion.suggestGrow(reduceMotion: reduceMotion), value: state.showsTaste)
                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { onCardHeight($0) }
                .onChange(of: focus.ticket) { _, _ in textFocused = true }
                // In the field however it got there once they clicked the panel (a tab from a chip, the field's own
                // click): the person is about to write or dictate — no timer closes it. Focus the field took by itself
                // when the panel showed is nobody's act.
                .onChange(of: textFocused) { _, focused in if focused, clickedInside() { center.input(.engage) } }
                .accessibilityElement(children: .contain)
                .accessibilityLabel(Copy.SaveWhy.question)
        }
    }

    private func card(_ state: SaveWhyPanelState) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            header(state)
            reasons(state)
            words(state)
            HStack {
                Text(Copy.SaveWhy.hint(pending: state.isPending, chosen: !state.selection.isEmpty,
                                       editing: state.isEditing, noBookmark: center.noBookmark))
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.Notch.textTertiary)
                    .lineLimit(1)
                Spacer()
                // Kept in place while pending (no site to name yet), so the footer never moves when the link arrives.
                Button(Copy.SaveWhy.dontAsk) { center.input(.dontAskForSite) }
                    .buttonStyle(.cicadaPlain)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.Notch.textSecondary)
                    .opacity(state.isPending ? 0 : 1)
                    .disabled(state.isPending)
                    .accessibilityHidden(state.isPending)
            }
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.top, CicadaTheme.spacingSM)
        .padding(.bottom, CicadaTheme.spacingMD)
        .frame(width: Self.width, alignment: .leading)
    }

    /// The four reasons on one line (owner 2026-10-19), wrapping into balanced rows only when a larger text size
    /// leaves no room (`SaveWhyChipRows`). No project chips: the field is the "something else". G191 v7: under them,
    /// once the link is known, a few reasons from the bank suggested for it (`SaveWhySuggest`) — the card makes room
    /// and they fade in; the fixed row never moves.
    private func reasons(_ state: SaveWhyPanelState) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
            SaveWhyReasonChips(reasons: center.options.reasons, isSelected: { state.isSelected(reason: $0) }) {
                center.input(.tapReason($0))
            }
            if !center.suggestions.isEmpty {
                SaveWhySuggestedChips(reasons: center.suggestions, isSelected: { state.isSelected(reason: $0) }) {
                    center.input(.tapReason($0))
                }
            }
            // 2026-12-05 — the taste ladder: three optional rows, part of the reason, fading in on a design save or
            // once The design is tapped.
            if state.showsTaste, center.tasteChips.values.contains(where: { !$0.isEmpty }) {
                SaveWhyTasteRows(chips: center.tasteChips, isSelected: { state.isSelected(taste: $0, $1) }) {
                    center.input(.tapTaste($0, $1))
                }
            }
        }
    }

    /// The field and Save, always there: a few words of the person's own, Return or Save to confirm. G191 v7: the field
    /// grows a line at a time as the words wrap or break (⌥⏎, the Mac's line break in a field) up to
    /// `SaveWhyField.maxLines`, then scrolls inside; it eases (`CicadaMotion.fieldGrow`), in one frame under Reduce
    /// Motion. Its height is the field's own (`lineLimit` + `fixedSize`), never predicted beside it: a prediction
    /// measured the words apart from AppKit's own layout and clipped what it under-counted (2026-11-23, twice). The
    /// words are stored as they always were — whitespace folded to single spaces.
    private func words(_ state: SaveWhyPanelState) -> some View {
        let lineHeight = SaveWhyField.lineHeight()
        let corner = (lineHeight + 2 * CicadaTheme.scaled(SaveWhyField.verticalInset)) / 2
        let outline = CicadaTheme.shape(corner)
        return HStack(alignment: .bottom, spacing: CicadaTheme.spacingSM) {
            TextField(Copy.SaveWhy.placeholder, text: $draft, axis: .vertical)
                .lineLimit(1...SaveWhyField.maxLines)
                .textFieldStyle(.plain)
                .font(SaveWhyField.swiftUIFont)
                .foregroundStyle(CicadaTheme.Notch.textPrimary)
                .focused($textFocused)
                .fixedSize(horizontal: false, vertical: true)
                // Past five lines the field scrolls inside itself, but AppKit still draws the next line's top below
                // the fifth: clipped to the field's own frame, so no text ever shows in the padding or past the
                // outline (owner 2026-12-02: long text "overflows").
                .clipped()
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .padding(.horizontal, CicadaTheme.scaled(SaveWhyField.horizontalInset))
                .padding(.vertical, CicadaTheme.scaled(SaveWhyField.verticalInset))
                // The bright ring says the person is in the field: not the focus the field takes by itself.
                .background(outline.strokeBorder(textFocused && state.inField ? CicadaTheme.Notch.chipSelectedRing
                                                                               : CicadaTheme.Notch.chipRing, lineWidth: 1))
                .contentShape(outline)
                .simultaneousGesture(TapGesture().onEnded { onFieldClick() })
                .onChange(of: draft) { _, text in center.send(.draftChanged(text)) }
                // The panel's own words into the field: an answer filled in on a saved page (`adopt`), which arrives
                // after the panel shows, and the cap (`maxText`). Before G191 v7 the field never showed them.
                .onAppear { draft = state.draft }
                .onChange(of: state.draft) { _, words in if words != draft { draft = words } }
                .onSubmit { center.input(.submit) }
                .accessibilityLabel(Copy.SaveWhy.wordsLabel)
            Button(Copy.SaveWhy.save) { center.input(.submit) }
                .buttonStyle(.cicadaPlain)
                .font(CicadaTheme.font(size: 12, weight: .semibold))
                .foregroundStyle(state.selection.isEmpty ? CicadaTheme.Notch.textTertiary
                                                         : CicadaTheme.Notch.textPrimary)
                .padding(.horizontal, CicadaTheme.scaled(12))
                .padding(.vertical, CicadaTheme.scaled(6))
                .background(Capsule().fill(state.selection.isEmpty ? Color.clear : CicadaTheme.Notch.chipSelected))
                .overlay(Capsule().strokeBorder(CicadaTheme.Notch.chipRing, lineWidth: 1))
                .disabled(state.selection.isEmpty)
        }
    }

    private func header(_ state: SaveWhyPanelState) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingSM) {
            // The mascot, curious (its "?" beat), on the sheet's own clock; decorative, the question says it all.
            // Owner 2026-11-23 (a trial, pending their look): the worm's small head, asking, in every notch panel. The
            // room worm's "?" is drawn in dark ink for a light wall, so on the notch's black only its light pixels
            // showed ("some weird white pixels"); the head is the menu bar's own sprite, made for a dark bar.
            WormFace(mood: .asking, size: Self.headPoints)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(Copy.SaveWhy.question)
                    .font(CicadaTheme.font(size: 13, weight: .semibold))
                    .foregroundStyle(CicadaTheme.Notch.textPrimary)
                HStack(alignment: .center, spacing: CicadaTheme.scaled(5)) {
                    // Where the save was noticed (owner 2026-11-23: "a small logo of the app that is being read, so
                    // there is some sort of confirmation"): the source's own mark (DR-52), before what was saved.
                    SaveWhySourceMark(origin: SavedBookmarkLookup.origin(forChannel: state.channel))
                    Text(state.item.map { Copy.SaveWhy.subject(title: $0.title, host: $0.host,
                                                               resave: $0.resave == true, saved: state.isEditing) }
                         ?? Copy.SaveWhy.pendingSubject(browser: BrowserInventory.spec(forBookmarksChannel: state.channel)?
                                                        .name))
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.Notch.textSecondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
            }
        }
    }
}

/// The mark of the source a save was noticed in, beside the notch's subject line: Chrome for a Chrome bookmark, and
/// each later source (X, Instagram, …) its own, keyed by the same origin its saves are stored under. `OriginMark`'s
/// precedence without its SF Symbol rung — the installed app's icon, else the bundled mark, else nothing: a stand-in
/// glyph would confirm nothing. Reads no `Store` (the notch's hosting view carries none), so it loads the mark itself.
struct SaveWhySourceMark: View {
    let origin: String
    /// The caption line's own height at 1×, so the header is no taller with the mark than without.
    static let points: CGFloat = 14

    /// Which mark a source draws: its installed app's icon, else its bundled logo.
    enum Rung: Equatable {
        case app(bundleId: String)
        case bundled(name: String)
    }

    /// The rung for `origin`, or nil when this source has no real mark on this Mac. Pure: the two lookups are passed
    /// in, so the precedence is tested without Launch Services or a resource bundle.
    static func rung(for origin: String, appInstalled: (String) -> Bool, bundled: (String) -> Bool) -> Rung? {
        guard !origin.isEmpty else { return nil }
        if let bundleId = OriginIconography.appBundleId(for: origin), appInstalled(bundleId) {
            return .app(bundleId: bundleId)
        }
        if let name = OriginIconography.logoName(for: origin), bundled(name) { return .bundled(name: name) }
        return nil
    }

    /// The mark to draw, or nil when this source has no real one on this Mac.
    @MainActor
    static func image(for origin: String, size: CGFloat) -> NSImage? {
        switch rung(for: origin, appInstalled: { InstalledAppIcon.image(bundleId: $0, size: size) != nil },
                    bundled: LogoImage.exists(name:)) {
        case let .app(bundleId)?: InstalledAppIcon.image(bundleId: bundleId, size: size)
        case let .bundled(name)?: LogoImage.bundledImageNow(for: name)
        case nil: nil
        }
    }

    var body: some View {
        let size = CicadaTheme.scaled(Self.points)
        if let image = Self.image(for: origin, size: size) {
            Image(nsImage: image)
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(width: size, height: size)
                .clipShape(CicadaTheme.shape(size * 0.22))
                .accessibilityLabel(OriginIconography.label(for: origin))
        }
    }
}

/// The reasons as toggles: a check slot that is filled or empty (always there, so a tap never moves the row), one
/// weight for both states (a bolder label would widen the chip and reflow the row). On one line at 1× (owner
/// 2026-10-19); `SaveWhyChipRows` wraps them into balanced rows when a larger text size leaves no room (DR-70).
struct SaveWhyReasonChips: View {
    /// The notch's dark panel, or a window surface (the drop card, owner 2026-12-05): one chip, two sets of neutrals.
    enum Palette {
        case notch, window
        var on: Color { self == .notch ? CicadaTheme.Notch.textPrimary : CicadaTheme.textPrimary }
        var off: Color { self == .notch ? CicadaTheme.Notch.textTertiary : CicadaTheme.textTertiary }
        var fill: Color { self == .notch ? CicadaTheme.Notch.chipSelected : CicadaTheme.bgSelected }
        var ring: Color { self == .notch ? CicadaTheme.Notch.chipRing : CicadaTheme.ring(.resting) }
        var selectedRing: Color { self == .notch ? CicadaTheme.Notch.chipSelectedRing : CicadaTheme.ring(.strong) }
    }

    let reasons: [SavedWhyOptions.Reason]
    let isSelected: (String) -> Bool
    let onTap: (String) -> Void
    var palette: Palette = .notch
    /// 2026-12-05 — a taste row: one line, never wrapped (`SaveWhyTasteRows` drops what does not fit).
    var oneLine = false

    var body: some View {
        if oneLine {
            HStack(spacing: CicadaTheme.scaled(6)) {
                ForEach(reasons) { reason in
                    chip(reason.label, selected: isSelected(reason.key)) { onTap(reason.key) }
                }
            }
            .fixedSize()
        } else {
            SaveWhyChipRows(spacing: CicadaTheme.scaled(6), lineSpacing: CicadaTheme.scaled(6)) {
                ForEach(reasons) { reason in
                    chip(reason.label, selected: isSelected(reason.key)) { onTap(reason.key) }
                }
            }
        }
    }

    private func chip(_ title: String, selected: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: CicadaTheme.scaled(3)) {
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .font(CicadaTheme.font(size: 11))
                    .foregroundStyle(selected ? palette.on : palette.off)
                Text(title)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(palette.on)
                    .lineLimit(1)
                    .fixedSize()
            }
            .padding(.leading, CicadaTheme.scaled(5))
            .padding(.trailing, CicadaTheme.scaled(6))
            .padding(.vertical, CicadaTheme.scaled(5))
            .background(Capsule().fill(selected ? palette.fill : Color.clear))
            .overlay(Capsule().strokeBorder(selected ? palette.selectedRing : palette.ring, lineWidth: 1))
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityAddTraits(selected ? [.isSelected, .isToggle] : [.isToggle])
    }
}

/// G191 v7 — the reasons suggested for this link, drawn exactly as the fixed ones (the same toggle, so a suggested
/// reason reads as one more choice, not a different kind of thing), fading in once as they arrive; the card's room for
/// them eases separately (`CicadaMotion.suggestGrow`). Under Reduce Motion only the fade remains (DR-66).
struct SaveWhySuggestedChips: View {
    let reasons: [SavedWhyOptions.Reason]
    let isSelected: (String) -> Bool
    let onTap: (String) -> Void
    @State private var shown = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        SaveWhyReasonChips(reasons: reasons, isSelected: isSelected, onTap: onTap)
            .opacity(shown ? 1 : 0)
            .onAppear { withAnimation(CicadaMotion.suggestFade(reduceMotion: reduceMotion)) { shown = true } }
            .accessibilityElement(children: .contain)
            .accessibilityLabel(Copy.SaveWhy.suggestedLabel)
    }
}

/// 2026-12-05 — the taste ladder's rows under the reasons: Feels, Feels like and Ingredients, each label in a fixed
/// left column (11 pt, sentence case, DR-16) and its chips on one line, as many of `SaveWhyTaste.notchChips` as fit.
/// The chips are the reasons' own toggle; the label is never repeated in a chip ("Calm", not "Feels calm"). A row with
/// no chips is not drawn (Feels like and Ingredients stay hidden until he has one of his own). Fades in once.
struct SaveWhyTasteRows: View {
    let chips: [SaveWhyTasteRow: [String]]
    let isSelected: (SaveWhyTasteRow, String) -> Bool
    let onTap: (SaveWhyTasteRow, String) -> Void
    /// The notch's dark panel, or a window surface (the drop card).
    var palette: SaveWhyReasonChips.Palette = .notch
    @State private var shown = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static let labelWidth: CGFloat = 76

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
            ForEach(SaveWhyTasteRow.allCases, id: \.self) { row in
                if let labels = chips[row], !labels.isEmpty {
                    HStack(spacing: CicadaTheme.scaled(6)) {
                        Text(Copy.SaveWhy.tasteRow(row))
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(palette.off)
                            .lineLimit(1)
                            .frame(width: CicadaTheme.scaled(Self.labelWidth), alignment: .leading)
                        ViewThatFits(in: .horizontal) {
                            ForEach((1...labels.count).reversed(), id: \.self) { n in
                                line(row, Array(labels.prefix(n)))
                            }
                        }
                    }
                    .accessibilityElement(children: .contain)
                    .accessibilityLabel(Copy.SaveWhy.tasteRow(row))
                }
            }
        }
        .opacity(shown ? 1 : 0)
        .onAppear { withAnimation(CicadaMotion.suggestFade(reduceMotion: reduceMotion)) { shown = true } }
    }

    private func line(_ row: SaveWhyTasteRow, _ labels: [String]) -> some View {
        SaveWhyReasonChips(reasons: labels.map { SavedWhyOptions.Reason(key: $0, label: $0) },
                           isSelected: { isSelected(row, $0) }, onTap: { onTap(row, $0) }, palette: palette,
                           oneLine: true)
    }
}

/// The chips' rows: every chip on one line when they fit, else the fewest balanced rows that do (four chips: two
/// and two, never three and one), else one per row. Each chip keeps its own size; nothing truncates.
struct SaveWhyChipRows: Layout {
    var spacing: CGFloat
    var lineSpacing: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        // Typed sub-expressions: written as two chained one-liners, this sat at the type checker's limit and a
        // slower release runner gave up on it ("unable to type-check this expression in reasonable time").
        let sizes: [CGSize] = subviews.map { $0.sizeThatFits(.unspecified) }
        let widths: [CGFloat] = sizes.map(\.width)
        let available: CGFloat = proposal.width ?? .infinity
        let rows: [[Int]] = SaveWhyPanelLayout.rows(widths: widths, available: available, spacing: spacing)
        let rowWidths: [CGFloat] = rows.map { (row: [Int]) -> CGFloat in
            let chips: CGFloat = row.map { sizes[$0].width }.reduce(0, +)
            return chips + spacing * CGFloat(row.count - 1)
        }
        let rowHeights: [CGFloat] = rows.map { (row: [Int]) -> CGFloat in row.map { sizes[$0].height }.max() ?? 0 }
        let width: CGFloat = rowWidths.max() ?? 0
        let gaps: CGFloat = lineSpacing * CGFloat(max(0, rows.count - 1))
        let height: CGFloat = rowHeights.reduce(0, +) + gaps
        return CGSize(width: width, height: height)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let sizes = subviews.map { $0.sizeThatFits(.unspecified) }
        var y = bounds.minY
        for row in SaveWhyPanelLayout.rows(widths: sizes.map(\.width), available: bounds.width, spacing: spacing) {
            var x = bounds.minX
            let height = row.map { sizes[$0].height }.max() ?? 0
            for i in row {
                subviews[i].place(at: CGPoint(x: x, y: y + (height - sizes[i].height) / 2), anchor: .topLeading,
                                  proposal: ProposedViewSize(sizes[i]))
                x += sizes[i].width + spacing
            }
            y += height + lineSpacing
        }
    }
}

/// The chips' rows as indices, pure so the rule is tested: one row when every width fits in `available`, else the
/// fewest rows of an equal count (the last may be shorter) whose every row fits, else one chip per row.
enum SaveWhyPanelLayout {
    static func rows(widths: [CGFloat], available: CGFloat, spacing: CGFloat) -> [[Int]] {
        let n = widths.count
        guard n > 0 else { return [] }
        func fits(_ row: ArraySlice<Int>) -> Bool {
            row.map { widths[$0] }.reduce(0, +) + spacing * CGFloat(row.count - 1) <= available + 0.5
        }
        for count in 1...n {
            let perRow = Int((Double(n) / Double(count)).rounded(.up))
            let rows = stride(from: 0, to: n, by: perRow).map { Array($0..<min($0 + perRow, n)) }
            if rows.allSatisfy({ fits($0[...]) }) { return rows }
        }
        return (0..<n).map { [$0] }
    }
}

/// G191 live — which screen the panel grows on. The brief's measurement: Chrome on an external display, and the panel
/// there — `NSScreen.main` (the screen with the key window) happened to be right, but for a background app it is only
/// the screen of the last key window macOS reported, and it says nothing about the browser. So the panel goes where
/// the bookmark was made: the screen holding most of the browser's front window, else the front app's front window,
/// else `NSScreen.main`. Window bounds come from the window list (no Screen Recording needed for bounds and owner).
enum SaveWhyScreen {
    /// The index into `screens` (AppKit frames, origin bottom-left) for a window's AppKit frame, by the largest
    /// overlap; nil when no screen holds any of it.
    static func index(of window: CGRect, in screens: [CGRect]) -> Int? {
        var best: (index: Int, area: CGFloat)?
        for (i, screen) in screens.enumerated() {
            let overlap = screen.intersection(window)
            guard !overlap.isNull, overlap.width > 0, overlap.height > 0 else { continue }
            let area = overlap.width * overlap.height
            if area > (best?.area ?? 0) { best = (i, area) }
        }
        return best?.index
    }

    /// The first window rect any screen holds, in order of preference; else `fallback`.
    static func choose(screens: [CGRect], candidates: [CGRect?], fallback: Int?) -> Int? {
        for window in candidates.compactMap({ $0 }) {
            if let i = index(of: window, in: screens) { return i }
        }
        return fallback
    }

    /// A window-list rect (origin top-left of the primary display, y down) as an AppKit frame (origin bottom-left).
    static func appKitFrame(fromWindowList bounds: CGRect, primaryHeight: CGFloat) -> CGRect {
        CGRect(x: bounds.minX, y: primaryHeight - bounds.maxY, width: bounds.width, height: bounds.height)
    }

    /// The front-most normal (layer 0) on-screen window of `pid`, as an AppKit frame.
    @MainActor
    static func frontWindow(pid: pid_t) -> CGRect? {
        guard let primary = NSScreen.screens.first,
              let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
                as? [[String: Any]] else { return nil }
        for info in list {
            guard (info[kCGWindowOwnerPID as String] as? Int).map(pid_t.init) == pid,
                  (info[kCGWindowLayer as String] as? Int) == 0,
                  let dict = info[kCGWindowBounds as String] as? NSDictionary,
                  let bounds = CGRect(dictionaryRepresentation: dict as CFDictionary),
                  bounds.width > 1, bounds.height > 1 else { continue }
            return appKitFrame(fromWindowList: bounds, primaryHeight: primary.frame.height)
        }
        return nil
    }

    /// The live answer for a bookmark from `channel`'s browser.
    @MainActor
    static func live(channel: String?) -> NSScreen? {
        let screens = NSScreen.screens
        guard !screens.isEmpty else { return nil }
        let browser = channel.flatMap(BrowserInventory.spec(forBookmarksChannel:))
            .flatMap { NSRunningApplication.runningApplications(withBundleIdentifier: $0.bundleId).first }
        let front = NSWorkspace.shared.frontmostApplication
        let candidates: [CGRect?] = [browser.flatMap { frontWindow(pid: $0.processIdentifier) },
                                     front.flatMap { frontWindow(pid: $0.processIdentifier) }]
        let fallback = NSScreen.main.flatMap { main in screens.firstIndex { $0 == main } } ?? 0
        let i = choose(screens: screens.map(\.frame), candidates: candidates, fallback: fallback) ?? fallback
        return screens[i]
    }
}
