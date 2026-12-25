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
    enum Can: String, Decodable { case open, bringIn = "bring_in", beside }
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
}
