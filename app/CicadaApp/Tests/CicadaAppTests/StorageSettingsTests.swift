import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Settings → Storage (owner 2026-12-05): the wire shape, what the page lists, and the app's own folders measured on
/// an invented library.
final class StorageSettingsTests: XCTestCase {
    static let body = """
    {"format":1,"measuredAt":"2026-12-05T00:00:00+00:00","totalBytes":3000,"measuring":false,"appReported":true,
     "groups":[{"id":"memory","label":"Pages and conversations","bytes":1000},{"id":"history","label":"History","bytes":500},
               {"id":"indexes","label":"Search indexes","bytes":900},{"id":"caches","label":"Caches","bytes":0},
               {"id":"model","label":"Search model","bytes":600}],
     "banks":[{"name":"alpha-bank","active":true,"bytes":1500,"recentlyDeleted":{"count":2,"bytes":4096},
               "rows":[{"id":"pages","group":"memory","label":"Pages","bytes":1000,"clearable":false,"note":""},
                       {"id":"git","group":"history","label":"History","bytes":500,"clearable":false,"note":""}]}],
     "rows":[{"id":"word_index","group":"indexes","label":"Word index","bytes":900,"clearable":true,"note":"Rebuilt."},
             {"id":"logos","group":"caches","label":"Logos","bytes":0,"clearable":true,"note":""},
             {"id":"search_model","group":"model","label":"Search model download","bytes":600,"clearable":false,"note":""}]}
    """

    private func decoded() throws -> StorageUsage {
        try JSONDecoder().decode(StorageUsage.self, from: Data(Self.body.utf8))
    }

    func testTheWireDecodesAndTheBarSkipsEmptySegments() throws {
        let usage = try decoded()
        XCTAssertEqual(usage.totalBytes, 3000)
        XCTAssertEqual(usage.barSegments.map(\.id), ["memory", "history", "indexes", "model"])
        XCTAssertEqual(usage.banks.first?.recentlyDeleted.count, 2)
        XCTAssertEqual(usage.rows(in: "indexes").map(\.id), ["word_index"])
    }

    func testTheListedGroupsLeaveTheBanksOwnAndEmptyOnesOut() throws {
        XCTAssertEqual(StorageSettingsView.listedGroups(try decoded()).map(\.id), ["indexes", "model"])
    }

    func testEverySegmentHasItsOwnHue() {
        let groups = ["memory", "history", "indexes", "caches", "media", "model", "system", "app"]
        XCTAssertEqual(Set(groups.map { "\(StorageHue.color($0))" }).count, groups.count)
    }

    func testTheAppMeasuresOnlyItsOwnFolders() throws {
        let library = FileManager.default.temporaryDirectory.appendingPathComponent("storage-lib-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: library) }
        func put(_ rel: String, _ n: Int) throws {
            let url = library.appendingPathComponent(rel)
            try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            try Data(repeating: 1, count: n).write(to: url)
        }
        try put("Caches/example.cicada/Cache.db", 50_000)
        try put("WebKit/example.cicada/data", 10_000)
        try put("Application Support/Cicada/cache/snapshot.json", 20_000)
        try put("Caches/some.other.app/huge.bin", 900_000)
        let sizes = AppFolders.measure(library: library, bundleID: "example.cicada")
        XCTAssertGreaterThanOrEqual(sizes.caches, 60_000)
        XCTAssertLessThan(sizes.caches, 200_000)
        XCTAssertGreaterThanOrEqual(sizes.support, 20_000)
    }

    func testTheCopyHasNoEmDash() {
        for line in [Copy.Storage.clearLine, Copy.Storage.waiting(3), Copy.Storage.unreachable, Copy.Storage.freed("1 MB")] {
            XCTAssertFalse(line.contains("\u{2014}"), line)
        }
    }
}
