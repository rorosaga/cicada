import Foundation

extension Copy {
    /// G249 (owner 2026-11-30) — a saved post drawn as a post (`PostCard`). Sentence case, plain verbs (DR-59).
    enum PostCard {
        static let reasonLabel = "Why you saved it"
        static let folderReasonLabel = "Why you saved its folder"
        static let savedPage = "Saved page"
        static let seeMore = "See more"
        static let seeLess = "See less"
        static let pictureLabel = "The post's picture"
        /// A screenshot or photo saved from the phone (`saved_images` on the backend).
        static let savedPicture = "Saved picture"
        static let savedPictureLabel = "The saved picture"
        static let pictureWordsLabel = "Text in the picture"
        /// The placeholder address a notch save holds until the site's saved list is read (ruling 77e).
        static let linkComing = "Link coming after your saved list is read"
        static let unsaved = "Unsaved"
        static func unsavedOn(_ day: String) -> String { "Unsaved \(day)" }
        static func unsavedHelp(_ site: String) -> String {
            site.isEmpty ? "You took this off your saved list after saving it."
                         : "You took this off your \(site) saved list after saving it."
        }
        static func savedOn(_ day: String) -> String { "Saved \(day)" }
        /// A walled site's pictures and video are never fetched (the ToS rail), so the card says where they are.
        static func mediaStaysOn(_ site: String) -> String {
            site.isEmpty ? "Pictures and video stay on the page" : "Pictures and video stay on \(site)"
        }
    }
}
