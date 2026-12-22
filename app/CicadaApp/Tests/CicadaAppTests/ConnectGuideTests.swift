import XCTest
@testable import CicadaApp

final class ConnectGuideTests: XCTestCase {
    private func node(_ role: String, _ words: String..., y: CGFloat = 100) -> GuideNode {
        GuideNode(role: role, words: words, frame: CGRect(x: 40, y: y, width: 120, height: 28))
    }

    func testEveryProviderEndsOnTheCodeAndOpensItsOwnPage() {
        for provider in ConnectProvider.allCases {
            let steps = ConnectGuide.steps(for: provider)
            XCTAssertEqual(steps.last?.kind, .code, provider.rawValue)
            XCTAssertEqual(Set(steps.map(\.id)).count, steps.count, provider.rawValue)
            // A custom app has no page of the provider's own to point at.
            let noPage = provider == .custom
            XCTAssertTrue(steps.filter { $0.kind == .onPage }.allSatisfy { !$0.targets.isEmpty || noPage })
            if !noPage {
                XCTAssertEqual(steps.first?.kind, .open, provider.rawValue)
                XCTAssertNotNil(provider.openURL(serverURL: "https://mac.example.ts.net/mcp"))
                XCTAssertFalse(provider.hosts.isEmpty, provider.rawValue)  // else the guide has nothing to run on
            }
            // Owner 2026-12-01: no em dash in anything the app says.
            XCTAssertFalse(steps.contains { $0.text.contains("\u{2014}") }, provider.rawValue)
        }
    }

    func testAControlWinsOverTextThatOnlySaysTheLabel() {
        let text = node("AXStaticText", "Add custom connector", y: 50)
        let button = node("AXButton", "Add custom connector", y: 300)
        XCTAssertEqual(GuideMatch.best(for: ["Add custom connector"], in: [text, button])?.node, button)
    }

    func testLabelsAreTriedInOrderAndFoldCaseAndSpacing() {
        let add = node("AXButton", "Add", y: 10)
        let custom = node("AXMenuItem", "  add   CUSTOM connector  Beta", y: 200)
        let hit = GuideMatch.best(for: ["Add custom connector", "Add"], in: [add, custom])
        XCTAssertEqual(hit?.label, "Add custom connector")
        XCTAssertEqual(hit?.node, custom)
        // Text only matches whole: "Add" never matches "Address".
        XCTAssertNil(GuideMatch.best(for: ["Add"], in: [node("AXStaticText", "Address")]))
        XCTAssertNil(GuideMatch.best(for: ["Add"], in: [node("AXButton", "Address")]))
    }

    func testAnInvisibleNodeIsNeverPointedAt() {
        let hidden = GuideNode(role: "AXButton", words: ["Next"], frame: CGRect(x: 0, y: 0, width: 0, height: 0))
        XCTAssertNil(GuideMatch.best(for: ["Next"], in: [hidden]))
    }

    func testTheGuideMovesAheadWhenThePersonDidButNeverBack() {
        let steps = ConnectGuide.steps(for: .claude).filter { $0.kind == .onPage }
        let dialog = [node("AXTextField", "Remote MCP server URL"), node("AXButton", "Add")]
        XCTAssertEqual(ConnectGuideController.furthest(steps: steps, from: 0, nodes: dialog), 1)
        // A plain "Add" is on every page: it never pulls the guide back or forward.
        XCTAssertEqual(ConnectGuideController.furthest(steps: steps, from: 2, nodes: [node("AXButton", "Add")]), 2)
        XCTAssertEqual(ConnectGuideController.furthest(steps: steps, from: 0, nodes: [node("AXButton", "Add")]), 0)
    }

    func testTheSheetsCurrentStep() {
        XCTAssertEqual(ConnectGuide.current(for: .claude, opened: false, waiting: false, pageStep: nil), 1)
        XCTAssertEqual(ConnectGuide.current(for: .claude, opened: true, waiting: false, pageStep: nil), 2)
        XCTAssertEqual(ConnectGuide.current(for: .claude, opened: true, waiting: false, pageStep: 4), 4)
        XCTAssertEqual(ConnectGuide.current(for: .claude, opened: false, waiting: true, pageStep: nil), 5)
        XCTAssertEqual(ConnectGuide.current(for: .custom, opened: false, waiting: false, pageStep: nil), 1)
    }

    func testAccessibilityFramesFlipToAppKit() {
        let frame = GuideMatch.appKitFrame(CGRect(x: 10, y: 100, width: 50, height: 20), primaryHeight: 900)
        XCTAssertEqual(frame, CGRect(x: 10, y: 780, width: 50, height: 20))
    }

    func testTheConnectionPulseTravelsLeftToRight() {
        XCTAssertGreaterThan(ConnectHero.brightness(dot: 0, of: 5, phase: 0), ConnectHero.brightness(dot: 4, of: 5, phase: 0))
        XCTAssertGreaterThan(ConnectHero.brightness(dot: 4, of: 5, phase: 1), ConnectHero.brightness(dot: 0, of: 5, phase: 1))
        XCTAssertEqual(ConnectHero.brightness(dot: 2, of: 5, phase: 0.5), 1, accuracy: 0.001)
    }
}
