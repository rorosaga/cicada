import Foundation
import CicadaUI

/// Server hits → palette rows (G136 S4; round-3 design §3.3). Pure.
enum FindServerRows {
    /// R-SU14 — Pass A's and Pass B's kinds; `inbox` is the local tier's already; `backlog` (G150) has no local
    /// tier — it is not a Store domain — so the server is its only tier.
    static let kinds = ["entity", "claim", "episode", "media", "backlog"]
    /// Meaning index 2 — the Files group's kinds, asked by the hybrid pass: a recording's or video's words, and the
    /// text read from its pictures (`file`), and a video's kept frames (`image`, by meaning only).
    static let fileKinds = ["file", "image"]
    static var hybridKinds: [String] { kinds + fileKinds }
    /// ROR-117 — the prefix pass (as you type) also asks for `file`: the server finds a word said in a recording by
    /// the word itself, with no embedding call. Frames are pictures, found by meaning, so `image` waits for hybrid.
    static var prefixKinds: [String] { kinds + ["file"] }

    static func group(forKind kind: String) -> FindGroupID? {
        switch kind {
        case "entity": .entities
        case "episode": .conversations
        case "claim": .beliefs
        case "media": .sources
        case "backlog": .backlog
        case "file", "image": .files
        default: nil
        }
    }

    /// G259 — the row key of the server's top hit (a saved thing the person asked for), when it names one.
    static func topKey(_ response: MemorySearchResponse) -> FindRowKey? {
        guard let top = response.top, top.kind == "media" else { return nil }
        return FindRowKey(kind: .media, id: top.id)
    }

    static func kind(for group: FindGroupID) -> String? {
        kinds.first { self.group(forKind: $0) == group }
    }

    struct Context {
        var now = Date()
        var locale = Locale.autoupdatingCurrent
        var calendar = Calendar.current
        /// A saved item's URL from the Feed snapshot the app holds — a hit carries none.
        var mediaURL: (String) -> String? = { _ in nil }
        var readerAvailable = FindReaderSeam.isAvailable
        /// G150 — a project's name for a backlog row's detail line (the Store's entity names).
        var projectName: (String) -> String? = { _ in nil }
    }

    static func rows(_ response: MemorySearchResponse, query: String, context: Context) -> [FindRow] {
        let tokens = QuickMatch.tokens(query)
        func bold(_ text: String) -> [[Int]] {
            QuickMatch.match(tokens, fields: [QuickMatch.Field(text, weight: QuickMatch.Weight.name)])?.ranges(inField: 0) ?? []
        }
        func date(_ iso: String?) -> String? {
            FindDates.short(iso, now: context.now, locale: context.locale, calendar: context.calendar)
        }
        var rows: [FindRow] = []
        var conversationRow: [String: Int] = [:]
        var conversationHits: [String: Int] = [:]
        var pictureRows: Set<String> = []
        for hit in response.results {
            switch hit.kind {
            case "entity":
                let type = EntityType(rawValue: hit.type) ?? .unknown
                rows.append(FindRow(key: FindRowKey(kind: .entity, id: hit.id), group: .entities, title: hit.name,
                                    qualifier: hit.qualifier, titleRanges: bold(hit.name), detail: entityDetail(hit), badge: type.label,
                                    mark: .entity(id: hit.id, name: hit.name, type: type), score: hit.score,
                                    destination: .entity(id: hit.id), secondary: .entityInClusters(id: hit.id)))
            case "media":
                // G259: a saved thing shows its words (the post's, or why the person saved it), never boilerplate.
                let words = hit.snippet.trimmingCharacters(in: .whitespacesAndNewlines)
                rows.append(FindRow(key: FindRowKey(kind: .media, id: hit.id), group: .sources, title: hit.name,
                                    qualifier: hit.qualifier, titleRanges: bold(hit.name), detail: hit.subtitle,
                                    snippet: words.isEmpty ? nil : words, snippetRanges: words.isEmpty ? [] : hit.snippetOffsets,
                                    badge: "Saved",
                                    mark: .entity(id: hit.id, name: hit.name, type: .media),
                                    trailing: date(hit.timestamp), score: hit.score,
                                    destination: .feedItem(mediaEntityId: hit.id),
                                    secondary: context.mediaURL(hit.id).map { .openURL($0) }))
            case "claim":
                let subject = hit.subjectId ?? ""
                let type = EntityType(rawValue: hit.type) ?? .concept
                // R-SU19 — the server ranks these after every current claim (R10); drawn as history.
                let isHistory = hit.validTo != nil || hit.supersededBy != nil
                let future = ISODay(hit.validFrom).map {
                    $0 > ISODay.today(now: context.now, calendar: context.calendar)
                } ?? false
                let span = hit.episodeId.map {
                    ReaderSpan(doc: $0, start: hit.start, end: hit.end, hash: hit.hash, claimId: hit.id)
                }
                let detail = [hit.subtitle, date(hit.eventDay), hit.eventStatus, speaker(hit.evidenceKind)]
                    .compactMap { $0 }.joined(separator: " · ")
                let history: String? = future && !isHistory
                    ? date(hit.validFrom).map { "from \($0)" }
                    : isHistory
                    ? (hit.eventStatus != nil
                        ? (hit.supersededBy != nil ? "earlier state" : "past event")
                        : (date(hit.validTo).map { "until \($0)" } ?? "no longer current"))
                    : nil
                rows.append(FindRow(key: FindRowKey(kind: .belief, id: hit.id), group: .beliefs, title: hit.name,
                                    titleRanges: bold(hit.name), detail: detail.isEmpty ? nil : detail,
                                    mark: .entity(id: subject, name: hit.subtitle ?? subject, type: type),
                                    history: history,
                                    score: hit.score, destination: .belief(subjectId: subject, claimId: hit.id),
                                    secondary: context.readerAvailable ? span.map { .evidence($0) } : nil))
            case "episode":
                // One row per conversation (the wire: "the palette does that
                // grouping on conversationId"); its best passage is the first.
                let key = hit.conversationId ?? hit.episodeId ?? hit.id
                if let index = conversationRow[key], pictureRows.contains(key) {
                    // A saved picture already found by what it shows: its words are the row's passage now.
                    pictureRows.remove(key)
                    if rows[index].snippet == nil, !hit.snippet.isEmpty {
                        rows[index].snippet = hit.snippet
                        rows[index].snippetRanges = hit.snippetOffsets
                    }
                    continue
                }
                conversationHits[key, default: 0] += 1
                if let index = conversationRow[key] {
                    rows[index].detail = "\(UsageFormat.count(conversationHits[key] ?? 1)) matches"
                    continue
                }
                conversationRow[key] = rows.count
                let span = ReaderSpan(doc: hit.episodeId ?? hit.id, start: hit.start, end: hit.end,
                                      hash: hit.hash, claimId: nil)
                let target = ConversationTarget(span: span, conversationId: hit.conversationId,
                                                harness: hit.harness, origin: hit.origin, title: hit.name)
                rows.append(FindRow(key: FindRowKey(kind: .conversation, id: key), group: .conversations,
                                    title: hit.name, titleRanges: bold(hit.name),
                                    snippet: hit.snippet.isEmpty ? nil : hit.snippet, snippetRanges: hit.snippetOffsets,
                                    mark: savedPictureMark(hit) ?? SavedLinkMarkModel.mark(hit).map(FindMark.savedLink)
                                        ?? .origin(hit.harness ?? hit.origin ?? "unknown"),
                                    trailing: date(hit.timestamp), speaker: speaker(hit.evidenceKind, origin: hit.origin), score: hit.score,
                                    destination: .conversation(target),
                                    secondary: .conversations(harness: hit.harness, origin: hit.origin, query: nil)))
            case "backlog":
                // G150 (R-B25) — the id is the item's address (R-B24); the row lands on Projects with the item open.
                let project = hit.subjectId ?? ""
                let state = BacklogModel.statusLabel(BacklogStatus(rawValue: hit.status) ?? .open)
                rows.append(FindRow(key: FindRowKey(kind: .backlog, id: "\(project)/\(hit.id)"), group: .backlog,
                                    title: hit.name, titleRanges: bold(hit.name),
                                    detail: [hit.id, context.projectName(project) ?? project, state]
                                        .joined(separator: " · "),
                                    badge: BacklogModel.triageLabel(hit.type), mark: .symbol("checklist"),
                                    trailing: date(hit.timestamp), score: hit.score,
                                    destination: .backlogItem(project: project, id: hit.id)))
            case "file":
                // Meaning index 2 — the recording's words (never the person's: the subtitle says so), drawn as a
                // conversation row's passage (DR-48), its kind glyph and its kind as the one `Tag` (DR-44).
                guard let fileId = hit.fileId else { continue }
                rows.append(FindRow(key: FindRowKey(kind: .file, id: hit.id), group: .files, title: hit.name,
                                    titleRanges: bold(hit.name), detail: hit.subtitle,
                                    snippet: hit.snippet.isEmpty ? nil : hit.snippet,
                                    snippetRanges: hit.snippetOffsets,
                                    badge: hit.type == "video" ? "Video" : "Recording",
                                    mark: .symbol(hit.type == "video" ? "film" : "waveform"), score: hit.score,
                                    destination: .addedFile(id: fileId, at: hit.atSeconds),
                                    secondary: .revealAddedFile(id: fileId)))
            case "image" where hit.imageSource == "frame" || hit.imageSource == "photo":
                // A video's kept frame: its own thumbnail or no mark at all (#512), its time in the title. A photo
                // the person added (ROR-117) is the same row with its own words; it opens the viewer.
                guard let fileId = hit.fileId else { continue }
                let photo = hit.imageSource == "photo"
                rows.append(FindRow(key: FindRowKey(kind: .file, id: hit.id), group: .files, title: hit.name,
                                    titleRanges: bold(hit.name), detail: photo ? Copy.findPhotoDetail : Copy.findFrameDetail,
                                    badge: photo ? "Photo" : "Video",
                                    mark: hit.thumbnail.map { .still(path: $0) } ?? .blank, score: hit.score,
                                    destination: .addedFile(id: fileId, at: hit.atSeconds),
                                    secondary: .revealAddedFile(id: fileId)))
            case "image" where hit.imageSource == "saved":
                // A picture saved from the phone, found by what it shows: its save's row, its own thumbnail as the
                // mark. Found by its words too, it is the same one row (the conversation's key).
                guard let episode = hit.episodeId else { continue }
                if conversationRow[episode] != nil { continue }
                conversationRow[episode] = rows.count
                pictureRows.insert(episode)
                let target = ConversationTarget(span: ReaderSpan(doc: episode, start: nil, end: nil, hash: nil, claimId: nil),
                                                conversationId: nil, harness: nil, origin: "saved-image", title: hit.name)
                rows.append(FindRow(key: FindRowKey(kind: .conversation, id: episode), group: .conversations,
                                    title: hit.name, titleRanges: bold(hit.name), detail: Copy.findSavedPictureDetail,
                                    mark: hit.thumbnail.map { .still(path: $0) } ?? .blank,
                                    trailing: date(hit.timestamp), score: hit.score,
                                    destination: .conversation(target)))
            default:
                continue
            }
        }
        return rows
    }

    /// A saved picture's conversation row draws the picture itself (`/capture/pictures/<episode>`).
    static func savedPictureMark(_ hit: MemorySearchHit) -> FindMark? {
        guard hit.origin == "saved-image", let episode = hit.episodeId ?? Optional(hit.id), episode.hasPrefix("ep_") else {
            return nil
        }
        return .still(path: "/capture/pictures/\(episode)")
    }

    /// R-SU15 — per group, what the header and "Show all" may claim.
    static func totals(_ response: MemorySearchResponse, rows: [FindRow], kinds: [String], perKind: Int) -> [FindGroupID: FindCount] {
        var out: [FindGroupID: FindCount] = [:]
        for kind in kinds {
            guard let group = group(forKind: kind) else { continue }
            if group == .files {
                // Meaning index 2 — the server already shows only what clears its floor and has nothing more to
                // give on "More…" (no prefix pass for files), so the group counts what it holds: never a "More…"
                // that fetches nothing (R-SU15).
                out[group] = .exact(rows.filter { $0.group == .files }.count)
                continue
            }
            let hits = response.results.filter { $0.kind == kind }
            let shown = rows.filter { $0.group == group }.count
            if hits.contains(where: { $0.matchedField == "semantic" }) {
                out[group] = .atLeast   // semantic neighbours are ranked, never counted (G136 R11)
            } else if let total = response.totals[kind] {
                // `totals.episode` counts episodes: once two merged into one row it is not a row count.
                out[group] = (kind == "episode" && shown < hits.count) ? .atLeast : .exact(total)
            } else {
                out[group] = hits.count >= perKind ? .atLeast : .exact(shown)
            }
        }
        return out
    }

    /// Design §4.2's labels for `evidenceKind` — the row-level twin of the
    /// chips Track P draws on the entity card. DR-57 — the TRUE speaker: a
    /// feed item or a calendar event is stored on the person's side of the
    /// episode, but nobody said it, so its passage reads "From the feed" or
    /// "On your calendar", never "You said" (QA 2026-10-16, finding 11).
    static func speaker(_ kind: String?, origin: String? = nil) -> String? {
        if kind == "user", let source = sourceSpeaker(origin) { return source }
        switch kind ?? "" {
        case "user": return "You said"
        case "assistant": return "Agent replied"
        // A saved picture's words were read from the picture: never the person's, and no page of anyone's.
        case "page": return origin == "saved-image" ? "In the picture" : "From page"
        case "reasoning": return "Inferred"
        default: return nil
        }
    }

    /// Origins whose "user" side is a thing that arrived, not words the person said (`EvidenceSpeaker.sourceSpeaker`).
    static func sourceSpeaker(_ origin: String?) -> String? { EvidenceSpeaker.sourceSpeaker(origin) }

    private static func entityDetail(_ hit: MemorySearchHit) -> String? {
        switch hit.matchedField ?? "" {
        case "alias": return hit.subtitle.map { "Also called \($0)" }
        case "claim": return hit.subtitle
        default: return hit.snippet.isEmpty ? nil : hit.snippet
        }
    }
}

/// "3 Sep" this year, "2 Jan 2025" otherwise — in the reader's own order
/// ("Sep 3" in en_US). A timestamp that does not parse is no date, never a guess.
enum FindDates {
    static func parse(_ iso: String?) -> Date? {
        guard let iso, !iso.isEmpty else { return nil }
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = formatter.date(from: iso) { return date }
        formatter.formatOptions = [.withInternetDateTime]
        if let date = formatter.date(from: iso) { return date }
        formatter.formatOptions = [.withFullDate]
        return formatter.date(from: String(iso.prefix(10)))
    }

    static func short(_ iso: String?, now: Date = Date(), locale: Locale = .autoupdatingCurrent,
                      calendar: Calendar = .current) -> String? {
        guard let date = parse(iso) else { return nil }
        let sameYear = calendar.component(.year, from: date) == calendar.component(.year, from: now)
        let formatter = DateFormatter()
        formatter.locale = locale
        formatter.calendar = calendar
        formatter.timeZone = calendar.timeZone
        formatter.setLocalizedDateFormatFromTemplate(sameYear ? "dMMM" : "dMMMyyyy")
        return formatter.string(from: date)
    }
}
