import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Drop anything (owner 2026-12-05): what a drop becomes, the card's send, and the dither's own pieces.
final class FakeDropAPI: DropCaptureAPI, @unchecked Sendable {
    struct File: Equatable { let filename: String; let why: DropWhy?; let caption: String? }
    private let lock = NSLock()
    private var _files: [File] = []
    private var _links: [(String, DropWhy?)] = []
    private var _notes: [(String, String)] = []
    var failLinks = false
    /// 2026-12-05 — the options the backend answers (`taste` set: a backend that knows the taste ladder).
    var options: SavedWhyOptions = .basic

    var files: [File] { lock.withLock { _files } }
    var links: [(String, DropWhy?)] { lock.withLock { _links } }
    var notes: [(String, String)] { lock.withLock { _notes } }

    func captureDropped(data: Data, filename: String, id: String, why: DropWhy?, caption: String?) async throws {
        lock.withLock { _files.append(File(filename: filename, why: why, caption: caption)) }
    }
    func saveDroppedLink(_ url: String, why: DropWhy?) async throws {
        if failLinks { throw APIError.serverUnreachable }
        lock.withLock { _links.append((url, why)) }
    }
    func captureDroppedText(_ text: String, title: String, id: String) async throws {
        lock.withLock { _notes.append((text, title)) }
    }
    func savedWhyOptions() async throws -> SavedWhyOptions { options }
}

@MainActor
final class DropCaptureTests: XCTestCase {
    private var folder: URL!

    override func setUp() async throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("drop-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    }

    override func tearDown() async throws { try? FileManager.default.removeItem(at: folder) }

    private func file(_ name: String, _ bytes: Data = Data("synthetic words".utf8)) throws -> URL {
        let url = folder.appendingPathComponent(name)
        try bytes.write(to: url)
        return url
    }

    private func eventually(_ what: String, _ condition: @MainActor () -> Bool) async throws {
        for _ in 0..<200 where !condition() { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertTrue(condition(), what)
    }

    // MARK: Routing

    /// Real drag test (2026-12-05): a page's own drop target (Sleep's room, an empty page) wins the drop over the
    /// window's, so its pictures and documents must reach the drop card through the router, not search or the import.
    func testAPageDropHandsPicturesAndDocumentsToTheCard() throws {
        let png = try file("shot.png"), pdf = try file("paper.pdf")
        let router = IntakeRouter(api: FakeIntakeAPI(), home: folder)
        var carded: [DropItem] = [], media: [URL] = []
        router.onCaptures = { carded += $0 }
        router.onMedia = { media += $0 }
        for origin: IntakeOrigin in [.sleepRoom, .emptyState(.graph), .home, .dock, .windowDrop] {
            carded = []
            XCTAssertEqual(router.accept(urls: [png, pdf], from: origin), .accepted, "\(origin)")
            XCTAssertEqual(carded, [.file(png, .picture), .file(pdf, .document)], "\(origin)")
        }
        XCTAssertEqual(media, [], "a dropped picture is a save, never only added to search")
    }

    func testTheWelcomeAndThePickersKeepTheirFiles() throws {
        let png = try file("shot.png")
        let router = IntakeRouter(api: FakeIntakeAPI(), home: folder)
        var carded: [DropItem] = []
        router.onCaptures = { carded += $0 }
        router.onMedia = { _ in }
        for origin: IntakeOrigin in [.welcome, .fileMenu, .feedPlus(nil), .onboardingRow] {
            _ = router.accept(urls: [png], from: origin)
        }
        XCTAssertEqual(carded, [])
    }

    /// The window's delegate reads the Welcome from the router at drop time: one made while the Welcome showed must
    /// take anything once it closed (the stale `showFirstRun` that sent every drop to the Welcome's door).
    func testTheWindowDropReadsTheWelcomeLive() {
        let router = IntakeRouter(api: FakeIntakeAPI(), home: folder)
        router.welcomeActive = true
        let drop = WindowDrop(intake: router, capture: DropCaptureCenter(api: FakeDropAPI(), hold: {}), store: Store())
        XCTAssertEqual(drop.types, [.fileURL])
        router.welcomeActive = false
        XCTAssertEqual(drop.types, DropRouting.windowTypes)
    }


    func testPicturesAndDocumentsAreSavesAndExportsKeepTheIntakeDoor() throws {
        let png = try file("shot.png"), webp = try file("art.webp"), pdf = try file("paper.pdf")
        let txt = try file("thoughts.txt"), md = try file("notes.md")
        let zip = try file("export.zip"), json = try file("conversations.json"), mov = try file("clip.mov")
        let tiktok = try file("Favorite Videos.txt")
        let dir = folder.appendingPathComponent("takeout")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)

        let split = DropRouting.split([png, webp, pdf, txt, md, zip, json, mov, tiktok, dir])
        XCTAssertEqual(split.captures, [.file(png, .picture), .file(webp, .picture), .file(pdf, .document),
                                        .file(txt, .document), .file(md, .document)])
        XCTAssertEqual(split.intake, [zip, json, mov, tiktok, dir])
    }

    func testDraggedWordsAreALinkOnlyWhenTheyAreOneLink() {
        XCTAssertEqual(DropRouting.item(forText: "  https://example.com/a  "),
                       .link(URL(string: "https://example.com/a")!))
        XCTAssertEqual(DropRouting.item(forText: "read https://example.com later"),
                       .text("read https://example.com later"))
        XCTAssertNil(DropRouting.item(forText: "   "))
        XCTAssertNil(DropRouting.item(forURL: URL(fileURLWithPath: "/tmp/x.png")))
        XCTAssertNil(DropRouting.item(forURL: URL(string: "javascript:alert(1)")!))
    }

    func testOnlyAPictureOrALinkAsksWhy() {
        XCTAssertTrue(DropItem.link(URL(string: "https://example.com")!).asksWhy)
        XCTAssertTrue(DropItem.pictureData(Data(), name: "p").asksWhy)
        XCTAssertFalse(DropItem.text("words").asksWhy)
        XCTAssertFalse(DropItem.file(URL(fileURLWithPath: "/a.pdf"), .document).asksWhy)
    }

    func testAPictureNeedsNoReencodeUnlessItsTypeOrSizeAsks() {
        let jpeg = Data([0xFF, 0xD8, 0xFF, 0xE0, 0, 0, 0, 0])
        XCTAssertEqual(DropPictureBytes.prepare(jpeg, name: "a.jpg")?.name, "a.jpg")
        XCTAssertEqual(DropPictureBytes.prepare(jpeg, name: "Picture")?.name, "Picture.jpg", "named by its bytes")
        XCTAssertNil(DropPictureBytes.prepare(Data("not a picture".utf8), name: "x.gif"))
    }

    // MARK: The card

    func testOneSendCarriesTheReasonInTheSamePostForEveryPictureAndLink() async throws {
        let api = FakeDropAPI()
        let center = DropCaptureCenter(api: api, now: { Date(timeIntervalSince1970: 1_800_000_000) }, hold: {})
        let png = try file("shot.png", Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]))
        center.present([.file(png, .picture), .link(URL(string: "https://example.com/post")!)])
        XCTAssertTrue(center.asksWhy)
        center.toggle("someday")
        center.toggle("design")
        center.words = "for the layout"
        center.send()
        XCTAssertEqual(center.phase, .sending)
        try await eventually("the card closes after its hold") { !center.isPresented }

        let why = DropWhy(answer: SavedWhyAnswer(reasons: ["design", "someday"], text: "for the layout"),
                          at: Date(timeIntervalSince1970: 1_800_000_000))
        XCTAssertEqual(Set(why.json.keys), ["reasons", "text", "at"], "the save routes refuse any other key")
        XCTAssertEqual(api.files, [.init(filename: "shot.png", why: why, caption: nil)], "the options' order, not taps'")
        XCTAssertEqual(api.links.map(\.0), ["https://example.com/post"])
        XCTAssertEqual(api.links.first?.1, why)
    }

    func testAPictureShowsTheTasteRowsAndNotForMeIsKeptAsASave() async throws {
        let api = FakeDropAPI()
        api.options.taste = .init(feels: [.init(label: "Tense")], ingredients: [.init(label: "Grain")])
        let center = DropCaptureCenter(api: api, now: { Date(timeIntervalSince1970: 1_800_000_000) }, hold: {})
        let png = try file("shot.png", Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]))
        center.present([.file(png, .picture)])
        try await eventually("the options arrive") { center.offersTaste }
        XCTAssertTrue(center.showsTaste, "a picture is a design save: the rows show at once, nothing ticked")
        XCTAssertTrue(center.chosen.isEmpty)
        XCTAssertEqual(center.tasteChips(.feels), ["Tense"])
        XCTAssertEqual(center.tasteChips(.feelsLike), [], "no invented taste")
        center.toggleTaste(.ingredients, "Grain")
        center.toggleReject()
        center.send()
        try await eventually("the card closes after its hold") { !center.isPresented }
        let why = try XCTUnwrap(api.files.first?.why)
        XCTAssertEqual(why.json["stance"] as? String, "reject")
        XCTAssertEqual(why.json["ingredients"] as? [String], ["Grain"])
        XCTAssertNil(why.json["reasons"], "a reject alone is the reason")
        XCTAssertFalse(center.rejected, "the next drop starts as a like")
    }

    func testWithoutTasteOptionsTheCardSendsWhatItAlwaysDid() async throws {
        let api = FakeDropAPI()
        let center = DropCaptureCenter(api: api, hold: {})
        center.present([.link(URL(string: "https://dribbble.com/shots/1")!)])
        center.toggleReject()
        center.toggleTaste(.feels, "Tense")
        XCTAssertFalse(center.offersTaste)
        XCTAssertFalse(center.showsTaste)
        XCTAssertNil(center.why, "nothing chosen: an older backend is never sent a taste field")
    }

    func testWordsAreANoteAndADocumentsWordsAreItsCaption() async throws {
        let api = FakeDropAPI()
        let center = DropCaptureCenter(api: api, hold: {})
        let pdf = try file("paper.pdf")
        center.present([.text("a line of words\nand more"), .file(pdf, .document)])
        XCTAssertFalse(center.asksWhy)
        center.words = "from the talk"
        center.send(byKey: true)
        XCTAssertTrue(center.closedByKey)
        try await eventually("sent") { !center.isPresented }
        XCTAssertEqual(api.notes.first?.0, "a line of words\nand more\n\nNote: from the talk")
        XCTAssertEqual(api.notes.first?.1, "a line of words")
        XCTAssertEqual(api.files, [.init(filename: "paper.pdf", why: nil, caption: "from the talk")])
    }

    func testAFailedSendStaysOpenAndSaysSo() async throws {
        let api = FakeDropAPI()
        api.failLinks = true
        let center = DropCaptureCenter(api: api, hold: {})
        center.present([.link(URL(string: "https://example.com")!)])
        center.send()
        try await eventually("failed") { if case .failed = center.phase { return true }; return false }
        XCTAssertTrue(center.isPresented)
        center.close()
        XCTAssertFalse(center.isPresented)
    }

    func testCancelSendsNothingAndASecondDropJoinsAnOpenCard() {
        let api = FakeDropAPI()
        let center = DropCaptureCenter(api: api, hold: {})
        XCTAssertTrue(center.present([.text("one")]))
        XCTAssertTrue(center.present([.text("two")]))
        XCTAssertEqual(center.items.count, 2)
        center.close(byKey: true)
        XCTAssertFalse(center.isPresented)
        XCTAssertTrue(api.notes.isEmpty)
    }

    // MARK: The dither

    func testTheBayerMatrixIsAPermutationBuiltByItsRule() {
        XCTAssertEqual(Bayer.matrix.count, 8)
        XCTAssertEqual(Set(Bayer.matrix.flatMap { $0 }), Set(0..<64))
        XCTAssertEqual(Array(Bayer.matrix[0].prefix(4)), [0, 32, 8, 40], "the standard first row")
        XCTAssertEqual(Bayer.threshold(-1, -1), Bayer.threshold(7, 7), "wraps both ways for the crawl")
        XCTAssertGreaterThan(Bayer.threshold(0, 0), 0)
        XCTAssertLessThan(Bayer.threshold(7, 7), 1)
    }

    func testTheBarHeadDissolvesAndAFullBarIsSolid() {
        XCTAssertEqual(DitherBar.coverage(column: 0, head: 50, full: false), 1)
        XCTAssertEqual(DitherBar.coverage(column: 60, head: 50, full: false), 0)
        let edge = DitherBar.coverage(column: 45, head: 50, full: false)
        XCTAssertTrue(edge > 0 && edge < 1)
        XCTAssertEqual(DitherBar.coverage(column: 99, head: 0, full: true), 1)
    }

    func testDitherLevelsResolveCoarseToFineAndKeepTheCellsSquare() throws {
        let ctx = try XCTUnwrap(CGContext(data: nil, width: 64, height: 40, bitsPerComponent: 8, bytesPerRow: 0,
                                          space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        ctx.setFillColor(CGColor(gray: 0.5, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: 64, height: 40))
        let source = try XCTUnwrap(ctx.makeImage())
        let levels = try XCTUnwrap(DitherLevels.make(from: source, size: CGSize(width: 320, height: 200), art: false,
                                                     dark: false))
        XCTAssertEqual(levels.steps, 5)
        XCTAssertEqual(levels.levels.map(\.image.width), [40, 80, 107, 160])
        XCTAssertEqual(levels.levels.map(\.tinted), [true, true, true, false])
        let art = try XCTUnwrap(DitherLevels.make(from: source, size: CGSize(width: 320, height: 200), art: true,
                                                  dark: true))
        XCTAssertEqual(art.steps, 4, "a card of words has no colour step")
        XCTAssertTrue(art.final.tinted)
    }

    /// Evidence only: with `DROP_FRAMES_DIR` set, writes the reveal's steps for a synthetic picture as one PNG strip
    /// (each step drawn at 2x with its cells kept square, a mask's ink in black). Skipped otherwise.
    func testWritesTheRevealAsAFrameStripWhenAsked() throws {
        guard let dir = ProcessInfo.processInfo.environment["DROP_FRAMES_DIR"] else {
            throw XCTSkip("set DROP_FRAMES_DIR to write the strip")
        }
        let w = 320, h = 200
        let src = try XCTUnwrap(CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                                          space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        let colors = [CGColor(red: 0.95, green: 0.62, blue: 0.30, alpha: 1), CGColor(red: 0.20, green: 0.35, blue: 0.70, alpha: 1)]
        let gradient = try XCTUnwrap(CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(), colors: colors as CFArray,
                                                locations: [0, 1]))
        src.drawLinearGradient(gradient, start: .zero, end: CGPoint(x: w, y: h), options: [])
        src.setFillColor(CGColor(gray: 0.98, alpha: 1))
        src.fillEllipse(in: CGRect(x: 200, y: 110, width: 70, height: 70))
        src.setFillColor(CGColor(gray: 0.08, alpha: 1))
        src.fill(CGRect(x: 30, y: 20, width: 120, height: 60))
        let source = try XCTUnwrap(src.makeImage())
        let levels = try XCTUnwrap(DitherLevels.make(from: source, size: CGSize(width: w, height: h), art: false,
                                                     dark: false))
        let gap = 16, scale = 2
        let out = try XCTUnwrap(CGContext(data: nil, width: (w * scale + gap) * levels.steps - gap, height: h * scale,
                                          bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        out.setFillColor(CGColor(gray: 1, alpha: 1))
        out.fill(CGRect(x: 0, y: 0, width: out.width, height: out.height))
        out.interpolationQuality = .none
        for step in 0..<levels.steps {
            let rect = CGRect(x: step * (w * scale + gap), y: 0, width: w * scale, height: h * scale)
            out.setFillColor(CGColor(red: 0.95, green: 0.95, blue: 0.94, alpha: 1))
            out.fill(rect)
            let level = levels.level(step)
            out.draw(level.image, in: rect)   // a mask's ink is black already; the app tints it
        }
        let image = try XCTUnwrap(out.makeImage())
        let url = URL(fileURLWithPath: dir).appendingPathComponent("dither-reveal-strip.png")
        let dest = try XCTUnwrap(CGImageDestinationCreateWithURL(url as CFURL, "public.png" as CFString, 1, nil))
        CGImageDestinationAddImage(dest, image, nil)
        XCTAssertTrue(CGImageDestinationFinalize(dest))
    }

    func testTheDitherRevealSitsInsideTheBudget() {
        XCTAssertLessThanOrEqual(CicadaMotion.ditherRevealDuration, 0.3)
        XCTAssertGreaterThanOrEqual(CicadaMotion.ditherFrameInterval, 1.0 / 30.0)
    }
}
