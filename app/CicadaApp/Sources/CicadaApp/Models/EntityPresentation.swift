import SwiftUI
import CicadaUI

/// The entity card's decisions, pure (Direction D, DS-3a; DESIGN_RULES §10 Entity card). The views render these;
/// `EntityHeaderTests`, `EntityContentTests` and `EntityTabsContentTests` pin them.

/// R-DG16 — the brief's order.
enum EntityCardTab: Hashable, CaseIterable {
    case content, perspectives, history, timeline

    var label: String {
        switch self {
        case .content: Copy.Graph.tabContent
        case .perspectives: Copy.Graph.tabPerspectives
        case .history: Copy.Graph.tabHistory
        case .timeline: Copy.Graph.tabTimeline
        }
    }
}

/// One belief's slot: a predicate in a context. It was the card's own nested timeline key; the tabs' counts and the
/// Timeline tab need it outside the view.
struct BeliefKey: Hashable, Identifiable {
    let predicate: String
    let context: String
    var id: String { "\(predicate)|\(context)" }

    init(predicate: String, context: String) {
        self.predicate = predicate
        self.context = context
    }

    init(_ claim: Claim) { self.init(predicate: claim.predicate, context: claim.context) }
}

enum EntityHeaderWords {
    /// A list's own page (a list of saved things, `media.kind: list`) is a container, not a belief: "Active · fairly
    /// confident" says nothing about it, so its header carries no status line (2026-11-26).
    static func saysStatus(of entity: Entity) -> Bool {
        !(entity.media?.isList ?? false)
    }

    /// R-DG14 — the mock's four steps; 0.85 and up is "very confident".
    static func confidence(_ value: Double) -> String {
        switch value {
        case 0.85...: "very confident"
        case 0.6..<0.85: "fairly confident"
        case 0.4..<0.6: "unsure"
        default: "doubtful"
        }
    }

    /// G194 D1 — a page whose newest source is more than this many days old is "old": its header says when it was
    /// last mentioned instead of how confident Cicada is. The backend's `source_dates.OLD_AFTER_DAYS`, pinned by
    /// `api/tests/test_g194_header_pin.py`.
    static let oldAfterDays = 90

    /// The newest source's day when it is a readable past day more than `oldAfterDays` before `today`; a missing,
    /// invalid or future day is never old (G194 A2).
    static func oldDay(_ lastReferenced: String?, today: ISODay) -> ISODay? {
        guard let day = calendarDay(lastReferenced), today - day > oldAfterDays else { return nil }
        return day
    }

    /// A strict stored day (G194 fix round 1): `YYYY-MM-DD`, alone or before a time (`T` or a space), naming a day
    /// the Gregorian calendar has. `ISODay` normalizes "2025-02-30" into Mar 2; the header must never show a day the
    /// page did not name, so anything else is no day and the confidence words stay.
    static func calendarDay(_ raw: String?) -> ISODay? {
        guard let raw else { return nil }
        let bytes = Array(raw.utf8)
        let digits = [0, 1, 2, 3, 5, 6, 8, 9]
        guard bytes.count >= 10, bytes[4] == UInt8(ascii: "-"), bytes[7] == UInt8(ascii: "-"),
              digits.allSatisfy({ (UInt8(ascii: "0")...UInt8(ascii: "9")).contains(bytes[$0]) }),
              bytes.count == 10 || bytes[10] == UInt8(ascii: "T") || bytes[10] == UInt8(ascii: " "),
              let day = ISODay(raw) else { return nil }
        func number(_ range: Range<Int>) -> Int { range.reduce(0) { $0 * 10 + Int(bytes[$1] - UInt8(ascii: "0")) } }
        let civil = day.civil
        return (civil.year, civil.month, civil.day) == (number(0..<4), number(5..<7), number(8..<10)) ? day : nil
    }

    /// "Feb 2025" in the viewer's language — the header's month (G194 A2); `nil` when the page is not old.
    static func lastMentionedMonth(_ lastReferenced: String?, today: ISODay,
                                   locale: Locale = .autoupdatingCurrent) -> String? {
        oldDay(lastReferenced, today: today).map { RelativeDay.monthYear($0, locale: locale) }
    }

    /// R-DG14, with G194 A2 (owner D4): an old page reads "Active · last mentioned Feb 2025" — the confidence word
    /// is replaced, never appended, because a meta line is one line (DR-59) and confidence is not freshness.
    static func statusLine(status: EntityStatus, confidence: Double, lastReferenced: String? = nil,
                           today: ISODay = .today(), locale: Locale = .autoupdatingCurrent) -> String {
        if let month = lastMentionedMonth(lastReferenced, today: today, locale: locale) {
            return "\(status.word) · \(Copy.Graph.lastMentioned(month))"
        }
        return "\(status.word) · \(self.confidence(confidence))"
    }

    /// The number lives here, in `.help`, and never as a bare "%" (DR-59); an old page adds the absolute day it was
    /// last mentioned (DR-58: the full date in `.help`).
    static func statusHelp(status: EntityStatus, confidence: Double, lastReferenced: String? = nil,
                           today: ISODay = .today(), locale: Locale = .autoupdatingCurrent) -> String {
        var base = Copy.Graph.confidenceOutOf100(Int((confidence * 100).rounded()))
        if let day = oldDay(lastReferenced, today: today) {
            base += Copy.Graph.lastMentionedHelp(RelativeDay.absolute(day, today: today, locale: locale))
        }
        return status == .decaying ? base + Copy.Graph.fadingReason : base
    }

    /// G233, ruling 48 (DR-38), amended 2026-11-06: a book's description draws once, in the box under its header
    /// (`BookDescriptionBox`), so the article leaves the `## Summary` section out. The words stay in the page's file
    /// for recall and search.
    static func articleMarkdown(_ markdown: String, isBook: Bool) -> String {
        guard isBook else { return markdown }
        var kept: [String] = []
        var inSummary = false
        for line in markdown.components(separatedBy: "\n") {
            let head = line.trimmingCharacters(in: .whitespaces)
            if head == "## Summary" { inSummary = true; continue }
            if inSummary, head.hasPrefix("## ") { inSummary = false }
            if !inSummary { kept.append(line) }
        }
        return kept.joined(separator: "\n").trimmingCharacters(in: .newlines)
    }

    /// The description a book's page holds, split for its box: the paragraph, its source's name and link, and the day it
    /// was saved ("From [Open Library](https://…), saved 2026-11-06"). Nil when the page has none.
    struct BookDescription: Equatable {
        let text: String
        let source: String?
        let url: String?
        let saved: String?
    }

    static func bookDescription(_ markdown: String) -> BookDescription? {
        guard let section = EntityProse.section(named: "## Summary", in: markdown),
              !EntityProse.isPlaceholderSummary(section) else { return nil }
        let parts = section.components(separatedBy: "\n\nFrom ")
        let text = parts[0].trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return nil }
        var source: String?, url: String?, saved: String?
        if parts.count > 1 {
            let line = parts[1]
            if let open = line.firstIndex(of: "["), let close = line.firstIndex(of: "]"), open < close {
                source = String(line[line.index(after: open)..<close])
                if let lp = line.range(of: "]("), let rp = line[lp.upperBound...].firstIndex(of: ")") {
                    url = String(line[lp.upperBound..<rp])
                }
            } else {
                source = line.components(separatedBy: ", saved").first?.trimmingCharacters(in: .whitespaces)
            }
            if let r = line.range(of: ", saved ") { saved = String(line[r.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines) }
        }
        return BookDescription(text: text, source: source, url: url, saved: saved)
    }

    /// R-DG15 — the page's `## Summary` (never the agentic-write placeholder, R-FX11). A graph-node stub's
    /// markdown IS its server preview, so it stands in until the page lands; a full page with no Summary has none.
    ///
    /// A book page (G233; ruling 48, DR-38): its description is the article's first paragraph under the head, with its
    /// source line, never lifted above the tabs.
    static func summary(markdown: String, isStub: Bool, isBook: Bool = false) -> String? {
        if isBook { return nil }
        if let text = EntityProse.section(named: "## Summary", in: markdown), !EntityProse.isPlaceholderSummary(text) {
            return text
        }
        guard isStub else { return nil }
        let preview = EntityProse.stripClaimsFence(markdown)
        return preview.isEmpty ? nil : preview
    }
}

enum EntityTabs {
    /// R-DG16 — a count only once it is known: current beliefs, commits in hand, contested beliefs.
    static func tabs(claims: [Claim]?, historyCount: Int?, selected: EntityCardTab? = nil) -> [TextTab<EntityCardTab>] {
        tabs(digest: claims.map { ClaimDigest($0) }, historyCount: historyCount, selected: selected)
    }

    /// The card's form: the counts from the digest it computed once per load, never re-derived per render.
    ///
    /// QA 2026-10-16 — "Timeline 0" offered a tab with nothing in it: once the claims are read and no belief is
    /// contested, the Timeline tab is not drawn (DR-38). It stays while it is the selected tab — a belief's clock opens
    /// an uncontested belief's own timeline there (R-DG23) — and while the count is unknown, so the row never jumps
    /// on a load that has not answered.
    static func tabs(digest: ClaimDigest?, historyCount: Int?, selected: EntityCardTab? = nil) -> [TextTab<EntityCardTab>] {
        var tabs: [TextTab<EntityCardTab>] = [
            TextTab(id: .content, label: EntityCardTab.content.label),
            TextTab(id: .perspectives, label: EntityCardTab.perspectives.label, count: digest?.current.count),
            TextTab(id: .history, label: EntityCardTab.history.label, count: historyCount),
        ]
        let contested = digest?.contested.count
        if contested != 0 || selected == .timeline {
            tabs.append(TextTab(id: .timeline, label: EntityCardTab.timeline.label, count: contested))
        }
        return tabs
    }

    /// The full page carries its history; an empty embedded list is "not fetched yet" until a fetch says 0
    /// (a count must never say 0 while the tab is still reading).
    static func historyCount(embedded: [EntityHistoryEntry], fetched: [EntityHistoryEntry]?) -> Int? {
        if let fetched { return fetched.count }
        return embedded.isEmpty ? nil : embedded.count
    }

    /// (predicate, context) slots with two or more claims over time, current and superseded.
    static func contested(_ claims: [Claim]) -> [BeliefKey] {
        Dictionary(grouping: claims, by: { BeliefKey($0) })
            .filter { $0.value.count >= 2 }
            .keys
            .sorted { $0.id < $1.id }
    }
}

/// DR-58 — an absolute day for `.help` and the Details grid. A stored day is a calendar day, so it is shown in
/// UTC and never slips a day west of Greenwich; a timestamp is shown where the reader is.
enum EntityDates {
    static func day(_ iso: String?, locale: Locale = .autoupdatingCurrent) -> String? {
        format(iso, locale: locale, year: true)
    }

    static func shortDay(_ iso: String?, locale: Locale = .autoupdatingCurrent) -> String? {
        format(iso, locale: locale, year: false)
    }

    private static func format(_ iso: String?, locale: Locale, year: Bool) -> String? {
        guard let iso, let date = InboxAge.date(iso) else { return nil }
        let zone: TimeZone = iso.count == 10 ? .gmt : .autoupdatingCurrent
        let style = Date.FormatStyle(locale: locale, timeZone: zone).month(.abbreviated).day()
        return date.formatted(year ? style.year() : style)
    }
}

/// R-DG18 — one G61 source in words. The voices mirror `fact_sources.voiced_hint`, so the card and a conflict's
/// hint never disagree about who added a source.
enum FactSourceWords {
    struct Line: Equatable {
        let ref: String
        let isLink: Bool
        let forFact: String
        let readBy: String?
        let addedBy: String
        /// The app whose mark stands beside `addedBy` (DR-52).
        let addedByOrigin: String?
        let note: String?
        /// The ref in full (a long one is truncated on screen) and, for an agent, its raw id (DR-54).
        let help: String
    }

    static func line(_ s: EntitySource, locale: Locale = .autoupdatingCurrent) -> Line {
        let who = addedBy(s.addedBy)
        let words = EntityDates.shortDay(s.addedAt, locale: locale).map { "\(who.words) · \($0)" } ?? who.words
        let rawShown = who.origin != nil || who.words != Copy.Graph.foundBy(AgentName.unknown)
        // G154 (R-SR16) — a Contacts card is named as one; its `addressbook://` id is only ever in the tooltip.
        let shown = s.ref.hasPrefix("addressbook://") ? Copy.contactsCardRef : s.ref
        return Line(ref: shown, isLink: s.url != nil, forFact: forFact(s.predicate),
                    readBy: readBy(access: s.access ?? s.effectiveAccess, kind: s.kind), addedBy: words,
                    addedByOrigin: who.origin,
                    note: note(accepted: s.accepted, onlyMe: s.onlyMe) ?? confirmation(of: s, locale: locale),
                    help: rawShown ? s.ref : "\(s.ref)\n\(Copy.Graph.addedByRaw(s.addedBy))")
    }

    /// G61 S3-b — whether a proposed official site was confirmed, in words. Only a `website` speaks: "Confirmed 2 Oct" once
    /// Cicada's own read found the page's name and its own words there, "Read, but not confirmed yet" when the read was
    /// thin, "Proposed, not confirmed yet" before any read. Never a provider, a model or a host.
    static func confirmation(of s: EntitySource, locale: Locale = .autoupdatingCurrent) -> String? {
        guard s.isOfficialSite else { return nil }
        if let verified = s.verified {
            return EntityDates.shortDay(verified.at, locale: locale).map(Copy.Graph.siteConfirmedOn) ?? Copy.Graph.siteConfirmed
        }
        guard s.isUnconfirmedSite else { return nil }
        return s.checked?.outcome == "unconfirmed" ? Copy.Graph.siteReadNotConfirmed : Copy.Graph.siteProposed
    }

    static func forFact(_ predicate: String?) -> String {
        let p = (predicate ?? "").trimmingCharacters(in: .whitespaces)
        guard !p.isEmpty else { return Copy.Graph.forAnyFact }
        if p.lowercased() == "website" { return Copy.Graph.sourcesOfficialSite }
        return Copy.Graph.forFact(p.replacingOccurrences(of: "-", with: " ").replacingOccurrences(of: "_", with: " "))
    }

    /// The stated access wins (a stated `unknown` says nothing); unstated, only the kind can speak.
    static func readBy(access: String?, kind: String) -> String? {
        if let stated = access?.trimmingCharacters(in: .whitespaces).lowercased(), !stated.isEmpty {
            switch stated {
            case "public": return Copy.Graph.publicPage
            case "signed_in": return Copy.Graph.needsSignIn
            case "local": return Copy.Graph.fileOnThisMac
            default: return nil
            }
        }
        switch kind {
        case "path", "repo": return Copy.Graph.fileOnThisMac
        case "app": return Copy.Graph.anApp
        default: return nil
        }
    }

    static func addedBy(_ raw: String) -> (words: String, origin: String?) {
        let who = raw.trimmingCharacters(in: .whitespaces)
        if who.isEmpty || who == "user" { return (Copy.Graph.addedByYou, nil) }
        if who == ContributorIdentity.systemAuthor { return (Copy.Graph.foundByCicada, nil) }
        // Ruling 106: a harness or app the app knows is named, with its mark when it has one. A model id or a
        // placeholder does not say which agent it was, and the words say so (the raw id stays in the help, DR-54).
        let marked = OriginIconography.logoName(for: who) != nil || OriginIconography.appBundleId(for: who) != nil
        guard let name = AgentName.addedByLabel(who) else { return (Copy.Graph.foundBy(AgentName.unknown), nil) }
        return (Copy.Graph.addedBy(name), marked ? who : nil)
    }

    static func note(accepted: Bool?, onlyMe: Bool?) -> String? {
        if onlyMe == true { return Copy.Graph.onlyYouKnow }
        if accepted == true { return Copy.Graph.youChoseThis }
        return nil
    }
}

/// R-DG19 — the first visible question about this page, in the Inbox's own order.
enum EntityOpenQuestion {
    static func first(in items: [InboxItem], entityId: String) -> InboxItem? {
        items.first { $0.entityId == entityId }
    }
}

/// R-DG21 — a repository in words (`git_service`'s statuses), never a raw id (DR-54).
enum RepoWords {
    static func status(_ status: String) -> String {
        switch status {
        case "ok": "On this Mac"
        case "other_device": "On another Mac"
        case "missing": "Not found on this Mac"
        case "not_a_repo": "Not a git folder"
        case "git_unavailable": "git isn't installed"
        case "timeout": "git didn't answer"
        case "denied": "Not allowed to open"
        case "stale": "Last looked a while ago"
        default: "Can't tell right now"
        }
    }

    /// The one failure whose fix the card can name: macOS refused Cicada the folder (`denied`).
    static func fix(_ status: String) -> String? {
        status == "denied" ? Copy.Graph.folderNotAllowed : nil
    }

    /// Neutral tags, never semantic fills (DR-7).
    static func tags(branch: String?, dirty: Int?, ahead: Int?, behind: Int?) -> [String] {
        var out: [String] = []
        if let branch, !branch.isEmpty { out.append(branch) }
        if let dirty, dirty > 0 { out.append(Copy.Graph.changedFiles(dirty)) }
        if let ahead, ahead > 0 { out.append(Copy.Graph.ahead(ahead)) }
        if let behind, behind > 0 { out.append(Copy.Graph.behind(behind)) }
        return out
    }
}

/// R-DG21 — the Details disclosure.
enum DetailsWords {
    /// DR-39 — collapsed by default, remembered per viewer.
    static let openKey = "cicada.entity.detailsOpen"

    /// G66 — how fast it fades, as a person says it.
    static func fades(_ decay: DecayClass) -> String {
        switch decay {
        case .evergreen: "Never"
        case .durable: "Slowly"
        case .active: "If it stops coming up"
        case .volatile: "Quickly, it's expected to change"
        }
    }

    /// DR-58 — the day, then the age phrase the inbox uses.
    static func lastMentioned(_ iso: String, now: Date, locale: Locale = .autoupdatingCurrent) -> String {
        guard let day = EntityDates.day(iso, locale: locale) else { return "Unknown" }
        return "\(day) · \(InboxAge.phrase(days: InboxAge.days(since: iso, now: now)))"
    }

    /// Owner page, 2026-10-14 — how many related names Details shows. A hub links thousands of pages (the owner's
    /// 2,024): one chip each made opening the card lag, and the page's own `## Related` already lists them (DR-38).
    static let relatedShown = 12

    /// The related names Details shows, and how many more there are.
    static func relatedPreview(_ related: [String]) -> (shown: [String], more: Int) {
        let shown = Array(related.prefix(relatedShown))
        return (shown, related.count - shown.count)
    }

    /// `related:` holds ids or names; a link opens only when one matches a page in the graph.
    static func relatedTarget(_ related: String, in entities: [Entity]) -> String? {
        let key = related.trimmingCharacters(in: .whitespaces)
        if entities.contains(where: { $0.id == key }) { return key }
        return entities.first { $0.name.caseInsensitiveCompare(key) == .orderedSame }?.id
    }
}

/// R-DG22 — what a belief row does not print, and its age.
enum BeliefWords {
    static func help(_ claim: Claim) -> String {
        var parts = [claim.observer.label]
        if claim.context != "general" { parts.append(ClaimContext.displayName(claim.context)) }
        let kind = ContributorIdentity.kind(author: claim.authoredBy, serverKind: claim.authorKind)
        // Round-4 C3 (R-FA14) — "Claude Code · Opus 5.5 · high effort at 0.85"
        // when the write's turn carried a model; byte-for-byte today's otherwise.
        let author = [ContributorIdentity.displayName(author: claim.authoredBy, kind: kind),
                      ModelNames.line(model: claim.authorModel, effort: claim.authorEffort)]
            .compactMap { $0 }.joined(separator: " · ")
        parts.append(Copy.Graph.writtenBy(author, confidence: claim.confidence))
        return parts.joined(separator: " · ")
    }

    /// QA 2026-10-16 — "You said · Oct 16" beside a "today" `Tag` gave the day twice (DR-38): the age is drawn only
    /// when it says something the row's evidence chips do not, i.e. when the belief became true on a day none of the
    /// chips shown names. `chipEpisodes` are the episodes of the chips the row draws.
    static func ageRepeatsChips(_ claim: Claim, chipEpisodes: [String]) -> Bool {
        guard let since = ISODay(claim.validFrom) else { return false }
        return chipEpisodes.contains { $0.hasPrefix("ep_") && ISODay(String($0.dropFirst(3).prefix(10))) == since }
    }

    static func age(_ claim: Claim, now: Date, locale: Locale = .autoupdatingCurrent) -> (text: String, help: String)? {
        guard let days = InboxAge.days(since: claim.validFrom, now: now),
              let since = EntityDates.day(claim.validFrom, locale: locale) else { return nil }
        var help = Copy.Graph.trueSince(since)
        if let noted = EntityDates.day(claim.recordedAt, locale: locale) { help += Copy.Graph.notedOn(noted) }
        return (InboxAge.compact(days: days), help)
    }
}

/// R-DG23 — the Timeline tab's rows: the contested beliefs, and first the one a belief's clock asked for when it is
/// not one of them (a clock on an uncontested belief still opens its own timeline — the sheet it replaced did).
enum TimelineKeys {
    static func rows(claims: [Claim], requested: BeliefKey?) -> [BeliefKey] {
        rows(contested: EntityTabs.contested(claims), requested: requested)
    }

    static func rows(contested: [BeliefKey], requested: BeliefKey?) -> [BeliefKey] {
        guard let requested, !contested.contains(requested) else { return contested }
        return [requested] + contested
    }

    /// "2 beliefs since Jan 5" — the row's count and its first day (DR-58: an absolute day, no year in a row).
    static func summary(_ key: BeliefKey, claims: [Claim], locale: Locale = .autoupdatingCurrent) -> String {
        summary(of: claims.filter { BeliefKey($0) == key }, locale: locale)
    }

    /// One key's own claims, already grouped.
    static func summary(of group: [Claim], locale: Locale = .autoupdatingCurrent) -> String {
        let first = group.map(\.validFrom).filter { !$0.isEmpty }.min()
        return Copy.Graph.beliefsSince(group.count, EntityDates.shortDay(first, locale: locale))
    }

    static func heading(contested: Int) -> String { contested > 0 ? Copy.Graph.contestedBeliefs : Copy.Graph.thisBelief }
}

/// R-DG24 — where "Show in conversation" goes: the Reader when every session a commit carries maps to one episode
/// in this bank; otherwise the chooser, whose Resume may still work for a session with no episode here.
enum HistoryConversation {
    enum Action: Equatable {
        case none
        case open(episode: String)
        case choose
    }

    /// Ruling 98: the conversations a history row's change came from that are in this bank, once each, which Delete
    /// may be offered on.
    static func episodes(sessions: [String], openEpisode: [String: String]) -> [String] {
        ConversationDeleteRequest.deletable(sessions.map { openEpisode[$0] })
    }

    static func action(sessions: [String], openEpisode: [String: String]) -> Action {
        guard !sessions.isEmpty else { return .none }
        let episodes = sessions.compactMap { openEpisode[$0] }
        if episodes.count == sessions.count, let first = episodes.first, Set(episodes).count == 1 {
            return .open(episode: first)
        }
        return .choose
    }
}

/// R-DG24 — a history row says its change in words; the per-kind hue it replaced spent data colour on a change
/// kind (P-c: hue is for data identity).
enum HistoryWords {
    static func change(_ type: HistoryChangeType) -> String {
        switch type {
        case .created: "Created"
        case .updated: "Updated"
        case .statusChange: "Status changed"
        case .confidenceChange: "Confidence changed"
        case .relationAdded: "Link added"
        }
    }
}

/// §3b — who believes what: current beliefs grouped by observer, Cicada, then the person, then outside sources.
/// It was the card's own `observerGroups` / `divergences`; pure so the order and the one-line disagreement are pinned.
enum PerspectiveGroups {
    struct Group: Identifiable {
        let observer: Observer
        let claims: [Claim]
        var id: String { observer.id }
    }

    struct Divergence: Identifiable, Equatable {
        let key: BeliefKey
        /// "Cicada: sqlite-vec · You: csv-storage"
        let line: String
        var id: String { key.id }
    }

    static func rank(_ observer: Observer) -> Int {
        switch observer {
        case .agent: 0
        case .rodrigo: 1
        case .external: 2
        }
    }

    static func of(_ claims: [Claim]) -> [Group] {
        of(current: claims.filter(\.isValid))
    }

    static func of(current: [Claim]) -> [Group] {
        Dictionary(grouping: current, by: \.observer)
            .map { Group(observer: $0.key, claims: $0.value) }
            .sorted { rank($0.observer) != rank($1.observer) ? rank($0.observer) < rank($1.observer)
                                                             : $0.observer.label < $1.observer.label }
    }

    static func heading(_ group: Group) -> String { "\(group.observer.label) · \(UsageFormat.count(group.claims.count))" }

    /// Keys where two or more observers hold different current values.
    static func divergences(_ claims: [Claim]) -> [Divergence] {
        divergences(current: claims.filter(\.isValid))
    }

    static func divergences(current: [Claim]) -> [Divergence] {
        Dictionary(grouping: current, by: { BeliefKey($0) })
            .compactMap { key, group -> Divergence? in
                guard Set(group.map(\.observer)).count >= 2, Set(group.map(\.object)).count >= 2 else { return nil }
                let ordered = group.sorted { rank($0.observer) < rank($1.observer) }
                return Divergence(key: key, line: ordered.map { "\($0.observer.label): \($0.object)" }.joined(separator: " · "))
            }
            .sorted { $0.id < $1.id }
    }
}

/// Everything the entity card shows that is derived from a page's claims, computed once per load (off the main
/// actor) rather than in every render. On an owner-sized page (3,500 claims) the card re-derived these — current
/// beliefs, newest first, contested keys, observer groups, divergences, a summary per key — on every SwiftUI update,
/// ~200 ms each time in a debug build (`OwnerScaleBenchTests`).
struct ClaimDigest {
    let all: [Claim]
    /// Current beliefs (`Claim.isCurrent` on one `today`), in page order.
    let current: [Claim]
    /// `PersonBeliefs.ordered`: current beliefs by when they were written, else when they became true.
    let newestFirst: [Claim]
    /// (predicate, context) keys with two or more claims over time, current and superseded, by id.
    let contested: [BeliefKey]
    let groups: [PerspectiveGroups.Group]
    let divergences: [PerspectiveGroups.Divergence]
    private let summaries: [BeliefKey: String]

    static let empty = ClaimDigest([])

    init(_ claims: [Claim], today: ISODay = .today(), locale: Locale = .autoupdatingCurrent) {
        all = claims
        current = claims.filter { $0.isCurrent(on: today) }
        newestFirst = PersonBeliefs.newestFirst(current)
        let byKey = Dictionary(grouping: claims, by: { BeliefKey($0) })
        contested = byKey.filter { $0.value.count >= 2 }.keys.sorted { $0.id < $1.id }
        summaries = byKey.mapValues { TimelineKeys.summary(of: $0, locale: locale) }
        groups = PerspectiveGroups.of(current: current)
        divergences = PerspectiveGroups.divergences(current: current)
    }

    /// "2 beliefs since Jan 5" for a Timeline row (`TimelineKeys.summary`).
    func summary(_ key: BeliefKey) -> String { summaries[key] ?? TimelineKeys.summary(of: []) }
}

enum BeliefTimelineWords {
    /// DR-54 — the replacing claim's id belongs in `.help`.
    static func superseded(by id: String?) -> (text: String, help: String?) {
        (Copy.Graph.supersededByNewer, id.map { "Claim \($0)" })
    }
}
