import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G237 (owner 2026-12-22): *Half-price Sleep*, the Labs switch. It is drawn and searchable only on a Claude API key,
/// and says what it costs in time and retention before it is turned on.
final class HalfPriceSleepTests: XCTestCase {
    private func response(_ extra: String) throws -> SleepEngineResponse {
        let json = #"{"mode":"byok","model":"anthropic/claude-sonnet-5-6","disambiguationModel":"","source":"prefs""# + extra + "}"
        return try JSONDecoder().decode(SleepEngineResponse.self, from: Data(json.utf8))
    }

    func test_anOlderBackendHasNoSwitch() throws {
        XCTAssertNil(try response("").batchApi)
    }

    func test_theStatusAndTheWriteAreTheServersWords() throws {
        let status = try XCTUnwrap(response(#","batchApi":{"available":true,"on":true,"locked":false}"#).batchApi)
        XCTAssertEqual(status, SleepBatchApiStatus(available: true, on: true))
        XCTAssertEqual(SleepRunOptionsChange.batchApi(true).body as? [String: Bool], ["batchApi": true])
    }

    func test_searchOffersItOnlyWhereTheRowIsDrawn() {
        XCTAssertFalse(SettingsIndex.dynamicEntries(connections: [], sponsors: []).contains { $0.id == .halfPriceSleep })
        XCTAssertTrue(SettingsIndex.dynamicEntries(connections: [], sponsors: [], halfPrice: true)
            .contains { $0.id == .halfPriceSleep })
    }

    func test_theRowSaysTheTimeTheClosedMemoryAndTheRetentionBeforeItIsOn() {
        XCTAssertTrue(Copy.Intelligence.halfPriceDetail.contains("hours"))
        XCTAssertTrue(Copy.Intelligence.halfPriceDetail.contains("agents can't change your memory's pages"))
        XCTAssertTrue(Copy.Intelligence.halfPriceDetail.contains("29 days"))
    }
}
