import Foundation
import CicadaUI

/// A memory that was here before the app (owner 2026-12-22: "memory bank detected"): an agent installed Cicada, and it
/// has been filling up since. The first launch says so and opens it; it never offers a new one beside it.
struct FoundMemory: Equatable {
    var conversations: Int
    var pages: Int
    /// The agent that installed Cicada and when (`SetupRecord`), when the installer said so.
    var madeBy: String?
    var madeAt: Date?
    /// Agents on this Mac that already use it (`GET /agents/live`), by name.
    var usedBy: [String]

    /// Nil when there is nothing to find: no conversation, no page but the person's own, and no agent set it up.
    /// Unknown counts are never a found memory (the first-run gate's rule).
    static func of(entities: Int?, episodes: Int?, record: SetupRecord?, live: [AgentLiveRow],
                   name: (String) -> String? = { AgentCatalog.entry(for: $0)?.name }) -> FoundMemory? {
        guard let entities, let episodes else { return nil }
        let pages = max(0, entities - 1)   // every memory starts with its owner's page
        guard episodes > 0 || pages > 0 || record != nil else { return nil }
        return FoundMemory(conversations: episodes, pages: pages, madeBy: record.flatMap { name($0.madeBy) },
                           madeAt: record?.at, usedBy: live.filter(\.connectedLocally).compactMap { name($0.id) })
    }

    var who: String? {
        if let madeBy { return Copy.FirstMinutes.madeBy(madeBy, on: madeAt.map { DayWords.day($0, .long) }) }
        return usedBy.isEmpty ? nil : Copy.FirstMinutes.usedBy(usedBy)
    }

    var holds: String? {
        conversations == 0 && pages == 0 ? nil : Copy.FirstMinutes.holds(conversations: conversations, pages: pages)
    }
}

/// `$CICADA_HOME/setup.json`, written once by an install an agent ran: `{"made_by": "<harness id>", "at": "<ISO time>"}`.
struct SetupRecord: Equatable {
    var madeBy: String
    var at: Date?

    static func parse(_ data: Data?) -> SetupRecord? {
        guard let data, let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let by = root["made_by"] as? String, !by.isEmpty else { return nil }
        return SetupRecord(madeBy: by, at: (root["at"] as? String).flatMap { ISO8601DateFormatter().date(from: $0) })
    }

    static func load(home: URL = CicadaRuntime.current.cicadaHome) -> SetupRecord? {
        parse(try? Data(contentsOf: home.appendingPathComponent("setup.json")))
    }
}

/// Where a memory already is on this Mac when it is not in the usual folder: the backend keeps that in
/// `$CICADA_HOME/memory_places.json` (bank id to folder). Without this a new app would start an empty memory beside it.
enum MemoryPlaces {
    /// The one memory folder every recorded bank that still exists is in; nil when there is none, or more than one (then
    /// nothing is guessed). A bank is at `<memory>/banks/<name>`, or is the memory folder itself.
    static func root(_ data: Data?, fileExists: (String) -> Bool) -> String? {
        guard let data, let places = try? JSONSerialization.jsonObject(with: data) as? [String: String] else { return nil }
        let roots = Set(places.values.filter { fileExists($0 + "/.git") }.map { path -> String in
            let url = URL(fileURLWithPath: path)
            let parent = url.deletingLastPathComponent()
            return parent.lastPathComponent == "banks" ? parent.deletingLastPathComponent().path : url.path
        })
        return roots.count == 1 ? roots.first : nil
    }
}
