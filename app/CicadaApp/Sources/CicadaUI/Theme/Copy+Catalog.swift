import Foundation

/// G217 (ruling 36 D6) — the Sources catalogue's words. Few on purpose: a row is a mark, a name and one status word.
extension Copy {
    public enum Catalog {
        /// ROR-7 — the grid's sections: what waits on the person, what is connected, what they could add.
        public static let needsYou = "Needs you"
        public static let suggested = "Suggested"
        public static let messaging = "Messaging"
        public static let calendarsAndContacts = "Calendars and contacts"
        public static let browsers = "Browsers"
        public static let social = "Social"
        public static let videoAndMusic = "Video and music"
        public static let notesAndWork = "Notes and work"
        public static let filesAndActivity = "Files and activity"
        public static let conversations = "Agents' conversations"
        public static let searchPrompt = "Search sources"
        public static func noMatch(_ words: String) -> String { "No source called \u{201C}\(words.prefix(40))\u{201D}" }

        public static let connected = "Connected"
        public static let needsSignIn = "Needs sign-in"
        public static let off = "Off"
        /// A list that is on but that only the person's own agent reads, while no agent on this Mac is connected.
        public static let waitingForAgent = "On · waits for your agent"
        public static let waitingForAgentHelp = "Your own agent reads this in your signed-in browser. Connect one on the "
            + "Agents page; until then nothing is read."
        /// A tile's short form of `waitingForAgent`: its section already says it is waiting.
        public static let waitsForAgent = "Waits for your agent"
        public static let needsAccess = "Needs access"
        public static let justNow = "just now"

        public static let connect = "Connect"
        public static let connectCalendar = "Connect the calendar"
        public static let connectContacts = "Connect Contacts"
        public static let connectReminders = "Connect Reminders"
        public static let connectMail = "Connect Mail"
        public static let connectNotes = "Connect Notes"
        public static let chooseChats = "Choose chats"
        public static let addFolder = "Add a folder"
        public static let addFeed = "Add a feed"
        public static let turnOn = "Turn on"
        public static let importFile = "Import a file"
        public static let openAgents = "Open Agents"
        public static let signIn = "Sign in"
        public static let manage = "Manage"
        public static let refresh = "Refresh"

        public static let folders = "Folders"
        public static let filesAndLinks = "Files and links"
        /// Owner 2026-12-01 — the entry leads with another AI app's memory; a full chat export is its Advanced fold.
        public static let chatExports = "AI apps"
        public static let calendarFeeds = "Calendar feeds"

        /// G95 (2026-11-03) — meeting recorders: Hex's Markdown folder, Wispr Flow, any folder of transcripts.
        public static let meetings = "Meeting recorders"
        public static let meetingFolders = "Transcripts"
        public static let addHexFolder = "Add Hex's folder"
        public static let hexHow = "Hex saves each meeting it records as a Markdown file in its meetings folder. Pick that "
            + "folder and Cicada keeps up with new and edited meetings."
        public static let meetingFolderHow = "Any recorder's transcripts: Markdown, text, subtitles (VTT or SRT) or JSON, one "
            + "meeting per file. Cicada reads the words, never the audio."
        /// Said once under a meeting source: whose words they are, and that Sleep reads them (owner, 2026-11-03).
        public static let meetingWords = "Lines marked You or Me are your own words; everyone else's stay theirs, and the "
            + "recorder's summary is never yours. Sleep reads every meeting like a conversation."
        public static let addMeetingTitle = "Add a meeting folder"

        /// 2026-10-26 — where each platform hands out the file an "Import a file" row takes, in the platform's own
        /// words, checked that day (TikTok against its data-types page; the backend reads today's JSON layout).
        public static let howYouTube = "From Google Takeout: Deselect all, tick YouTube and YouTube Music, keep history and "
            + "playlists, export once, and drop the .zip here."
        public static let howInstagram = "From Instagram: Accounts Center → Your information and permissions → Export your "
            + "information → Saved, format JSON. Unzip it and drop saved_posts.json here."
        public static let howTikTok = "From TikTok: Profile → menu → Settings and privacy → Account → Download your data, "
            + "file format JSON. When it's ready (a few days), unzip it and drop user_data_tiktok.json here."
        public static let howSpotify = "From Spotify: on spotify.com, open Account → Privacy settings → Download your "
            + "data, and ask for Extended streaming history (every play) or Account data (the last year and your "
            + "library). Spotify emails a .zip, which can take up to 30 days; drop it here. Each day of listening "
            + "becomes one entry, and your liked songs, albums and podcasts become saved items."
        public static let howLinkedIn = "From LinkedIn: Settings → Data privacy → Get a copy of your data → Saved items. "
            + "Unzip the archive and drop Saved Items.csv here."
        /// CIC8 — where a chat export comes from, and where its conversations show once imported.
        public static let howChatExports = "ChatGPT, Claude and Gemini each email a link to a .zip of your chats. Drop it "
            + "here as it is, without unzipping. Imported chats also show on their app's row on the Agents page."
        public static let howBookmarksFile = "A bookmarks file any browser exports (HTML or JSON). In Chrome, Bookmarks → "
            + "Bookmark manager → ⋮ → Export bookmarks."
        public static let whatCameIn = "What came in"
        public static let reading = "Reading"
        public static func readSite(_ name: String) -> String { "Your agent may read \(name) in your browser" }
        /// G206 (#426) — what exists: the person's own agent on this Mac reads the saved list in their signed-in browser
        /// once its switch is on, at most 10 reads a day; or an export. (2026-10-23: it said "coming".)
        public static let instagramHonest = "Your own agent on this Mac can read your Saved posts in your signed-in browser: "
            + "turn on the list below. Or import a data export."
        public static let savedListOff = "Your own agent reads this list in your signed-in browser, at most 10 times a day. "
            + "Sleep then reads the posts it brings in, a few a night, newest first."
        public static func readSavedList(_ site: String) -> String {
            switch site {
            case "x": "Read my Bookmarks in my browser"
            case "linkedin": "Read my Saved posts in my browser"
            case "goodreads": "Read my shelves in my browser"
            case "spotify": "Read my Library in my browser"
            default: "Read my Saved in my browser"
            }
        }
        /// CIC8 (2026-10-29) — the Sources header's one add, named for what people arrive holding.
        public static let importChatsOrFiles = "Import chats or files"
        public static let dropHint = "A chat export from ChatGPT, Claude or Gemini, a bookmarks file or another export. "
            + "You can also drop one anywhere on the window."
        /// The Sources header: how many sources are on (G245, owner 2026-11-24). A source that is on and waiting for
        /// its first read is on, and says so on its own card; "connected" would claim a read that has not happened.
        public static func eyebrow(_ on: Int) -> String { "\(on) on" }
        /// `channel_registry.FEED_FETCH_OFF`, for a poll the person asked for.
        public static let feedsNotChecked =
            "Feeds and calendar links aren't being checked: turn on Keep memory working in Settings → General."
        /// The one action beside it: the row that holds that switch.
        public static let feedsTurnOn = "Open setting"

        // 2026-10-23 — connectors that work, said as they work.
        public static let disconnect = "Disconnect"
        public static let howToSetUp = "How to set it up"
        /// Apple Notes keeps up once read, and only while Notes is open (`AppleNotesWatcher`).
        public static let notesOff = "Cicada reads every folder once when you connect, then every two hours while Notes is "
            + "open. macOS asks once whether Cicada may read Notes."
        public static let notesOn = "Reads new and edited notes every two hours while Notes is open."
        /// Telegram reaches Cicada only through a webhook on a public address (`POST /capture/telegram`).
        public static let telegramHonest = "Telegram needs a public web address that reaches this Mac, and Cicada doesn't "
            + "open one. A developer setup for now."
    }
}
