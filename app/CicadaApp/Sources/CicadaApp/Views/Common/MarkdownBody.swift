import SwiftUI
import CicadaUI

// MARK: - MarkdownBody
//
// Markdown outside the entity card, drawn by the entity card's own article
// renderer (`WikiPageView`, 2026-12-01: one renderer app-wide). This file also
// keeps the inline helpers every surface shares.
//
// Inline spans (bold/italic/inline-code/real `[text](url)` links) are handled
// by `AttributedString(markdown:)` in one pass. `[[Wikilinks]]` /
// `[[id|Alias]]` are rewritten into ordinary markdown links pointed at a
// synthetic `cicada://entity/<ref>` URL *before* that parse, so a wikilink
// gets exactly the same treatment as any other link instead of needing a
// second attribute-surgery step afterward. Any `Text` rendering that
// resulting `AttributedString` becomes tappable automatically; what makes the
// tap DO something is the `\.openURL` interceptor installed by
// `View.wikilinkNavigation(onSelect:)` below — applied ONCE near the root of
// whichever presentation hosts the render (`EntityDetailCard`, `AskPanel`),
// not re-implemented per surface. Everything else (http/https, or any
// non-`cicada` scheme) falls through to the system (opens in the browser).
// `ClaimChip.renderWikilinks` builds the same `cicada://entity/<ref>` links
// for claim text, reusing `MarkdownBody.entityLink(for:)` so the two can't
// drift.
//
// `<ref>` is the wikilink's target text VERBATIM (percent-encoded), never a
// pre-sanitized id: many real entity filenames don't round-trip through name
// sanitization (`api/services/id_utils.py` — `algorithms-&-data-structures.md`
// keeps its `&`), so minting `sanitizeID(name)` here produced links to stems
// that `GET /entities/{id}` 404s on. The ref is resolved to a real id at
// CLICK time, in the one `wikilinkNavigation` handler, against the graph
// snapshot the app already holds (`resolveEntityID`) — no backend round-trip.
//
// The `` ```claims `` fence (machine-owned relation data written by
// `api/services/claims.py`) is parsed as an ordinary code block — so it still
// can't leak into surrounding blocks — but is SKIPPED at render time. Claims
// already have a dedicated surface (EntityDetailCard's Perspectives/Timeline
// tabs); re-showing the raw YAML inline in the reading pane would just be
// noise, not prose.
struct MarkdownBody: View {
    let text: String

    /// One renderer app-wide (owner 2026-12-01: "the renderer is not standard throughout the app"): the entity
    /// page's article (`WikiPageView` over `WikiArticle`) draws every other markdown too — an Ask answer, a backlog
    /// note, a skill's instructions — so headings, lists, code and links look the same everywhere. Nothing is
    /// dropped (a page's own surfaces are the entity card's business), and the ```claims fence stays hidden there.
    var body: some View {
        WikiPageView(key: .init(markdown: text, dropping: []))
    }

    // MARK: - Inline rendering

    /// Renders one line/paragraph's worth of inline markdown (bold, italic,
    /// inline code, real `[text](url)` links) after rewriting wikilinks into
    /// ordinary markdown links. Falls back to a plain (but still-linkified)
    /// string if the markdown parse throws on malformed input.
    ///
    /// `links` (a screen with the graph in reach) makes each wikilink read as the page's own name; nil keeps the
    /// words it was written under (the entity article's own flow resolves a link from its URL, not its text).
    ///
    /// `quietLinks`: a link is the text's own ink with no underline, still a link and still tappable — the entity page
    /// draws no link blue or underlined (DESIGN_RULES §9, 2026-11-23), the header's Summary included.
    static func inlineAttributed(_ raw: String, links: PageLinkIndex? = nil, quietLinks: Bool = false) -> AttributedString {
        let prepped = linkifyWikilinks(DayWords.inText(raw), links: links)
        var attr: AttributedString
        if let parsed = try? AttributedString(
            markdown: prepped,
            options: AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        ) {
            attr = parsed
        } else {
            attr = AttributedString(prepped)
        }

        // Base color for runs the parser left uncolored (i.e. everything that
        // isn't a link).
        for run in attr.runs where run.foregroundColor == nil {
            attr[run.range].foregroundColor = CicadaTheme.textPrimary
        }
        // Both wikilinks (cicada://) and real markdown links get the same
        // accent + underline treatment so a tappable span always reads as one.
        for run in attr.runs where run.link != nil {
            attr[run.range].foregroundColor = quietLinks ? CicadaTheme.textPrimary : CicadaTheme.accent
            attr[run.range].underlineStyle = quietLinks ? nil : .single
        }
        return attr
    }

    /// `[[Entity Name]]` → `[Entity Name](cicada://entity/Entity%20Name)`;
    /// `[[id|Alias]]` → `[Alias](cicada://entity/id)`. The target half is
    /// carried verbatim (see `entityLink(for:)`) — NOT sanitized here.
    ///
    /// Internal (not `private`) so `MarkdownWikilinkTests` can assert the
    /// rewrite directly, including the `[[id|Alias]]` and encoding cases,
    /// without round-tripping through `AttributedString(markdown:)`.
    static func linkifyWikilinks(_ text: String, links: PageLinkIndex? = nil) -> String {
        guard let regex = try? NSRegularExpression(pattern: "\\[\\[([^\\[\\]|]+)(?:\\|([^\\[\\]]+))?\\]\\]") else {
            return text
        }
        let ns = text as NSString
        var out = ""
        var lastEnd = 0
        for match in regex.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
            out += ns.substring(with: NSRange(location: lastEnd, length: match.range.location - lastEnd))
            let name = ns.substring(with: match.range(at: 1)).trimmingCharacters(in: .whitespaces)
            let alias = match.range(at: 2).location != NSNotFound
                ? ns.substring(with: match.range(at: 2)).trimmingCharacters(in: .whitespaces)
                : nil
            let display = links.map { $0.resolve(name).map { escaped($0.name) } ?? alias ?? PageLine.humanised(name) }
                ?? alias ?? name
            out += "[\(display)](\(entityLink(for: name)))"
            lastEnd = match.range.location + match.range.length
        }
        out += ns.substring(from: lastEnd)
        return out
    }

    /// A page's own name as the text of a markdown link: its brackets and emphasis marks are the name's, not syntax.
    private static func escaped(_ name: String) -> String {
        var out = ""
        for ch in name {
            if "\\[]*_`".contains(ch) { out.append("\\") }
            out.append(ch)
        }
        return out
    }

    // MARK: - `cicada://entity/<ref>` mint / parse / resolve

    /// Only unreserved characters survive un-encoded: a `/` in a name must
    /// not become a path separator, `(`/`)` must not close the surrounding
    /// markdown link, and `&`/`'` must reach the resolver intact.
    private static let wikilinkRefAllowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))

    /// The ONE place a `cicada://entity/…` URL is minted — `linkifyWikilinks`
    /// (body prose), `ClaimChip.renderWikilinks` (claim text), and
    /// `TransclusionCard` (embed title) all call this. `ref` is the wikilink's
    /// target text verbatim: a display name, or an explicit `[[id|Alias]]` id.
    static func entityLink(for ref: String) -> String {
        let encoded = ref.addingPercentEncoding(withAllowedCharacters: wikilinkRefAllowed) ?? ref
        return "cicada://entity/\(encoded)"
    }

    /// Inverse of `entityLink(for:)`: the verbatim ref a `cicada://entity/…`
    /// URL carries (percent-decoded), or `nil` for any other URL.
    static func wikilinkRef(from url: URL) -> String? {
        guard url.scheme == "cicada" else { return nil }
        let ref = url.lastPathComponent
        // `lastPathComponent` of `cicada://entity/` (empty ref) is "/".
        guard !ref.isEmpty, ref != "/" else { return nil }
        return ref
    }

    /// Click-time resolution of a wikilink ref to a real entity id, against
    /// the graph snapshot the app already holds — never a backend round-trip
    /// per click. In order: (a) the ref IS a node id (`[[id|Alias]]`, a
    /// transclusion title), (b) case-insensitive match on a node's display
    /// name (the common `[[Entity Name]]` case, including names whose real
    /// filename keeps punctuation `sanitizeID` would drop), (c) the
    /// sanitized form — the pre-existing convention, kept as the fallback
    /// for a ref the graph doesn't (yet) know.
    /// G227 — every page a wikilink ref can mean: the page whose id it is, else every page (not a facet) whose name it
    /// is — two or more when the name is shared, and the link then asks which (`WikilinkNavigationModifier`), never
    /// picks one — else the sanitized fallback.
    static func entityIDs(_ ref: String, in nodes: [GraphNode]) -> [String] {
        if nodes.contains(where: { $0.id == ref }) { return [ref] }
        let lowered = ref.lowercased()
        let named = nodes.filter { !$0.isFacet && $0.name.lowercased() == lowered }.map(\.id)
        return named.isEmpty ? [sanitizeID(ref)] : named
    }

    static func resolveEntityID(_ ref: String, in nodes: [GraphNode]) -> String {
        if nodes.contains(where: { $0.id == ref }) { return ref }
        let lowered = ref.lowercased()
        if let byName = nodes.first(where: { $0.name.lowercased() == lowered }) { return byName.id }
        return sanitizeID(ref)
    }

    /// The pre-existing name → id convention, now only the resolver's last
    /// resort (step (c) above): lowercase, runs of non-alphanumerics collapsed
    /// to a single `-`, trimmed. Internal so tests can pin it down.
    static func sanitizeID(_ raw: String) -> String {
        let lowered = raw.lowercased()
        var result = ""
        var lastWasDash = false
        for scalar in lowered.unicodeScalars {
            if CharacterSet.alphanumerics.contains(scalar) {
                result.unicodeScalars.append(scalar)
                lastWasDash = false
            } else if !lastWasDash {
                result += "-"
                lastWasDash = true
            }
        }
        return result.trimmingCharacters(in: CharacterSet(charactersIn: "-"))
    }
}

// MARK: - Wikilink navigation (shared `\.openURL` interceptor)

extension View {
    /// Installs the ONE `cicada://entity/<ref>` interceptor every
    /// wikilink-rendering surface relies on — `MarkdownBody`/
    /// `TranscludingMarkdownView`'s prose, `TransclusionCard`'s embed title,
    /// `ClaimChip`'s claim text, `AskPanel`'s answer prose. Apply it once,
    /// near the root of whichever presentation owns "where a tap goes"
    /// (`EntityDetailCard`, `AskPanel`) — every descendant `Text` showing a
    /// `cicada://` link, and every `Button` that calls
    /// `openURL(URL(string: "cicada://entity/…"))` directly (`TransclusionCard`),
    /// inherits it. Never re-implement this parsing/dispatch locally; a
    /// second copy is exactly how a wikilink ends up rendered-but-dead.
    /// Any non-`cicada` scheme (http/https) falls through to the system.
    ///
    /// `onSelect` receives a RESOLVED entity id (`MarkdownBody.resolveEntityID`
    /// against the Store's graph nodes), never the raw ref the URL carried.
    func wikilinkNavigation(onSelect: @escaping (String) -> Void) -> some View {
        modifier(WikilinkNavigationModifier(onSelect: onSelect))
    }
}

/// A `ViewModifier` rather than a bare `environment(\.openURL, …)` call so
/// the handler can read the graph snapshot it resolves against.
///
/// G227 — a bare `[[<name>]]` that two or more pages answer to opens the system's own choice dialog, one button per
/// page by its qualified name ("<name-a> (IDE)", "<name-a> (program)"): a link never silently picks one.
private struct WikilinkNavigationModifier: ViewModifier {
    let onSelect: (String) -> Void
    @Environment(Store.self) private var store
    @State private var choices: [GraphNode] = []
    @State private var choosing = false
    @State private var asked = ""

    func body(content: Content) -> some View {
        content.environment(\.openURL, OpenURLAction { url in
            guard url.scheme == "cicada" else { return .systemAction }
            guard let ref = MarkdownBody.wikilinkRef(from: url) else { return .handled }
            let nodes = store.graph.value?.nodes ?? []
            let ids = MarkdownBody.entityIDs(ref, in: nodes)
            if ids.count > 1 {
                choices = ids.compactMap { id in nodes.first { $0.id == id } }
                asked = ref
                choosing = true
            } else {
                onSelect(ids.first ?? MarkdownBody.sanitizeID(ref))
            }
            return .handled
        })
        .confirmationDialog(Copy.Graph.whichPage(asked), isPresented: $choosing, titleVisibility: .visible) {
            ForEach(choices, id: \.id) { node in
                Button(node.shownName) { onSelect(node.id) }
            }
            Button(Copy.Graph.whichPageCancel, role: .cancel) {}
        } message: {
            Text(Copy.Graph.whichPageMessage)
        }
    }
}
