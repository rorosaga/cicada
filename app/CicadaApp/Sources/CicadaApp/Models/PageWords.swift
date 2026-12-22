import Foundation
import CicadaUI

/// Ruling 48 — the entity page's blocks in words. Pure, so every line the page draws is pinned by a test
/// (`PagesV2Tests`); the views only lay them out.
enum PageWords {
    // MARK: Where to check (DR-79)

    /// The rows the box draws: what Cicada and the person use — never a link Cicada holds unused (ruling 90: nothing
    /// waits for the person's yes; an older server may still send one as `proposed`).
    static func rows(_ sources: PageBlocks.Sources?) -> [PageBlocks.Source] {
        (sources?.items ?? []).filter { $0.state != "proposed" }
    }

    /// A row's state on its trailing edge, in words (DR-79): "checked yesterday", "looks stale · last checked Aug 1",
    /// "the page changed", "not reachable", "not checked yet" — and nothing for a link with nothing to visit or one
    /// nobody has vouched for (ruling 90 retired "not confirmed yet"). Dates are relative at read (DR-58).
    static func state(_ source: PageBlocks.Source, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String {
        let when = ISODay(source.checkedAt).map { RelativeDay.phrase($0, today: today, locale: locale).lowercasedFirst }
        switch source.state {
        case "checked": return when.map(Copy.Pages.checked) ?? Copy.Pages.checked(Copy.Pages.notChecked)
        case "stale": return [Copy.Pages.stale, when.map(Copy.Pages.lastChecked)].compactMap { $0 }
            .joined(separator: " · ")
        case "changed": return Copy.Pages.changed
        case "dead": return Copy.Pages.dead
        case "kept": return Copy.Pages.kept
        case "unconfirmed", "listed", "proposed": return ""
        default: return Copy.Pages.notChecked
        }
    }

    /// A row's words: the site in tertiary, the link's own words in primary ink (the 2026-10-26 mention view). The
    /// title is the label when it says more than the site does; else the URL's path, else nothing.
    static func mention(_ source: PageBlocks.Source) -> (site: String?, title: String) {
        let words = LinkWords.of(ref: source.ref, label: source.label, linkKind: source.linkKind)
        guard let site = source.site, !site.isEmpty else { return (nil, words.label) }
        if words.label.caseInsensitiveCompare(site) != .orderedSame { return (site, words.label) }
        let path = URL(string: source.ref)?.path.trimmingCharacters(in: CharacterSet(charactersIn: "/")) ?? ""
        // A site's own home page: the site once, in primary ink (never "example.org example.org").
        return path.isEmpty ? (nil, site) : (site, path)
    }

    // MARK: Ongoing (ruling 48 (4))

    /// "Since Oct 1" for what is happening, "planned for Dec 1" for a milestone (DR-58: relative words at read).
    static func ongoingMeta(_ item: PageBlocks.Ongoing, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String {
        var parts: [String] = []
        if let target = ISODay(item.target) {
            parts.append(Copy.Pages.planned(RelativeDay.phrase(target, today: today, locale: locale)))
        } else if let since = ISODay(item.since) {
            parts.append(Copy.Pages.since(RelativeDay.absolute(since, today: today, locale: locale)))
        }
        if item.verbatim == true { parts.append(Copy.Pages.inYourWords) }
        return parts.joined(separator: " · ")
    }

    // MARK: References (DR-80)

    /// One reference's lead: "You, in Claude Code", "You, in Messages · with Bob Example", "Looked up", or the page's
    /// name for another page of the bank.
    static func refWho(_ ref: PageBlocks.Citations.Ref) -> String {
        who(kind: ref.kind, harness: ref.harness, origin: ref.origin, correspondent: ref.correspondent)
    }

    /// `refWho`'s words from a reference's own fields, so a popover row (`PageCitationDetail`) says them the same way.
    static func who(kind: String, harness: String?, origin: String?, correspondent: String?) -> String {
        switch kind {
        case "web": return Copy.Pages.lookedUp
        case "page": return Copy.Pages.fromPage
        default:
            let place = ProvenanceSummary.placeName(harness: harness, origin: origin)
            let you = Copy.Pages.you(in: place.prefix(1).uppercased() + place.dropFirst())
            return correspondent.map { "\(you) · \(Copy.Pages.with($0))" } ?? you
        }
    }

    /// The mark a source wears: a looked-up page `web`, another page `page`, else the agent's product, else the channel
    /// it came in by — `page_citations.mark_key`'s rule, for a source whose fields the app holds (a popover's).
    static func markKey(kind: String, harness: String?, origin: String?) -> String {
        if kind == "web" || kind == "page" { return kind }
        if let h = harness?.trimmingCharacters(in: .whitespaces), !h.isEmpty, h != "unknown", h != "mcp" { return h }
        let o = origin?.trimmingCharacters(in: .whitespaces) ?? ""
        return o.isEmpty ? SourceClusterModel.unknown : o
    }

    /// One line of the References list: the source's mark, who and where, its title, its day. The same source cited
    /// twice (two imports of one conversation, a page re-read the same day) is one line, never two.
    struct ReferenceRow: Equatable, Identifiable {
        let id: String
        let markKey: String
        let who: String
        let title: String?
        let when: String?
        let removed: Bool
        /// Ruling 98: the conversations this line cites, which Delete may be offered on (`ep_…`, once each).
        var episodeIds: [String] = []
        /// Ruling 97: the person deleted it (its words are gone), as against a source that went.
        var deleted = false
        /// G244: a quiet note when an agent edited the source (the quote is never changed).
        var edited: String? = nil
    }

    static func referenceRows(_ refs: [PageBlocks.Citations.Ref], today: ISODay,
                              locale: Locale = .autoupdatingCurrent) -> [ReferenceRow] {
        var seen: [String: Int] = [:]
        var rows: [ReferenceRow] = []
        for ref in refs {
            let mark = markKey(kind: ref.kind, harness: ref.harness, origin: ref.origin)
            let who = refWho(ref)
            let title = ref.title.flatMap { $0.isEmpty ? nil : $0 }
            let when = refWhen(first: ref.first, last: ref.last, today: today, locale: locale)
            let key = [mark, who, title ?? "", when ?? ""].joined(separator: "\u{1F}")
            // A source cited twice is one line; every conversation under it is still offered for Delete.
            let deletable = ref.kind == "conversation" ? ConversationDeleteRequest.deletable([ref.episodeId]) : []
            if let index = seen[key] {
                rows[index].episodeIds = ConversationDeleteRequest.deletable(rows[index].episodeIds + deletable)
                continue
            }
            seen[key] = rows.count
            rows.append(ReferenceRow(id: key, markKey: mark, who: who, title: title, when: when,
                                     removed: ref.sourceRemoved == true, episodeIds: deletable,
                                     deleted: ref.sourceDeleted == true, edited: ref.editedBy?.note))
        }
        return rows
    }

    /// The reference's day or range: "Oct 9", "Jun 4 – Yesterday" (DR-58).
    static func refWhen(first: String?, last: String?, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String? {
        let a = ISODay(first), b = ISODay(last)
        switch (a, b) {
        case let (a?, b?) where a != b:
            return "\(RelativeDay.absolute(a, today: today, locale: locale)) – "
                + RelativeDay.phrase(b, today: today, locale: locale).lowercasedFirst
        case let (a?, _): return RelativeDay.phrase(a, today: today, locale: locale)
        case let (nil, b?): return RelativeDay.phrase(b, today: today, locale: locale)
        default: return nil
        }
    }

    /// References' closing line: "9 conversations and 2 web pages in all".
    static func closing(_ c: PageBlocks.Citations) -> String {
        var parts: [String] = []
        if c.conversations > 0 { parts.append(Copy.Pages.conversations(c.conversations)) }
        if c.web > 0 { parts.append(Copy.Pages.webPages(c.web)) }
        if c.pages > 0 { parts.append(Copy.Pages.otherPages(c.pages)) }
        return Copy.Pages.inAll(parts)
    }

    /// References' closing line: "9 conversations and 2 web pages in all". Nil when the page cites nothing. Every count
    /// in it went through `UsageFormat` (R-S18). Who wrote each change is the History link's own hover, above the cards,
    /// and the History tab's: the line no longer says it a third time (say it once, 2026-12-01).
    static func closingLine(_ c: PageBlocks.Citations) -> String? {
        let counts = closing(c)
        return counts.isEmpty ? nil : counts
    }

    // MARK: Belief sentences (DR-80)

    /// A belief as a sentence: an inference is worded as one ("It seems that …"), and what ended says until when
    /// ("… (until March 2025)") — never a list, never an Earlier section.
    static func sentence(_ belief: PageBlocks.Citations.Belief, today: ISODay = .today(),
                         locale: Locale = .autoupdatingCurrent) -> String {
        var text = belief.text.trimmingCharacters(in: .whitespacesAndNewlines)
        if belief.inferred {
            let first = text.split(separator: " ", maxSplits: 1).first.map(String.init) ?? ""
            let lowered = commonOpeners.contains(first.lowercased()) ? text.lowercasedFirst : text
            text = "\(Copy.Pages.itSeems) \(lowered)"
        }
        if let until = ISODay(belief.until) {
            let month = RelativeDay.fullMonthYear(until, locale: locale)
            let body = text.hasSuffix(".") ? String(text.dropLast()) : text
            text = "\(body) (\(Copy.Pages.until(month)))."
        }
        return closed(plainDates(text, today: today, locale: locale))
    }

    /// A day written as "2027-01-30" inside served words, as the page's other dates are ("Jan 30, 2027"). A date that is
    /// part of a longer token (a link, a file name, a time) is left as it is.
    static func plainDates(_ text: String, today: ISODay = .today(), locale: Locale = .autoupdatingCurrent) -> String {
        guard let regex = isoDay else { return text }
        var out = text
        for match in regex.matches(in: text, range: NSRange(text.startIndex..., in: text)).reversed() {
            guard let range = Range(match.range, in: out), let day = ISODay(String(out[range])) else { continue }
            out.replaceSubrange(range, with: RelativeDay.absolute(day, today: today, locale: locale))
        }
        return out
    }

    private static let isoDay = try? NSRegularExpression(pattern: #"(?<![\w/.:=_-])\d{4}-\d{2}-\d{2}(?![\w/:=_-]|\.\w)"#)

    /// Facts read as one paragraph, so each one ends: a full stop where the words bring no mark of their own.
    private static func closed(_ text: String) -> String {
        guard let last = text.last(where: { !"\"'”’)]*_`".contains($0) }) else { return text }
        return ".!?…:;".contains(last) ? text : text + "."
    }

    /// The link past the belief sentences: "3 more in Perspectives", "More in Perspectives" when the page's ledger
    /// holds an uncounted rest, nothing when every belief is shown.
    static func moreBeliefs(shown: Int, total: Int?) -> String? {
        guard let total else { return Copy.Pages.morePerspectives }
        return total > shown ? Copy.Pages.moreBeliefs(total - shown) : nil
    }

    /// Words that start a sentence without naming anyone — lowered after "It seems that"; a name keeps its capital.
    static let commonOpeners: Set<String> = ["the", "a", "an", "this", "that", "these", "those", "they", "he", "she",
                                             "it", "his", "her", "their", "its", "there", "some", "most", "many"]

    // MARK: The popover (DR-80, DR-57 amended)

    /// The popover's lead: who and how — "You said", "<agent> replied", "Looked up", "From the page", "From this
    /// conversation" (a line written from the conversation with no quote located), "Inferred" (a belief the agent
    /// only inferred).
    static func popoverKind(_ d: PageCitationDetail, inferred: Bool = false) -> String {
        if inferred { return Copy.Pages.inferred }
        if d.kind == "web" { return Copy.Pages.lookedUp }
        let kind = EvidenceKind(wire: d.evidenceKind)
        switch kind {
        case .reasoning, .unknown: return d.kind == "page" ? Copy.Pages.fromPage : Copy.Pages.fromConversation
        default:
            let agent = d.correspondent ?? EvidenceSpeaker.agentName(harness: d.harness, origin: d.origin)
            return EvidenceLabel.speaker(kind: kind, agent: agent, source: d.origin, origin: d.origin)
        }
    }
}

extension String {
    /// "Yesterday" → "yesterday", for a relative day inside a sentence.
    var lowercasedFirst: String { prefix(1).lowercased() + dropFirst() }
}
