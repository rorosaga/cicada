import AppKit
import SwiftUI
import CicadaUI

// MARK: - A link is a chip (owner 2026-11-23, DESIGN_RULES §9; amends how a page draws links)
//
// *"I want something minimal where hyperlinks look nice, like embedded buttons that take you to the other pages, with a
// picture if relevant, like a YouTube logo, or the pfp of a person."* A link to another page is a soft rounded chip: the
// page's own picture where it has one (`EntityPicture`'s precedence: a person's photo or initials, a company's logo, a
// media thumbnail, a project's mark — a page with none draws the name alone, DR-48), then **the page's own name**, never
// the words the link was written under. A link to the web is the same chip with the site's mark where the app already
// has one (a bundled brand mark, or the icon the page's own icon route serves) and nothing otherwise. No underline, no
// accent (DR-5): the fill and the picture say it is a control; hover takes the row-hover fill; ⏎ opens it from the
// keyboard. The app loads no picture from the web to draw one (rail: `network.md`).

/// Which bundled mark a link's site wears, by host. Pure: `PageInlineTests` pins it. A site with no mark here may still
/// have the icon the page's own icon route serves (`LinkFact.icon`); otherwise the chip has no picture.
enum PageChipMark {
    private static let hosts: [(suffix: String, mark: String)] = [
        ("youtube.com", "youtube"), ("youtu.be", "youtube"), ("youtube-nocookie.com", "youtube"),
        ("github.com", "github"), ("x.com", "x"), ("twitter.com", "x"), ("linkedin.com", "linkedin"),
        ("instagram.com", "instagram"), ("reddit.com", "reddit"), ("tiktok.com", "tiktok"),
        ("pinterest.com", "pinterest"), ("spotify.com", "spotify"), ("notion.so", "notion"),
        ("notion.site", "notion"), ("linear.app", "linear"), ("goodreads.com", "goodreads"),
        ("substack.com", "substack"), ("claude.ai", "claude"), ("chatgpt.com", "chatgpt"),
        ("openai.com", "openai"), ("gemini.google.com", "gemini"), ("perplexity.ai", "perplexity"),
        ("t.me", "telegram"), ("whatsapp.com", "whatsapp"), ("mail.google.com", "gmail"),
    ]

    /// The bundled mark for `url`'s host (a host or any subdomain of it), when one ships.
    static func bundled(url: URL, exists: (String) -> Bool = LogoImage.exists(name:)) -> String? {
        guard let host = url.host?.lowercased() else { return nil }
        for entry in hosts where host == entry.suffix || host.hasSuffix("." + entry.suffix) {
            return exists(entry.mark) ? entry.mark : nil
        }
        return nil
    }
}

struct PageLinkChip: View {
    enum Face: Equatable {
        case page(PageLinkTarget)
        case web(label: String)
    }

    let face: Face
    let url: URL
    /// The page the chip is on: its icon route serves a linked site's mark.
    let entityId: String?

    @Environment(\.openURL) private var openURL
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(Store.self) private var store: Store?
    @State private var hovering = false
    @State private var siteImage: NSImage?
    /// The keyboard's stop is on this chip. The article's text view owns the keyboard (`PageTextView`: Tab moves between
    /// chips, quiet links and the cluster, ⏎ opens), because the key-view loop does not reach a view inside text.
    var focused = false

    private var name: String {
        switch face {
        case .page(let target): target.name
        case .web(let label): label
        }
    }

    /// 16 pt, the line's own size: a person's disc and a company's mark; a media page's thumbnail is its 3:2 well.
    private static var side: CGFloat { CicadaTheme.scaled(16) }

    private var pageHasPicture: Bool {
        guard case .page(let target) = face else { return false }
        return store.map { !EntityPictureLayout.isEmpty(target.type, picture: $0.picture(for: target.id)) } ?? false
    }

    private var bundledMark: String? {
        guard case .web = face else { return nil }
        return PageChipMark.bundled(url: url)
    }

    private var drawsPicture: Bool { pageHasPicture || bundledMark != nil || siteImage != nil }

    private var pictureWidth: CGFloat {
        if case .page(let target) = face, pageHasPicture {
            return EntityPictureLayout.frame(target.type, size: Self.side).width
        }
        return Self.side
    }

    private var shape: RoundedRectangle { CicadaTheme.shape(CicadaTheme.cornerRadiusSmall) }

    var body: some View {
        Button(action: open) {
            // The picture is an overlay, so the chip's first text baseline is its name's: the layout lines it up with
            // the words around it.
            Text(name)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(1)
                .truncationMode(.tail)
                .padding(.leading, drawsPicture ? pictureWidth + CicadaTheme.scaled(8) : CicadaTheme.scaled(6))
                // Snug on the trailing side: a full stop or a bracket after the chip must read as hugging it.
                .padding(.trailing, CicadaTheme.scaled(6))
                .overlay(alignment: .leading) {
                    picture
                        .padding(.leading, CicadaTheme.scaled(4))
                        .accessibilityHidden(true)
                }
                // The fill reaches past the text's own height into the line gap, so a line with a chip is as tall as a
                // line of words and a paragraph keeps one rhythm.
                .background {
                    shape.fill(hovering || focused ? CicadaTheme.bgHover : CicadaTheme.bgFocus)
                        .padding(.vertical, -CicadaTheme.scaled(1.5))
                }
                .overlay {
                    shape.strokeBorder(CicadaTheme.ring(focused ? .strong : .resting), lineWidth: 1)
                        .padding(.vertical, -CicadaTheme.scaled(1.5))
                }
                .contentShape(shape)
        }
        .buttonStyle(.cicadaPlain)
        .onHover { hovering = $0 }
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
        .help(help)
        .accessibilityLabel(name)
        .accessibilityHint(hint)
        .accessibilityAddTraits(.isLink)
        .task(id: siteKey) { await loadSiteImage() }
    }

    @ViewBuilder
    private var picture: some View {
        switch face {
        case .page(let target):
            if pageHasPicture {
                let well = EntityPictureLayout.frame(target.type, size: Self.side)
                // `EntityPicture` is 20 pt at the least (C11); the chip's 16 is that, drawn at four fifths.
                EntityPicture(id: target.id, name: target.name, type: target.type, size: 20)
                    .scaleEffect(0.8)
                    .frame(width: well.width, height: well.height)
            }
        case .web:
            if let mark = bundledMark {
                LogoImage(name: mark, size: Self.side)
            } else if let siteImage {
                Image(nsImage: siteImage).resizable().interpolation(.high).scaledToFit()
                    .frame(width: Self.side, height: Self.side)
                    .clipShape(CicadaTheme.shape(CicadaTheme.scaled(SiteIconLayout.cornerRadius)))
            }
        }
    }

    private func open() { openURL(url) }

    private var help: String {
        switch face {
        case .page(let target): Copy.Pages.openPage(target.name)
        case .web: url.absoluteString
        }
    }

    private var hint: String {
        switch face {
        case .page: Copy.Pages.opensPage
        case .web: Copy.Pages.opensInBrowser
        }
    }

    // MARK: A linked site's icon, from the page's own icon route

    /// Only a site whose icon the page's link facts say is served (`LinkFact.icon`, a trusted source or a saved page) —
    /// the same rule a mention's icon always followed; never a fetch the app makes itself.
    private var siteKey: String {
        guard case .web = face, bundledMark == nil, let entityId else { return "" }
        let fact = LinkFactsCache.shared.fact(url.absoluteString, on: entityId)
        return fact.icon ? "\(store?.bank ?? "")|\(entityId)|\(fact.site ?? LinkGrammar.site(url.absoluteString) ?? "")" : ""
    }

    private func loadSiteImage() async {
        guard !siteKey.isEmpty, let entityId,
              let site = LinkFactsCache.shared.fact(url.absoluteString, on: entityId).site
                ?? LinkGrammar.site(url.absoluteString) else {
            siteImage = nil
            return
        }
        siteImage = await SiteIconStore.shared.image(site: site, bank: store?.bank ?? "", entity: entityId, saved: nil)
    }
}

// MARK: - A person's profile link wears its site's real mark (owner 2026-11-24, DESIGN_RULES §9)
//
// *"The link to the profile with the logo of the site, kind of how the logos appear in the consolidation queue, like for
// the meeting platform in hex transcripts."* On a person's page — "Where to check" and "Sites and links" — a link to
// one of the sites people keep a profile on is the same soft chip as a link in prose: the bundled real mark, then the
// account's own name, opening the link. Bundled assets only; nothing is fetched to draw one (the app loads no picture
// from the web). A link to any other site keeps the row it had.

enum PersonSiteLink {
    /// The families whose mark a person's profile link wears: the sites a person keeps an account on.
    static let families: [String] = ["linkedin", "x", "instagram", "github", "youtube", "telegram", "whatsapp"]

    /// The bundled mark a profile `ref` wears, when it is a link to one of the families and the mark ships. Nil for any
    /// other link, and for a note that is not a link at all.
    static func mark(ref: String, exists: (String) -> Bool = LogoImage.exists(name:)) -> String? {
        guard let url = URL(string: ref.trimmingCharacters(in: .whitespacesAndNewlines)),
              let scheme = url.scheme?.lowercased(), scheme == "https" || scheme == "http",
              let mark = PageChipMark.bundled(url: url, exists: exists), families.contains(mark) else { return nil }
        return mark
    }

    /// The chip's name: the account (`@handle`) where the link IS a profile, else the link's own words when they are words,
    /// else the site's name — never a bare address, and never a handle made of a path that is not one (a post, a repo, an
    /// invite link, a site page).
    static func name(ref: String, label: String?, mark: String) -> String {
        if let handle = profileHandle(ref: ref, mark: mark) { return mark == "youtube" ? handle : "@" + handle }
        let words = (label ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let isAddress = words.contains("/") || (words.contains(".") && !words.contains(" "))
        if !words.isEmpty, !isAddress { return words }
        return siteName(mark)
    }

    /// The first path segments that name a page of the site, never an account, per site. A single segment is a profile only
    /// when it is not one of these and is spelled the way that site spells an account (`isAccountName`).
    static let reservedSegments: [String: Set<String>] = [
        "x": ["home", "i", "intent", "share", "search", "explore", "hashtag", "messages", "settings", "compose", "notifications",
              "login", "logout", "signup", "tos", "privacy", "about", "jobs", "download", "account", "lists", "topics", "bookmarks"],
        "instagram": ["p", "reel", "reels", "tv", "stories", "explore", "accounts", "direct", "about", "legal", "developer",
                      "directory", "web", "challenge", "tags", "locations", "s", "popular", "press", "privacy", "terms", "api"],
        "github": ["about", "features", "pricing", "enterprise", "topics", "marketplace", "sponsors", "explore", "notifications",
                   "login", "join", "search", "issues", "pulls", "settings", "orgs", "organizations", "apps", "collections",
                   "trending", "readme", "security", "customer-stories", "solutions", "resources", "codespaces", "new", "gist",
                   "support", "site", "contact", "events", "stars", "watching", "dashboard", "users", "team", "premium-support",
                   "mobile", "logout", "sessions", "signup", "copilot", "models", "partners", "education", "why-github"],
        "telegram": ["joinchat", "addstickers", "addemoji", "addlist", "addtheme", "share", "iv", "proxy", "socks", "setlanguage",
                     "login", "contact", "boost", "invoice", "c", "s", "m", "i", "blog", "faq", "privacy", "tos", "apps", "dl",
                     "web", "k", "a", "z"],
    ]

    /// How each site spells an account name; a segment outside it is a page, an invite or a hash, never a handle.
    private static func isAccountName(_ segment: String, mark: String) -> Bool {
        let letters = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
        let allowed: CharacterSet
        let range: ClosedRange<Int>
        switch mark {
        case "x": allowed = letters.union(CharacterSet(charactersIn: "_")); range = 1...15
        case "instagram": allowed = letters.union(CharacterSet(charactersIn: "._")); range = 1...30
        case "github": allowed = letters.union(CharacterSet(charactersIn: "-")); range = 1...39
        case "telegram": allowed = letters.union(CharacterSet(charactersIn: "_")); range = 5...32
        default: return false
        }
        return range.contains(segment.count) && segment.unicodeScalars.allSatisfy(allowed.contains)
    }

    /// The account a profile link names, without an `@`: the ONE path segment of an X, Instagram, GitHub or Telegram link
    /// (so a post, a repository, a `joinchat` invite or a site page names nobody), or a YouTube `@handle` channel link.
    /// Nil for anything else; the caller then falls back to the link's own words or the site's name.
    static func profileHandle(ref: String, mark: String) -> String? {
        guard let url = URL(string: ref.trimmingCharacters(in: .whitespacesAndNewlines)) else { return nil }
        let parts = url.path.split(separator: "/").map(String.init)
        if mark == "youtube" {
            guard let first = parts.first, first.hasPrefix("@"), first.count > 1 else { return nil }
            return first
        }
        guard parts.count == 1 else { return nil }
        let raw = parts[0]
        let segment = raw.hasPrefix("@") ? String(raw.dropFirst()) : raw
        guard reservedSegments[mark] != nil, !reservedSegments[mark]!.contains(segment.lowercased()),
              isAccountName(segment, mark: mark) else { return nil }
        return segment
    }

    static func siteName(_ mark: String) -> String {
        switch mark {
        case "linkedin": "LinkedIn"
        case "x": "X"
        case "youtube": "YouTube"
        case "whatsapp": "WhatsApp"
        default: mark.prefix(1).uppercased() + mark.dropFirst()
        }
    }
}

/// A person's profile link as a chip: the bundled mark and the account's name; a click opens the link.
struct ProfileLinkChip: View {
    let url: URL
    let name: String
    let entityId: String?

    var body: some View {
        PageLinkChip(face: .web(label: name), url: url, entityId: entityId)
    }
}
