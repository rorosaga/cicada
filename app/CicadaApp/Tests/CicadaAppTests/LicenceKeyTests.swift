import CryptoKit
import XCTest
@testable import CicadaApp
import CicadaUI

/// G268 — the offline licence key, checked against the vector `api/tests/test_licence_keys.py` mints with
/// `scripts/release/licence.py` (a synthetic seed of 32 sevens), so both sides agree on the format.
final class LicenceKeyTests: XCTestCase {
    static let publicKey = "6kpsY+KcUgq+9VB7Ey7F+ZVHdq6+vnuSQh7qaRRG0iw="
    static let withUpdates = "CICADA1-eyJlZCI6InBlcnNvbmFsIiwiaWF0IjoiMjAyNi0xMi0wOCIsImlkIjoidGVzdC1vcmRlci0xIiwidXBkIjoiMjAyNy0xMi0wOCIsInYiOjF9.j-F6kltFNuU7nr7HYIZ3fGlvbCQPQkDuGWySIKhrIK8Bd_bqcBXzXJ6XrkOvZTRH7iKyvlH-BmNhGdYyAzwlAw"
    static let forever = "CICADA1-eyJlZCI6InBlcnNvbmFsIiwiaWF0IjoiMjAyNi0xMi0wOCIsImlkIjoidGVzdC1vcmRlci0yIiwidiI6MX0.0vC4xou4fNTGJZRHHZetxVl_dbu7TLoNMnrJb8eiNNBRZDWmSo1CGUSR2Wcj0bNgRFiIBswYw6bzUzHsNGvzDA"

    func testThePythonVectorVerifies() throws {
        let key = try LicenceKey.verify(Self.withUpdates, publicKeyBase64: Self.publicKey)
        XCTAssertEqual(key.id, "test-order-1")
        XCTAssertEqual(key.edition, "personal")
        XCTAssertEqual(key.issued, "2026-12-08")
        XCTAssertEqual(key.updatesUntil, "2027-12-08")
        XCTAssertNil(try LicenceKey.verify(Self.forever, publicKeyBase64: Self.publicKey).updatesUntil)
    }

    func testAKeyWrappedInAnEmailStillReads() throws {
        let k = Self.withUpdates
        let wrapped = "  " + k.prefix(40) + "\n" + k.dropFirst(40) + "\n"
        XCTAssertEqual(try LicenceKey.verify(wrapped, publicKeyBase64: Self.publicKey).text, k)
    }

    func testATamperedOrForeignKeyIsRefused() {
        // A different payload with the original signature.
        let parts = Self.withUpdates.dropFirst(LicenceKey.prefix.count).split(separator: ".")
        let forged = LicenceKey.prefix + String(parts[0].dropLast()) + "Q." + parts[1]
        XCTAssertThrowsError(try LicenceKey.verify(forged, publicKeyBase64: Self.publicKey))
        let other = Curve25519.Signing.PrivateKey().publicKey.rawRepresentation.base64EncodedString()
        XCTAssertThrowsError(try LicenceKey.verify(Self.withUpdates, publicKeyBase64: other)) {
            XCTAssertEqual($0 as? LicenceKey.Failure, .badSignature)
        }
        XCTAssertThrowsError(try LicenceKey.verify("not a key", publicKeyBase64: Self.publicKey)) {
            XCTAssertEqual($0 as? LicenceKey.Failure, .malformed)
        }
        XCTAssertThrowsError(try LicenceKey.verify(Self.withUpdates, publicKeyBase64: nil)) {
            XCTAssertEqual($0 as? LicenceKey.Failure, .noPublicKey)
        }
    }

    func testCoversByBuildDate() throws {
        let key = try LicenceKey.verify(Self.withUpdates, publicKeyBase64: Self.publicKey)
        XCTAssertTrue(key.covers(buildDate: "2027-12-08"))
        XCTAssertFalse(key.covers(buildDate: "2027-12-09"))
        XCTAssertTrue(key.covers(buildDate: nil))
        XCTAssertTrue(try LicenceKey.verify(Self.forever, publicKeyBase64: Self.publicKey).covers(buildDate: "2099-01-01"))
    }

    func testStatusStates() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let day: TimeInterval = 86_400
        XCTAssertEqual(LicenceStatus.evaluate(enabled: false, key: nil, trialStarted: nil, now: now, buildDate: nil), .off)
        XCTAssertEqual(LicenceStatus.evaluate(enabled: true, key: nil, trialStarted: nil, now: now, buildDate: nil),
                       .trial(daysLeft: 30))
        XCTAssertEqual(LicenceStatus.evaluate(enabled: true, key: nil, trialStarted: now - 29.5 * day, now: now,
                                              buildDate: nil), .trial(daysLeft: 1))
        XCTAssertEqual(LicenceStatus.evaluate(enabled: true, key: nil, trialStarted: now - 30 * day, now: now,
                                              buildDate: nil), .trialEnded)
        let key = try LicenceKey.verify(Self.withUpdates, publicKeyBase64: Self.publicKey)
        XCTAssertEqual(LicenceStatus.evaluate(enabled: true, key: key, trialStarted: now - 99 * day, now: now,
                                              buildDate: "2027-01-01"), .licensed(key))
        XCTAssertEqual(LicenceStatus.evaluate(enabled: true, key: key, trialStarted: nil, now: now,
                                              buildDate: "2028-01-01"), .notCovered(key))
    }

    @MainActor
    func testModelOffReadsAndWritesNothing() {
        let defaults = TestDefaults.suite("licence-off-\(UUID())")!
        let store = MemoryLicenceStore(Self.forever)
        let model = LicenceModel(config: LicenceConfig(publicKeyBase64: nil, buildDate: nil, buyURL: nil),
                                 store: store, defaults: defaults)
        XCTAssertEqual(model.status, .off)
        XCTAssertNil(defaults.object(forKey: LicenceModel.trialStartedKey), "no trial clock in a build without licensing")
    }

    @MainActor
    func testModelEnterAndRemove() throws {
        let defaults = TestDefaults.suite("licence-on-\(UUID())")!
        let store = MemoryLicenceStore()
        let config = LicenceConfig(publicKeyBase64: Self.publicKey, buildDate: "2027-06-01", buyURL: nil)
        let model = LicenceModel(config: config, store: store, defaults: defaults)
        XCTAssertEqual(model.status, .trial(daysLeft: 30))
        XCTAssertFalse(model.enter("CICADA1-nope.nope"))
        XCTAssertEqual(model.entryError, .malformed)
        XCTAssertNil(store.text, "a refused key is never kept")
        XCTAssertTrue(model.enter(Self.withUpdates))
        XCTAssertNil(model.entryError)
        XCTAssertEqual(store.text, Self.withUpdates)
        XCTAssertEqual(model.status, .licensed(try LicenceKey.verify(Self.withUpdates, publicKeyBase64: Self.publicKey)))
        model.remove()
        XCTAssertNil(store.text)
        XCTAssertEqual(model.status, .trial(daysLeft: 30))
    }

    func testConfigFromInfoPlist() {
        XCTAssertFalse(LicenceConfig.current(info: [:]).enabled)
        let on = LicenceConfig.current(info: [LicenceConfig.publicKeyInfoKey: Self.publicKey,
                                              LicenceConfig.buyURLInfoKey: "https://example.com/buy",
                                              LicenceConfig.buildDateInfoKey: "2026-12-08"])
        XCTAssertTrue(on.enabled)
        XCTAssertEqual(on.buyURL?.absoluteString, "https://example.com/buy")
        XCTAssertNil(LicenceConfig.current(info: [LicenceConfig.buyURLInfoKey: "http://example.com"]).buyURL)
        XCTAssertEqual(LicenceConfig.current(info: [LicenceConfig.trialDaysInfoKey: "21"]).trialDays, 21)
        XCTAssertEqual(LicenceConfig.current(info: [LicenceConfig.trialDaysInfoKey: "0"]).trialDays, LicenceStatus.trialDays)
    }

    func testCopyDatesRead() {
        let now = ISO8601DateFormatter().date(from: "2026-12-22T12:00:00Z")!, uk = Locale(identifier: "en_GB")
        XCTAssertEqual(Copy.Licence.display("2027-12-08", now: now, locale: uk), "Dec 8th, 2027")
        XCTAssertEqual(Copy.Licence.licensed(until: "2027-12-08", now: now, locale: uk), "Licensed. Updates until Dec 8th, 2027.")
    }
}
