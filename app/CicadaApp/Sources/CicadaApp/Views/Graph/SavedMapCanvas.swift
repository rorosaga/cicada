import ImageIO
import SwiftUI
import UniformTypeIdentifiers
import WebKit

// G260 S4 — Graph › Map's canvas: its own WKWebView (`Resources/map/`), beside the graph's and never sharing its code.
// The app hands it the areas and their saves, the theme, the picked save and its look-alikes; it hands back a tap.
// Pictures come through `MapPictureScheme`: the picture Cicada already stores for a save, shrunk to a small square on
// this Mac. The web view asks nothing of the network itself.

/// What the canvas is sent, pure (tests read it): areas in order, each with its rows' id, title and picture path.
enum SavedMapPayload {
    struct Area: Encodable {
        let id: String
        let label: String
        let count: Int
        let rows: [Row]
    }

    struct Row: Encodable {
        let id: String
        let t: String
        let p: String?
    }

    struct Body: Encodable {
        let areas: [Area]
        let refit: Bool
    }

    static func json(_ areas: [SavedAreas.Area], refit: Bool) -> String {
        let body = Body(areas: areas.map { area in
            Area(id: area.id, label: area.label, count: area.rows.count,
                 rows: area.rows.map { Row(id: $0.id, t: $0.title, p: MapPictureScheme.servable($0.picture)) })
        }, refit: refit)
        let encoder = JSONEncoder()
        encoder.outputFormatting = .withoutEscapingSlashes
        guard let data = try? encoder.encode(body) else { return "{\"areas\":[]}" }
        return String(decoding: data, as: UTF8.self)
    }
}

/// `cicada-pic://local/<api path>` — a save's stored picture for the Map, as a small square JPEG. Only a path on
/// Cicada's own API that a save's picture can be (`StoredPreviewPath`'s, or a saved video's still); anything else is
/// refused. The small copies are kept in memory for the session; the full bytes stay in `PictureStore`'s disk cache.
final class MapPictureScheme: NSObject, WKURLSchemeHandler, @unchecked Sendable {
    static let scheme = "cicada-pic"
    /// The square's side in pixels: a tile is at most ~76 pt in the gather, so this is sharp on a Retina screen.
    static let side = 192

    /// The path the canvas may ask for, or nil (drawn as the source's tint).
    static func servable(_ path: String?) -> String? {
        guard let path, !path.isEmpty, !path.contains(".."), !path.contains("//") else { return nil }
        if StoredPreviewPath.loads(path) { return path }
        if path.hasPrefix("/sources/saved/"), path.hasSuffix("/still") { return path }
        return nil
    }

    private let small = NSCache<NSString, NSData>()
    private let lock = NSLock()
    private var running: [ObjectIdentifier: Task<Void, Never>] = [:]
    var bank: () -> String = { "" }

    override init() {
        small.countLimit = 4000
        super.init()
    }

    func webView(_ webView: WKWebView, start task: any WKURLSchemeTask) {
        guard let url = task.request.url, url.host == "local" else { return fail(task) }
        var path = url.path
        if let query = url.query, !query.isEmpty { path += "?" + query }
        guard let servable = Self.servable(path) else { return fail(task) }
        let key = "\(bank())|\(servable)" as NSString
        if let hit = small.object(forKey: key) { return finish(task, url: url, data: hit as Data) }
        let id = ObjectIdentifier(task)
        let bank = bank()
        let job = Task { [weak self] in
            let data = await Self.load(servable, bank: bank)
            guard let self, !Task.isCancelled else { return }
            await MainActor.run {
                guard self.take(id) else { return }
                if let data {
                    self.small.setObject(data as NSData, forKey: key)
                    self.finish(task, url: url, data: data)
                } else {
                    self.fail(task)
                }
            }
        }
        lock.lock(); running[id] = job; lock.unlock()
    }

    func webView(_ webView: WKWebView, stop task: any WKURLSchemeTask) {
        _ = take(ObjectIdentifier(task), cancel: true)
    }

    /// Whether the task was still running (so it may still be answered); removes it either way.
    private func take(_ id: ObjectIdentifier, cancel: Bool = false) -> Bool {
        lock.lock(); defer { lock.unlock() }
        guard let job = running.removeValue(forKey: id) else { return false }
        if cancel { job.cancel() }
        return true
    }

    private func finish(_ task: any WKURLSchemeTask, url: URL, data: Data) {
        task.didReceive(URLResponse(url: url, mimeType: "image/jpeg", expectedContentLength: data.count,
                                    textEncodingName: nil))
        task.didReceive(data)
        task.didFinish()
    }

    private func fail(_ task: any WKURLSchemeTask) {
        task.didFailWithError(URLError(.fileDoesNotExist))
    }

    private static func load(_ path: String, bank: String) async -> Data? {
        if path.hasPrefix("/sources/saved/") {
            guard let image = await SourcePictureStore.shared.image(path: path, bank: bank),
                  let tiff = image.tiffRepresentation else { return nil }
            return square(tiff)
        }
        guard let url = StoredPreviewPath.url(path), let bytes = await PictureStore.shared.bytes(url, bank: bank) else {
            return nil
        }
        return square(bytes)
    }

    /// The picture's centre square, `side` pixels, as JPEG: ImageIO's thumbnailer reads only what it needs.
    static func square(_ data: Data, side: Int = side) -> Data? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                        kCGImageSourceCreateThumbnailWithTransform: true,
                                        kCGImageSourceThumbnailMaxPixelSize: side * 2]
        guard let thumb = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
        let edge = min(thumb.width, thumb.height)
        let crop = CGRect(x: (thumb.width - edge) / 2, y: (thumb.height - edge) / 2, width: edge, height: edge)
        guard let cropped = thumb.cropping(to: crop),
              let context = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0,
                                      space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
        context.interpolationQuality = .high
        context.draw(cropped, in: CGRect(x: 0, y: 0, width: side, height: side))
        guard let image = context.makeImage() else { return nil }
        let out = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        CGImageDestinationAddImage(dest, image, [kCGImageDestinationLossyCompressionQuality: 0.82] as CFDictionary)
        return CGImageDestinationFinalize(dest) ? out as Data : nil
    }
}

/// The Map's web view. Kept mounted once shown (like the graph's), so the zoom the person left survives a view switch.
struct SavedMapCanvas: NSViewRepresentable {
    let areas: [SavedAreas.Area]
    /// Moves when `areas` holds a new answer: the rows are sent again only then.
    let generation: Int
    /// The source filter: a new one fits the whole map again.
    let scope: String
    let selected: String?
    let rings: [String]
    var isActive: Bool
    let zoom: SavedMapZoom.Request?
    let onSelect: (String) -> Void
    let onBackground: () -> Void
    let onEscape: () -> Void
    /// The page loaded: the first push waits for it, so the view asks SwiftUI for one more update.
    let onReady: () -> Void

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(Store.self) private var store: Store?

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeNSView(context: Context) -> WKWebView {
        Self.makeWebView(coordinator: context.coordinator)
    }

    /// The page, its one message handler and its picture scheme (a test builds the same view offscreen).
    static func makeWebView(coordinator: Coordinator) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.userContentController.add(coordinator, name: Coordinator.handlerName)
        let scheme = MapPictureScheme()
        config.setURLSchemeHandler(scheme, forURLScheme: MapPictureScheme.scheme)
        coordinator.scheme = scheme
        let webView = ClickableWebView(frame: .zero, configuration: config)
        webView.setValue(false, forKey: "drawsBackground")
        webView.underPageBackgroundColor = .clear
        webView.setAccessibilityLabel(Copy.GraphViews.mapLabel)
        if let url = Bundle.cicadaResources.cicadaResource("index", ext: "html", in: "map")
            ?? Bundle.cicadaResources.url(forResource: "map/index", withExtension: "html") {
            webView.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        }
        coordinator.webView = webView
        return webView
    }

    static func dismantleNSView(_ webView: WKWebView, coordinator: Coordinator) {
        webView.evaluateJavaScript("setActive(false)", completionHandler: nil)
        webView.configuration.userContentController.removeScriptMessageHandler(forName: Coordinator.handlerName)
        webView.stopLoading()
        coordinator.webView = nil
    }

    func updateNSView(_ webView: WKWebView, context: Context) {
        let c = context.coordinator
        c.onSelect = onSelect
        c.onBackground = onBackground
        c.onEscape = onEscape
        c.onReady = onReady
        let bank = store?.bank ?? ""
        c.scheme?.bank = { bank }
        guard c.ready else { return }
        var calls: [String] = []
        let mode = colorScheme == .light ? "light" : "dark"
        if c.sent.mode != mode { c.sent.mode = mode; calls.append("setTheme(\"\(mode)\")") }
        if c.sent.reduceMotion != reduceMotion {
            c.sent.reduceMotion = reduceMotion
            calls.append("setReduceMotion(\(reduceMotion))")
        }
        if c.sent.generation != generation || c.sent.scope != scope {
            let refit = c.sent.scope != scope
            c.sent.generation = generation
            c.sent.scope = scope
            c.sent.selected = nil
            c.sent.rings = []
            calls.append("setData(\(SavedMapPayload.json(areas, refit: refit)))")
        }
        if c.sent.selected != selected {
            c.sent.selected = selected
            c.sent.rings = []
            calls.append("setSelected(\(selected.map(GraphJS.literal) ?? "null"))")
        }
        if c.sent.rings != rings {
            c.sent.rings = rings
            calls.append("setRings([\(rings.map(GraphJS.literal).joined(separator: ","))])")
        }
        if let zoom, c.sent.zoom != zoom.serial {
            c.sent.zoom = zoom.serial
            calls.append(zoom.kind == .fit ? "fitAll()" : "zoomBy(\(zoom.kind == .in ? 1.6 : 1 / 1.6))")
        }
        if c.sent.active != isActive { c.sent.active = isActive; calls.append("setActive(\(isActive))") }
        if !calls.isEmpty { webView.evaluateJavaScript(calls.joined(separator: ";"), completionHandler: nil) }
    }

    @MainActor
    final class Coordinator: NSObject, WKScriptMessageHandler {
        static let handlerName = "map"
        weak var webView: WKWebView?
        var scheme: MapPictureScheme?
        var ready = false
        var onSelect: (String) -> Void = { _ in }
        var onBackground: () -> Void = {}
        var onEscape: () -> Void = {}

        struct Sent {
            var mode: String?
            var reduceMotion: Bool?
            var generation: Int?
            var scope: String?
            var selected: String??
            var rings: [String]?
            var zoom: Int?
            var active: Bool?
        }
        var sent = Sent()

        nonisolated func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
            let id = body["id"] as? String
            MainActor.assumeIsolated {
                switch type {
                case "ready":
                    ready = true
                    sent = Sent()
                    onReady()
                case "select": if let id { onSelect(id) }
                case "background": onBackground()
                case "escape": onEscape()
                default: break
                }
            }
        }

        var onReady: () -> Void = {}
    }
}

/// The +, − and fit buttons' asks: a serial, so the same ask twice is two zooms.
enum SavedMapZoom {
    enum Kind: Equatable { case `in`, out, fit }
    struct Request: Equatable {
        let kind: Kind
        let serial: Int
    }
}
