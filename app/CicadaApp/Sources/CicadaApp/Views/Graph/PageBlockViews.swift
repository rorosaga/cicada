import AppKit
import SwiftUI
import CicadaUI

// MARK: - The entity page's blocks (ruling 48, 2026-10-28; DR-78…DR-81)
//
// Each block draws what `GET /entities/{id}`'s `blocks` hold and nothing else: an absent block draws nothing, an open
// block holds at most five rows, and nothing on the page folds (DR-81). The card lays them out in DR-78's order.

// MARK: In short (DR-78)

/// Where Sleep's 2–3 sentence summary lands (ruling 48 (5), part B). Until a page has one, the slot holds the served
/// why-it-matters line and, under it, what a person's facts strip used to repeat (ruling 48 (3)): how many
/// conversations, and the latest.
struct PageInShort: View {
    let relevance: EntityRelevance?
    /// Owner 2026-12-21 (DR-38) — the article right under it already says every fact the line lists: only the counts draw.
    var saidBelow = false
    var today: ISODay = .today()

    /// Whether the In short slot draws for this page: never for an added file (its own Why it matters), and never the
    /// "no personal relation" line on a book (G233, DR-38: the head already says how it came in). A relation that
    /// exists still shows.
    static func isDrawn(relevance: EntityRelevance?, media: MediaBlock?) -> Bool {
        if media?.isFile == true { return false }
        if media?.isList == true { return false }   // G246: a list says what it is in its own head
        if media?.isBook == true, (relevance?.tense ?? "none") == "none" { return false }
        return true
    }

    /// Whether each fact in the served line ("Why it matters to you: A (since …); B (since …).") is a sentence of the
    /// article below. Exact words only: one clause that is not there keeps the whole line.
    static func repeats(_ line: String?, below sentences: [String]) -> Bool {
        guard let line, let colon = line.range(of: ": ") else { return false }
        func plain(_ s: String) -> String {
            s.replacingOccurrences(of: "\\s*\\(since [^)]*\\)", with: "", options: .regularExpression)
                .trimmingCharacters(in: CharacterSet(charactersIn: " .")).lowercased()
        }
        let clauses = line[colon.upperBound...].components(separatedBy: "; ").map(plain).filter { !$0.isEmpty }
        let said = Set(sentences.map(plain))
        return !clauses.isEmpty && clauses.allSatisfy(said.contains)
    }

    static func counts(_ r: EntityRelevance?, today: ISODay) -> String? {
        guard let r, r.conversations > 0 else { return nil }
        var parts = [Copy.Pages.conversations(r.conversations)]
        if let last = ISODay(r.lastMentioned) {
            // "the latest yesterday", but "the latest Friday" and "the latest Dec 3": a name keeps its capital.
            let day = RelativeDay.phrase(last, today: today)
            parts.append("the latest \(["Today", "Yesterday", "Tomorrow"].contains(day) ? day.lowercasedFirst : day)")
        }
        return parts.joined(separator: " · ")
    }

    var body: some View {
        if let line = relevance?.shownLine, !saidBelow || Self.counts(relevance, today: today) != nil {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                if !saidBelow {
                    Text(line)
                        .font(CicadaTheme.detailBodyFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .lineSpacing(CicadaTheme.scaled(2))
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                        .accessibilityIdentifier("entity-relevance")
                }
                if let counts = Self.counts(relevance, today: today) {
                    Text(counts).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

// MARK: Where to check (DR-79)

/// One box of mention rows near the top of the page: the site in tertiary, the link's own words in primary ink, its
/// state in words on the trailing edge. A person's rows draw the link's kind, never a site's icon (G159). Ruling 90
/// (2026-12-01): Cicada picks these links itself — a link it holds unused is never drawn and nothing waits for a yes.
/// At most five rows, then "All N". A click opens the link; a right-click removes it (remembered, never re-added);
/// *Add a link* adds one. The rows come with the page (`blocks.sources`) — opening a page reads
/// nothing more; the full entries are read only when the person changes one.
struct WhereToCheckBox: View {
    let entityId: String
    let isPerson: Bool
    let sources: PageBlocks.Sources?
    /// The add field is open — from *Add a link* here, or the page's menu when the page has no link yet.
    @Binding var adding: Bool
    /// Re-reads the page after a write, so the box shows the server's answer.
    var onChanged: () -> Void = {}
    var isCurrent: () -> Bool = { true }
    var today: ISODay = .today()

    @Environment(Store.self) private var store
    @State private var draft = ""
    @State private var showsAll = false
    @State private var entries: [EntitySource] = []
    @State private var writes = SourceWriteQueue()

    static let maxRows = 5

    var body: some View {
        let rows = PageWords.rows(sources)
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                SectionLabel(rows.isEmpty ? Copy.Pages.whereToCheck : "\(Copy.Pages.whereToCheck) · \(rows.count)")
                Spacer(minLength: 0)
                TextButton(title: Copy.Pages.addLink, inline: true) { adding = true }
                    .popover(isPresented: $adding, arrowEdge: .bottom) { addField }
            }
            if !rows.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(rows.prefix(Self.maxRows), id: \.ref) { row($0) }
                    if rows.count > Self.maxRows {
                        HStack(spacing: CicadaTheme.spacingSM) {
                            TextButton(title: Copy.Pages.all(rows.count), inline: true) { showsAll = true }
                                .popover(isPresented: $showsAll, arrowEdge: .bottom) { allRows(rows) }
                            Spacer(minLength: 0)
                        }
                        .padding(.horizontal, CicadaTheme.spacingMD)
                        .padding(.vertical, CicadaTheme.spacingXS)
                    }
                }
                .padding(.vertical, CicadaTheme.spacingXS)
                .background(CicadaTheme.shape(CicadaTheme.cornerRadius).fill(CicadaTheme.bgOption))
                .ringed(.resting, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.Pages.whereToCheck)
    }

    @ViewBuilder
    private func row(_ source: PageBlocks.Source) -> some View {
        if isPerson, let mark = PersonSiteLink.mark(ref: source.ref), let url = URL(string: source.ref) {
            profileRow(source, mark: mark, url: url)
        } else {
            plainRow(source)
        }
    }

    /// 2026-11-24 — a person's link to a site people keep a profile on is the page's own link chip: the site's bundled
    /// real mark and the account's name, opening the link; its state stays on the trailing edge (DESIGN_RULES §9).
    private func profileRow(_ source: PageBlocks.Source, mark: String, url: URL) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ProfileLinkChip(url: url, name: PersonSiteLink.name(ref: source.ref, label: source.label, mark: mark),
                            entityId: entityId)
            Spacer(minLength: CicadaTheme.spacingSM)
            stateWords(source)
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .frame(minHeight: CicadaTheme.scaled(36))
        .contextMenu {
            Button(Copy.Pages.remove, role: .destructive) { change(source.ref, .remove) }
        }
    }

    private func plainRow(_ source: PageBlocks.Source) -> some View {
        let words = PageWords.mention(source)
        return Button {
            if let url = URL(string: source.ref), url.scheme != nil { NSWorkspace.shared.open(url) }
        } label: {
            HStack(spacing: CicadaTheme.spacingSM) {
                glyph(source)
                    .frame(width: CicadaTheme.scaled(16))
                if let site = words.site {
                    Text(site).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
                }
                Text(words.title)
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .underline(true, color: CicadaTheme.textTertiary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Spacer(minLength: CicadaTheme.spacingSM)
                stateWords(source)
            }
            .padding(.horizontal, CicadaTheme.spacingMD)
            .frame(minHeight: CicadaTheme.scaled(36))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .help(Copy.Pages.open(source.ref))
        .contextMenu {
            Button(Copy.Pages.remove, role: .destructive) { change(source.ref, .remove) }
        }
    }

    /// G159 — a person's links draw their kind; a site's icon only where the server serves one (`iconSite`).
    @ViewBuilder
    private func glyph(_ source: PageBlocks.Source) -> some View {
        if !isPerson, let site = source.iconSite {
            SiteIcon(site: site, size: .inline, entity: entityId)
        } else {
            Image(systemName: LinkKindGlyph.symbol(source.linkKind ?? (source.kind == "url" ? "website" : "note")))
                .font(CicadaTheme.icon(.inline))
                .foregroundStyle(CicadaTheme.textTertiary)
        }
    }

    private func allRows(_ rows: [PageBlocks.Source]) -> some View {
        ScrollView {
            // Lazy, like every "All N" (inbox freeze, 2026-10-29): the popover opens at once however long the list.
            LazyVStack(alignment: .leading, spacing: 0) { ForEach(rows, id: \.ref) { row($0) } }
                .padding(.vertical, CicadaTheme.spacingXS)
        }
        .frame(width: CicadaTheme.scaled(520))
        .frame(maxHeight: CicadaTheme.scaled(420))
    }

    /// The row's state on its trailing edge — nothing when there is nothing to say (a link Cicada lists and never
    /// visits, another writer's link nobody has vouched for).
    @ViewBuilder
    private func stateWords(_ source: PageBlocks.Source) -> some View {
        let words = PageWords.state(source, today: today)
        if !words.isEmpty {
            Text(words)
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textTertiary)
                .lineLimit(1)
        }
    }

    private var addField: some View {
        TextField("", text: $draft)
            .textFieldStyle(.plain)
            .cicadaField(prompt: Copy.Pages.addPrompt, isEmpty: draft.isEmpty)
            .frame(width: CicadaTheme.scaled(280))
            .padding(CicadaTheme.spacingMD)
            .onSubmit { add() }
    }

    /// The full entries, read once the person changes something (a write is keyed by the entry's `(ref, predicate)`).
    private func loadEntries() async -> Bool {
        if !entries.isEmpty { return true }
        guard let fresh = try? await APIClient.shared.fetchEntitySources(entityId: entityId), isCurrent() else {
            return false
        }
        entries = fresh
        return true
    }

    private func change(_ ref: String, _ change: SourceChange) {
        writes.run {
            guard await loadEntries(), let source = entries.first(where: { $0.ref == ref }) else { return }
            let mutation = EntitySourceWrite(entityId: entityId, source: source, change: change,
                                             sources: $entries, isCurrent: isCurrent)
            if await store.perform(mutation) {
                if let words = change.doneMessage { store.toast = words }
                onChanged()
            }
        }
    }

    private func add() {
        let ref = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !ref.isEmpty else { return }
        let mutation = EntitySourceAdd(entityId: entityId, ref: ref, predicate: nil, sources: $entries,
                                       isCurrent: isCurrent)
        writes.run {
            if await store.perform(mutation) {
                draft = ""
                adding = false
                await SiteIconStore.shared.forget(entity: entityId)
                onChanged()
            }
        }
    }
}

// MARK: Marks (ruling 64)

/// Ruling 64: what the person marked in this book, word for word. A passage reads as a quote in the book's voice, the note
/// under it as their own (DR-3, DR-78).
struct PageMarks: View {
    let marks: PageBlocks.Marks
    var entityId: String? = nil
    @Environment(ProvenanceRouter.self) private var router: ProvenanceRouter?

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            SectionLabel("\(Copy.Pages.marked) · \(UsageFormat.count(marks.total))")
            ForEach(marks.items, id: \.claimId) { item in
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    if let text = item.text {
                        Text(text)
                            .font(CicadaTheme.bodyFont)
                            .italic()
                            .foregroundStyle(CicadaTheme.textPrimary)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                    if let note = item.note {
                        Text(note)
                            .font(CicadaTheme.bodyFont)
                            .foregroundStyle(CicadaTheme.textPrimary)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                    HStack(spacing: CicadaTheme.spacingSM) {
                        if let day = item.day, !day.isEmpty {
                            Text(DayWords.day(iso: day) ?? day).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                        }
                        // ROR-16 (DR-31): a mark points at its own words in the record, as any citation does.
                        if let router, let target = item.evidence.flatMap({ ReaderTarget.evidence($0, subjectId: entityId) }) {
                            TextButton(title: Copy.Provenance.showIn(SpanSourceKind.book) + " ›") { router.open(target) }
                                .fixedSize()
                        }
                    }
                }
            }
            if marks.total > marks.items.count {
                Text(Copy.Pages.markedMore(marks.total - marks.items.count))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
        }
    }
}

// MARK: Ongoing (ruling 48 (4))

/// Open threads and planned dates on any page (G141's open happenings and milestones), each on the Projects band's
/// hollow node. At most five, then the count. It replaced a person's *What's happening*.
struct PageOngoing: View {
    let items: [PageBlocks.Ongoing]
    let total: Int
    var today: ISODay = .today()

    static let maxRows = 5

    var body: some View {
        if !items.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                SectionLabel("\(Copy.Pages.ongoing) · \(UsageFormat.count(max(total, items.count)))")
                VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                    ForEach(items.prefix(Self.maxRows), id: \.claimId) { item in
                        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingMD) {
                            Circle()
                                .strokeBorder(CicadaTheme.textSecondary, lineWidth: 1.5)
                                .frame(width: CicadaTheme.scaled(8), height: CicadaTheme.scaled(8))
                                .accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                                Text(item.text)
                                    .font(CicadaTheme.bodyFont)
                                    .foregroundStyle(CicadaTheme.textPrimary)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .textSelection(.enabled)
                                let meta = PageWords.ongoingMeta(item, today: today)
                                if !meta.isEmpty {
                                    Text(meta).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                                }
                            }
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

// MARK: Belief sentences (DR-80)

/// A page whose prose cites nothing yet carries its beliefs as sentences of one paragraph, each with its markers — an
/// ended one says until when, an inference says so — never a list. Past twelve, the rest are in Perspectives.
struct PageBeliefSentences: View {
    let entityId: String
    let beliefs: [PageBlocks.Citations.Belief]
    /// The page's citations: each belief's sources wear their marks (`blocks-7`).
    var citations: PageBlocks.Citations? = nil
    /// The link past the sentences ("3 more in Perspectives"), or nil: decided by the card, which counts the older facts
    /// too (`PageWords.moreBeliefs`).
    var more: String? = nil
    /// Ruling 94 (d): these are the facts that have faded, drawn in the tertiary ink.
    var faded = false
    var onMore: () -> Void = {}

    /// A fact is a sentence, so it ends like one: several in a row ran together ("… on motion planning Leo wants …").
    static func stopped(_ sentence: String) -> String {
        // A closing quote or bracket may sit after the stop.
        guard let last = sentence.last(where: { !$0.isWhitespace && !"\"'”’)]".contains($0) }) else { return sentence }
        return ".!?…:".contains(last) ? sentence : sentence + "."
    }

    /// One flow of sentences, each ending in its own cluster of source marks (DR-80, amended 2026-11-23).
    static func pieces(_ beliefs: [PageBlocks.Citations.Belief], citations: PageBlocks.Citations?) -> [PageInlinePiece] {
        var pieces: [PageInlinePiece] = []
        for belief in beliefs {
            let keys = belief.refs.map {
                CiteKey(n: $0, claim: belief.claimId, inferred: belief.inferred, faded: belief.faded)
            }
            let more = PageInline.pieces(of: AttributedString(DayWords.inText(stopped(PageWords.sentence(belief)))), resolve: { _ in nil },
                                         cluster: CitationMarks.cluster(keys, in: citations))
            let offset = pieces.count
            pieces += more.map { PageInlinePiece(id: offset + $0.id, token: $0.token, glued: $0.glued) }
        }
        return pieces
    }

    var body: some View {
        if !beliefs.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                PageTextRunView(paragraphs: [PageTextParagraph(id: 0, style: faded ? .faded : .body,
                                                               pieces: Self.pieces(beliefs, citations: citations))],
                                look: "\(CicadaTheme.mode)|\(CicadaTheme.uiScale)", entityId: entityId, watched: [])
                if let more {
                    TextButton(title: more, inline: true, flushLeading: true, action: onMore)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

// MARK: Older (ruling 94 (d))

/// The facts that have faded close the article: one paragraph under "Older", in the tertiary ink, each with its sources'
/// marks, at most five. Not a fold and not a list (DR-80, DR-81): nothing is hidden, a fact only moves down and dims. Its
/// marks open the sources popover, which carries *Keep this fact*. Ask, recall and agents read these facts as before.
struct PageOlderFacts: View {
    let entityId: String
    let facts: [PageBlocks.Citations.Belief]
    var citations: PageBlocks.Citations? = nil
    var more: String? = nil
    var onMore: () -> Void = {}

    var body: some View {
        if !facts.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                SectionLabel(Copy.Pages.olderFacts)
                PageBeliefSentences(entityId: entityId, beliefs: facts, citations: citations, more: more, faded: true,
                                    onMore: onMore)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

// MARK: Facts kept beside the page (G290)

/// What a page's own list no longer shows: one collapsed row under the article (DR-39), read a part at a time when the
/// person opens it, newest first, and drawn as the article draws its facts.
struct PageFactsBeside: View {
    let entityId: String
    let count: Int
    @State private var held = FactsBeside()

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            if !held.facts.isEmpty {
                SectionLabel(Copy.Pages.factsBeside(held.total))
                WikiPageView(key: .init(markdown: held.markdown, dropping: []), entityId: entityId)
            }
            if held.failed {
                Text(Copy.Pages.factsBesideUnavailable)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            if let title = held.title(count: count) {
                TextButton(title: title, flushLeading: true) { Task { await held.more(entityId) } }
                    .disabled(held.reading)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The parts read so far. A failed read keeps what is shown and leaves the button to ask again.
@MainActor @Observable
final class FactsBeside {
    private(set) var facts: [String] = []
    private(set) var total = 0
    private(set) var reading = false
    private(set) var failed = false

    var markdown: String { facts.map { "- \($0)" }.joined(separator: "\n") }

    /// The button's words: how many there are, then how many are left; nil once every one is shown.
    func title(count: Int) -> String? {
        if facts.isEmpty { return Copy.Pages.factsBeside(count) }
        return total > facts.count ? Copy.Pages.moreFactsBeside(total - facts.count) : nil
    }

    func more(_ entityId: String, read: (String, Int) async throws -> OlderFacts = {
        try await APIClient.shared.fetchOlderFacts(id: $0, offset: $1)
    }) async {
        guard !reading else { return }
        reading = true
        defer { reading = false }
        do {
            let part = try await read(entityId, facts.count)
            facts += part.facts
            total = part.facts.isEmpty ? facts.count : part.total
            failed = false
        } catch {
            failed = true
        }
    }
}

// MARK: References (DR-80)

/// Always open, closing the page: its sources as cards leading with their marks, one line each, at most six, then the line that says how many in
/// all.
struct PageReferences: View {
    let citations: PageBlocks.Citations
    let onHistory: () -> Void
    var today: ISODay = .today()

    var body: some View {
        if !citations.refs.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                HStack(alignment: .firstTextBaseline) {
                    SectionLabel(Copy.Pages.references)
                    Spacer(minLength: 0)
                    TextButton(title: Copy.Pages.history, help: Copy.Pages.historyHelp, inline: true, action: onHistory)
                }
                // Each source is a card leading with its mark, never a number (owner 2026-11-23); the same source cited
                // twice is one card.
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
                    ForEach(PageWords.referenceRows(citations.refs, today: today)) { ReferenceCard(row: $0) }
                }
                if let closing = PageWords.closingLine(citations) {
                    Text(closing)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

// MARK: The brand block (ruling 48 (7))

/// A page saved for its look leads with its brand, drawn from the looks the page holds (`blocks.looks`): the palette as
/// swatches with copyable hex (DR-19; the page's own colours are data, DR-8), the type set in the look's own faces (a
/// specimen is data, 2026-10-15), and *Copy as tokens*. The look tiles follow (`PageLooksSection`).
struct PageBrandBlock: View {
    let looks: [PageBlocks.Look]
    @Environment(Store.self) private var store

    static func palette(_ looks: [PageBlocks.Look]) -> [String] {
        var seen = Set<String>()
        return looks.flatMap { $0.palette ?? [] }.filter { seen.insert($0.uppercased()).inserted }.prefix(6).map { $0 }
    }

    static func fonts(_ looks: [PageBlocks.Look]) -> [String] {
        var seen = Set<String>()
        return looks.flatMap { $0.fonts ?? [] }.filter { seen.insert($0.lowercased()).inserted }.prefix(2).map { $0 }
    }

    /// The palette and type as CSS variables, for an agent or the person to build with.
    static func tokens(_ looks: [PageBlocks.Look]) -> String {
        var lines = [":root {"]
        for (i, hex) in palette(looks).enumerated() { lines.append("  --brand-color-\(i + 1): \(hex);") }
        for (i, face) in fonts(looks).enumerated() { lines.append("  --brand-font-\(i + 1): \"\(face)\";") }
        lines.append("}")
        return lines.joined(separator: "\n")
    }

    /// Ruling 48 (7): the brand leads when looks are what the page is about — two or more, or a page with no article.
    static func leads(looks: Int, articleEmpty: Bool) -> Bool { looks >= 2 || (looks >= 1 && articleEmpty) }

    var body: some View {
        let colours = Self.palette(looks)
        let faces = Self.fonts(looks)
        if !colours.isEmpty || !faces.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                HStack(alignment: .firstTextBaseline) {
                    SectionLabel(Copy.Pages.brand(looks: looks.count))
                    Spacer(minLength: 0)
                    TextButton(title: Copy.Pages.copyTokens, inline: true) {
                        AppPasteboard.copy(Self.tokens(looks))
                        store.toast = Copy.Pages.tokensCopied
                    }
                }
                if !colours.isEmpty {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: CicadaTheme.scaled(96)),
                                                 spacing: CicadaTheme.spacingSM)],
                              alignment: .leading, spacing: CicadaTheme.spacingSM) {
                        ForEach(colours, id: \.self) { hex in
                            VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                                CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                                    .fill(LooksColour.color(hex))
                                    .frame(height: CicadaTheme.scaled(44))
                                    .ringed(.resting, in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
                                // DR-19: copyable by selection, in SF with even digits — as the Looks page draws hex.
                                Text(hex.uppercased())
                                    .font(CicadaTheme.metaFont)
                                    .monospacedDigit()
                                    .foregroundStyle(CicadaTheme.textSecondary)
                                    .textSelection(.enabled)
                            }
                        }
                    }
                }
                if !faces.isEmpty {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        ForEach(faces, id: \.self) { face in
                            VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                                // G137 R-M3: no face but the theme's. The look's family is named under the sample;
                                // the sample is the Looks page's stand-in (`LooksSpecimenGlyph`), never a custom font.
                                Text(Copy.Pages.typeSample)
                                    .font(CicadaTheme.font(size: 30, design: LooksSpecimenFace.design(nil)))
                                    .foregroundStyle(CicadaTheme.textPrimary)
                                Text(face).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                                    .textSelection(.enabled)
                            }
                            .padding(CicadaTheme.spacingMD)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(CicadaTheme.shape(CicadaTheme.cornerRadius).fill(CicadaTheme.bgOption))
                            .ringed(.resting, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
