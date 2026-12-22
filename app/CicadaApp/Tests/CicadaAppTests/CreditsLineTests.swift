import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G268 — the Credits line names only who agreed to it, from the app's own bundle, and is not there for nobody.
@MainActor
final class CreditsLineTests: XCTestCase {
    /// Made-up names, in the file's order.
    static let twenty = ["ada", "ben", "cy", "dee", "eli", "fay", "gus", "hal", "ida", "jo", "kit", "lou", "mia", "ned",
                         "ora", "pip", "quinn", "rae", "sol", "tess"].map { "\($0)-example" }

    func testOnlyLinesThatSayAppAreNamed() {
        XCTAssertEqual(SponsorCredits.parse("# x app\n\nada-example app readme\nben-example readme\ncy-example app\n"),
                       ["ada-example", "cy-example"])
        XCTAssertEqual(SponsorCredits.parse("# nobody yet\n"), [])
    }

    func testTheAppReadsItsOwnBundledFile() throws {
        let url = try XCTUnwrap(Bundle.cicadaResources.cicadaResource("sponsors", ext: "txt", in: "credits"))
        XCTAssertEqual(SponsorCredits.names, SponsorCredits.parse(try String(contentsOf: url, encoding: .utf8)))
    }

    func testTheWordsForOneAndForSeveral() {
        XCTAssertEqual(Copy.credits(["ada-example"]), "Credits: thanks to ada-example for supporting Cicada.")
        XCTAssertEqual(Copy.credits(["ada-example", "ben-example", "cy-example"]),
                       "Credits: thanks to ada-example, ben-example and cy-example for supporting Cicada.")
    }

    func testSearchFindsCreditsOnlyWhenThereIsSomeoneToName() {
        XCTAssertFalse(SettingsIndex.dynamicEntries(connections: [], sponsors: []).contains { $0.id == .credits })
        let named = SettingsIndex.dynamicEntries(connections: [], sponsors: ["ada-example"])
        XCTAssertEqual(SettingsIndex.search("credits", in: SettingsIndex.staticEntries + named).first?.entry.id, .credits)
    }

    func testNobodyDrawsNothing() {
        XCTAssertEqual(NSHostingView(rootView: CreditsLine(names: [])).fittingSize.height, 0)
        XCTAssertGreaterThan(NSHostingView(rootView: CreditsLine(names: ["ada-example"])).fittingSize.height, 0)
    }

    /// The whole General page offscreen, for review: nobody, one and twenty made-up names, light and dark. Written only
    /// when `CREDITS_RENDER_DIR` names a folder.
    func testRenderTheGeneralPageForReview() throws {
        guard let dir = ProcessInfo.processInfo.environment["CREDITS_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set CREDITS_RENDER_DIR to write the review renders")
        }
        let defaults = try XCTUnwrap(TestDefaults.suite("cicada.test.credits.\(UUID().uuidString)"))
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let runtime = CicadaRuntime.developer(codeRoot: URL(fileURLWithPath: "/x/cicada"))
        defer { CicadaTheme.mode = .dark }
        for mode in [AppColorScheme.light, .dark] {
            CicadaTheme.mode = mode
            for (label, names) in [("nobody", []), ("one", ["ada-example"]), ("twenty", Self.twenty)] {
                let size = CGSize(width: 760, height: 900)
                let page = SettingsGeneralView(sponsors: names)
                    .frame(width: size.width, height: size.height, alignment: .topLeading)
                    .background(CicadaTheme.bgBase)
                    .environment(store)
                    .environment(LoginItemService(control: FakeLoginItem(), defaults: defaults))
                    .environment(BackendAgentService(runner: FakeRunner(), runtime: runtime,
                                                     plistURL: URL(fileURLWithPath: "/nonexistent/agent.plist"), uid: 501,
                                                     memoryRoot: { nil }, envFileContents: { nil }, onInstalled: {}))
                    .environment(UpdateService(runtime: runtime, repoConfigured: false, currentVersion: "0.3.0",
                                               defaults: defaults, dependencies: UpdateServiceTests.Fakes().dependencies()))
                    .environment(AppRouter())
                    .environment(TourController(defaults: defaults))
                    .environment(SetupRunner())
                    .environment(LocalInventory(probes: LocalInventoryProbes(
                        wiring: { nil }, isInstalled: { _ in false }, browserPresence: { _ in .absent },
                        claudeDesktopHasCicada: { nil })))
                    .environment(BrowserWatcher(defaults: defaults, channels: []))
                    .environment(IntakeRouter(api: FakeIntakeAPI()))
                    .environment(GraphViewModel(store: store))
                    .environment(\.colorScheme, mode == .dark ? .dark : .light)
                let host = NSHostingView(rootView: page)
                host.frame = NSRect(origin: .zero, size: size)
                let window = NSWindow(contentRect: host.frame.offsetBy(dx: -20_000, dy: -20_000), styleMask: [.borderless],
                                      backing: .buffered, defer: false)
                window.appearance = NSAppearance(named: mode == .dark ? .darkAqua : .aqua)
                window.contentView = host
                host.layoutSubtreeIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.3))
                let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
                host.cacheDisplay(in: host.bounds, to: rep)
                try XCTUnwrap(rep.representation(using: .png, properties: [:]))
                    .write(to: URL(fileURLWithPath: dir).appendingPathComponent("general-\(label)-\(mode == .dark ? "dark" : "light").png"))
            }
        }
    }
}
