import Foundation

extension Copy {
    /// G249 (owner 2026-11-30) — a saved post drawn as a post (`PostCard`). Sentence case, plain verbs (DR-59).
    public enum PostCard {
        public static let reasonLabel = "Why you saved it"
        public static let folderReasonLabel = "Why you saved its folder"
        public static let savedPage = "Saved page"
        public static let seeMore = "See more"
        public static let seeLess = "See less"
        public static let pictureLabel = "The post's picture"
        /// A screenshot or photo saved from the phone (`saved_images` on the backend).
        public static let savedPicture = "Saved picture"
        public static let savedPictureLabel = "The saved picture"
        public static let pictureWordsLabel = "Text in the picture"
        /// The placeholder address a notch save holds until the site's saved list is read (ruling 77e).
        public static let linkComing = "Link coming after your saved list is read"
        public static let unsaved = "Unsaved"
        public static func unsavedOn(_ day: String) -> String { "Unsaved \(day)" }
        public static func unsavedHelp(_ site: String) -> String {
            site.isEmpty ? "You took this off your saved list after saving it."
                         : "You took this off your \(site) saved list after saving it."
        }
        public static func savedOn(_ day: String) -> String { "Saved \(day)" }
        /// A walled site's pictures and video are never fetched (the ToS rail), so the card says where they are.
        public static func mediaStaysOn(_ site: String) -> String {
            site.isEmpty ? "Pictures and video stay on the page" : "Pictures and video stay on \(site)"
        }
    }
}
