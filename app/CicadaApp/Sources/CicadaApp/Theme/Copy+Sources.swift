import Foundation
import CicadaUI

extension Copy {
    // MARK: Browsers (C9)
    static func browserReads(_ what: BrowserReadable) -> String {
        switch what {
        case .bookmarks: "Bookmarks"
        case .readingList: "Reading List"
        case .favorites: "Favorites"
        case .recentlySaved: "recently saved first"
        case .tabGroups: "open tab groups"
        }
    }

    static func capturedOpenHelp(_ kind: ChannelItem.Kind) -> String {
        switch kind {
        case .episode: "Open in the Reader"
        case .media: "Open in Saved"
        case .page: "Open the card"
        case .chat, .unknown: ""
        }
    }
}
