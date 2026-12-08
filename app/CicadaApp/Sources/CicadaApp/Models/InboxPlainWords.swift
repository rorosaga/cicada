import Foundation
import CicadaUI

/// Inbox v2 (owner 2026-10-26: "I don't really get the confirmation of links, for example. It's a bit weird, as are
/// possible duplicates and stuff"). What the two confusing kinds show a first-time reader, decided here so it is
/// tested without a view: the two sides of a possible duplicate, and what confirming a link does. Display only — the
/// answers each card sends are exactly the ones they sent before.

/// A possible duplicate's two sides, side by side: the name a conversation used (with its page when it has one) and the
/// existing page it may be. The existing page is the merge's data source (`mergeTargetHint`), as before.
struct MergePair: Equatable {
    struct Side: Equatable {
        let id: String
        let name: String
        let type: EntityType?
        let summary: String?
        /// A name below the promotion bar has no page yet: it is only a name said in a conversation.
        let hasPage: Bool
    }

    let mention: Side
    let existing: Side

    /// The candidate's name as Sleep wrote it ("Possible duplicate of Bob Example" → "Bob Example").
    static func candidateName(_ item: InboxItem) -> String? {
        let prefix = "possible duplicate of "
        guard let raw = item.uncertaintyType, raw.lowercased().hasPrefix(prefix) else { return nil }
        let name = String(raw.dropFirst(prefix.count)).trimmingCharacters(in: .whitespacesAndNewlines)
        return name.isEmpty ? nil : name
    }

    /// `target` is what the card will send as the merge target (`MergeBody`'s field, seeded with `mergeTargetHint`):
    /// when the person typed another page, the existing side and Merge's sentence follow it, never Sleep's suggestion
    /// (review of #481). Looked up by page id, then by name (case-insensitive), as the backend's tolerant lookup does.
    static func of(_ item: InboxItem, nodes: [GraphNode], target: String? = nil) -> MergePair {
        func node(_ id: String) -> GraphNode? {
            id.isEmpty ? nil : nodes.first { $0.id == id && !$0.isFacet }
        }
        func named(_ text: String) -> GraphNode? {
            node(text) ?? nodes.first { !$0.isFacet && $0.name.compare(text, options: .caseInsensitive) == .orderedSame }
        }
        func summary(_ node: GraphNode?) -> String? {
            let text = node?.summary?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return text.isEmpty ? nil : text
        }
        let mentionNode = node(item.entityId)
        let mention = Side(id: item.entityId, name: mentionNode?.name ?? item.displayName,
                           type: mentionNode?.type ?? item.entityType.flatMap(EntityType.init(rawValue:)),
                           summary: summary(mentionNode), hasPage: mentionNode != nil)
        let hint = (item.mergeTargetHint ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let typed = (target ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if !typed.isEmpty, typed != hint {
            let typedNode = named(typed)
            let existing = Side(id: typedNode?.id ?? typed, name: typedNode?.name ?? typed, type: typedNode?.type,
                                summary: summary(typedNode), hasPage: typedNode != nil)
            return MergePair(mention: mention, existing: existing, existingIsTyped: true)
        }
        let existingNode = node(hint)
        let existingName = existingNode?.name ?? candidateName(item) ?? hint
        let existing = Side(id: hint, name: existingName, type: existingNode?.type, summary: summary(existingNode),
                            hasPage: existingNode != nil)
        return MergePair(mention: mention, existing: existing)
    }

    /// The existing side is the page the person typed under "Something else", not Sleep's suggestion.
    var existingIsTyped = false

    /// The graph carries a page's summary clipped at 200 characters (`graph_builder.summarize`), often inside a word.
    /// A summary that long ends at its last whole sentence, else its last whole word, with "…" — never mid-word
    /// (owner 2026-11-24: "a summary cut off mid-word"). A shorter one is whole and unchanged.
    static func wholeWords(_ summary: String?, clippedAt limit: Int = 200) -> String? {
        guard let summary else { return nil }
        let text = summary.trimmingCharacters(in: .whitespacesAndNewlines)
        let scalars = Array(text.unicodeScalars)
        guard scalars.count >= limit else { return text.isEmpty ? nil : text }
        var cut = scalars.count
        if let stop = scalars.indices.last(where: { i in
            ".!?".unicodeScalars.contains(scalars[i]) && i + 1 < scalars.count && scalars[i + 1] == " " && i > 40
        }) {
            cut = stop + 1
            return String(String.UnicodeScalarView(scalars[..<cut]))
        }
        if let space = scalars.lastIndex(of: " ") { cut = space }
        let head = String(String.UnicodeScalarView(scalars[..<cut])).trimmingCharacters(in: .whitespaces)
        return head + "…"
    }

    /// Whether the card can offer Merge at once: it knows which existing page the name would join.
    var canMerge: Bool { !existing.id.isEmpty }

    /// What Merge does, in one sentence: the name joins the existing page, and a page of its own folds into it.
    var mergeWords: String {
        mention.hasPage
            ? Copy.Inbox.Duplicate.mergeFolds(mention.name, existing.name)
            : Copy.Inbox.Duplicate.mergeNames(mention.name, existing.name)
    }
}

/// One waiting link of the "Confirm N links" review, in words: what kind of link it is, why Cicada proposed it, and
/// what confirming it changes. Taking a link makes it a trusted source of its page (`storage.md`, "Where to check"):
/// re-checked on a schedule, checked by agents before they answer, and — a person's own profile — where their picture
/// can come from, or — a site on a page that is not a person — where its logo comes from (G146/G159).
enum WhereToCheckWords {
    static let profileKinds: Set<String> = ["github", "x", "instagram", "linkedin"]

    /// "GitHub profile", "website" — the link kind as a person would say it.
    static func kindName(_ kind: String, pageType: String) -> String {
        switch kind {
        case "github": pageType == "person" ? "GitHub profile" : "GitHub page"
        case "x": "X profile"
        case "instagram": "Instagram profile"
        case "linkedin": "LinkedIn profile"
        case "scholar": "Google Scholar page"
        case "orcid": "ORCID record"
        case "repo": "repository"
        case "contacts": "Contacts card"
        case "app": "app"
        case "path": "folder"
        case "note": "note"
        default: "website"
        }
    }

    /// What confirming does, for this page and this kind of link.
    static func effect(_ row: WhereToCheckRow, kind: String) -> String {
        let name = row.pageName.isEmpty ? row.page : row.pageName
        let what = kindName(kind, pageType: row.pageType)
        if row.pageType == "person" {
            return profileKinds.contains(kind)
                ? Copy.WhereToCheck.effectPersonProfile(name, what)
                : Copy.WhereToCheck.effectPersonOther(name, what)
        }
        switch kind {
        case "website": return Copy.WhereToCheck.effectWebsite(name)
        case "repo", "github": return Copy.WhereToCheck.effectRepo(name, what)
        default: return Copy.WhereToCheck.effectOther(name, what)
        }
    }

    /// Why Cicada proposed it, from where it was found (DR-54: never an episode id).
    static func why(_ row: WhereToCheckRow) -> String {
        // Ruling 106: the agent that proposed it, by name ("Codex suggested it."), or "An unknown agent".
        let agent = AgentName.cap(AgentName.addedByLabel(row.addedBy) ?? AgentName.unknown)
        guard let evidence = row.evidence else { return Copy.WhereToCheck.fromAgentNoLine(agent) }
        if evidence.page == true { return Copy.WhereToCheck.fromPage }
        // A public listing (never "you mentioned it"): where it came from and what stopped Cicada trusting it alone.
        if evidence.lookup != nil { return Copy.WhereToCheck.fromListing(doubt: evidence.reason) }
        switch evidence.kind ?? "user" {
        case "user": return Copy.WhereToCheck.fromYou
        case "save": return Copy.WhereToCheck.fromSave
        default: return Copy.WhereToCheck.fromAgent(agent)
        }
    }

    /// The decline's words: a person's account is "Not theirs", anything else "Not this one".
    static func declineLabel(_ row: WhereToCheckRow) -> String {
        row.pageType == "person" ? Copy.WhereToCheck.notTheirs : Copy.WhereToCheck.notThis
    }

    /// The link as a short line: host and path, no scheme, no "www.", no trailing slash.
    static func shortRef(_ ref: String) -> String {
        guard let url = URL(string: ref), let host = url.host else { return ref }
        let bare = host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
        let path = url.path == "/" ? "" : url.path
        return bare + path
    }

    /// The rows under their pages, each page where its first row is, so a page with three links is named once.
    struct PageRows: Identifiable, Equatable {
        let page: String
        let pageName: String
        let pageType: String
        let rows: [WhereToCheckRow]

        var id: String { page }
    }

    static func byPage(_ rows: [WhereToCheckRow]) -> [PageRows] {
        var order: [String] = []
        var groups: [String: [WhereToCheckRow]] = [:]
        for row in rows {
            if groups[row.page] == nil { order.append(row.page) }
            groups[row.page, default: []].append(row)
        }
        return order.map { page in
            let rows = groups[page] ?? []
            return PageRows(page: page, pageName: rows[0].pageName.isEmpty ? page : rows[0].pageName,
                            pageType: rows[0].pageType, rows: rows)
        }
    }

    /// Pages shown before "Show N more": a long review starts short (DR-39), the rest one click away.
    static let firstPages = 3
}
