import Foundation
import CicadaUI

/// A memory that was here before the app (ruling 124, owner 2026-12-22: "memory bank detected"): an agent or the
/// terminal has been filling it since. The first launch says so and opens it; it never offers a new one beside it.
struct FoundMemory: Equatable {
    var conversations: Int
    var pages: Int
    /// Agents on this Mac that already use it (`GET /agents/live`), by name.
    var usedBy: [String]

    /// Nil when there is nothing to find: no conversation and no page but the person's own.
    /// Unknown counts are never a found memory (the first-run gate's rule).
    static func of(entities: Int?, episodes: Int?, live: [AgentLiveRow],
                   name: (String) -> String? = { AgentCatalog.entry(for: $0)?.name }) -> FoundMemory? {
        guard let entities, let episodes else { return nil }
        let pages = max(0, entities - 1)   // every memory starts with its owner's page
        guard episodes > 0 || pages > 0 else { return nil }
        return FoundMemory(conversations: episodes, pages: pages,
                           usedBy: live.filter(\.connectedLocally).compactMap { name($0.id) })
    }

    /// Who uses it, only when it is known; who made it is recorded nowhere, so it is never said.
    var who: String? { usedBy.isEmpty ? nil : Copy.FirstMinutes.usedBy(usedBy) }

    var holds: String { Copy.FirstMinutes.holds(conversations: conversations, pages: pages) }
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
