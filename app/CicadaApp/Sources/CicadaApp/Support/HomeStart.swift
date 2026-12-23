import Foundation
import CicadaUI

/// Home's one card after onboarding (ruling 124): bring what another AI app knows, then ask. Kept per bank, so
/// it is gone for good once the person asked something or hid it, and nobody from before this build ever sees it.
enum HomeStart: String {
    /// Pick an AI app and paste its answer.
    case bring
    /// The memory already holds something: a question to press.
    case ask

    static func key(_ bank: String) -> String { "cicada.home.start.\(bank)" }

    static func load(bank: String, defaults: UserDefaults = .standard) -> HomeStart? {
        defaults.string(forKey: key(bank)).flatMap(HomeStart.init(rawValue:))
    }

    static func save(_ start: HomeStart?, bank: String, defaults: UserDefaults = .standard) {
        defaults.set(start?.rawValue ?? "done", forKey: key(bank))
    }

    /// Up to three questions Ask can answer from what this memory really holds: the person first (`aboutMe`), then a
    /// project and a person by name. What was just brought in comes before the pages already here.
    static func questions(sections: [MemoryImportSection], nodes: [GraphNode], aboutMe: Bool, limit: Int = 3) -> [String] {
        let pages = nodes.filter { !$0.isOwner && !$0.isFacet && !$0.isHub }.sorted { $0.degree > $1.degree }
        let named = sections.map { (kind: $0.kind, name: $0.title) }
            + pages.map { (kind: $0.type == .person ? "person" : $0.type == .project ? "project" : "topic", name: $0.name) }
        var seen: Set<String> = []
        let known = named.filter { ["person", "project", "topic"].contains($0.kind) && seen.insert($0.name.lowercased()).inserted }
        let leads = ["project", "person"].compactMap { kind in known.first { $0.kind == kind } }
        let rest = known.filter { one in !leads.contains { $0.name == one.name } }
        let byName = (leads + rest).map {
            $0.kind == "person" ? Copy.FirstMinutes.askWhoIs($0.name) : Copy.FirstMinutes.askAbout($0.name)
        }
        return Array(((aboutMe ? [Copy.FirstMinutes.askAboutMe] : []) + byName).prefix(limit))
    }

    /// "What do you know about me?" names no subject to search for, so it needs an engine that looks things up in steps
    /// (`ask_loop`, G257): a plan or a key. A model on this Mac answers from one search and finds nothing for it.
    static func canAskAboutMe(_ response: SleepEngineResponse?) -> Bool {
        guard let manual = response?.preview?.manual, FirstRead.canReadNow(response) else { return false }
        return manual.engine != "ollama" && !manual.model.hasPrefix("ollama/")
    }

    /// Onboarding ended: a memory that already holds something goes straight to the question.
    static func arm(bank: String, holdsSomething: Bool, defaults: UserDefaults = .standard) {
        save(holdsSomething ? .ask : .bring, bank: bank, defaults: defaults)
    }
}
