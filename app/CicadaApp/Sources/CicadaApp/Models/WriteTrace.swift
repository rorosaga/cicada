import Foundation
import CicadaUI

/// G118 slice 3, the app half: which turn made an agent write a belief or a page change (`write_trace` on the
/// server, `TraceModel` on the wire). Carried by `Claim.trace` and `EntityHistoryEntry.trace`; nil when the write
/// named no tool call (Sleep's, the person's, or an agent's from before traces existed), and then nothing is drawn.
///
/// `episode`/`start`/`end` span the words that began the turn, in the agent session's captured conversation; the
/// server sends them only when the line there is a person's (`asked`) or a script's (`agent`) turn. Ids, enums and
/// offsets: the words themselves are read in the Reader, never carried here.
struct WriteTrace: Codable, Hashable {
    enum Status: String, Codable, Hashable {
        /// The person began the turn.
        case asked
        /// A script or another agent began it.
        case agent
        /// Nothing asked: the agent wrote while working on its own (a background task's notice).
        case unasked
        /// The call is recorded, but the session's conversation has not been captured yet.
        case pending
        /// A status a newer backend sends that this app does not know: drawn as nothing.
        case unknown
    }

    let status: Status
    let call: String
    let tool: String?
    let by: String?
    let episode: String?
    let start: Int?
    let end: Int?
    /// Ruling 106: who began an `agent` turn, by name ("another Claude Code session", "a script", "an unknown
    /// agent"); nil from an older backend, and then the mark says "An unknown agent asked".
    let asker: String?

    init(status: Status, call: String = "", tool: String? = nil, by: String? = nil,
         episode: String? = nil, start: Int? = nil, end: Int? = nil, asker: String? = nil) {
        self.status = status
        self.call = call
        self.tool = tool
        self.by = by
        self.episode = episode
        self.start = start
        self.end = end
        self.asker = asker
    }

    enum CodingKeys: String, CodingKey { case status, call, tool, by, episode, start, end, asker }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let raw = (try? c.decodeIfPresent(String.self, forKey: .status)) ?? nil
        status = raw.flatMap(Status.init(rawValue:)) ?? .unknown
        call = (try? c.decodeIfPresent(String.self, forKey: .call)) ?? nil ?? ""
        tool = (try? c.decodeIfPresent(String.self, forKey: .tool)) ?? nil
        by = (try? c.decodeIfPresent(String.self, forKey: .by)) ?? nil
        episode = (try? c.decodeIfPresent(String.self, forKey: .episode)) ?? nil
        start = (try? c.decodeIfPresent(Int.self, forKey: .start)) ?? nil
        end = (try? c.decodeIfPresent(Int.self, forKey: .end)) ?? nil
        asker = (try? c.decodeIfPresent(String.self, forKey: .asker)) ?? nil
    }

    /// The person's own words that began the turn, when the server found them: only an `asked` trace opens, since a
    /// script's or another agent's words are never the person's.
    var personSpan: (episode: String, start: Int, end: Int)? {
        guard status == .asked, let episode, !episode.isEmpty, let start, let end, end > start, start >= 0 else {
            return nil
        }
        return (episode, start, end)
    }
}

/// The quiet mark's words and where its click goes (one rule for the belief row and the History row).
enum TraceWords {
    /// The mark's text, or nil when nothing is drawn (no trace, or a status this app does not know).
    static func label(_ trace: WriteTrace?) -> String? {
        switch trace?.status {
        case .asked: Copy.WriteTrace.asked
        case .agent: trace?.by == "headless" ? Copy.WriteTrace.script : Copy.WriteTrace.agent(asker(trace))
        case .unasked: Copy.WriteTrace.unasked
        case .pending: Copy.WriteTrace.pending
        case .unknown, nil: nil
        }
    }

    static func help(_ trace: WriteTrace) -> String {
        switch trace.status {
        case .asked: trace.personSpan == nil ? Copy.WriteTrace.askedNoWordsHelp : Copy.WriteTrace.askedHelp
        case .agent: Copy.WriteTrace.agentHelp(asker(trace))
        case .unasked: Copy.WriteTrace.unaskedHelp
        case .pending: Copy.WriteTrace.pendingHelp
        case .unknown: ""
        }
    }

    /// Who began an `agent` turn, at a sentence start: the server's words, "A script" for a headless one, else
    /// "An unknown agent" (ruling 106: never "another agent").
    static func asker(_ trace: WriteTrace?) -> String {
        if trace?.by == "headless" { return AgentName.cap("a script") }
        let words = (trace?.asker ?? "").trimmingCharacters(in: .whitespaces)
        return AgentName.cap(words.isEmpty ? AgentName.unknown : words)
    }

    /// Where a click opens: the Reader on the person's words, landed and washed as words they said.
    static func target(_ trace: WriteTrace?, subjectId: String?) -> ReaderTarget? {
        guard let span = trace?.personSpan else { return nil }
        let subject = subjectId.flatMap { $0.isEmpty ? nil : $0 }
        return ReaderTarget(episode: span.episode,
                            focus: .span(start: span.start, end: span.end, hash: nil, derived: false),
                            subjectId: subject)
    }

    /// DR-38: a History row whose mark opens the conversation does not also offer "Show in conversation".
    static func opensConversation(_ trace: WriteTrace?) -> Bool { trace?.personSpan != nil }
}
