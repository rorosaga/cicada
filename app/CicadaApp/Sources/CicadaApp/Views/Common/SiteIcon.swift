import AppKit
import SwiftUI
import CicadaUI

/// G166 (DESIGN_RULES §9, 2026-09-30) — a site's mark, drawn like the icon on a browser tab: the site's own favicon at
/// its natural shape, a 4 pt corner on the favicon alone so a square icon does not bleed, never a circle and never a ring around a real icon (an entity's circle is
/// for brands-as-avatars). The favicon comes from Cicada's own API (`GET /reading/sites/{site}/icon`, which asks an icon
/// service; the site itself is never contacted and the app makes no network call of its own). Until it arrives, and
/// for a site that has none: the bundled mark of a known family (LinkedIn, X, …), else a ring monogram — never a solid
/// fill. The bundled mark is drawn bare at the same size (never clipped or altered, DR-52), so the row does not move
/// when the favicon lands.
struct SiteIcon: View {
    let site: String
    var label: String? = nil
    var size: SiteIconLayout.Size = .row
    /// G61 S3-b — the page whose source names this site: its icon is asked of that page's own route.
    var entity: String? = nil
    /// Owner ruling 2026-10-19 — a saved link's media id: its icon is its own site's, asked of that site by the backend.
    var savedItem: String? = nil
    /// Owner 2026-10-20 — the same, for a saved link Sleep has not made a page of yet: its episode's id.
    var savedEpisode: String? = nil
    /// ROR-108 — the same, for a followed feed's row: the feed's id.
    var feed: String? = nil
    @Environment(Store.self) private var store
    @State private var image: NSImage?

    var body: some View {
        let side = CicadaTheme.scaled(size.points)
        Group {
            switch SiteIconLayout.rung(favicon: image != nil, site: site) {
            case .favicon:
                // Only a fetched favicon is clipped: a bundled brand mark stands bare (DR-52).
                if let image {
                    Image(nsImage: image).resizable().interpolation(.high).scaledToFit()
                        .clipShape(CicadaTheme.shape(CicadaTheme.scaled(SiteIconLayout.cornerRadius)))
                }
            case .bundled(let name):
                LogoImage(name: name, size: side)
            case .monogram:
                SiteMonogram(letter: SiteMonogram.letter(label ?? site), side: side)
            }
        }
        .frame(width: side, height: side)
        .accessibilityHidden(true)
        .task(id: "\(store.bank)|\(site)|\(entity ?? "")|\(savedItem ?? "")|\(savedEpisode ?? "")|\(feed ?? "")") {
            let saved: SiteIconStore.SavedRef? = savedItem.map { .media($0) } ?? savedEpisode.map { .episode($0) }
                ?? feed.map { .feed($0) }
            image = await SiteIconStore.shared.image(site: site, bank: store.bank, entity: entity, saved: saved)
        }
    }
}

/// The pure half of `SiteIcon`: its sizes, its corner, and which rung draws. Tested without a view.
enum SiteIconLayout {
    enum Size: Equatable {
        /// A Settings row's leading mark.
        case row
        /// Inline beside a line of text (the Feed's Read section, Home).
        case inline

        var points: CGFloat { self == .row ? 20 : 16 }
    }

    enum Rung: Equatable {
        case favicon
        case bundled(String)
        case monogram
    }

    /// A small radius, like a tab's icon — never a circle. Applied to a fetched favicon only.
    static let cornerRadius: CGFloat = 4

    /// Whether a rung is clipped to `cornerRadius`: only the favicon. A bundled brand mark stands bare (DR-52) and the
    /// monogram draws its own rounded ring.
    static func clips(_ rung: Rung) -> Bool { rung == .favicon }

    /// The site keys of the families whose mark ships in the app (`Resources/logos`), by the file it draws from.
    static let familyMarks: [String: String] = [
        "linkedin": "linkedin", "x": "x", "instagram": "instagram", "tiktok": "tiktok", "reddit": "reddit",
        "youtube": "youtube", "github": "github",
    ]

    /// Every domain a family answers to, the twin of the backend's `reading_hosts.WALLED_DOMAINS` (`lnkd.in` and
    /// `twitter.com` fold into `linkedin` and `x`), plus the two open families whose mark ships.
    private static let familyDomains: [(family: String, domains: [String])] = [
        ("linkedin", ["linkedin.com", "lnkd.in"]), ("x", ["x.com", "twitter.com"]),
        ("instagram", ["instagram.com"]), ("tiktok", ["tiktok.com"]), ("reddit", ["reddit.com", "redd.it"]),
        ("youtube", ["youtube.com", "youtu.be"]), ("github", ["github.com"]),
    ]

    /// The family a site belongs to, from either spelling the app holds: the family's own key (`linkedin`, what the
    /// backend's `mark_key` sends for a walled site) or a host (`linkedin.com`, `www.x.com`, `m.youtube.com`, what
    /// `SourceSite.key` and a card's `host` send), or a URL. Nil for any other site. One fold, so a host never draws
    /// a monogram where the family's own mark ships (the person page's "Sites and links", an item card's footer).
    static func family(of site: String) -> String? {
        var host = site.trimmingCharacters(in: .whitespaces).lowercased()
        if let scheme = host.range(of: "://") { host = String(host[scheme.upperBound...]) }
        host = host.split(separator: "/", maxSplits: 1).first.map(String.init) ?? host
        host = host.split(separator: ":", maxSplits: 1).first.map(String.init) ?? host
        if familyDomains.contains(where: { $0.family == host }) { return host }
        if host == "twitter" { return "x" }
        for entry in familyDomains {
            for domain in entry.domains where host == domain || host.hasSuffix("." + domain) { return entry.family }
        }
        return nil
    }

    /// The favicon, else the family's bundled mark when one ships, else the monogram.
    static func rung(favicon: Bool, site: String, markExists: (String) -> Bool = LogoImage.exists(name:)) -> Rung {
        if favicon { return .favicon }
        if let family = family(of: site), let name = familyMarks[family], markExists(name) { return .bundled(name) }
        return .monogram
    }
}

/// A hairline ring with the site's first letter — the "no icon" mark (never a solid fill).
struct SiteMonogram: View {
    let letter: String
    let side: CGFloat

    var body: some View {
        ZStack {
            CicadaTheme.shape(CicadaTheme.scaled(SiteIconLayout.cornerRadius))
                .strokeBorder(CicadaTheme.border, lineWidth: 1)
            Text(letter)
                .font(CicadaTheme.font(size: side * 0.55, weight: .medium))
                .foregroundStyle(CicadaTheme.textSecondary)
                .minimumScaleFactor(0.6)
                .lineLimit(1)
        }
        .frame(width: side, height: side)
    }

    /// The first letter or digit of the site's name, uppercased; `?` when there is none. Deterministic.
    static func letter(_ name: String) -> String {
        guard let first = name.first(where: { $0.isLetter || $0.isNumber }) else { return "?" }
        return String(first).uppercased()
    }
}
