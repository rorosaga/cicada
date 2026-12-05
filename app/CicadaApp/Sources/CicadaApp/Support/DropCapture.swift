import AppKit
import Foundation
import ImageIO
import Observation
import UniformTypeIdentifiers
import CicadaUI

/// Drop anything on the window (owner 2026-12-05): one dragged thing is one capture, through a route that already
/// exists. A chat export, a folder, a recording or a video keeps the intake door (`IntakeRouter.accept`); everything
/// else a person can drag becomes a save of its own:
///
/// - a picture (a file, or the picture itself dragged out of a browser) → `POST /capture/file`, a picture save
///   (`saved_images`), the phone share sheet's own route;
/// - a PDF or a plain-text file → `POST /capture/file`, a file capture;
/// - a link → `POST /sources/save`;
/// - dragged words → `POST /capture/note`, as the phone shares a thought.
///
/// A picture or a link asks why it was saved (the phone's question, optional: saving is the reason, ruling 80); the
/// answer goes in the same post, never a second writer.
enum DropItem: Equatable, Sendable {
    enum FileKind: Equatable, Sendable { case picture, document }
    case file(URL, FileKind)
    /// A picture that came as bytes, not a file (dragged out of a web page). `name` is what the drag called it.
    case pictureData(Data, name: String)
    case link(URL)
    case text(String)

    var asksWhy: Bool {
        switch self {
        case .file(_, .picture), .pictureData, .link: true
        case .file(_, .document), .text: false
        }
    }
}

enum DropRouting {
    /// The picture types a drop saves. JPEG, PNG and HEIC go as they are; the rest are made a JPEG first, the one
    /// picture type `/capture/file` reads besides those (`capture_files.TYPES`).
    static let pictureExtensions: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "gif", "webp", "tif", "tiff",
                                                 "bmp"]
    static let documentExtensions: Set<String> = ["pdf", "txt", "md", "markdown"]

    /// Which dropped files are saves of their own and which go to the intake door. A folder, an export (a `.zip`, a
    /// `.json`, a chat page), a save list a platform exported, a recording or a video, and every type nothing reads
    /// stay with intake, which says what it does with each. Pure; tested.
    static func split(_ urls: [URL]) -> (captures: [DropItem], intake: [URL]) {
        var captures: [DropItem] = []
        var intake: [URL] = []
        for url in urls {
            var isDir: ObjCBool = false
            let exists = FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir)
            let ext = url.pathExtension.lowercased()
            if exists, isDir.boolValue {
                intake.append(url)
            } else if pictureExtensions.contains(ext) {
                captures.append(.file(url, .picture))
            } else if documentExtensions.contains(ext), !IntakeRouter.isSaveListPath(url.path) {
                captures.append(.file(url, .document))
            } else {
                intake.append(url)
            }
        }
        return (captures, intake)
    }

    /// Words someone dragged: one link alone is a link (Home's field rule, `LinkPaste`); anything else is words.
    static func item(forText text: String) -> DropItem? {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return nil }
        if let url = LinkPaste.url(in: words) { return .link(url) }
        return .text(words)
    }

    /// A URL a drag carried that is not a file: only a web link is saved.
    static func item(forURL url: URL) -> DropItem? {
        if url.isFileURL { return nil }
        return LinkPaste.url(in: url.absoluteString).map(DropItem.link)
    }

    /// The types the window's drop target takes: files first, then a picture's bytes, a link, words.
    static let windowTypes: [UTType] = [.fileURL, .image, .url, .plainText]
}

/// Reads what a drop carries, one provider per dragged thing, by the first kind it offers in `windowTypes`' order:
/// a file (handed to `split`), a picture's bytes, a link, words.
enum DropLoader {
    struct Loaded: Sendable {
        var files: [URL] = []
        var items: [DropItem] = []
    }

    private final class Slots: @unchecked Sendable {
        private let lock = NSLock()
        private var slots: [Loaded]
        init(count: Int) { slots = Array(repeating: Loaded(), count: count) }
        func put(_ loaded: Loaded, at index: Int) { lock.withLock { slots[index] = loaded } }
        var all: [Loaded] { lock.withLock { slots } }
    }

    static func load(_ providers: [NSItemProvider], _ completion: @escaping @MainActor (Loaded) -> Void) {
        let group = DispatchGroup()
        // Kept in the order dragged, so the card shows the first thing first.
        let slots = Slots(count: providers.count)
        for (index, provider) in providers.enumerated() {
            group.enter()
            let put: @Sendable (Loaded) -> Void = { loaded in
                slots.put(loaded, at: index)
                group.leave()
            }
            if provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
                _ = provider.loadObject(ofClass: URL.self) { url, _ in put(Loaded(files: url.map { [$0] } ?? [])) }
            } else if let type = provider.registeredContentTypes.first(where: { $0.conforms(to: .image) }) {
                let name = provider.suggestedName ?? "Picture"
                _ = provider.loadDataRepresentation(for: type) { data, _ in
                    put(Loaded(items: data.map { [.pictureData($0, name: name)] } ?? []))
                }
            } else if provider.canLoadObject(ofClass: URL.self) {
                _ = provider.loadObject(ofClass: URL.self) { url, _ in
                    put(Loaded(items: url.flatMap(DropRouting.item(forURL:)).map { [$0] } ?? []))
                }
            } else if provider.canLoadObject(ofClass: String.self) {
                _ = provider.loadObject(ofClass: String.self) { text, _ in
                    put(Loaded(items: text.flatMap(DropRouting.item(forText:)).map { [$0] } ?? []))
                }
            } else {
                put(Loaded())
            }
        }
        group.notify(queue: .main) {
            let all = slots.all.reduce(into: Loaded()) { $0.files += $1.files; $0.items += $1.items }
            MainActor.assumeIsolated { completion(all) }
        }
    }
}

/// A page's own drop target (Sleep's room, a page's picture area) sits inside the window's and wins every drag over it,
/// so it takes the types the window takes and keeps only what it uses: the room's files, a page's picture. Everything
/// else goes up to the window's drop card, so a drop anywhere on a page opens it (owner 2026-12-05, G91).
enum PageDrop {
    static let types = DropRouting.windowTypes

    /// Hands up what the page's target did not keep: files through the intake (it opens the card for pictures and
    /// documents and keeps the door for exports), links, words and picture bytes straight to the card.
    /// `takesPicture`: the first picture (a file or bytes) goes to `picture` instead. `takesFiles`: files stay with
    /// the page's own door (the Sleep room feeds them itself).
    @MainActor
    static func handOver(_ loaded: DropLoader.Loaded, intake: IntakeRouter?, takesPicture: Bool = false,
                         picture: (NSImage) -> Void = { _ in }) {
        var taken = !takesPicture
        var files: [URL] = []
        var items: [DropItem] = []
        for url in loaded.files {
            if !taken, DropRouting.pictureExtensions.contains(url.pathExtension.lowercased()),
               let image = NSImage(contentsOf: url) {
                taken = true
                picture(image)
            } else {
                files.append(url)
            }
        }
        for item in loaded.items {
            if !taken, case .pictureData(let data, _) = item, let image = NSImage(data: data) {
                taken = true
                picture(image)
            } else {
                items.append(item)
            }
        }
        if !files.isEmpty { intake?.accept(urls: files, from: .windowDrop) }
        if !items.isEmpty { intake?.onCaptures?(items) }
    }

    /// The providers a page's target did not take, read and handed up.
    @MainActor
    static func handOver(_ providers: [NSItemProvider], intake: IntakeRouter?) {
        guard !providers.isEmpty else { return }
        DropLoader.load(providers) { handOver($0, intake: intake) }
    }
}

/// The bytes a dropped picture is sent as: JPEG, PNG and HEIC as they are when under the backend's 25 MB, anything
/// else (or bigger) re-encoded as a JPEG no wider than 4096 px on its long side. Never kept on disk.
enum DropPictureBytes {
    static let maxBytes = 25 * 1024 * 1024
    static let maxSide = 4096
    static let sentAsIs: Set<String> = ["jpg", "jpeg", "png", "heic"]

    static func prepare(_ data: Data, name: String) -> (data: Data, name: String)? {
        let ext = (name as NSString).pathExtension.lowercased()
        if sentAsIs.contains(ext), data.count <= maxBytes { return (data, name) }
        if ext.isEmpty, data.count <= maxBytes, let sniffed = sniffedExtension(data) {
            return (data, "\(name).\(sniffed)")
        }
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
                  kCGImageSourceCreateThumbnailFromImageAlways: true,
                  kCGImageSourceCreateThumbnailWithTransform: true,
                  kCGImageSourceThumbnailMaxPixelSize: maxSide,
              ] as CFDictionary) else { return nil }
        let out = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil) else {
            return nil
        }
        CGImageDestinationAddImage(dest, image, [kCGImageDestinationLossyCompressionQuality: 0.85] as CFDictionary)
        guard CGImageDestinationFinalize(dest) else { return nil }
        let stem = ((name as NSString).deletingPathExtension as String)
        return (out as Data, "\(stem.isEmpty ? "Picture" : stem).jpg")
    }

    /// JPEG and PNG by their first bytes, for a picture a browser handed over with no name.
    static func sniffedExtension(_ data: Data) -> String? {
        let head = [UInt8](data.prefix(8))
        if head.starts(with: [0xFF, 0xD8, 0xFF]) { return "jpg" }
        if head.starts(with: [0x89, 0x50, 0x4E, 0x47]) { return "png" }
        return nil
    }
}

/// The reason sent with a save: the notch's own answer (`SavedWhyAnswer`, so what the save panel grows into the drop
/// card gets too) and when it was given, sent as the `{reasons?, text?, at?}` the save routes take (`SaveWhy` on the
/// backend, which refuses any other key: no `project`, no `via`). 2026-12-05: plus the taste ladder's `stance` and
/// rows, set only when the backend's options carried `taste` (a backend that knows them).
struct DropWhy: Equatable, Sendable {
    var answer: SavedWhyAnswer
    var at: Date

    var isEmpty: Bool { answer.reasons.isEmpty && (answer.text ?? "").isEmpty && !answer.isReject && !answer.hasTaste }

    var json: [String: Any] {
        var out: [String: Any] = ["at": ISO8601DateFormatter.cicadaFractional.string(from: at)]
        if !answer.reasons.isEmpty { out["reasons"] = answer.reasons }
        if let text = answer.text, !text.isEmpty { out["text"] = text }
        if answer.isReject { out["stance"] = "reject" }
        if !answer.feels.isEmpty { out["feels"] = answer.feels }
        if !answer.feelsLike.isEmpty { out["feelsLike"] = answer.feelsLike }
        if !answer.ingredients.isEmpty { out["ingredients"] = answer.ingredients }
        return out
    }
}

extension ISO8601DateFormatter {
    static let cicadaFractional: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()
}

protocol DropCaptureAPI: Sendable {
    /// `POST /capture/file`; a picture carries `why`, a document the person's words as its `caption`.
    func captureDropped(data: Data, filename: String, id: String, why: DropWhy?, caption: String?) async throws
    /// `POST /sources/save` with the reason in the same body.
    func saveDroppedLink(_ url: String, why: DropWhy?) async throws
    /// `POST /capture/note`.
    func captureDroppedText(_ text: String, title: String, id: String) async throws
    func savedWhyOptions() async throws -> SavedWhyOptions
}

/// The open drop card: what was dropped, the reason being given, and how far the send has got.
@MainActor
@Observable
final class DropCaptureCenter {
    enum Phase: Equatable {
        case asking
        case sending
        case done(String)
        case failed(String)
    }

    private(set) var items: [DropItem] = []
    private(set) var phase: Phase = .asking
    /// Saves landed out of `items.count`, 0...1: what the dither bar follows.
    private(set) var progress: Double = 0
    private(set) var options = SavedWhyOptions.basic
    var chosen: Set<String> = []
    var words = ""
    /// 2026-12-05 — the taste ladder: his picks per row, and "Not for me" (a reject, kept as a save: owner yes). Both
    /// only when the backend's options carry `taste`.
    private(set) var taste: [SaveWhyTasteRow: [String]] = [:]
    private(set) var rejected = false
    /// The card was sent or closed from the keyboard: its leaving does not animate (DR-60).
    private(set) var closedByKey = false
    /// Every send that saved something, for the store to refresh what a save moves.
    @ObservationIgnored var onSaved: (() -> Void)?

    @ObservationIgnored private let api: any DropCaptureAPI
    @ObservationIgnored private let now: () -> Date
    @ObservationIgnored private let hold: @Sendable () async -> Void
    @ObservationIgnored private var sending: Task<Void, Never>?

    init(api: any DropCaptureAPI = APIClient.shared, now: @escaping () -> Date = Date.init,
         hold: @escaping @Sendable () async -> Void = {
             try? await Task.sleep(for: .seconds(CicadaMotion.dropSavedHold))
         }) {
        self.api = api
        self.now = now
        self.hold = hold
    }

    var isPresented: Bool { !items.isEmpty }
    var asksWhy: Bool { items.contains(where: \.asksWhy) }

    /// A new drop. While the card is still asking, a second drop joins the first (one reason for both); once a send
    /// has started, it waits for the card to close and is refused with a word.
    @discardableResult
    func present(_ dropped: [DropItem]) -> Bool {
        guard !dropped.isEmpty else { return true }
        switch phase {
        case .sending: return false
        case .done, .failed: reset()
        case .asking: break
        }
        if items.isEmpty { loadOptions() }
        items += dropped
        return true
    }

    func toggle(_ key: String) {
        guard phase == .asking else { return }
        if chosen.contains(key) { chosen.remove(key) } else { chosen.insert(key) }
    }

    /// The backend knows the taste ladder: its options carried `taste`.
    var offersTaste: Bool { options.taste != nil && asksWhy }

    /// The taste rows show: a picture or a design site (by code, `SaveWhyTaste.isDesignSave`), The design tapped, or a
    /// pick or a reject already made. Nothing is ticked for him.
    var showsTaste: Bool {
        guard offersTaste else { return false }
        let design = items.contains { item in
            switch item {
            case .file(_, .picture), .pictureData: return true
            case .link(let url): return SaveWhyTaste.isDesignSave(url: url.absoluteString, taste: options.taste)
            case .file(_, .document), .text: return false
            }
        }
        return design || chosen.contains("design") || rejected || taste.values.contains { !$0.isEmpty }
    }

    /// A row's chips for this drop: the backend's order, the ones he used on this link's site first. Independent of
    /// what is picked, so a tap never moves a chip.
    func tasteChips(_ row: SaveWhyTasteRow) -> [String] {
        guard let all = options.taste else { return [] }
        let url: String? = items.lazy.compactMap { if case .link(let u) = $0 { return u.absoluteString } else { return nil } }.first
        return SaveWhyTaste.chips(row, taste: all, url: url, picked: [])
    }

    func isPicked(_ row: SaveWhyTasteRow, _ label: String) -> Bool { taste[row]?.contains(label) == true }

    func toggleTaste(_ row: SaveWhyTasteRow, _ label: String) {
        guard phase == .asking, offersTaste else { return }
        var picks = taste[row] ?? []
        if let i = picks.firstIndex(of: label) { picks.remove(at: i) }
        else if picks.count < SaveWhyTaste.maxPicks { picks.append(label) }
        taste[row] = picks
    }

    /// "Not for me": he is sending something he does not like. A second tap takes it back.
    func toggleReject() {
        guard phase == .asking, offersTaste else { return }
        rejected.toggle()
    }

    /// The reason in the options' own order, the words when they fit the backend's cap (a longer text is a note).
    var why: DropWhy? {
        let reasons = options.order.filter(chosen.contains)
        let text = words.trimmingCharacters(in: .whitespacesAndNewlines)
        let answer = DropWhy(answer: SavedWhyAnswer(reasons: reasons, text: text.count <= options.maxText ? text : nil,
                                                    stance: offersTaste && rejected ? "reject" : nil,
                                                    feels: offersTaste ? taste[.feels] ?? [] : [],
                                                    feelsLike: offersTaste ? taste[.feelsLike] ?? [] : [],
                                                    ingredients: offersTaste ? taste[.ingredients] ?? [] : []),
                             at: now())
        return answer.isEmpty ? nil : answer
    }

    func send(byKey: Bool = false) {
        guard phase == .asking, !items.isEmpty else { return }
        closedByKey = byKey
        phase = .sending
        progress = 0
        let batch = items
        let why = self.why
        let note = words.trimmingCharacters(in: .whitespacesAndNewlines)
        sending = Task { [api, hold] in
            var failures: [String] = []
            for (index, item) in batch.enumerated() {
                do {
                    try await Self.post(item, why: why, note: note, api: api)
                } catch {
                    failures.append(Self.message(for: error))
                }
                progress = Double(index + 1) / Double(batch.count)
            }
            if failures.count < batch.count { onSaved?() }
            if let first = failures.first {
                phase = .failed(failures.count == batch.count ? first : Copy.Drop.someFailed(failures.count, of: batch.count))
                return
            }
            phase = .done(batch.count == 1 ? Copy.Drop.saved : Copy.Drop.savedMany(batch.count))
            await hold()
            if case .done = phase { reset() }
        }
    }

    /// Esc or Cancel while asking: nothing is sent. After a send, the card just leaves.
    func close(byKey: Bool = false) {
        guard phase != .sending else { return }
        closedByKey = byKey
        reset()
    }

    private func reset() {
        items = []
        chosen = []
        words = ""
        taste = [:]
        rejected = false
        progress = 0
        phase = .asking
    }

    private func loadOptions() {
        Task { [api] in
            if let fetched = try? await api.savedWhyOptions(), !fetched.reasons.isEmpty { options = fetched }
        }
    }

    private static func post(_ item: DropItem, why: DropWhy?, note: String, api: any DropCaptureAPI) async throws {
        let id = "drop-" + UUID().uuidString.lowercased().prefix(24)
        switch item {
        case .file(let url, .picture):
            let raw = try Data(contentsOf: url, options: .mappedIfSafe)
            guard let ready = DropPictureBytes.prepare(raw, name: url.lastPathComponent) else {
                throw DropError.unreadablePicture
            }
            try await api.captureDropped(data: ready.data, filename: ready.name, id: id, why: why, caption: nil)
        case .pictureData(let data, let name):
            guard let ready = DropPictureBytes.prepare(data, name: name) else { throw DropError.unreadablePicture }
            try await api.captureDropped(data: ready.data, filename: ready.name, id: id, why: why, caption: nil)
        case .file(let url, .document):
            let data = try Data(contentsOf: url, options: .mappedIfSafe)
            guard data.count <= DropPictureBytes.maxBytes else { throw DropError.tooBig }
            // `/capture/file` reads a text file by its bytes; a Markdown file is sent as the plain text it is.
            let name = ["md", "markdown"].contains(url.pathExtension.lowercased())
                ? url.deletingPathExtension().lastPathComponent + ".txt" : url.lastPathComponent
            try await api.captureDropped(data: data, filename: name, id: id, why: nil, caption: note.isEmpty ? nil : note)
        case .link(let url):
            try await api.saveDroppedLink(url.absoluteString, why: why)
        case .text(let text):
            let body = note.isEmpty ? text : "\(text)\n\nNote: \(note)"
            try await api.captureDroppedText(body, title: Copy.Drop.textTitle(text), id: String(id))
        }
    }

    private static func message(for error: Error) -> String {
        switch error {
        case DropError.unreadablePicture: return Copy.Drop.unreadablePicture
        case DropError.tooBig: return Copy.Drop.tooBig
        case APIError.httpError(let status, _) where status == 413: return Copy.Drop.tooBig
        case APIError.httpError(let status, _) where status == 415: return Copy.Drop.notReadable
        default: return Copy.Drop.failed
        }
    }
}

enum DropError: Error { case unreadablePicture, tooBig }

/// What `/capture/file` and `/capture/note` answer; only that they answered matters here.
struct DropCaptureAnswer: Decodable { let status: String? }
