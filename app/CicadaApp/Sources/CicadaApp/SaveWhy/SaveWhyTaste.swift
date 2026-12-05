import Foundation

/// The taste ladder on the save sheet (owner yes, 2026-12-05): which saves show the three taste rows from the first frame,
/// and which chips each row shows. **No model at capture:** a table and the backend's ranked chips, the same for the same
/// inputs.
///
/// - **A design save**, by code, is a picture or screenshot (its link is an image file), a link on a design site
///   (`designSites`), or a site he picked *The design* on two or more times before (`taste.designSites`, from the
///   backend's count of his own answers). *The design* is never ticked for him: only the rows show.
/// - **The chips** keep the backend's order (his uses, by recency) with two lifts: what he already picked leads, and a
///   chip he used on this same site comes before one he did not. The notch shows at most `notchChips` per row on one
///   line.
enum SaveWhyTaste {
    /// At most this many picks per row (the backend's cap, `saved_why.MAX_TASTE`).
    static let maxPicks = 5
    /// At most this many chips per row in the notch: one line (the mockup's 468 pt card).
    static let notchChips = 4

    /// Sites whose saves are about how something looks: the rows show at once there.
    static let designSites: Set<String> = [
        "dribbble.com", "behance.net", "awwwards.com", "mobbin.com", "figma.com", "siteinspire.com", "pinterest.com",
        "pin.it", "are.na", "savee.it", "cosmos.so", "godly.website", "land-book.com", "unsplash.com", "artstation.com",
    ]
    /// A link to a picture: its path ends in one of these.
    static let pictureExtensions: Set<String> = ["png", "jpg", "jpeg", "gif", "webp", "heic", "avif", "tif", "tiff"]

    static func isDesignSave(url: String, taste: SavedWhyOptions.Taste?) -> Bool {
        let path = (URLComponents(string: url)?.path ?? "").lowercased()
        if let ext = path.split(separator: ".").last, path.contains("."), pictureExtensions.contains(String(ext)) {
            return true
        }
        guard let site = SaveWhySuggest.site(of: url) else { return false }
        let host = SaveWhySuggest.host(of: url)
        if designSites.contains(where: { SaveWhySuggest.matches(site: site, $0, host: host) }) { return true }
        let his = Set(taste?.designSites ?? [])
        return his.contains(site) || host.map(his.contains) == true
    }

    /// The labels `row` shows for a save of `url`, at most `limit`: his picks first, then the backend's chips with the
    /// ones he used on this site first.
    static func chips(_ row: SaveWhyTasteRow, taste: SavedWhyOptions.Taste, url: String?, picked: [String],
                      limit: Int = notchChips) -> [String] {
        let all = taste.chips(row)
        let site = url.flatMap(SaveWhySuggest.site(of:))
        let host = url.flatMap(SaveWhySuggest.host(of:))
        func onSite(_ chip: SavedWhyOptions.Taste.Chip) -> Bool {
            guard site != nil || host != nil else { return false }
            return chip.sites.contains { chipSite in
                chipSite == host || chipSite == site || (site.map { chipSite.hasSuffix("." + $0) } ?? false)
            }
        }
        let ordered = all.filter(onSite) + all.filter { !onSite($0) }
        var out = picked
        for chip in ordered where out.count < max(limit, picked.count) {
            if !out.contains(where: { $0.caseInsensitiveCompare(chip.label) == .orderedSame }) { out.append(chip.label) }
        }
        return out
    }
}
