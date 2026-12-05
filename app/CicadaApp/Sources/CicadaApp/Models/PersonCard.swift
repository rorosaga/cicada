import Foundation
import CicadaUI

/// F-12 (G146 plan R-PE16) — one cell of the person card's facts strip: a label, a value, and the compressed provenance
/// line under it. A cell exists only when there is something true to put in it — never a placeholder.
struct PersonFact: Equatable, Identifiable {
    enum Kind: String { case worksAt, role, knownSince, lastMentioned, conversations, contacts }

    let kind: Kind
    let label: String
    let value: String
    /// The page the value names, when it names one — the cell opens it.
    var valueEntity: String? = nil
    var valueType: EntityType? = nil
    var line: String? = nil
    /// Origins whose real marks lead the line (≤ 4; DR-52).
    var marks: [String] = []

    /// Every value when the cell holds more than one (a person's places, 2026-10-14): at most
    /// `PersonFacts.maxPlaces`, newest first, each opening its own page; `value` is their words joined for reading.
    var values: [PersonFactValue] = []
    /// The current values past the cap — shown as "+N", their names in the help tag.
    var more: [String] = []

    var id: String { kind.rawValue }
}

/// One named value in a facts cell, with the page it names when it names one.
struct PersonFactValue: Equatable, Identifiable {
    let name: String
    var entity: String? = nil
    var type: EntityType? = nil

    var id: String { entity ?? name }
}

enum PersonFacts {
    static let worksAt: Set<String> = ["works-at"]
    /// R-PE16 — the predicate vocabulary has no `role` yet; the first of these a current belief uses.
    static let role = ["role", "has-role", "job-title", "is-a"]
    /// Every predicate a cell reads from a belief: the card asks for these current beliefs alone when it opens
    /// (`GET /entities/{id}/claims?predicate=…`), never the page's whole claims list.
    static let predicates: [String] = worksAt.sorted() + role
    static let maxMarks = 4
    /// A person holds more than one place at once (2026-10-14): the cell names this many, then "+N".
    static let maxPlaces = 2

    static func cells(entity: Entity, claims: [Claim], provenance: EntityProvenance?, names: EntityNames,
                      typeOf: @escaping (String) -> EntityType?, picture: EntityPictureRef?, docs: EvidenceDocIndex,
                      today: ISODay, locale: Locale = .autoupdatingCurrent,
                      timeZone: TimeZone = .autoupdatingCurrent) -> [PersonFact] {
        var cells: [PersonFact] = []
        /// The newest current belief with one of `predicates` — one pass, no sort of every belief per render.
        func latest(_ predicates: Set<String>) -> Claim? {
            var best: Claim?
            for claim in claims where predicates.contains(claim.predicate) && claim.isCurrent(on: today) {
                if best == nil || claim.validFrom > best!.validFrom { best = claim }
            }
            return best
        }
        func valueCell(_ kind: PersonFact.Kind, _ label: String, _ claim: Claim) -> PersonFact {
            let page = names.name(for: claim.object) != nil ? claim.object : nil
            return PersonFact(kind: kind, label: label, value: names.display(claim.object), valueEntity: page,
                              valueType: page.flatMap(typeOf),
                              line: evidenceLine(claim, docs: docs, locale: locale, timeZone: timeZone))
        }
        let places = current(worksAt, in: claims, today: today, names: names)
        if let newest = places.first {
            if places.count == 1 {
                cells.append(valueCell(.worksAt, Copy.People.worksAt, newest))
            } else {
                let shown = places.prefix(maxPlaces).map { claim -> PersonFactValue in
                    let page = names.name(for: claim.object) != nil ? claim.object : nil
                    return PersonFactValue(name: names.display(claim.object), entity: page, type: page.flatMap(typeOf))
                }
                let more = places.dropFirst(maxPlaces).map { names.display($0.object) }
                let words = shown.map(\.name).joined(separator: " \(Copy.People.dot) ")
                cells.append(PersonFact(kind: .worksAt, label: Copy.People.worksAt,
                                        value: more.isEmpty ? words : "\(words) \(Copy.People.more(more.count))",
                                        line: evidenceLine(newest, docs: docs, locale: locale, timeZone: timeZone),
                                        values: shown, more: more))
            }
        }
        if let claim = role.lazy.compactMap({ latest([$0]) }).first {
            cells.append(valueCell(.role, Copy.People.role, claim))
        }
        let conversations = (provenance?.conversations ?? []).sorted { ($0.timestamp ?? "") < ($1.timestamp ?? "") }
        // When it was said (G194's basis, over every conversation), not when a page was written: the owner page is
        // seeded on the bank's first day and Sleep only moves its dates forward. The page's own dates stand when the
        // server sends none (an older backend, or a page no conversation fed).
        let totals = provenance?.totals
        let firstSaid = said(totals?.firstSaid, timeZone: timeZone)
        let lastSaid = said(totals?.lastSaid, timeZone: timeZone)
        let created = [ISODay(entity.created), firstSaid].compactMap { $0 }.min()
        if let created, created <= today {
            let first = provenance?.firstConversation ?? conversations.first
            cells.append(PersonFact(kind: .knownSince, label: Copy.People.knownSince,
                                    value: Copy.People.knownSinceValue(RelativeDay.absolute(created, today: today, locale: locale),
                                                                       days: today - created),
                                    line: first.flatMap(app).map(Copy.People.firstIn),
                                    marks: first.flatMap(origin).map { [$0] } ?? []))
        }
        if let last = lastSaid ?? ISODay(entity.lastReferenced) {
            let latest = provenance?.lastConversation ?? conversations.last
            let stamp = lastSaid != nil ? totals?.lastSaid : latest?.timestamp
            let line = [latest.flatMap(app), clock(stamp, locale: locale, timeZone: timeZone)].compactMap { $0 }
            cells.append(PersonFact(kind: .lastMentioned, label: Copy.People.lastMentioned,
                                    value: RelativeDay.phrase(last, today: today, locale: locale),
                                    line: line.isEmpty ? nil : line.joined(separator: " · "),
                                    marks: latest.flatMap(origin).map { [$0] } ?? []))
        }
        if !conversations.isEmpty {
            var seen = Set<String>()
            let marks = conversations.compactMap(origin).filter { seen.insert($0).inserted }.prefix(maxMarks)
            let pages = provenance?.pages.count ?? 0
            // `conversations` is the 50 shown, ranked by claims; the total is the honest count.
            cells.append(PersonFact(kind: .conversations, label: Copy.People.conversations,
                                    value: UsageFormat.count(max(totals?.conversations ?? 0, conversations.count)),
                                    line: pages > 0 ? Copy.People.pages(pages) : nil, marks: Array(marks)))
        }
        if picture?.source == .contacts {
            cells.append(PersonFact(kind: .contacts, label: Copy.People.contacts, value: Copy.People.matched,
                                    line: Copy.People.photoMatched))
        }
        return cells
    }

    /// Every current belief with one of `predicates`, one per place (named the same way twice is one place), newest
    /// first — when it became true, then when it was written; ties keep page order.
    static func current(_ predicates: Set<String>, in claims: [Claim], today: ISODay, names: EntityNames) -> [Claim] {
        var seen = Set<String>()
        return claims.enumerated()
            .filter { predicates.contains($0.element.predicate) && $0.element.isCurrent(on: today) }
            .sorted { a, b in
                let (ka, kb) = ((a.element.validFrom, a.element.recordedAt ?? ""), (b.element.validFrom, b.element.recordedAt ?? ""))
                return ka != kb ? ka > kb : a.offset < b.offset
            }
            .map(\.element)
            .filter { seen.insert(names.display($0.object).lowercased()).inserted }
    }

    /// "You said · Mar 12" — the belief's first evidence chip, in the chip's own words (DR-57).
    static func evidenceLine(_ claim: Claim, docs: EvidenceDocIndex, locale: Locale, timeZone: TimeZone) -> String? {
        guard let chip = EvidenceChipModel.chips(evidence: claim.evidence, sourceEpisodes: claim.sourceEpisodes,
                                                 subjectId: claim.subject).first else { return nil }
        return EvidenceLabel.chipText(chip, meta: docs.meta(chip.episode), locale: locale, timeZone: timeZone)
    }

    /// A conversation's app, as a person names it (DR-54).
    static func app(_ c: ProvenanceConversation) -> String? {
        EvidenceSpeaker.agentName(harness: c.harness, origin: c.origin) ?? origin(c).map(OriginIconography.label(for:))
    }

    static func origin(_ c: ProvenanceConversation) -> String? {
        for raw in [c.harness, c.origin] {
            if let value = raw?.trimmingCharacters(in: .whitespaces), !value.isEmpty, value != "unknown", value != "mcp" {
                return value
            }
        }
        return nil
    }

    /// The calendar day a conversation was said: a timestamp's day where the reader is, a bare day as written.
    static func said(_ iso: String?, timeZone: TimeZone) -> ISODay? {
        guard let iso else { return nil }
        guard iso.contains("T"), let date = InboxAge.date(iso) else { return ISODay(iso) }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        return ISODay.today(now: date, calendar: calendar)
    }

    /// A conversation's time of day, only when it has one (a day-only stamp says nothing about the clock).
    static func clock(_ iso: String?, locale: Locale, timeZone: TimeZone) -> String? {
        guard let iso, iso.contains("T"), let date = InboxAge.date(iso) else { return nil }
        return date.formatted(Date.FormatStyle(locale: locale, timeZone: timeZone).hour().minute())
    }
}

/// F-12 (G146 plan R-PE18) — who wrote a belief, as the person card signs it: "Written by Claude Code · Opus 5.5 · high
/// effort · Sep 24". The model is the captured turn's (round-4 C3, TODO ruling 11) — never a guess; an app with no
/// capture says so; a legacy write with no author signs nothing.
enum SignedLine {
    /// `bare` rather than `none`, so `?? .bare` is never read as `Optional.none`.
    enum Mark: Equatable { case origin(String), logo(String), bare }

    static func who(_ claim: Claim) -> String? {
        switch ContributorIdentity.kind(author: claim.authoredBy, serverKind: claim.authorKind) {
        case "user": return Copy.People.you
        case "system": return Copy.People.cicada
        case "harness":
            return ModelNames.agentLine(agent: OriginIconography.label(for: claim.authoredBy), harness: claim.authoredBy,
                                        model: claim.authorModel, effort: claim.authorEffort)
        case "model": return "\(Copy.People.sleep) · \(ModelNames.display(claim.authoredBy))"
        default: return nil
        }
    }

    /// When it was written, else when it became true — the calendar day only, so it never slips across a time zone.
    static func day(_ claim: Claim, locale: Locale = .autoupdatingCurrent) -> String? {
        guard let raw = [claim.recordedAt, claim.validFrom].compactMap({ $0 }).first(where: { !$0.isEmpty }) else {
            return nil
        }
        return EntityDates.shortDay(String(raw.prefix(10)), locale: locale)
    }

    static func text(_ claim: Claim, locale: Locale = .autoupdatingCurrent) -> String? {
        guard let who = who(claim) else { return nil }
        return [Copy.People.writtenBy(who), day(claim, locale: locale)].compactMap { $0 }.joined(separator: " · ")
    }

    static func mark(_ claim: Claim) -> Mark {
        switch ContributorIdentity.kind(author: claim.authoredBy, serverKind: claim.authorKind) {
        case "harness": return .origin(claim.authoredBy)
        case "model": return ContributorIdentity.modelMark(author: claim.authoredBy).map(Mark.logo) ?? .bare
        default: return .bare
        }
    }
}

/// A long list of beliefs grows a page at a time: "Show N more" reveals the next `step` rows, never thousands at once.
enum BeliefPaging {
    static let step = 20

    /// How many the next "Show N more" reveals, or nil when everything is shown.
    static func more(shown: Int, total: Int) -> Int? {
        total > shown ? min(step, total - shown) : nil
    }

    static func next(shown: Int, total: Int) -> Int { min(total, shown + step) }
}

/// F-12 — "What Cicada believes · N, newest first": current beliefs by when they were written, else when they became
/// true; four, then "Show N more".
enum PersonBeliefs {
    static let collapsed = 4

    static func ordered(_ claims: [Claim], today: ISODay = .today()) -> [Claim] {
        newestFirst(claims.filter { $0.isCurrent(on: today) })
    }

    /// Already-current beliefs, newest first. Each key is read once, not once per comparison (88 ms → a few on an
    /// owner-sized page); ties keep page order, as the old comparison sort happened to for this data.
    static func newestFirst(_ current: [Claim]) -> [Claim] {
        typealias Keyed = (key: String, index: Int, claim: Claim)
        let keyed: [Keyed] = current.enumerated().map { (key: key($0.element), index: $0.offset, claim: $0.element) }
        let sorted: [Keyed] = keyed.sorted { (a: Keyed, b: Keyed) -> Bool in
            a.key != b.key ? a.key > b.key : a.index < b.index
        }
        return sorted.map(\.claim)
    }

    private static func key(_ claim: Claim) -> String {
        [claim.recordedAt, claim.validFrom].compactMap { $0 }.first { !$0.isEmpty } ?? ""
    }
}

/// One neighbour on "How you know <name>" (R-PE17): where it sits in the map's unit box and what links it.
struct PersonMapNode: Equatable, Identifiable {
    let id: String
    let name: String
    let type: EntityType
    let label: String
    let isOwner: Bool
    let x: Double
    let y: Double
}

struct PersonMap: Equatable {
    let nodes: [PersonMapNode]
    /// Every neighbour, for the sentence — the map draws at most `PersonMapLayout.limit`.
    let total: Int
}

/// R-PE17 — C-09's radial map, pure: the graph's own edges around the person, the owner first at the top, then the
/// busiest pages clockwise. Hubs and facets are views of pages, never neighbours.
enum PersonMapLayout {
    static let limit = 6
    static let radius = 0.38

    /// The section's title: how you know someone, or — on the owner's own page (its `owner` flag, never a name) —
    /// what you are connected to; the map is the same graph edges either way.
    static func title(name: String, isOwner: Bool) -> String {
        isOwner ? Copy.People.whatYouAreConnectedTo : Copy.People.howYouKnow(name)
    }

    static func make(personId: String, nodes: [GraphNode], edges: [GraphEdge], limit: Int = limit) -> PersonMap {
        let pages = pageIndex(nodes)
        let (order, labels) = neighbours(personId, edges: edges, pages: pages)
        let ranked = rank(order, pages: pages)
        let picked = Array(ranked.prefix(limit))
        let placed = picked.enumerated().compactMap { index, id -> PersonMapNode? in
            guard let node = pages[id] else { return nil }
            let angle = -Double.pi / 2 + 2 * Double.pi * Double(index) / Double(picked.count)
            return PersonMapNode(id: id, name: node.name, type: node.type, label: labels[id] ?? "", isOwner: node.isOwner,
                                 x: round3(0.5 + radius * cos(angle)), y: round3(0.5 + radius * sin(angle)))
        }
        return PersonMap(nodes: placed, total: order.count)
    }

    /// R-PE19 — the projects a person is linked to, busiest first: where "What's happening" looks.
    static func projects(personId: String, nodes: [GraphNode], edges: [GraphEdge], limit: Int = 2) -> [String] {
        let pages = pageIndex(nodes)
        let (order, _) = neighbours(personId, edges: edges, pages: pages)
        return Array(rank(order.filter { pages[$0]?.type == .project }, pages: pages).prefix(limit))
    }

    private static func pageIndex(_ nodes: [GraphNode]) -> [String: GraphNode] {
        Dictionary(nodes.filter { !$0.isFacet && !$0.isHub }.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    }

    private static func neighbours(_ personId: String, edges: [GraphEdge],
                                   pages: [String: GraphNode]) -> (order: [String], labels: [String: String]) {
        var order: [String] = []
        var labels: [String: String] = [:]
        for edge in edges where edge.label != "member of" && !edge.isSourceLink {
            let other: String
            if edge.source == personId { other = edge.target } else if edge.target == personId { other = edge.source } else { continue }
            guard other != personId, pages[other] != nil, labels[other] == nil else { continue }
            labels[other] = edge.label
            order.append(other)
        }
        return (order, labels)
    }

    private static func rank(_ ids: [String], pages: [String: GraphNode]) -> [String] {
        ids.sorted { a, b in
            let (na, nb) = (pages[a], pages[b])
            let (oa, ob) = (na?.isOwner ?? false, nb?.isOwner ?? false)
            if oa != ob { return oa }
            let (da, db) = (na?.degree ?? 0, nb?.degree ?? 0)
            if da != db { return da > db }
            return (na?.name ?? a).localizedCaseInsensitiveCompare(nb?.name ?? b) == .orderedAscending
        }
    }

    private static func round3(_ value: Double) -> Double { (value * 1000).rounded() / 1000 }
}

/// One row of "What's happening" (R-PE19), in the Projects band's grammar: a planned milestone (a hollow diamond), an
/// ongoing thread (a span), or something that happened (a dot).
struct PersonHappening: Equatable, Identifiable {
    enum Mark: Equatable { case planned, ongoing, done }

    let id: String
    let mark: Mark
    let day: ISODay
    let text: String
    let projectId: String
    /// Where it was heard — its mark leads the source line; nil for a plan.
    let origin: String?
}

/// R-PE19 — from the timelines the Projects page already fetched, never a new endpoint: each timeline the person takes
/// part in (any item names them) gives its next planned milestone, and every happening naming the person gives a row;
/// planned soonest first, then ongoing, then done — newest first, each item once. `ProjectItem` carries its state in
/// `state` (`ongoing` | `done` | `dropped` for a `happening`; a `moment` is `said`, a `created` item has none) — there is
/// no `status` on an item; only a happening is a row, and a dropped one is not "happening".
enum PersonHappenings {
    static let limit = 3

    static func rows(personId: String, timelines: [ProjectTimeline], limit: Int = limit) -> [PersonHappening] {
        var planned: [PersonHappening] = []
        var ongoing: [PersonHappening] = []
        var done: [PersonHappening] = []
        var seen = Set<String>()
        for timeline in timelines {
            let mine = timeline.items.filter { $0.participants.contains { $0.id == personId } }
            guard !mine.isEmpty else { continue }
            if let next = timeline.now.next, next.status == "planned", let target = ISODay(next.target) {
                planned.append(PersonHappening(id: "next:\(timeline.project.id):\(next.slug)", mark: .planned, day: target,
                                               text: next.name, projectId: timeline.project.id, origin: nil))
            }
            for item in mine where item.kind == "happening" && ["ongoing", "done"].contains(item.state ?? "")
                && seen.insert(item.id).inserted {
                guard let day = ISODay(item.day) else { continue }
                let row = PersonHappening(id: item.id, mark: item.state == "ongoing" ? .ongoing : .done, day: day,
                                          text: item.text, projectId: item.project ?? timeline.project.id,
                                          origin: item.conversation?.harness ?? item.conversation?.origin)
                if row.mark == .ongoing { ongoing.append(row) } else { done.append(row) }
            }
        }
        planned.sort { $0.day < $1.day }
        ongoing.sort { $0.day > $1.day }
        done.sort { $0.day > $1.day }
        return Array((planned + ongoing + done).prefix(limit))
    }
}
