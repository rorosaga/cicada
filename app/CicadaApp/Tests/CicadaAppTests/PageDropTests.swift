import AppKit
import PDFKit
import XCTest
@testable import CicadaApp

/// Drop anywhere on a page opens the card (owner 2026-12-05, G91 follow-ups): a page's own drop targets keep only what
/// they use and hand the rest up; the PDF card draws its first page, or a document glyph and the name.
@MainActor
final class PageDropTests: XCTestCase {
    private var folder: URL!

    override func setUp() async throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("pagedrop-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: folder) }

    private func router() -> (IntakeRouter, () -> [DropItem]) {
        let router = IntakeRouter(api: FakeIntakeAPI(), home: folder)
        var carded: [DropItem] = []
        router.onCaptures = { carded += $0 }
        router.onMedia = { _ in }
        return (router, { carded })
    }

    private func pngData() -> Data {
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 4, pixelsHigh: 4, bitsPerSample: 8, samplesPerPixel: 4,
                                   hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0,
                                   bitsPerPixel: 0)!
        return rep.representation(using: .png, properties: [:])!
    }

    func testAPageTargetTakesEveryTypeTheWindowTakes() {
        XCTAssertEqual(PageDrop.types, DropRouting.windowTypes)
        XCTAssertTrue(PageDrop.types.contains(.url) && PageDrop.types.contains(.plainText))
    }

    func testALinkAndWordsDroppedOnAPageGoUpToTheCard() {
        let (router, carded) = router()
        let link = URL(string: "https://example.com/alpha")!
        PageDrop.handOver(.init(files: [], items: [.link(link), .text("some words")]), intake: router)
        XCTAssertEqual(carded(), [.link(link), .text("some words")])
    }

    func testAPageKeepsItsFirstPictureAndHandsUpTheRest() throws {
        let (router, carded) = router()
        let pdf = folder.appendingPathComponent("paper.pdf")
        try Data("%PDF".utf8).write(to: pdf)
        var kept: [NSImage] = []
        PageDrop.handOver(.init(files: [pdf], items: [.pictureData(pngData(), name: "a"), .pictureData(pngData(), name: "b"),
                                                      .text("words")]),
                          intake: router, takesPicture: true) { kept.append($0) }
        XCTAssertEqual(kept.count, 1, "one picture is the page's look")
        XCTAssertEqual(carded().count, 3, "the document, the second picture and the words reach the card")
        XCTAssertTrue(carded().contains(.file(pdf, .document)))
        XCTAssertTrue(carded().contains(.text("words")))
    }

    func testAPageThatTakesNoPictureHandsUpEvery() {
        let (router, carded) = router()
        var kept = 0
        PageDrop.handOver(.init(files: [], items: [.pictureData(pngData(), name: "a")]), intake: router) { _ in kept += 1 }
        XCTAssertEqual(kept, 0)
        XCTAssertEqual(carded().count, 1)
    }

    // MARK: the PDF card's preview

    private func pdf(named name: String, text: String?) throws -> URL {
        let url = folder.appendingPathComponent(name)
        var box = CGRect(x: 0, y: 0, width: 612, height: 792)
        let ctx = try XCTUnwrap(CGContext(url as CFURL, mediaBox: &box, nil))
        ctx.beginPDFPage(nil)
        if let text {
            let string = NSAttributedString(string: text, attributes: [.font: NSFont.boldSystemFont(ofSize: 40),
                                                                       .foregroundColor: NSColor.black])
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
            string.draw(at: NSPoint(x: 40, y: 700))
            NSGraphicsContext.restoreGraphicsState()
        }
        ctx.endPDFPage()
        ctx.closePDF()
        return url
    }

    private func darkPixels(_ image: CGImage) -> Int {
        let width = image.width, height = image.height
        var bytes = [UInt8](repeating: 255, count: width * height * 4)
        let ctx = CGContext(data: &bytes, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4,
                            space: CGColorSpaceCreateDeviceRGB(),
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        ctx.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
        return stride(from: 0, to: bytes.count, by: 4).filter { bytes[$0] < 100 && bytes[$0 + 3] > 200 }.count
    }

    func testThePDFCardDrawsTheTopOfTheFirstPageOnWhite() throws {
        let url = try pdf(named: "paper.pdf", text: "Alpha paper")
        let box = CGSize(width: 408, height: 168)
        let image = try XCTUnwrap(DropCaptureArt.pdfFirstPage(url: url, box: box))
        XCTAssertEqual(image.width, 816)
        XCTAssertEqual(image.height, 336)
        XCTAssertGreaterThan(darkPixels(image), 200, "the title at the page's top is drawn, not a blank band")
        // The corner is the page's white, not clear.
        var corner = [UInt8](repeating: 0, count: 4)
        let ctx = CGContext(data: &corner, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        ctx.draw(image, in: CGRect(x: -image.width + 1, y: -image.height + 1, width: image.width, height: image.height))
        XCTAssertEqual(corner[3], 255)
        XCTAssertGreaterThan(corner[0], 240)
    }

    func testAPDFThatWillNotOpenGetsTheDocumentGlyphAndItsName() async throws {
        let broken = folder.appendingPathComponent("broken.pdf")
        try Data("not a pdf".utf8).write(to: broken)
        XCTAssertNil(DropCaptureArt.pdfFirstPage(url: broken, box: CGSize(width: 408, height: 168)))
        let box = CGSize(width: 408, height: 168)
        let made = await DropCaptureArt.picture(for: .file(broken, .document), box: box)
        let image = try XCTUnwrap(made.image, "a glyph card, never an empty box")
        XCTAssertTrue(made.art)
        XCTAssertGreaterThan(image.width, 0)
    }

    func testAnOpenablePDFIsShownAsAPictureNotInk() async throws {
        let url = try pdf(named: "ok.pdf", text: "Alpha")
        let made = await DropCaptureArt.picture(for: .file(url, .document), box: CGSize(width: 408, height: 168))
        XCTAssertNotNil(made.image)
        XCTAssertFalse(made.art)
    }
}
