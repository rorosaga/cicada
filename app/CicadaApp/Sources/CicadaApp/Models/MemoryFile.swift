import Foundation

/// `POST /memory-files` — what a file is, before anyone types its password (G279).
struct MemoryFileLook: Decodable, Equatable {
    var id: String
    /// `memory` (a `.cicada` file) or `export` (one made before there was such a file).
    var kind: String
    var sealed: Bool
    /// The day it was made, `yyyy-MM-dd`.
    var made: String?
}

/// `POST /memory-files/{id}/open` — what it holds, and what can be done with it on this Mac.
struct MemoryFileOpened: Decodable, Equatable {
    enum Can: String, Decodable { case open, bringIn = "bring_in", beside, receive }
    var id: String
    var name: String
    var made: String?
    var pages: Int
    var conversations: Int
    var numbers: Int
    var recentlyDeleted: Int
    /// Parts this Cicada doesn't know, by name.
    var unknown: [String]
    var can: Can
    var why: String?
    /// For `receive`, somebody else's pages: who the file says it is from, the people here, the ones it could be, and
    /// every line it holds.
    var from: String?
    var people: [Person]?
    var likely: [String]?
    var sent: [Page]?

    struct Person: Decodable, Equatable, Identifiable {
        var id: String
        var name: String
    }

    struct Page: Decodable, Equatable {
        var name: String
        var type: String
        var lines: [Line]
    }

    struct Line: Decodable, Equatable {
        var kind: String
        var text: String
        var date: String?
        var quote: String?
    }
}

/// Who somebody's pages are from, as the person answers it. The file's own word is only a claim.
enum PagesSender: Hashable {
    case page(String)
    case name(String)

    var body: [String: Any] {
        switch self {
        case .page(let id): ["page": id]
        case .name(let name): ["name": name]
        }
    }
}
