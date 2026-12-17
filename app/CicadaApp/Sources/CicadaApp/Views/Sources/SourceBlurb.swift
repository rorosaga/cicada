import Foundation
import CicadaUI

/// One honest sentence of what Cicada reads from a source — no price, no
/// token count (the 2026-09-03 ruling), just what shows up in memory when
/// this source is connected. Keyed by `source.id` for the eighteen rows
/// `api/services/source_overview.CATALOG` declares today; a harness or
/// origin the catalog has never heard of (the `harness:<name>` and
/// `origin:<id>` open families, G124 R1) falls back to one sentence per
/// kind, built from the row's own label so it still reads as a specific
/// sentence rather than a generic placeholder.
enum SourceBlurb {
    static func text(for source: SourceOverview) -> String {
        // G133: one row per watched folder, named by the person.
        if source.id.hasPrefix("folder:") { return "Notes in \(source.label), kept in step as you edit them." }
        return byId[source.id] ?? fallback(kind: source.kind, label: source.label)
    }

    /// source-page-v3 — the sentence for a catalogue entry's channel id when the overview has no row for it yet.
    static func text(id: String) -> String? { byId[id] }

    private static func fallback(kind: SourceKind, label: String) -> String {
        switch kind {
        case .harness:
            return "Conversations captured from \(label), one per session."
        case .browser:
            return "Bookmarks and tabs from \(label), synced as you browse."
        case .social:
            return "Items you saved on \(label), as links with their titles and boards."
        case .feed:
            return "New items from \(label), the feeds and calendars you subscribed to."
        case .messaging:
            return "Messages you send to \(label), as notes."
        case .voice:
            return "Meetings and notes from \(label), with who said what."
        case .reading:
            return "Books from \(label), with what you're reading and what you highlighted."
        case .import, .unknown:
            return "Links or files you added through \(label)."
        }
    }

    // Every id below is one `source_overview.CATALOG` declares (verified
    // against api/services/source_overview.py at plan time). A gap here
    // would silently fall through to the kind fallback above rather than
    // fail loud — SourcesPageTests asserts every catalog id by name so a
    // future catalog addition without a matching blurb still passes here
    // (the kind fallback is a legitimate answer), but never regresses one
    // that already had a specific sentence.
    private static let byId: [String: String] = [
        "chat-export:claude": "Claude conversations you exported and imported, one per thread.",
        "chat-export:chatgpt": "ChatGPT conversations you exported and imported, one per thread.",
        "chat-export:gemini": "Your Gemini prompts and replies from Takeout, one per prompt.",
        "chrome-bookmarks": "Bookmarks you save in Chrome, synced as you add them.",
        "safari-bookmarks": "Bookmarks you save in Safari, synced as you add them.",
        // Round 4 (C9, R-SR1): the default profile only, so the blurb says "main profile".
        "brave-bookmarks": "Bookmarks you save in Brave, read from its main profile as you add them.",
        "vivaldi-bookmarks": "Bookmarks you save in Vivaldi, read from its main profile as you add them.",
        "comet-bookmarks": "Bookmarks you save in Comet, read from its main profile as you add them.",
        "dia-bookmarks": "Bookmarks you save in Dia, read from its main profile as you add them.",
        // Round 4 (G160, R-SR3): only after the person turns its own switch on.
        "chrome-tab-groups": "Your open Chrome tab groups: each group's name, colour and its tabs' titles and links, kept in step while it is on.",
        // G71 (2026-10-16): only after the person turns its own switch on; never the rest of the history.
        "chrome-youtube-history": "The YouTube videos you watch in Chrome, one entry per day of what you watched, never saved links. Nothing else in your history is read.",
        "safari-tabs": "Your open Safari tabs across devices, via iCloud.",
        "pinterest": "Pins you save on Pinterest, as links with their boards.",
        "reddit": "Posts and comments you save on Reddit, as links with their titles.",
        "x": "Posts you bookmark on X, as links with their text.",
        "instagram": "Posts you save on Instagram, as links with their captions.",
        "youtube": "Videos in the YouTube playlists you follow.",
        "linkedin": "Posts you save on LinkedIn, as links with their titles.",
        "tiktok": "Videos you save on TikTok, as links with their captions.",
        // Sources v3 (review of #347): history rows, never saves (G71, ruling 30).
        "youtube-history": "What you watched on YouTube, one entry per day, never saved links.",
        "tiktok-history": "What you watched on TikTok, one entry per day, never saved links.",
        "rss": "New posts from the feeds you subscribed to.",
        "calendar": "Events from the calendars you subscribed to.",
        "telegram": "Messages you send the bot, as notes.",
        "notes": "Notes you write in Apple Notes.",
        "files": "Links you pasted or files you dropped.",
        "wispr-flow": "Your Wispr Flow meetings (with who said what) and Scratchpad notes.",
        // Sources v4 (owner 2026-10-19: "just put what the source is").
        "imessage": "The Messages conversations you ticked, by chat.",
        "whatsapp": "The WhatsApp chats you ticked, by chat, groups included.",
        "telegram-chats": "The Telegram chats you ticked, through your own account, groups included.",
        "calendar-local": "Events from the calendars on this Mac.",
        // G219.
        "reminders-local": "Reminders from the lists you ticked.",
        "apple-mail": Copy.mailReads,
        // G39, G233.
        "apple-books": "Your Apple Books library: what you're reading and finished, your highlights and notes.",
        "goodreads": "Your Goodreads shelves, ratings and reviews, from the export you chose.",
        "book-scan": "Books you added by number or scanned, with what you said you're doing with each.",
        "notion": "Pages and database rows from a Notion export.",
        // Ruling 47 tier 2.
        "notion-api": "The Notion pages you shared with your own connection, kept current.",
        // ROR-115.
        "linear": "Your Linear issues and the discussion on them, kept current.",
        "linear-api": "Your Linear issues and the discussion on them, kept current.",
        "clickup": "Your ClickUp tasks and the discussion on them, kept current.",
        "clickup-api": "Your ClickUp tasks and the discussion on them, kept current.",
        "fireflies": "Your Fireflies meetings, with their transcripts and summaries, kept current.",
        "fireflies-api": "Your Fireflies meetings, with their transcripts and summaries, kept current.",
        "granola": "Your Granola meeting notes, their summaries and, on a paid Granola plan, their transcripts, kept current.",
        "granola-api": "Your Granola meeting notes, their summaries and, on a paid Granola plan, their transcripts, kept current.",
        "circleback": "Your Circleback meetings, with their notes and transcripts, kept current.",
        "circleback-api": "Your Circleback meetings, with their notes and transcripts, kept current.",
        "wispr-notetaker": "Your Wispr Flow Notetaker meetings, with their notes and transcripts, kept current. Never your dictation.",
        "wispr-flow-api": "Your Wispr Flow Notetaker meetings, with their notes and transcripts, kept current. Never your dictation.",
        "otter": "Your Otter meetings, with their summaries and transcripts, kept current.",
        "otter-api": "Your Otter meetings, with their summaries and transcripts, kept current.",
        "read-ai": "Your Read AI meetings, with their summaries and transcripts, kept current.",
        "read-ai-api": "Your Read AI meetings, with their summaries and transcripts, kept current.",
        // G155.
        "gmail": "The mail you sent, the threads you answered, and the received mail that looks important.",
        "gmail-api": "The mail you sent, the threads you answered, and the received mail that looks important.",
        "google-calendar": "The events on the Google calendars you own or edit, kept current.",
        "google-drive": "The Google Docs you own or edited lately, as text, kept current.",
        // G230.
        "github": "Repositories you starred or added, each with a preview of its README, and the ones you own.",
        // G32.
        "spotify": "Your liked songs, saved albums and podcasts, from your Spotify download.",
        "spotify-listening": "What you listened to on Spotify, one entry per day, from your Spotify download.",
        // A conversation an agent saved without saying which app it is (no harness on its episodes): kept, and named
        // for what it is, rather than folded into an app it may not be.
        "harness:unknown": "Conversations from agents that didn't say which app they are.",
    ]
}
