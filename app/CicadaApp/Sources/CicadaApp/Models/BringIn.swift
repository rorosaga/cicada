import Foundation

/// `GET /sync/bring-in/<id>` — the review of another computer's memory before it comes into this one: counts, the page
/// pairs with both names, and what the person deleted. Never a conversation's words.
struct BringInReview: Decodable, Equatable {
    struct Conversations: Decodable, Equatable { var new = 0; var already = 0; var otherVersions = 0 }
    struct Deletes: Decodable, Equatable { var deletedHere = 0; var deletedThereStillHere = 0 }
    struct Pair: Decodable, Equatable, Identifiable {
        var b: String
        var a: String
        var ticked: Bool
        var type: String?
        var bName: String
        var aName: String
        /// What both pages say, in a few lines, when they are somebody else's (G279): for *Compare*.
        var aSays: [String]?
        var bSays: [String]?
        var id: String { "\(b)|\(a)" }
    }
    var mergeId: String
    var name: String
    var conversations = Conversations()
    var pairs: [Pair] = []
    var newPages: [String: Int] = [:]
    /// What comes beside the pages (backlog items, open questions, looks…), by kind.
    var carried: [String: Int]?
    /// What stays on the other computer (its connections' records, what its Sleep settled), by kind.
    var notCarried: [String: Int] = [:]
    var deletes = Deletes()
    /// Set when these are pages somebody else sent.
    var received: Received?

    /// The pages that will be new. Of somebody else's, one that isn't ticked comes in as a page of its own too.
    func willBeNew(_ ticked: Set<String>) -> [String: Int] {
        guard received != nil else { return newPages }
        let joined = Set(pairs.filter { ticked.contains($0.id) }.map(\.b))
        let apart = Dictionary(pairs.filter { !joined.contains($0.b) }.map { ($0.b, $0.type ?? "page") }, uniquingKeysWith: { a, _ in a })
        return apart.values.reduce(into: newPages) { $0[$1, default: 0] += 1 }
    }

    struct Received: Decodable, Equatable {
        struct Earlier: Decodable, Equatable { var mergeId: String; var at: Double? }
        var from: String
        /// An earlier file of the same pages, still here.
        var earlier: Earlier?
    }
}

/// `GET /sync/bring-in/offer` — whether a paired computer holds a memory of its own, and how many conversations.
struct BringInOffer: Decodable, Equatable {
    var state: String
    var conversations: Int
    /// Its own memory is there to bring in.
    var isReady: Bool { state == "ready" }
    /// It answered (a computer just paired starts again first, so it is asked until it does).
    var answered: Bool { state != "unreachable" }
}

/// `GET /sync/bring-in` — the running or last bring-in job (plan, apply or undo): its step while it runs, then its
/// result or the sentence it stopped with.
struct BringInJob: Decodable, Equatable {
    var kind: String?
    var mergeId: String?
    var running: Bool?
    var step: String?
    var state: String?
    var detail: String?
    var result: BringInResult?
}

struct BringInResult: Decodable, Equatable {
    /// The plan's merge id (its review is fetched by it).
    var mergeId: String?
    var state: String?
    var followed: Bool?
    var sourceRestored: Bool?
}

/// `GET /sync/bring-in/history` — one row per bring-in that finished, with its Undo while it lasts (30 days).
struct BringInHistoryRow: Decodable, Equatable, Identifiable {
    var mergeId: String
    var name: String
    var state: String
    var at: Double?
    var undoUntil: Double?
    var sourceRestored: Bool?
    /// It came from a file (G279): no other computer to name or to give anything back.
    var file: Bool?
    var isFile: Bool { file == true }
    /// Pages somebody else sent.
    var received: Bool?
    var id: String { mergeId }

    func canUndo(now: Date = Date()) -> Bool {
        state == "done" && (undoUntil ?? 0) > now.timeIntervalSince1970
    }
}

struct BringInHistory: Decodable, Equatable { var rows: [BringInHistoryRow] }

/// The ticks the person left on, as `POST /sync/bring-in/<id>/apply` takes them: one choice per page of theirs; a
/// page with no tick says so (`null`), so a pre-ticked pair the person unticked stays apart.
enum BringInTicks {
    /// Ticking a pair unticks the other pairs of the same page of theirs: a page joins one page here.
    static func toggled(_ ticked: Set<String>, pair: BringInReview.Pair, in pairs: [BringInReview.Pair]) -> Set<String> {
        var out = ticked
        if out.remove(pair.id) != nil { return out }
        for other in pairs where other.b == pair.b { out.remove(other.id) }
        out.insert(pair.id)
        return out
    }

    static func body(_ ticked: Set<String>, pairs: [BringInReview.Pair]) -> [String: Any] {
        var out: [String: Any] = [:]
        for pair in pairs {
            if ticked.contains(pair.id) { out[pair.b] = pair.a } else if out[pair.b] == nil { out[pair.b] = NSNull() }
        }
        return out
    }
}

/// `GET /sync/bring-in/kept` — this computer's own memory that was brought into another one, kept for the undo;
/// `removable` once the undo window is over.
struct KeptMemory: Decodable, Equatable, Identifiable {
    var bank: String
    var into: String?
    var at: String?
    var removable: Bool
    var id: String { bank }
}

struct KeptMemories: Decodable, Equatable { var kept: [KeptMemory] }
