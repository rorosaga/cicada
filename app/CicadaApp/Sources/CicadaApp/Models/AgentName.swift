import Foundation

/// Which agent it was, by name: the one helper every surface reads (ruling 106, owner 2026-12-08), the app's half of
/// `api/services/agent_name.py`.
///
/// Owner 2026-12-08: "when you respond or any agent uses cicada to reference smth about another agent/s it would be
/// good to call them by the name, claude, chatgpt, gemini, etc." So wherever the app tells the person about a past
/// conversation or a write that came from an agent, it names the harness or app it came from ("Claude Code (Opus)",
/// "Codex", "ChatGPT"), never "an agent"; when the record does not say which, it says so: "an unknown agent". The
/// person stays "You"; Cicada's own agent stays "Cicada". Generic copy about what an agent *can* do is not this.
///
/// Not the rail "copy never names a provider as doing a job": that one is about Cicada's own UI claiming a provider
/// does Cicada's work; this names where a conversation happened or who wrote a line. Nothing is guessed: a name the
/// record does not hold is never filled in. The harness→name map is `OriginIconography.label(for:)`, the one the
/// app's marks use. Pure; `AgentNameTests`.
enum AgentName {
    /// The words for an agent whose harness the record does not name.
    static let unknown = "an unknown agent"

    /// Ids that name no agent: stamped when nothing better was known, or a placeholder a caller passed on.
    static let nameless: Set<String> = ["", "unknown", "agent", "an agent", "an unknown agent", "mcp", "other",
                                        "none", "null"]

    /// The harness's own name (`claude-code` → "Claude Code"), or nil when the id names no agent. A value that is
    /// already a name (it has a capital or a space: "Claude Code", "ChatGPT") is kept as sent.
    static func label(_ harness: String?) -> String? {
        let h = (harness ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let lower = h.lowercased()
        if nameless.contains(lower) { return nil }
        if lower == "cicada" || lower == "sleep" { return "Cicada" }   // Cicada's own agent stays Cicada
        if h != lower || h.contains(" ") { return h }
        return OriginIconography.label(for: h)
    }

    /// Whether the id names an agent.
    static func known(_ harness: String?) -> Bool { label(harness) != nil }

    /// A model id in the few words a person uses for it, the backend's rule: `claude-opus-5-5` → "Opus",
    /// `gpt-5.5-codex` → "GPT-5.5", `o3` → "o3", `gemini-2.5-pro` → "Gemini 2.5 Pro". An id of another line reads as
    /// its own bare id; nil for nothing.
    static func modelShort(_ model: String?) -> String? {
        let trimmed = (model ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let bare = (trimmed.split(separator: "/").last.map(String.init) ?? "").lowercased()
        guard !bare.isEmpty else { return nil }
        let words = Set(bare.split { !("a"..."z").contains($0) }.map(String.init))
        if let tier = ["opus", "sonnet", "haiku", "fable"].first(where: words.contains) {
            return tier.prefix(1).uppercased() + tier.dropFirst()
        }
        if let g = groups(#"^gpt-?(\d+(?:\.\d+)?)"#, bare), let v = g[0] { return "GPT-\(v)" }
        if let g = groups(#"^(o\d)(?:$|[-_])"#, bare), let v = g[0] { return v }
        if let g = groups(#"^gemini-?(\d+(?:\.\d+)?)?-?(pro|flash|ultra|nano)?"#, bare), g[0] != nil || g[1] != nil {
            let tier = g[1].map { $0.prefix(1).uppercased() + $0.dropFirst() }
            return ["Gemini", g[0], tier].compactMap { $0 }.joined(separator: " ")
        }
        return bare
    }

    /// "Claude Code (Opus)", "Codex", "ChatGPT"… or `unknown`. A model rides only beside a named harness: an unknown
    /// harness with a known model is still an unknown agent, since the model does not say where it ran.
    static func name(harness: String?, model: String? = nil) -> String {
        guard let lab = label(harness) else { return unknown }
        guard var short = modelShort(model) else { return lab }
        let head = (lab.split(separator: " ").first.map(String.init) ?? lab).lowercased()
        if short.lowercased().hasPrefix(head + " ") { short = String(short.dropFirst(head.count + 1)) }   // Gemini (2.5 Pro)
        return lab.lowercased().contains(short.lowercased()) ? lab : "\(lab) (\(short))"
    }

    /// A source's `added_by` by name: a harness or app the app knows ("claude-code" → "Claude Code"), else nil. Older
    /// records may hold a model id there ("gpt-5.4-mini"), which does not say which agent it was, so only an id the
    /// app has a mark or a label for is named.
    static func addedByLabel(_ raw: String?) -> String? {
        let id = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let listed = ["cicada", "sleep"].contains(id.lowercased()) || OriginIconography.allKnownOrigins.contains(id) || OriginIconography.logoName(for: id) != nil
            || OriginIconography.appBundleId(for: id) != nil
        return listed ? label(id) : nil
    }

    /// Sentence start: "an unknown agent" → "An unknown agent", "another Claude Code session" → "Another…"; a name
    /// keeps its own case ("claude.ai").
    static func cap(_ text: String) -> String {
        let first = text.split(separator: " ", maxSplits: 1).first.map(String.init) ?? ""
        guard ["a", "an", "another"].contains(first) else { return text }
        return text.prefix(1).uppercased() + text.dropFirst()
    }

    /// "Claude Code's", "an unknown agent's".
    static func possessive(_ text: String) -> String {
        text.hasSuffix("s") && !text.hasSuffix(")") ? "\(text)'" : "\(text)'s"
    }

    /// The capture groups of `pattern`'s first match at the start of `text`, or nil for no match.
    private static func groups(_ pattern: String, _ text: String) -> [String?]? {
        guard let re = try? NSRegularExpression(pattern: pattern),
              let m = re.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) else { return nil }
        return (1..<m.numberOfRanges).map { i in Range(m.range(at: i), in: text).map { String(text[$0]) } }
    }
}
