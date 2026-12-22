import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// F-12 (plan R-PE16) — the facts strip, pure: every cell from something true, never a placeholder.
final class PersonFactsTests: DatedTestCase {
    private let us = Locale(identifier: "en_US")
    private let utc = TimeZone(identifier: "UTC")!
    private let today = ISODay(year: 2026, month: 9, day: 24)

    private func claim(_ id: String, _ predicate: String, _ object: String, episode: String,
                       validFrom: String = "2026-03-12", validTo: String? = nil) throws -> Claim {
        let closed = validTo.map { #","validTo":"\#($0)""# } ?? ""
        return try JSONDecoder().decode(Claim.self, from: Data(#"""
        {"id":"\#(id)","text":"t","subject":"leo-example","predicate":"\#(predicate)","object":"\#(object)",
         "context":"general","observer":"owner-example","validFrom":"\#(validFrom)"\#(closed),
         "evidence":[{"episode":"\#(episode)","start":0,"end":10,"kind":"user","hash":"abc"}]}
        """#.utf8))
    }

    private func leo(created: String = "2026-03-12", lastReferenced: String = "2026-09-24") -> Entity {
        Entity(id: "leo-example", name: "Leo Example", type: .person, status: .active, confidence: 0.9,
               created: created, lastReferenced: lastReferenced, decayRate: 0.05, sourceEpisodes: [], tags: [],
               related: [], version: 1, markdownContent: "## Summary\nRobotics engineer at Northwind Example.",
               history: [])
    }

    private var provenance: EntityProvenance {
        EntityProvenance(entityId: "leo-example", conversations: [
            ProvenanceConversation(episodeId: "ep_2026-09-24_003", harness: "claude-code", timestamp: "2026-09-24T10:42:00Z"),
            ProvenanceConversation(episodeId: "ep_2026-03-12_001", origin: "claude-export", timestamp: "2026-03-12T09:00:00Z"),
            ProvenanceConversation(episodeId: "ep_2026-09-17_002", origin: "wispr-flow", timestamp: "2026-09-17T15:00:00Z"),
            ProvenanceConversation(episodeId: "ep_2026-09-20_004", harness: "codex", timestamp: "2026-09-20T11:00:00Z"),
        ], pages: [ProvenancePage(entityId: "a"), ProvenancePage(entityId: "b"), ProvenancePage(entityId: "c")])
    }

    private func cells(claims: [Claim], picture: EntityPictureRef? = nil, entity: Entity? = nil,
                       provenance: EntityProvenance? = nil) -> [PersonFact] {
        PersonFacts.cells(entity: entity ?? leo(), claims: claims, provenance: provenance,
                          names: EntityNames(byId: ["northwind-example": "Northwind Example",
                                                    "lab-example": "Lab Example"]),
                          typeOf: { ["northwind-example", "lab-example"].contains($0) ? .company : nil },
                          picture: picture,
                          docs: EvidenceDocIndex(), today: today, locale: us, timeZone: utc)
    }

    func testEveryCellFromSomethingTrue() throws {
        let facts = cells(claims: [try claim("c1", "works-at", "northwind-example", episode: "ep_2026-03-12_001"),
                                   try claim("c2", "is-a", "robotics engineer", episode: "ep_2026-09-17_002")],
                          picture: EntityPictureRef(url: "/entities/leo-example/picture?v=0a1b2c3d4e5f", source: .contacts),
                          provenance: provenance)
        XCTAssertEqual(facts.map(\.kind), [.worksAt, .role, .knownSince, .lastMentioned, .conversations, .contacts])
        XCTAssertEqual(facts[0].value, "Northwind Example")
        XCTAssertEqual(facts[0].valueEntity, "northwind-example")
        XCTAssertEqual(facts[0].valueType, .company)
        XCTAssertEqual(facts[0].line, "You said · Mar 12th")
        XCTAssertEqual(facts[1].value, "robotics engineer")
        XCTAssertNil(facts[1].valueEntity, "a literal names no page")
        XCTAssertEqual(facts[2].value, "Mar 12th · 6 months")
        XCTAssertEqual(facts[2].line, "first in Claude")
        XCTAssertEqual(facts[2].marks, ["claude-export"])
        XCTAssertEqual(facts[3].value, "Today")
        XCTAssertTrue(facts[3].line?.hasPrefix("Claude Code · 10:42") ?? false, facts[3].line ?? "nil")
        XCTAssertEqual(facts[4].value, "4")
        XCTAssertEqual(facts[4].marks, ["claude-export", "wispr-flow", "codex", "claude-code"], "oldest first, ≤ 4")
        XCTAssertEqual(facts[4].line, "3 pages")
        XCTAssertEqual(facts[5].value, "Matched")
    }

    /// 2026-10-14 — a person holds more than one place at once: the cell names every current one, newest first,
    /// each opening its own page, and past the cap says "+N" with the rest in its help.
    func testWorksAtNamesEveryCurrentPlaceNewestFirst() throws {
        let facts = cells(claims: [
            try claim("c1", "works-at", "northwind-example", episode: "ep_2026-03-12_001", validFrom: "2026-03-12"),
            try claim("c2", "works-at", "lab-example", episode: "ep_2026-09-01_001", validFrom: "2026-09-01"),
            try claim("c3", "works-at", "old-example", episode: "ep_2025-01-01_001", validFrom: "2025-01-01",
                      validTo: "2026-02-01"),
            try claim("c4", "works-at", "northwind-example", episode: "ep_2026-04-01_001", validFrom: "2026-04-01"),
        ])
        let cell = try XCTUnwrap(facts.first { $0.kind == .worksAt })
        XCTAssertEqual(cell.value, "Lab Example · Northwind Example", "a closed place is history, a repeat is one place")
        XCTAssertEqual(cell.values.map(\.entity), ["lab-example", "northwind-example"])
        XCTAssertEqual(cell.values.map(\.type), [.company, .company])
        XCTAssertNil(cell.valueEntity, "each place opens its own page")
        XCTAssertEqual(cell.more, [])
        XCTAssertEqual(cell.line, "You said · Sep 1st", "the newest place's evidence")
    }

    func testPlacesPastTheCapReadPlusN() throws {
        let facts = cells(claims: [
            try claim("c1", "works-at", "northwind-example", episode: "ep_2026-03-12_001", validFrom: "2026-03-12"),
            try claim("c2", "works-at", "lab-example", episode: "ep_2026-09-01_001", validFrom: "2026-09-01"),
            try claim("c3", "works-at", "side project", episode: "ep_2026-01-01_001", validFrom: "2026-01-01"),
            try claim("c4", "works-at", "night school", episode: "ep_2025-06-01_001", validFrom: "2025-06-01"),
        ])
        let cell = try XCTUnwrap(facts.first { $0.kind == .worksAt })
        XCTAssertEqual(cell.value, "Lab Example · Northwind Example +2")
        XCTAssertEqual(cell.values.count, PersonFacts.maxPlaces)
        XCTAssertEqual(cell.more, ["side project", "night school"])
        XCTAssertEqual(Copy.People.alsoAt(cell.more), "Also side project, night school")
    }

    func testOnePlaceIsTheCellItWasBefore() throws {
        let facts = cells(claims: [try claim("c1", "works-at", "northwind-example", episode: "ep_2026-03-12_001")])
        let cell = try XCTUnwrap(facts.first)
        XCTAssertEqual(cell.value, "Northwind Example")
        XCTAssertEqual(cell.valueEntity, "northwind-example")
        XCTAssertEqual(cell.values, [])
    }

    func testNoCellIsEverAPlaceholder() {
        XCTAssertEqual(cells(claims: [], entity: leo(created: "", lastReferenced: "")), [])
        XCTAssertFalse(cells(claims: []).contains { $0.kind == .contacts }, "Contacts only when the picture came from it")
        XCTAssertFalse(cells(claims: []).contains { $0.kind == .conversations }, "no provenance, no count")
    }

    /// The header's dates are when the conversations were said, over every one of them — never the page's write
    /// dates (the owner page is seeded on the bank's first day and only moves forward) or the 50 rows shown.
    func testDatesAndCountComeFromEveryConversationNotThePagesWriteDates() {
        let shown = [ProvenanceConversation(episodeId: "ep_2026-05-01_001", origin: "chatgpt-export",
                                            timestamp: "2026-05-01T09:00:00Z")]
        let provenance = EntityProvenance(
            entityId: "owner-example", conversations: shown,
            totals: ProvenanceTotals(conversations: 1519, firstSaid: "2023-04-02", lastSaid: "2026-09-23T22:10:00Z"),
            firstConversation: ProvenanceConversation(episodeId: "ep_2023-04-02_001", origin: "claude-export"),
            lastConversation: ProvenanceConversation(episodeId: "ep_2026-09-23_004", harness: "codex",
                                                     timestamp: "2026-09-23T22:10:00Z"))
        let owner = Entity(id: "owner-example", name: "Owner Example", type: .person, status: .active, confidence: 1,
                           created: "2026-09-23", lastReferenced: "2026-09-24", decayRate: 0, sourceEpisodes: [],
                           tags: [], related: [], version: 1, markdownContent: "## Summary\nThe owner.", history: [])
        let facts = cells(claims: [], entity: owner, provenance: provenance)
        let known = facts.first { $0.kind == .knownSince }
        XCTAssertEqual(known?.value, "Apr 2nd, 2023 · 3 years")
        XCTAssertEqual(known?.line, "first in Claude")
        let last = facts.first { $0.kind == .lastMentioned }
        XCTAssertEqual(last?.value, "Yesterday")
        XCTAssertTrue(last?.line?.hasPrefix("Codex · 10:10") ?? false, last?.line ?? "nil")
        XCTAssertEqual(facts.first { $0.kind == .conversations }?.value, UsageFormat.count(1519))
    }

    /// An older backend sends no dates: the page's own dates stand, as before.
    func testWithoutSaidDatesThePagesDatesStand() {
        let facts = cells(claims: [], provenance: provenance)
        XCTAssertEqual(facts.first { $0.kind == .knownSince }?.value, "Mar 12th · 6 months")
        XCTAssertEqual(facts.first { $0.kind == .lastMentioned }?.value, "Today")
    }

    func testASpanReadsInPlainUnits() {
        XCTAssertEqual(Copy.People.span(days: 1), "1 day")
        XCTAssertEqual(Copy.People.span(days: 20), "2 weeks")
        XCTAssertEqual(Copy.People.span(days: 196), "6 months")
        XCTAssertEqual(Copy.People.span(days: 800), "2 years")
    }
}
