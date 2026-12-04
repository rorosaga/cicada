import SwiftUI

/// The single source of truth for "how does this origin id read as a label
/// / SF Symbol / brand color" — extracted out of `OriginPill` (G106
/// amendment) so the Sleep debt breakdown's per-source grouping can reuse
/// the exact same iconography instead of re-declaring its own switch
/// statements that would inevitably drift from this one.
///
/// `label(for:)`'s cases for every id `OriginPill` already handled before
/// this extraction are byte-for-byte what it returned — including
/// `reddit-saved` ("Reddit Saved") and `x-bookmarks` ("X Bookmarks"), both
/// deliberate, already-reviewed choices (the G71 final-review M2 fix that
/// first added them) an earlier pass of this extraction briefly shortened
/// to "Reddit"/"X" by mistake; restored here (review M3). The bare
/// `"reddit"`/`"x"` cases are NEW, defensive aliases this extraction added
/// — no real episode ever carries them (connector-authored episodes use
/// the `-saved`/`-bookmarks` forms) — and get their own, intentionally
/// shorter labels since they aren't standing in for an existing behavior.
enum OriginIconography {
    /// Every origin id a writer stamps today, plus the defensive aliases. The
    /// bundle test drives off this list, so the list and the switches cannot
    /// drift — adding a case without adding it here is the bug (T1,
    /// `OriginIconographyTests.testEveryDeclaredLogoExistsInTheBundle`), and
    /// `LogoAssetTests`' T2 sweeps the same list in the other direction to
    /// catch a bundled PNG nothing claims.
    ///
    /// Verified against the backend by
    /// `grep -rhoE '"origin": *"[a-z0-9:_-]+"|origin *= *"[a-z0-9:_-]+"' api mcp --include='*.py'`
    /// (quote the `--include`; zsh globs it otherwise) and against
    /// `api/services/source_overview.py::CATALOG`'s `mark`/`origins` columns.
    static let allKnownOrigins: [String] = [
        "mcp", "claude-code", "claude-desktop", "cursor", "codex", "gemini-cli", "antigravity",
        "claude-export", "chatgpt-export", "gemini-export",
        "chrome-bookmark", "safari-bookmark", "safari-tab", "apple-notes",
        "telegram", "rss", "calendar", "share-sheet", "bookmark", "saved-link",
        // 2026-12-01: a screenshot or photo saved from the phone's share sheet (`saved_images`).
        "saved-image",
        "instagram-saved", "youtube-playlist", "pinterest", "reddit-saved", "reddit",
        "x-bookmarks", "x-likes", "x-reposts", "x", "linkedin-saved", "tiktok-saved", "tiktok-history", "unknown",
        // G71 (2026-10-16): YouTube watch history — one episode per day (`watch_history.ORIGINS`).
        "youtube-history",
        // G133 / G134 — a watched folder's episodes and Wispr Flow's.
        "folder", "wispr-flow",
        // 2026-11-23 (owner): the call apps a meeting transcript shows.
        "google-meet", "zoom", "microsoft-teams", "slack", "discord",
        // Round-4 D2 (C6, R-FA13): the Calendar app read on this Mac — the backend track stamps it.
        "calendar-local",
        // Round 4 (C9): the Chromium family, each its own origin (`bookmark_sync.origin_for`).
        "brave-bookmark", "vivaldi-bookmark", "comet-bookmark", "dia-bookmark",
        // Round 4 (G160): Chrome's open tab groups (`tab_groups.origin_for`).
        "chrome-tab-group",
        // Round 4 (G154): the Mac's address book — no episode carries it; its Integrations row does.
        "contacts-local",
        // G179: a ticked Messages conversation, one episode per sitting (`messages_source.ORIGIN`).
        "imessage",
        // G179 (2026-10-28): a ticked WhatsApp chat (`whatsapp_source`) and a ticked Telegram chat on the person's own
        // account (`telegram_source`, ruling 47a) — one episode per sitting each.
        "whatsapp", "telegram-chats",
        // G219: a ticked Reminders list's reminder, and a Notion export's page or row.
        "reminders-local", "notion-export",
        // G155: a ticked Mail account's thread (`mail_source.ORIGIN`).
        "apple-mail",
        // Ruling 47 tier 2: the live Notion connection (`notion.py`). Readwise was removed as a source by owner
        // direction (2026-11-03); its mark stays so a bank's earlier Readwise episodes still draw it in the Reader.
        "readwise", "notion-api",
        // ROR-115: a Linear issue and its comments.
        "linear-api",
        // 2026-12-01: a ClickUp task and its comments.
        "clickup-api",
        // 2026-12-01: a meeting from a recorder read through its sign-in (G95): its summary and transcript.
        "fireflies-api", "granola-api", "circleback-api", "wispr-flow-api", "read-ai-api", "otter-api",
        // G155: a Gmail thread, its kept messages.
        "gmail-api",
        // G155: a Google Calendar event, one episode each.
        "google-calendar", "google-drive",
        // G230: GitHub — a starred repository, a pasted one, one the person owns (`connectors/github.py`).
        "github", "github-starred", "github-added", "github-owned",
        // G32: Spotify's own download — its library (saved) and its plays (listening days).
        "spotify-saved", "spotify-history",
        // G89 (2026-11-04): the person's Substack, read by their own agent — Saved posts and reading days.
        "substack-saved", "substack-history",
        // G39, G233: books (ROR-107 gave Goodreads its mark, so the sweep must see it).
        "apple-books", "goodreads", "book-scan",
        // G43: Voice Memos, read by the app after the person turns it on (Apple's own mark, drawn from the installed app).
        "voice-memos",
        // G135 R-R26: a remote connector's app, as its episodes stamp it
        "claude-web", "chatgpt", "perplexity", "claude-code-remote", "gemini-web",
        "codex-remote", "vscode", "remote-app",
        // Round 4 R-AG7: Grok's connector.
        "grok",
        // G228: a host app's sessions (`host:` on the harness's episode).
        "t3code",
        // Round 4 C8 — agent pills, ready for the day G48 stamps a harness label for their stdio episodes.
        "opencode", "hermes", "openclaw",
    ]

    /// The origin of something done in Cicada's own app; its mark is the running app's icon (`OriginMark`).
    static let cicada = "cicada"

    static func label(for origin: String) -> String {
        switch origin {
        // "mcp" is the legacy origin of what an agent saved through Cicada's own tools (before G9 normalised the
        // harness ids; "claude-code" is the newer id for the same source). DR-54 (QA 2026-10-16): named the way a
        // person would, never the protocol — the Sleep page's Waiting group read "MCP".
        case "mcp": "Saved by an agent"
        case "claude-code": "Claude Code"
        // 2026-11-23 — something the person did in Cicada's own app (a reason written on a bookmark's page).
        case OriginIconography.cicada: "Cicada"
        // G124 R17 — harness ids an MCP client stamps (`mcp/server.py`
        // SESSION) read as the Sources grid's harness cards. Generic on
        // purpose: an unlisted harness falls through to `capitalized`.
        case "cursor": "Cursor"
        case "codex": "Codex"
        case "claude-desktop": "Claude Desktop"
        case "chrome-bookmark": "Chrome"
        case "safari-bookmark": "Safari"
        case "brave-bookmark": "Brave"
        case "vivaldi-bookmark": "Vivaldi"
        case "comet-bookmark": "Comet"
        case "dia-bookmark": "Dia"
        case "chrome-tab-group": "Chrome tab groups"
        // R3 — iCloud tabs are their own origin so a tab and a bookmark from
        // the same browser stay distinguishable in the origins strip.
        case "safari-tab": "Safari tab"
        case "telegram": "Telegram"
        case "claude-export": "Claude export"
        case "chatgpt-export": "ChatGPT export"
        // The Gemini Takeout importer's origin (`conversations.py`). The
        // backend has shipped a Sources card for it since G124 while the app
        // had no case, so the card read "Gemini-export" under a generic tray.
        case "gemini-export": "Gemini export"
        case "rss": "RSS"
        case "calendar": "Calendar"
        case "calendar-local": "Calendar"
        case "contacts-local": "Contacts"
        case "reminders-local": "Reminders"
        case "apple-mail": "Mail"
        // G39, G233 — books.
        case "apple-books": "Apple Books"
        case "voice-memos": "Voice Memos"
        case "goodreads": "Goodreads"
        case "book-scan": "Book scan"
        case "notion-export", "notion-api": "Notion"
        case "readwise": "Readwise"
        case "linear-api": "Linear"
        case "clickup-api": "ClickUp"
        case "fireflies-api": "Fireflies"
        case "granola-api": "Granola"
        case "circleback-api": "Circleback"
        case "wispr-flow-api": "Wispr Flow"
        case "read-ai-api": "Read AI"
        case "otter-api": "Otter"
        case "gmail-api": "Gmail"
        case "google-calendar": "Google Calendar"
        case "google-drive": "Google Docs"
        case "github", "github-added", "github-owned": "GitHub"
        case "github-starred": "GitHub stars"
        case "imessage": "Messages"
        case "whatsapp": "WhatsApp"
        case "telegram-chats": "Telegram"
        case "apple-notes": "Apple Notes"
        case "share-sheet": "Share Sheet"
        case "instagram-saved": "Instagram Saved"
        case "youtube-playlist": "YouTube Playlist"
        case "youtube-history": "YouTube History"
        case "pinterest": "Pinterest"
        case "reddit-saved": "Reddit Saved"
        case "x-bookmarks": "X Bookmarks"
        case "x-likes": "X Likes"
        case "x-reposts": "X Reposts"
        case "linkedin-saved": "LinkedIn Saved"
        case "tiktok-saved": "TikTok Saved"
        case "spotify-saved", "spotify-history": "Spotify"
        case "substack-saved", "substack-history": "Substack"
        case "tiktok-history": "TikTok History"
        case "bookmark": "Bookmark"
        // The `files` row's own origin (`source_overview.CATALOG`): what
        // `POST /sources/save` and `cicada_save_url`'s backend-down path
        // stamp. It had no case at all, so it read as "Saved-link" — a
        // `.capitalized` id, visibly not a product name.
        case "saved-link": "Saved link"
        case "saved-image": "Saved picture"
        case SourceCatalog.filesOrigin: Copy.Catalog.filesAndLinks
        // A page saved before origins were stamped, or from an uploaded link list (`source: url`, no origin):
        // its own word, never `"url".capitalized` ("Url", owner 2026-10-05).
        case "url": "Link"
        // G105: hook-driven harness capture. Product names, not ids — the
        // Sleep queue's "Catching up on" block reads these aloud. `codex`,
        // `claude-desktop` and `cursor` belong to this group too and are
        // spelled once, above: a second copy here was unreachable (Swift takes
        // the first match) and told the next editor a lie about where to edit.
        case "gemini-cli": "Gemini CLI"
        // G248: Google Antigravity (its CLI `agy`, the app and the IDE), its own harness apart from Gemini CLI.
        case "antigravity": "Antigravity"
        // Round 4 C8 — the three local agents the Agents page connects (R-AG3).
        case "opencode": "OpenCode"
        case "hermes": "Hermes"
        case "openclaw": "OpenClaw"
        case "folder": "Folder"
        case "wispr-flow": "Wispr Flow"
        case "hex": "Hex"
        // Not an origin a writer stamps: the mark of the "Obsidian vault" row
        // (a vault is a folder, so its episodes are `folder`).
        case "obsidian": "Obsidian"
        case "unknown": "Unknown"
        // 2026-10-23: a note typed on a paired phone (`/capture/note`) or another device.
        case "phone": "Phone"
        case "note": "Notes from your devices"
        // Defensive aliases only — see the type doc above.
        case "reddit": "Reddit"
        case "x": "X"
        // G135 R-R26 — the harness label a remote connector's episodes carry
        // (`api/remote/catalog.APPS`). "(remote)" keeps a terminal agent's
        // remote door distinguishable from its own local hook capture.
        case "claude-web": "Claude"
        case "gemini-web": "Gemini"
        case "chatgpt": "ChatGPT"
        case "perplexity": "Perplexity"
        case "grok": "Grok"
        case "t3code": "T3 Code"
        case "claude-code-remote": "Claude Code (remote)"
        case "codex-remote": "Codex (remote)"
        case "vscode": "GitHub Copilot"
        case "google-meet": "Google Meet"
        case "zoom": "Zoom"
        case "microsoft-teams": "Microsoft Teams"
        case "slack": "Slack"
        case "discord": "Discord"
        case "facetime": "FaceTime"
        case "webex": "Webex"
        case "remote-app": "Other remote app"
        // One fallback for every name the app shows (`SourceDisplayName.sentenceCase`): "ai-memory" reads "AI memory",
        // never "Ai-Memory".
        default: SourceDisplayName.sentenceCase(origin)
        }
    }

    static func symbol(for origin: String) -> String {
        switch origin {
        case "mcp", "claude-code", "cursor", "codex", "claude-desktop":
            "bubble.left.and.bubble.right"
        // ROR-107 (owner 2026-11-05: "chat exports should be actually like a export icon"): any vendor's export lands here.
        case SourceCatalog.chatExportsOrigin: "square.and.arrow.up"
        // ROR-107: a file or a list of links, not a bookmark ("bookmark" stays one saved thing's mark).
        case SourceCatalog.filesOrigin: "doc.on.doc"
        case "chrome-bookmark", "brave-bookmark", "vivaldi-bookmark", "comet-bookmark", "dia-bookmark": "globe"
        case "chrome-tab-group": "square.stack"
        case "safari-bookmark", "safari-tab": "safari"
        case "telegram": "paperplane.fill"
        case "claude-export", "chatgpt-export", "gemini-export": "square.and.arrow.down"
        case "rss": "dot.radiowaves.up.forward"
        // `calendar-local` too, else the Sources grid (which passes a channel id through) draws a tray.
        case "calendar", "calendar-local": "calendar"
        case "contacts-local": "person.crop.circle"
        case "reminders-local": "checklist"
        case "apple-mail": "envelope"
        case "apple-books", "goodreads", "book": "book.closed"
        case "voice-memos": "waveform"
        // ROR-107: what the phone's camera read off a book's barcode; two tiles never wore one book (Goodreads has its mark).
        case "book-scan": "barcode.viewfinder"
        case "notion-export", "notion-api": "doc.text"
        case "linear-api", "clickup-api": "checklist"
        case "gmail-api": "envelope"
        case "google-calendar": "calendar"
        case "google-drive": "doc.text"
        case "readwise": "highlighter"
        case "github", "github-starred", "github-added", "github-owned": "chevron.left.forwardslash.chevron.right"
        case "imessage": "message.fill"
        case "whatsapp": "phone.bubble.fill"
        case "telegram-chats": "paperplane.fill"
        case "apple-notes": "note.text"
        case "share-sheet": "square.and.arrow.up"
        case "instagram-saved": "camera.fill"
        case "youtube-playlist": "play.rectangle.fill"
        case "youtube-history": "clock.arrow.circlepath"
        case "pinterest": "pin.fill"
        case "reddit-saved", "reddit": "bubble.left.and.text.bubble.right.fill"
        case "x-bookmarks", "x-likes", "x-reposts", "x": "x.circle"
        case "linkedin-saved": "briefcase.fill"
        case "tiktok-saved": "music.note"
        case "spotify-saved", "spotify-history": "music.note"
        case "substack-saved", "substack-history": "newspaper.fill"
        case "tiktok-history": "clock.arrow.circlepath"
        case "bookmark": "bookmark.fill"
        case "saved-link": "link"
        case "saved-image": "photo"
        // `gemini-cli` ALONE: `codex`, `cursor` and `claude-desktop` are
        // already matched by the first case above, so this case never answered
        // `terminal` for them. `gemini-cli` is the one id here that is not
        // shadowed, and `terminal` is its live answer — narrowing the case,
        // not deleting it, is what keeps that true.
        case "gemini-cli", "antigravity", "opencode", "hermes", "openclaw": "terminal"
        case "folder": "folder"
        case "wispr-flow": "waveform"
        // A recorder's folder of meetings where the recorder's app is not here: the folder's own glyph (2026-11-23).
        case "hex": "folder"
        // G95 — a folder of meeting transcripts (any recorder's).
        case "meeting-folders": "person.2.wave.2"
        // G218 — activity traces (no episode carries it; its Sources row does).
        case "traces": "clock.arrow.circlepath"
        case "obsidian": "doc.text"
        case "unknown": "questionmark.circle"
        case "phone": "iphone"
        case "note": "note.text"
        // G135 R-R26 — the fallback when no mark ships (Perplexity and "Other"
        // by R-R34; any of them if a bundled PNG ever goes missing).
        // Grok (R-AG9): no sourced xAI mark yet, so it stays on the glyph.
        case "claude-web", "chatgpt", "grok", "gemini-web": "bubble.left.and.bubble.right"
        case "perplexity": "magnifyingglass.circle"
        case "claude-code-remote", "codex-remote": "terminal"
        case "vscode": "chevron.left.forwardslash.chevron.right"
        case "remote-app": "network"
        default: "tray"
        }
    }

    static func color(for origin: String) -> Color {
        switch origin {
        case "mcp", "claude-code", "claude-desktop": CicadaTheme.accent
        case "cursor": Color(hex: 0x6E56CF)
        case "codex": Color(hex: 0x10A37F)
        case "chrome-bookmark": Color(hex: 0x4285F4)
        case "safari-bookmark", "safari-tab": Color(hex: 0x00A2E8)
        case "telegram", "telegram-chats": Color(hex: 0x26A5E4)
        case "whatsapp": Color(hex: 0x25D366)
        case "rss": Color(hex: 0xEE802F)
        case "calendar", "calendar-local": Color(hex: 0xFF3B30)
        case "google-calendar": Color(hex: 0x4285F4)
        case "apple-notes": Color(hex: 0xFFCC00)
        case "share-sheet": Color(hex: 0x8896FF)
        case "instagram-saved": Color(hex: 0xE1306C)
        case "youtube-playlist", "youtube-history": Color(hex: 0xFF0000)
        case "pinterest": Color(hex: 0xE60023)
        case "reddit-saved", "reddit": Color(hex: 0xFF4500)
        case "x-bookmarks", "x-likes", "x-reposts", "x": Color(hex: 0x14171A)
        case "linkedin-saved": Color(hex: 0x0A66C2)
        case "tiktok-saved", "tiktok-history": Color(hex: 0xFE2C55)
        case "spotify-saved", "spotify-history": Color(hex: 0x1DB954)
        case "substack-saved", "substack-history": Color(hex: 0xFF6719)
        // Google blue, the same swatch the Chrome row carries — same vendor,
        // and this tint is only ever seen when the bundled mark is missing.
        case "gemini-export": Color(hex: 0x4285F4)
        // Matches `ConnectedChannelRow.tint(for: "files")`: `saved-link` is
        // that row's origin, and R-L4's whole point is that one source is one
        // picture wherever it is drawn.
        case "saved-link": Color(hex: 0x8896FF)
        case "saved-image": Color(hex: 0x8896FF)
        // ROR-118 round 5 - a folder wears the system folder's blue, so the Waiting list never mixes a grey glyph with full-colour marks.
        case "folder", "hex": Color(hex: 0x3B9AF2)
        // `gemini-cli` alone — see the same narrowing in `symbol` above.
        case "gemini-cli": CicadaTheme.textPrimary
        // Antigravity's own blue, only seen when the bundled mark is missing.
        case "antigravity": Color(hex: 0x3186FF)
        case "unknown": CicadaTheme.textTertiary
        default: CicadaTheme.textSecondary
        }
    }

    /// The bundled PNG under `Resources/logos/` for an origin — the ONE id →
    /// asset map (R-L4). `ConnectedChannelRow.logoName` delegates here through
    /// `origin(forChannel:)`, and `source_overview.SourceSpec.mark` is already
    /// an origin id, so the Sleep desk, the Sources grid, the `+` catalog and
    /// the Sources page cannot disagree about what a source looks like.
    ///
    /// `mcp` shares Claude Code's mark: it is the same harness under its
    /// legacy id. Safari and Apple Notes are deliberately absent — R-L3
    /// forbids redistributing Apple's marks, so they resolve through
    /// `appBundleId` and then their own SF Symbol. Calendar is absent for a
    /// different reason (R3): the only freely-licensed calendar mark is
    /// *Google* Calendar and this origin is any ICS publisher.
    ///
    /// Exhaustive by test over `allKnownOrigins`
    /// (`OriginIconographyTests.testEveryDeclaredLogoExistsInTheBundle`), so a
    /// typo fails before it ships a blank mark.
    static func logoName(for origin: String) -> String? {
        switch origin {
        case "claude-code", "mcp": "claude-code"
        case "codex": "codex"
        case "claude-export", "claude-desktop": "claude-desktop"
        case "cursor": "cursor"
        case "gemini-cli": "gemini-cli"
        case "antigravity": "antigravity"
        // Round 4 C8 — the agent pills' own marks (OpenCode through the `repo` origin, R-AG9).
        case "opencode": "opencode"
        case "hermes": "hermes"
        case "openclaw": "openclaw"
        case "chatgpt-export": "chatgpt"
        case "gemini-export": "gemini"
        case "chrome-bookmark", "chrome-tab-group": "chrome"
        // Round 4 (C9): the one Chromium-family mark Track L bundled (G119 reserved it); the others show their
        // installed icon and then a globe.
        case "brave-bookmark": "brave"
        case "rss": "rss"
        case "notion-export", "notion-api": "notion"
        case "linear-api": "linear"
        case "clickup-api": "clickup"
        case "fireflies-api": "fireflies"
        case "granola-api": "granola"
        case "circleback-api": "circleback"
        case "wispr-flow-api": "wispr"
        case "read-ai-api": "read-ai"
        case "otter-api": "otter"
        case "gmail-api": "gmail"
        case "google-calendar": "google-calendar"
        case "google-drive": "google-drive"
        case "telegram", "telegram-chats": "telegram"
        case "whatsapp": "whatsapp"
        // 2026-11-04 (owner: "whisperflow in the sources page doesn't have the logo of Whisperflow") — the vendor's own
        // mark was bundled (LOGOS.md `wispr`) but no origin claimed it, so the row fell to the installed app's icon and,
        // with the app removed, to a waveform glyph.
        case "wispr-flow": "wispr"
        // ROR-107 (owner 2026-11-05: "the Substack one is not there"): the marks these sources were missing.
        case "substack-saved", "substack-history": "substack"
        case "goodreads": "goodreads"
        // Below an installed copy's own icon, so a browser that is not on this Mac is not one more globe. Comet's site
        // serves 32 px; its mark is its App Store icon.
        case "vivaldi-bookmark": "vivaldi"
        case "dia-bookmark": "dia"
        case "comet-bookmark": "comet"
        case "pinterest": "pinterest"
        case "reddit-saved", "reddit": "reddit"
        case "x-bookmarks", "x-likes", "x-reposts", "x": "x"
        case "linkedin-saved": "linkedin"
        case "tiktok-saved", "tiktok-history": "tiktok"
        case "spotify-saved", "spotify-history": "spotify"
        case "github", "github-starred", "github-added", "github-owned": "github"
        case "instagram-saved": "instagram"
        case "youtube-playlist", "youtube-history": "youtube"
        // G135 R-R26/R-R34 — a remote app wears the same mark as its local twin. `remote-app` stays nil: "Other" has no
        // brand (`SourceMarkCoverageTests` holds the list).
        case "perplexity": "perplexity"
        case "grok": "grok"
        // G228 (owner 2026-11-05: "why does t3 code not have the logo"): a host app's sessions.
        case "t3code": "t3code"
        case "claude-web": "claude"
        case "gemini-web": "gemini"
        case "chatgpt": "chatgpt"
        case "claude-code-remote": "claude-code"
        case "codex-remote": "codex"
        case "vscode": "copilot"
        // 2026-11-23 (owner): the call app a meeting transcript was recorded on.
        case "google-meet": "google-meet"
        case "zoom": "zoom"
        case "microsoft-teams": "microsoft-teams"
        case "slack": "slack"
        case "discord": "discord"
        default: nil
        }
    }

    /// The app installed on THIS Mac whose icon is this origin's mark (R-L1),
    /// or nil when the origin is not a local app Cicada reads files from.
    ///
    /// Sound by construction: Cicada only offers a Chrome / Safari / Apple
    /// Notes channel because it reads that app's own files off this Mac, so
    /// the app is present and its icon is already on disk. This rung sits in
    /// FRONT of the bundled PNG in `OriginMark` and `PlatformTile` — it can
    /// never go stale when a vendor rebrands, and it is the only mark Safari
    /// and Apple Notes will ever have (R2/R-L3 forbid committing Apple's).
    /// The drawn glyphs this replaced were wrong on four axes for Chrome and
    /// an invented tint for Safari.
    static func appBundleId(for origin: String) -> String? {
        switch origin {
        case "safari-bookmark", "safari-tab": "com.apple.Safari"
        case "chrome-bookmark", "chrome-tab-group": "com.google.Chrome"
        // Round 4 (C9) — Cicada reads each browser's own files, so the app is here (`BrowserInventory.catalog`).
        case "brave-bookmark": "com.brave.Browser"
        case "vivaldi-bookmark": "com.vivaldi.Vivaldi"
        case "comet-bookmark": "ai.perplexity.comet"
        case "dia-bookmark": "company.thebrowser.dia"
        case "apple-notes": "com.apple.Notes"
        // R-LS27 — Cicada reads Wispr Flow's own files (so the app is here) and
        // offers the Obsidian row only when Obsidian is installed.
        case "wispr-flow": "com.electron.wispr-flow"
        // G95 — the Hex row is offered only when Hex is here (or has a folder), so its own icon is the mark.
        case "hex": "anomaly.hex"
        // Ruling 96 (G255): a conversation read from the Claude app's window opens the app itself.
        case "claude-desktop": ChatWindowApps.reading.first { $0.harness == origin }?.bundleId
        // Owner 2026-11-23 — a meeting's call app wears its own icon when it is on this Mac (`MeetingApp`); Google Meet
        // runs in a browser, so its mark is always the bundled one.
        case "zoom": "us.zoom.xos"
        case "microsoft-teams": "com.microsoft.teams2"
        case "slack": "com.tinyspeck.slackmacgap"
        case "discord": "com.hnc.Discord"
        case "facetime": "com.apple.FaceTime"
        case "webex": "Cisco-Systems.Spark"
        case "obsidian": "md.obsidian"
        // Round-4 D2 — Cicada reads the Calendar app's own store, so the app is here; its icon is the only mark
        // (Apple's are never committed, Track L).
        case "calendar-local": "com.apple.iCal"
        // Round 4 (G154) — Cicada reads the Contacts app's own store, so the app is here; Apple's marks are never
        // committed (Track L).
        case "contacts-local": "com.apple.AddressBook"
        // G219 — Cicada reads the Reminders app's own store, so the app is here; Apple's marks are never committed.
        case "reminders-local": "com.apple.reminders"
        // G155 — Cicada reads Mail through its own AppleScript, so the app is here; Apple's marks are never committed.
        case "apple-mail": "com.apple.mail"
        // G39 — Cicada reads Apple Books' own store, so the app is here; Apple's marks are never committed.
        case "apple-books": "com.apple.iBooksX"
        // G43 — Cicada reads Voice Memos' own store, so the app is here; Apple's marks are never committed.
        case "voice-memos": "com.apple.VoiceMemos"
        // G179 — Cicada reads the Messages app's own database, so the app is here; Apple's marks are never committed.
        case "imessage": "com.apple.MobileSMS"
        case "whatsapp": "net.whatsapp.WhatsApp"
        // ROR-118 round 4 — Files and links is what the person drops from Finder; Apple's icon is the colour mark it lacked.
        case SourceCatalog.filesOrigin: "com.apple.finder"
        default: nil
        }
    }
}
