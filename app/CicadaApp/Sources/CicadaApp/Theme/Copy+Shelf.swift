import Foundation

/// ROR-118 — the Sources page's kinds (its tabs, G245). Few words on purpose.
extension Copy {
    enum Shelf {
        static let conversations = "Conversations"
        static let documents = "Documents"
        static let events = "Events"
        static let work = "Work"
        static let saved = "Saved"
        static let media = "Media"
    }

    /// One honest line on a source that reads through the person's own sign-in or key, before its switch. Checked
    /// against `network.md` (ruling 47's table, 47a): Notion and Linear read-only, GitHub's read-only app, Telegram's
    /// ticked one-to-one chats. A source that needs none (a folder, an export) has none.
    enum Honest {
        static let notion = "Read-only: it reads only the pages and databases you choose and can't change anything in Notion."
        static let linear = "Read-only: your issues and their comments. It can't change anything in Linear."
        static let clickup = "Read-only: the tasks assigned to you and their comments. It can't change anything in ClickUp."
        static let fireflies = "Read-only: your meetings, their transcripts and summaries. It can't change anything in Fireflies."
        static let github = "Read-only: your repositories and stars. It can't change anything on GitHub."
        static let gmail = "Read-only: it can't send, delete or change anything in Gmail."
        static let googleCalendar = "Read-only: it can't add, move or delete anything in Google Calendar."
        static let googleDocs = "Read-only: only Google Docs, as text. It can't edit, share or delete anything in Drive."
        static let telegram = "Reads only the one-to-one chats you tick, through your own Telegram sign-in."
    }
}
