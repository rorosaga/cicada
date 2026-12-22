import CoreLocation
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Settings → Privacy & data → "What Cicada asks for online": the switches, and Off meaning no request for the three
/// things the Mac app asks itself. The backend's own gates are `api/tests/test_outbound.py`.
@MainActor
final class OutboundSwitchesTests: XCTestCase {
    private static func response(_ changes: [String: Bool] = [:]) -> OutboundResponse {
        OutboundResponse(switches: (OutboundSwitch.ID.online + [OutboundSwitch.ID.usage])
            .map { OutboundSwitch(id: $0, on: changes[$0] ?? true) })
    }

    func testTheWireDecodesAndAnAbsentFieldIsNeverAYes() throws {
        let json = #"{"switches":[{"id":"logos","on":false,"fixed":true,"offWith":null},{"id":"people"}]}"#
        let got = try JSONDecoder().decode(OutboundResponse.self, from: Data(json.utf8))
        XCTAssertEqual(got.switches, [OutboundSwitch(id: "logos", on: false, fixed: true), OutboundSwitch(id: "people", on: false)])
    }

    func testASwitchMovesOnlyOnceTheBackendHoldsIt() async {
        var sent: [[String: Bool]] = []
        var refuse = true
        let model = OutboundModel(deps: .init(load: { Self.response() }, save: { changes in
            sent.append(changes)
            if refuse { throw URLError(.cannotConnectToHost) }
            return Self.response(changes)
        }))
        XCTAssertNil(model["logos"], "nothing is drawn on a guess")
        await model.load()
        await model.set(["logos": false])
        XCTAssertEqual(model["logos"]?.on, true, "a refused Off never reads Off")
        XCTAssertNotNil(model.problem)
        refuse = false
        await model.set(["logos": false])
        XCTAssertEqual(model["logos"]?.on, false)
        XCTAssertNil(model.problem)
        XCTAssertEqual(sent, [["logos": false], ["logos": false]])
    }

    private static func updater(_ defaults: UserDefaults) -> UpdateService {
        UpdateService(runtime: UpdateServiceTests.releaseRuntime(), repoConfigured: true, currentVersion: "0.3.0",
                      defaults: defaults, dependencies: UpdateServiceTests.Fakes().dependencies())
    }

    func testTurnAllOffIsEveryOneInOneWriteAndLeavesTheLedger() async {
        let defaults = TestDefaults.suite("outbound-\(UUID().uuidString)")!
        var sent: [[String: Bool]] = []
        let model = OutboundModel(deps: .init(load: { Self.response() }, save: { sent.append($0); return Self.response($0) }))
        await model.load()
        let updates = Self.updater(defaults)
        XCTAssertTrue(updates.automatic && MapsGate.isOn(defaults) && model.anyOnline)
        await OutboundGroup.turnAllOff(model, updates: updates, defaults: defaults)
        XCTAssertEqual(sent, [Dictionary(uniqueKeysWithValues: OutboundSwitch.ID.online.map { ($0, false) })])
        XCTAssertFalse(updates.automatic || MapsGate.isOn(defaults) || model.anyOnline)
        XCTAssertEqual(SceneryMode.stored(defaults.string(forKey: SceneryMode.defaultsKey)), .sleep)
        XCTAssertEqual(model[OutboundSwitch.ID.usage]?.on, true)
        defaults.set(SceneryMode.choose.rawValue, forKey: SceneryMode.defaultsKey)
        await OutboundGroup.turnAllOff(model, updates: updates, defaults: defaults)
        XCTAssertEqual(defaults.string(forKey: SceneryMode.defaultsKey), SceneryMode.choose.rawValue)
    }

    // MARK: Off means no request

    func testMapsOffAsksAppleNothing() async {
        do {
            _ = try await MacPlaceGeocoder(isOn: { false }).locate("Example Park")
            XCTFail("the geocoder asked with Maps off")
        } catch { XCTAssertTrue(error is MacPlaceGeocoder.Off) }
        let defaults = UserDefaults.standard, held = defaults.object(forKey: MapsGate.defaultsKey)
        defer { defaults.set(held, forKey: MapsGate.defaultsKey) }
        defaults.set(false, forKey: MapsGate.defaultsKey)
        let pin = PlaceStill.Pin(name: UUID().uuidString, lat: 0, lon: 0)
        let still = await PlaceStill.image(for: .init(center: pin, nearby: [], width: 320, height: 220, dark: false))
        XCTAssertNil(still, "no map is drawn, so none is asked for")
    }

    func testWeatherOffAsksNothing() async {
        var calls = 0
        let zone = TimeZone(identifier: "Europe/London")!
        let reader = LocalWeatherReader(table: [zone.identifier: GeoPoint(latitude: 51.5, longitude: -0.12)],
                                        transport: { _ in calls += 1; return LocalWeatherReaderTests.json })
        await reader.refreshIfNeeded(onScreen: true, mode: .sleep, zone: zone)
        XCTAssertEqual(calls, 0)
        await reader.refreshIfNeeded(onScreen: true, mode: .localWeather, zone: zone)
        XCTAssertEqual(calls, 1)
    }

    // MARK: Pictures

    /// Drawn as the active window's, so On has its colour; never ordered on screen.
    private final class KeyWindow: NSWindow { override var isKeyWindow: Bool { true } }

    /// The PR's pictures, offscreen from made-up states. Skipped unless `OUTBOUND_RENDER_DIR` names a folder.
    func testRenderTheGroupInBothAppearances() async throws {
        guard let dir = ProcessInfo.processInfo.environment["OUTBOUND_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set OUTBOUND_RENDER_DIR to render the switches")
        }
        var mixed = Self.response(["feeds": false, "people": false])
        for i in mixed.switches.indices where mixed.switches[i].id == "profiles" {
            mixed.switches[i].on = false; mixed.switches[i].offWith = "people"
        }
        for i in mixed.switches.indices where mixed.switches[i].id == "lookups" {
            mixed.switches[i].on = false; mixed.switches[i].fixed = true
        }
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        for (name, response) in [("default", Self.response()), ("mixed", mixed)] {
            for dark in [false, true] {
                CicadaTheme.mode = dark ? .dark : .light
                let model = OutboundModel(deps: .init(load: { response }, save: { _ in response }))
                await model.load()
                let host = NSHostingView(rootView: OutboundGroup(model: model)
                    .padding(CicadaTheme.spacingXL)
                    .frame(width: 680, alignment: .topLeading)
                    .background(CicadaTheme.bgBase)
                    .environment(Self.updater(TestDefaults.suite("outbound-\(UUID().uuidString)")!))
                    .environment(\.controlActiveState, .key)
                    .environment(\.colorScheme, dark ? .dark : .light))
                host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
                host.frame = CGRect(x: 0, y: 0, width: 680, height: 900)
                let window = KeyWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
                window.appearance = host.appearance
                window.contentView = host
                host.layoutSubtreeIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.4))
                host.frame.size.height = host.fittingSize.height
                host.layoutSubtreeIfNeeded()
                let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
                host.cacheDisplay(in: host.bounds, to: rep)
                try XCTUnwrap(rep.representation(using: .png, properties: [:]))
                    .write(to: URL(fileURLWithPath: dir).appendingPathComponent("outbound-\(name)-\(dark ? "dark" : "light").png"))
            }
        }
    }
}
