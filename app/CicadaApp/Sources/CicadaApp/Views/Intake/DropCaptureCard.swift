import AppKit
import ImageIO
import PDFKit
import SwiftUI
import UniformTypeIdentifiers
import CicadaUI

/// The window's one drop target (Track I T5, R-IA24), as a delegate so the veil's dither can follow the pointer.
/// Under the Welcome only files are taken, as before (R-IB15); everywhere else anything a person can drag.
struct WindowDropDelegate: DropDelegate {
    @Binding var targeted: Bool
    @Binding var point: CGPoint?
    let drop: WindowDrop

    func validateDrop(info: DropInfo) -> Bool {
        info.hasItemsConforming(to: drop.types)
    }

    func dropEntered(info: DropInfo) {
        targeted = true
        point = info.location
    }

    func dropUpdated(info: DropInfo) -> DropProposal? {
        point = info.location
        return DropProposal(operation: .copy)
    }

    func dropExited(info: DropInfo) {
        targeted = false
        point = nil
    }

    func performDrop(info: DropInfo) -> Bool {
        targeted = false
        point = nil
        drop.perform(info.itemProviders(for: drop.types))
        return true
    }
}

/// One drop on the window, one capture each thing, through a route that already exists (`DropCapture`): exports,
/// folders, recordings and videos keep the intake door; pictures, documents, links and words open the drop card.
/// While the Welcome shows, files only, staged on it (R-IB15).
///
/// It holds only the app's long-lived objects and reads whether the Welcome shows from the router at drop time
/// (`IntakeRouter.welcomeActive`, kept in step with the window's `showFirstRun`), never a value copied from a view:
/// SwiftUI on macOS can keep the delegate it was first given, and one that copied `showFirstRun` while the Welcome
/// showed sent every later drop to the Welcome's door, so no card ever opened (real drag test, 2026-12-05).
@MainActor
struct WindowDrop {
    let intake: IntakeRouter
    let capture: DropCaptureCenter
    let store: Store

    var welcome: Bool { intake.welcomeActive }
    var types: [UTType] { welcome ? [.fileURL] : DropRouting.windowTypes }

    func perform(_ providers: [NSItemProvider]) {
        let (intake, capture, store) = (intake, capture, store)
        if welcome {
            IntakeDrop.load(providers) { intake.accept(urls: $0.filter(\.isFileURL), from: .welcome) }
            return
        }
        DropLoader.load(providers) { loaded in
            let split = DropRouting.split(loaded.files)
            if !split.intake.isEmpty { intake.accept(urls: split.intake, from: .windowDrop) }
            Self.present(split.captures + loaded.items, capture: capture, store: store)
        }
    }

    /// Opens the drop card on what was dropped, from the window or from a page's own drop target
    /// (`IntakeRouter.onCaptures`).
    static func present(_ items: [DropItem], capture: DropCaptureCenter, store: Store) {
        guard !items.isEmpty else { return }
        if capture.onSaved == nil {
            capture.onSaved = { [store] in Task { await store.refresh([.sources, .sourcesOverview]) } }
        }
        if !capture.present(items) { store.toast = Copy.Drop.busy }
    }
}

/// What a drop opens over the window: the dropped thing, its reason (when it is a picture or a link), Save. Never
/// closed by a click elsewhere (owner 2026-11-25, the notch panels' rule): Cancel, Esc, or a finished send close it.
struct DropCaptureOverlay: View {
    @Bindable var center: DropCaptureCenter

    var body: some View {
        ZStack {
            CicadaTheme.scrim.ignoresSafeArea().accessibilityHidden(true)
            DropCaptureCard(center: center)
        }
        .onExitCommand { center.close(byKey: true) }
    }
}

struct DropCaptureCard: View {
    @Bindable var center: DropCaptureCenter
    @State private var source: CGImage?
    @State private var art = false
    @FocusState private var writing: Bool

    static var width: CGFloat { CicadaTheme.scaled(440) }
    static var pictureHeight: CGFloat { CicadaTheme.scaled(168) }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            DitherPicture(source: source, art: art, scan: center.phase == .sending ? center.progress : nil)
                .frame(height: Self.pictureHeight)
                .clipShape(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
                .overlay(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                    .strokeBorder(CicadaTheme.ring(.resting), lineWidth: 1))
            subjectRow
            switch center.phase {
            case .asking: asking
            case .sending: DitherBar(progress: center.progress, running: true)
            case .done(let message):
                DitherBar(progress: 1, running: false)
                outcome(message, symbol: "checkmark.circle.fill", tint: CicadaTheme.success)
            case .failed(let message):
                outcome(message, symbol: "exclamationmark.circle", tint: CicadaTheme.textSecondary)
                HStack {
                    Spacer()
                    NeutralButton(title: Copy.Drop.close, size: .compact) { center.close() }
                }
            }
        }
        .padding(CicadaTheme.spacingLG)
        .frame(width: Self.width)
        .background(CicadaTheme.surface, in: CicadaTheme.shape(CicadaTheme.radiusLarge))
        .overlay(CicadaTheme.shape(CicadaTheme.radiusLarge).strokeBorder(CicadaTheme.ring(.floating), lineWidth: 1))
        .task(id: center.items.first.map(DropCaptureArt.key)) { await loadPicture() }
        .onAppear { writing = true }
    }

    private var subjectRow: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Image(systemName: DropCaptureArt.symbol(center.items))
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textTertiary)
                .accessibilityHidden(true)
            Text(DropCaptureArt.subject(center.items))
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .lineLimit(1)
                .truncationMode(.middle)
        }
    }

    @ViewBuilder private var asking: some View {
        if center.asksWhy {
            Text(Copy.SaveWhy.question)
                .font(CicadaTheme.headingFont)
                .foregroundStyle(CicadaTheme.textPrimary)
            // The notch's own chips (one component, so the save panel's revamp replaces both at once).
            SaveWhyReasonChips(reasons: center.options.reasons, isSelected: { center.chosen.contains($0) },
                               onTap: { center.toggle($0) }, palette: .window)
            // 2026-12-05 — the taste ladder: the notch's own rows, on a picture, a design site or The design.
            if center.showsTaste {
                SaveWhyTasteRows(chips: Dictionary(uniqueKeysWithValues: SaveWhyTasteRow.allCases.map {
                                     ($0, center.tasteChips($0)) }),
                                 isSelected: { center.isPicked($0, $1) }, onTap: { center.toggleTaste($0, $1) },
                                 palette: .window)
            }
        } else {
            Text(Copy.Drop.title)
                .font(CicadaTheme.headingFont)
                .foregroundStyle(CicadaTheme.textPrimary)
        }
        TextField(center.asksWhy ? Copy.Drop.wordsWhy : Copy.Drop.wordsNote, text: $center.words)
            .textFieldStyle(.plain)
            .font(CicadaTheme.bodyFont)
            .focused($writing)
            .padding(.horizontal, CicadaTheme.scaled(10))
            .frame(minHeight: CicadaTheme.scaled(32))
            .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            .overlay(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                .strokeBorder(CicadaTheme.ring(.input), lineWidth: 1))
            .onSubmit { center.send(byKey: true) }
            .accessibilityLabel(Copy.SaveWhy.wordsLabel)
        HStack(spacing: CicadaTheme.spacingSM) {
            // 2026-12-05 — "Not for me" where he is the one sending (owner yes): a reject kept as a save. Once tapped,
            // Save becomes Done, which never repeats it.
            if center.offersTaste {
                Toggle(Copy.Drop.notForMe, isOn: Binding(get: { center.rejected }, set: { _ in center.toggleReject() }))
                    .toggleStyle(.button)
                    .buttonStyle(.cicadaPlain)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(center.rejected ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                    .padding(.horizontal, CicadaTheme.scaled(10))
                    .padding(.vertical, CicadaTheme.scaled(5))
                    .background(Capsule().fill(center.rejected ? CicadaTheme.bgSelected : Color.clear))
                    .overlay(Capsule().strokeBorder(center.rejected ? CicadaTheme.ring(.strong)
                                                                    : CicadaTheme.ring(.resting), lineWidth: 1))
            }
            Spacer()
            TextButton(title: Copy.Drop.cancel) { center.close() }
            PrimaryActionButton(title: center.rejected ? Copy.Drop.done : Copy.Drop.save) { center.send() }
        }
    }

    private func outcome(_ message: String, symbol: String, tint: Color) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Image(systemName: symbol).foregroundStyle(tint).accessibilityHidden(true)
            Text(message)
                .font(CicadaTheme.rowFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }

    private func loadPicture() async {
        guard let first = center.items.first else { return }
        let box = CGSize(width: Self.width - 2 * CicadaTheme.spacingLG, height: Self.pictureHeight)
        let made = await DropCaptureArt.picture(for: first, box: box)
        source = made.image
        art = made.art
    }
}

/// What the card shows for a dropped thing: a picture's own pixels or a PDF's first page, else a small card of the
/// link or the words drawn as ink on clear (dithered in the ink colour).
enum DropCaptureArt {
    static func key(_ item: DropItem) -> String {
        switch item {
        case .file(let url, _): url.path
        case .pictureData(let data, let name): "\(name):\(data.count)"
        case .link(let url): url.absoluteString
        case .text(let text): String(text.prefix(80))
        }
    }

    static func symbol(_ items: [DropItem]) -> String {
        guard items.count == 1, let item = items.first else { return "square.stack" }
        switch item {
        case .file(_, .picture), .pictureData: return "photo"
        case .file(_, .document): return "doc.text"
        case .link: return "link"
        case .text: return "text.alignleft"
        }
    }

    static func subject(_ items: [DropItem]) -> String {
        guard items.count == 1, let item = items.first else { return Copy.Drop.many(items.count) }
        switch item {
        case .file(let url, _): return url.lastPathComponent
        case .pictureData(_, let name): return name.isEmpty ? Copy.Drop.picture : name
        case .link(let url): return LinkPaste.host(url) + (url.path.count > 1 ? url.path : "")
        case .text(let text): return Copy.Drop.textTitle(text)
        }
    }

    @MainActor
    static func picture(for item: DropItem, box: CGSize) async -> (image: CGImage?, art: Bool) {
        switch item {
        case .file(let url, .picture):
            return (await thumbnail { CGImageSourceCreateWithURL(url as CFURL, nil) }, false)
        case .pictureData(let data, _):
            return (await thumbnail { CGImageSourceCreateWithData(data as CFData, nil) }, false)
        case .file(let url, .document):
            if url.pathExtension.lowercased() == "pdf" {
                // The first page, top of the page filling the card's width on white (an aspect-fill of the whole page
                // showed its blank middle band, and a transparent page dithered to nothing); a PDF that will not open
                // gets the document glyph and its name instead, never an empty box.
                let page = await Task.detached(priority: .userInitiated) { pdfFirstPage(url: url, box: box) }.value
                if let page { return (page, false) }
                return (render(DocumentArt(name: url.lastPathComponent), box: box), true)
            }
            let head = await Task.detached(priority: .userInitiated) { () -> String in
                guard let handle = try? FileHandle(forReadingFrom: url) else { return "" }
                defer { try? handle.close() }
                let data = (try? handle.read(upToCount: 1200)) ?? Data()
                return String(decoding: data, as: UTF8.self)
            }.value
            return (render(WordsArt(text: head), box: box), true)
        case .link(let url):
            return (render(LinkArt(url: url), box: box), true)
        case .text(let text):
            return (render(WordsArt(text: text), box: box), true)
        }
    }

    /// The first page of a PDF as a picture the size of the card's picture well (at 2x): the page's top, full width,
    /// on white. Nil when the file has no first page to draw. Pure and offscreen; tested.
    nonisolated static func pdfFirstPage(url: URL, box: CGSize) -> CGImage? {
        guard let page = PDFDocument(url: url)?.page(at: 0) else { return nil }
        let width = max(1, Int(box.width * 2)), height = max(1, Int(box.height * 2))
        let thumb = page.thumbnail(of: NSSize(width: CGFloat(width), height: CGFloat(width) * 4), for: .mediaBox)
        guard thumb.size.width > 0, thumb.size.height > 0,
              let cg = thumb.cgImage(forProposedRect: nil, context: nil, hints: nil),
              let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        ctx.setFillColor(CGColor(gray: 1, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
        let drawnHeight = CGFloat(width) * thumb.size.height / thumb.size.width
        // Origin is bottom left: a page taller than the well sits with its top at the well's top; a shorter one centres.
        let y = drawnHeight >= CGFloat(height) ? CGFloat(height) - drawnHeight : (CGFloat(height) - drawnHeight) / 2
        ctx.interpolationQuality = .high
        ctx.draw(cg, in: CGRect(x: 0, y: y, width: CGFloat(width), height: drawnHeight))
        return ctx.makeImage()
    }

    private static func thumbnail(_ open: @escaping @Sendable () -> CGImageSource?) async -> CGImage? {
        await Task.detached(priority: .userInitiated) {
            guard let source = open() else { return nil }
            return CGImageSourceCreateThumbnailAtIndex(source, 0, [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
                kCGImageSourceThumbnailMaxPixelSize: 900,
            ] as CFDictionary)
        }.value
    }

    @MainActor
    private static func render(_ view: some View, box: CGSize) -> CGImage? {
        let renderer = ImageRenderer(content: view.foregroundStyle(CicadaTheme.maskInk).frame(width: box.width, height: box.height))
        renderer.scale = 2
        return renderer.cgImage
    }

    /// A document that cannot be drawn: its glyph and its name.
    struct DocumentArt: View {
        let name: String
        var body: some View {
            VStack(spacing: 6) {
                Image(systemName: "doc.text").font(CicadaTheme.font(size: 34, weight: .medium))
                Text(name).font(CicadaTheme.metaFont).lineLimit(1).truncationMode(.middle)
            }
            .padding(.horizontal, CicadaTheme.spacingXL)
        }
    }

    /// A link as a card: its glyph, its site, its path.
    private struct LinkArt: View {
        let url: URL
        var body: some View {
            VStack(spacing: 6) {
                Image(systemName: "link").font(CicadaTheme.font(size: 34, weight: .medium))
                Text(LinkPaste.host(url)).font(CicadaTheme.font(size: 22, weight: .semibold)).lineLimit(1)
                if url.path.count > 1 {
                    Text(url.path).font(CicadaTheme.metaFont).lineLimit(1).truncationMode(.middle).opacity(0.6)
                }
            }
            .padding(.horizontal, CicadaTheme.spacingXL)
        }
    }

    /// Words as a page: the first lines, left aligned.
    private struct WordsArt: View {
        let text: String
        var body: some View {
            Text(text)
                .font(CicadaTheme.font(size: 15))
                .lineLimit(6)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                .padding(18)
        }
    }
}
