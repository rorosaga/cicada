import SwiftUI
import WebKit
import CicadaUI

/// WKWebView that accepts a click even when its window isn't already key.
/// This app is a bundle-less SwiftPM executable launched from a terminal, so
/// the Cicada window is rarely the active window when the user reaches over to
/// click a graph node — and a plain WKWebView swallows that first click as a
/// mere window-activation (mousemove/hover still works, which is why the graph
/// reacts to hover but not to clicks). Accepting first mouse routes the click
/// straight through to the canvas as a real DOM mousedown.
final class ClickableWebView: WKWebView {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override var acceptsFirstResponder: Bool { true }
    /// Track I T5 (D10, R-IA24): a WKWebView registers for file drags itself and
    /// would load a dropped export INTO the canvas. Never registering lets the drop
    /// fall through to the window's one intake.
    override func registerForDraggedTypes(_ newTypes: [NSPasteboard.PasteboardType]) {}
    /// Not registering is not enough: AppKit finds a drag's destination with `_hitTest:dragTypes:`, and WebKit answers
    /// it for itself whatever was registered. The graph's web view stays mounted under every page, so it took every
    /// drag over the window and the window's drop target (the veil, the drop card, the intake) never heard one (real
    /// drag test 2026-12-05: AppKit's lookup returned this view at every point of the window). Answering nil sends the
    /// search on to the views beside it, the window's target among them. If AppKit stops asking this, the method is
    /// simply never called.
    @objc(_hitTest:dragTypes:)
    func dragDestination(at point: UnsafeMutablePointer<NSPoint>, types: NSSet) -> NSView? { nil }
}

struct GraphView: NSViewRepresentable {
    /// Audit 2026-10-02 A07: the Graph tab is selected and its window is on screen (not occluded, minimized or
    /// hidden). graph.js stops requesting frames and stops the d3 timer while this is false (`setGraphActive`).
    var isActive: Bool = true
    @Environment(GraphViewModel.self) private var viewModel
    @Environment(\.colorScheme) private var colorScheme
    /// G261 — the showing theme's id; an environment value, so a theme choice re-runs `updateNSView` like a mode flip.
    @Environment(\.cicadaThemeID) private var themeID

    /// The arguments of graph.js's `setTheme`: the mode as a JS string, then the theme's overrides when it has any.
    static func themeArguments(mode: AppColorScheme, theme: CicadaPalette) -> String {
        let name = "\"\(mode.rawValue)\""
        guard let overrides = theme.graphOverrides else { return name }
        return name + ", " + overrides
    }

    func makeNSView(context: Context) -> WKWebView {
        Self.makeWebView(coordinator: context.coordinator)
    }

    /// The page and its one message handler. The coordinator holds the view weakly (A08): the content
    /// controller retains the coordinator, so a strong reference back made a cycle that kept every graph
    /// web view — and its render loop — alive after its window went away.
    static func makeWebView(coordinator: Coordinator) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.userContentController.add(coordinator, name: Coordinator.handlerName)

        let webView = ClickableWebView(frame: .zero, configuration: config)
        webView.setValue(false, forKey: "drawsBackground")
        webView.underPageBackgroundColor = .clear
        webView.layer?.backgroundColor = .clear

        // Load bundled HTML
        // The both-layouts finder first (`cicadaResource`: the flat bundle, `bundle.sh`'s re-nested one and the Swift Build
        // engine's); the older path-style name stays as a last resort, so this can only add a working path.
        if let resourceURL = Bundle.cicadaResources.cicadaResource("index", ext: "html", in: "graph")
            ?? Bundle.cicadaResources.url(forResource: "graph/index", withExtension: "html") {
            webView.loadFileURL(resourceURL, allowingReadAccessTo: resourceURL.deletingLastPathComponent())
        }

        coordinator.webView = webView
        return webView
    }

    /// A08: SwiftUI removes the view — suspend the page's loop, drop the handler and the reference.
    static func dismantleNSView(_ webView: WKWebView, coordinator: Coordinator) {
        teardown(webView, coordinator: coordinator)
    }

    static func teardown(_ webView: WKWebView, coordinator: Coordinator) {
        webView.evaluateJavaScript(GraphJS.setGraphActive(false), completionHandler: nil)
        webView.configuration.userContentController.removeScriptMessageHandler(forName: Coordinator.handlerName)
        webView.stopLoading()
        coordinator.webView = nil
    }

    func updateNSView(_ webView: WKWebView, context: Context) {
        // A07: one push per change of on-screen state, gated on THIS page being ready (`activeCall`).
        if let call = context.coordinator.activeCall(wanted: isActive) {
            webView.evaluateJavaScript(call, completionHandler: nil)
        }

        // Mirror the toolbar's sticky pan mode into graph.js. Idempotent on the
        // JS side, so re-sending on every update is harmless; only push once
        // the page is ready (before that, graph.js has no setPanToggle yet).
        if viewModel.isGraphReady, context.coordinator.lastPanMode != viewModel.panModeOn {
            context.coordinator.lastPanMode = viewModel.panModeOn
            webView.evaluateJavaScript("setPanToggle(\(viewModel.panModeOn))", completionHandler: nil)
        }

        // Quiet the hover highlight while the entity column is open (the owner's 2026-09-03 rule; R-DG10).
        let cardOpen = viewModel.selectedEntity != nil
        if viewModel.isGraphReady, context.coordinator.lastHoverSuppressed != cardOpen {
            context.coordinator.lastHoverSuppressed = cardOpen
            webView.evaluateJavaScript("setHoverSuppressed(\(cardOpen))", completionHandler: nil)
        }

        // Track P R11 — the canvas follows the app's colour scheme.
        // `@Environment(\.colorScheme)` rather than a static `CicadaTheme.mode`
        // read: `CicadaApp.swift` sets `.preferredColorScheme` from the
        // persisted mode, so the environment value tracks it exactly — AND an
        // environment change is what reliably re-runs `updateNSView` on an
        // NSViewRepresentable, which reading an @Observable static in here
        // would not. Guarded on `isGraphReady` like every other push (before
        // that, graph.js has no `setTheme` yet) and latched on the
        // coordinator so an unrelated update never re-sends.
        //
        // Looks pass (2026-10-23): gated on THIS page's ready, never the view model's app-wide flag. Clusters and
        // the Graph each own a web view; with the other one ready, a new page was sent `setTheme` before graph.js
        // defined it, the call failed silently, and the latch then swallowed every later push — so a light window
        // drew the dark palette's white labels on a light canvas. The page's own ready pushes `wantsTheme`.
        // G261 (DR-83): a theme other than the two defaults sends its own label, plate and edge colours with the mode;
        // the defaults send the bare mode, so graph.js keeps its own table and the canvas is unchanged.
        let mode: AppColorScheme = colorScheme == .light ? .light : .dark
        context.coordinator.wantsTheme = Self.themeArguments(mode: mode,
                                                                theme: ThemeCatalog.palette(id: themeID, for: mode))
        if let call = context.coordinator.themeCall() {
            webView.evaluateJavaScript(call, completionHandler: nil)
        }

        // G123: land on a searched node (R-DG25 — the id is a JSON literal).
        if viewModel.isGraphReady, let id = viewModel.pendingReveal {
            webView.evaluateJavaScript(GraphJS.revealNode(id), completionHandler: nil)
            DispatchQueue.main.async { self.viewModel.pendingReveal = nil }
        }

        // DS-3a R-DG9 — the open entity's node: a neutral ring, kept in view as the column narrows the
        // canvas. Latched like the theme so an unrelated update never re-sends. AFTER the reveal on purpose:
        // `revealEntity` sets both in one update, and graph.js's reveal must hold the transform first.
        let selected = viewModel.selectedEntity?.id
        if viewModel.isGraphReady, !context.coordinator.hasPushedSelection || context.coordinator.lastSelected != selected {
            context.coordinator.hasPushedSelection = true
            context.coordinator.lastSelected = selected
            webView.evaluateJavaScript(GraphJS.setSelectedNode(selected), completionHandler: nil)
        }

        // Handle zoom actions from Swift UI
        if let action = viewModel.zoomAction {
            let jsCall: String
            switch action {
            case .zoomIn: jsCall = "zoomIn()"
            case .out: jsCall = "zoomOut()"
            case .reset: jsCall = "zoomReset()"
            case .fit: jsCall = "fitGraph()"
            case .closeBubble: jsCall = "closeOpenBubble(true)"
            case .closeBubbleNow: jsCall = "closeOpenBubble(false)"
            }
            webView.evaluateJavaScript(jsCall, completionHandler: nil)
            DispatchQueue.main.async {
                self.viewModel.zoomAction = nil
            }
        }

        // Handle graph data refresh (after sleep cycle or initial load).
        // Gate on isGraphReady — if graph.js hasn't loaded yet, the Coordinator
        // will push the pending data when it receives the "graphReady" message
        // from init(). Calling updateGraph() before DOMContentLoaded raises
        // "TypeError: undefined is not a function".
        // The JSON is prepared off the main actor by `GraphViewModel`
        // (`prepareGraphPush`); this method only evaluates it. A delta payload
        // goes to `updateGraphDelta`, which mutates the live simulation in
        // place so unchanged nodes keep their positions.
        if viewModel.pendingGraphUpdate && viewModel.isGraphReady,
           let json = viewModel.pendingPushJSON {
            let call = viewModel.pendingPushIsDelta ? "updateGraphDelta" : "updateGraph"
            let filterJSON = viewModel.filterJSON
            webView.evaluateJavaScript("\(call)(\(json))") { _, error in
                if let error { print("Graph update error: \(error)") }
                // Re-assert the current filter so a fresh payload respects it
                // (status/confidence defaults hide archived nodes from first paint).
                webView.evaluateJavaScript("applyFilters(\(filterJSON))", completionHandler: nil)
            }
            DispatchQueue.main.async {
                self.viewModel.clearPendingPush()
            }
        }

        // ROR-134: the nearest-pages pairs go in before the filter that turns the mode on, so the layout runs once.
        if viewModel.isGraphReady, let meaningJSON = viewModel.pendingMeaningPushJSON {
            webView.evaluateJavaScript("setMeaningPairs(\(meaningJSON))") { _, error in
                if let error { print("Meaning push error: \(error)") }
            }
            DispatchQueue.main.async {
                self.viewModel.clearPendingMeaningPush()
            }
        }

        // Handle filter updates (also requires graph.js to be loaded)
        if viewModel.pendingFilterUpdate && viewModel.isGraphReady {
            webView.evaluateJavaScript("applyFilters(\(viewModel.filterJSON))") { _, error in
                if let error { print("Filter error: \(error)") }
            }
            DispatchQueue.main.async {
                self.viewModel.pendingFilterUpdate = false
            }
        }

        // G59: hand the canvas the cached logo bitmaps as data URLs. The
        // webview can't call the bearer-authenticated API itself.
        if viewModel.isGraphReady, let logoJSON = viewModel.pendingLogoPushJSON {
            webView.evaluateJavaScript("setNodeLogos(\(logoJSON))") { _, error in
                if let error { print("Logo push error: \(error)") }
            }
            DispatchQueue.main.async {
                self.viewModel.clearPendingLogoPush()
            }
        }
    }

    func makeCoordinator() -> Coordinator {
        Coordinator(viewModel: viewModel)
    }

    class Coordinator: NSObject, WKScriptMessageHandler {
        static let handlerName = "cicada"
        var lastPanMode = false
        /// A07 — the last on-screen state pushed to `setGraphActive`; nil until the page is ready.
        var lastActive: Bool?
        /// A07 — what `GraphView(isActive:)` last asked for, pushed again when the page reports ready.
        var wantsActive = true
        var lastHoverSuppressed = false
        /// Latched so a theme push happens once per actual flip, never on
        /// every unrelated `updateNSView` (R11).
        var lastTheme: String?
        /// What `updateNSView` last asked for, pushed when this page reports ready (looks pass 2026-10-23).
        var wantsTheme = "\"dark\""
        /// DS-3a R-DG9 — the last open-entity id pushed to `setSelectedNode`, latched like `lastTheme`.
        var lastSelected: String?
        var hasPushedSelection = false
        let viewModel: GraphViewModel
        weak var webView: WKWebView?
        var isGraphReady = false
        private var hasPushedInitialData = false

        init(viewModel: GraphViewModel) {
            self.viewModel = viewModel
        }

        func userContentController(
            _ userContentController: WKUserContentController,
            didReceive message: WKScriptMessage
        ) {
            guard let parsed = GraphMessage.parse(message.body) else { return }
            DispatchQueue.main.async { [self] in
                switch parsed {
                case .graphReady:
                    isGraphReady = true
                    viewModel.isGraphReady = true
                    // A new page holds no open list bubble: the chip never outlives the page that opened it.
                    viewModel.openBubbleId = nil
                    pushGraphData()
                    if let call = themeCall() { webView?.evaluateJavaScript(call, completionHandler: nil) }
                    if let call = activeCall(wanted: wantsActive) {
                        webView?.evaluateJavaScript(call, completionHandler: nil)
                    }
                case .nodeClicked(let id):
                    viewModel.selectEntity(id: id)
                case .hubExpanded(let id):
                    // Hub tapped while in hubs-only paint: zoom into its 1-hop neighbourhood instead of
                    // opening a card.
                    webView?.evaluateJavaScript(GraphJS.setFocus(id, hops: 1), completionHandler: nil)
                case .backgroundClicked:
                    viewModel.receive(.backgroundClicked)
                case .escape:
                    viewModel.receive(.escape)
                case .nodeHovered(let id, let x, let y, let r):
                    viewModel.hover.hover(.init(id: id, x: x, y: y, r: r))
                case .hoverEnded:
                    viewModel.hover.end()
                case .bubbleOpened(let id):
                    viewModel.hover.end()
                    viewModel.openBubbleId = id
                case .bubbleClosed:
                    viewModel.openBubbleId = nil
                case .bubbleOutsideClicked:
                    viewModel.receive(.outsideBubbleClicked)
                case .nodeFocused, .focusCleared:
                    break   // informational — focus state lives in JS
                case .jsError(let detail):
                    print("Graph JS error: \(detail)")
                }
            }
        }

        /// The `setTheme` call to send, or nil, latching what it returns — only once this coordinator's own page is
        /// ready, so a call can never reach a graph.js that does not define it yet (the A07 rule, for the theme).
        func themeCall() -> String? {
            guard isGraphReady, lastTheme != wantsTheme else { return nil }
            lastTheme = wantsTheme
            return "setTheme(\(wantsTheme))"
        }

        /// The `setGraphActive` call to send, or nil, latching what it returns. Gated on this coordinator's own
        /// `isGraphReady`, never the view model's: that flag is app-wide and stays true after a window closes, so a
        /// reopened window's new page would be sent the call before graph.js defines it — and the latch would then
        /// swallow every later push (review of audit A07).
        func activeCall(wanted: Bool) -> String? {
            wantsActive = wanted
            guard isGraphReady, lastActive != wanted else { return nil }
            lastActive = wanted
            return GraphJS.setGraphActive(wanted)
        }

        private func pushGraphData() {
            guard !hasPushedInitialData, let webView else { return }
            hasPushedInitialData = true
            let json = viewModel.graphDataJSON
            let filterJSON = viewModel.filterJSON
            webView.evaluateJavaScript("updateGraph(\(json))") { _, error in
                if let error { print("Initial graph push error: \(error)") }
                // Re-assert the current filter on this cold paint too (G84a) —
                // without this, the FIRST push (this one) ran on graph.js's own
                // built-in defaults instead of Swift's GraphFilter defaults,
                // which used to disagree (minDegree 1 vs 0) and silently hid
                // every zero-degree node until the user touched any filter
                // control. Mirrors the completion handler above (`:74-79`).
                webView.evaluateJavaScript("applyFilters(\(filterJSON))", completionHandler: nil)
            }
        }
    }
}
