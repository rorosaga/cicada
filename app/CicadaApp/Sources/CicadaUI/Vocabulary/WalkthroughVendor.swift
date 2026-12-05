import AppKit
import SwiftUI

/// The export walkthrough shown inside the "+" sheet (G64): pick a vendor, read
/// three or four steps, jump straight to that vendor's export settings page,
/// then drop the file. The 16:9 area plays `Resources/walkthroughs/<vendor>.mp4`
/// when one has been recorded (muted, looping) and shows a static placeholder
/// otherwise — the recordings are a separate manual pass, see
/// docs/walkthrough-recording.md.
public enum WalkthroughVendor: String, CaseIterable, Identifiable {
    // Track I T5: `gemini` is appended, so no existing raw value moves.
    case claude, chatgpt, takeout, instagram, tiktok, linkedin, redditExport, gemini

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .claude: "Claude"
        case .chatgpt: "ChatGPT"
        case .takeout: "Google Takeout"
        case .instagram: "Instagram"
        case .tiktok: "TikTok"
        case .linkedin: "LinkedIn"
        case .redditExport: "Reddit"
        case .gemini: "Gemini"
        }
    }

    /// The page that actually holds the export button. Opened with
    /// `NSWorkspace.shared.open` — no deep-link scheme, just the web settings.
    public var exportURL: URL {
        switch self {
        case .claude: URL(string: "https://claude.ai/settings/data-privacy-controls")!
        case .chatgpt: URL(string: "https://chatgpt.com/#settings/DataControls")!
        case .takeout: URL(string: "https://takeout.google.com/")!
        case .instagram: URL(string: "https://accountscenter.instagram.com/info_and_permissions/dyi/")!
        case .tiktok: URL(string: "https://www.tiktok.com/setting/download-your-data")!
        case .linkedin: URL(string: "https://www.linkedin.com/mypreferences/d/download-my-data")!
        case .redditExport: URL(string: "https://www.reddit.com/settings/data-request")!
        case .gemini: URL(string: "https://takeout.google.com/")!
        }
    }

    public var steps: [String] {
        switch self {
        // Track I T5 — the one intake takes the .zip as it arrived, so no chat
        // walkthrough says "unzip" (`WalkthroughTests.testChatWalkthroughsNeverAskToUnzip`).
        case .claude: [
            "Open Settings → Privacy on claude.ai.",
            "Click “Export data” and confirm.",
            "Claude emails you a link to a .zip.",
            "Drop the .zip here, just as it arrived.",
        ]
        case .chatgpt: [
            "Open Settings → Data controls on chatgpt.com.",
            "Click “Export data” and confirm.",
            "ChatGPT emails you a link to a .zip.",
            "Drop the .zip here, just as it arrived.",
        ]
        case .gemini: [
            "Open Google Takeout and click “Deselect all”.",
            "Tick “My Activity”, then keep only “Gemini Apps” in its list.",
            "Export once as a .zip and download it.",
            "Drop the .zip here, just as it arrived.",
        ]
        case .takeout: [
            "Open Google Takeout and click “Deselect all”.",
            "Select YouTube, then limit it to “playlists” and “history”.",
            "Export as a .zip and download it.",
            "Drop the .zip here. Cicada reads the playlists and watch history.",
        ]
        case .instagram: [
            "Open Accounts Center → Your information and permissions.",
            "Choose “Export your information”, Saved, JSON format.",
            "Instagram emails you a link. Download and unzip it.",
            "Drop saved_posts.json here.",
        ]
        case .tiktok: [
            "Open Settings and privacy → Account → Download your data",
            "Choose JSON as the file format",
            "Request the data and wait for the email (1–4 days)",
            "Unzip it and drop user_data_tiktok.json below",
        ]
        case .linkedin: [
            "Open Settings → Data privacy → Get a copy of your data",
            "Pick \"Want something in particular\" → Saved items",
            "Request the archive (arrives in minutes; the link lasts 72 h)",
            "Unzip it and drop Saved Items.csv below",
        ]
        case .redditExport: [
            "Open Settings → Privacy → Request a copy of your data",
            "Choose the full date range and request it",
            "Download the archive from the email",
            "Unzip it and drop saved_posts.csv below",
        ]
        }
    }

    /// Base name of the bundled recording, if one exists.
    public var videoName: String { rawValue }

    /// The one-line "what this gets you" under the picker.
    public var summary: String {
        switch self {
        case .claude: "Every Claude conversation, backdated to when it happened."
        case .chatgpt: "Every ChatGPT conversation, backdated to when it happened."
        case .takeout: "Your YouTube playlists and watch history as saved links."
        case .instagram: "Your saved Instagram posts as saved links."
        case .tiktok: "Your TikTok favourites and likes as saved links."
        case .linkedin: "Your saved LinkedIn items: links and dates only."
        case .redditExport: "A one-off backfill past Reddit's 1,000-item API cap."
        case .gemini: "Your Gemini prompts and replies, each with its date."
        }
    }

    /// The one-line breadcrumb of exactly where to click (G71 §4.2). Lives in
    /// `Copy` so every user-facing string stays in one file.
    public var stepPath: String { Copy.exportStepPath(self) }
}
