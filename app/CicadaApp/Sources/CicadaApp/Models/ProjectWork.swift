import Foundation

/// `GET /projects/{id}/work` (ruling 119): a project's conversations and the person's own lines, newest first, with the
/// days they lit. The strip and the list both read this one answer, so a lit day never opens empty. Every field decodes
/// leniently (R-PP2).
struct ProjectWork: Decodable, Equatable, Sendable {
    var project: String
    var total: Int
    var conversations: Int
    /// Every day with anything in it and how much: the strip's squares.
    var days: [ProjectActivityDay]
    var rows: [ProjectWorkRow]
    /// The day the next page ends before; nil on the last page.
    var nextBefore: String?
    /// The sessions at work on it now, the newest prompt first. Claude Code and Codex only: they say when a turn ends.
    var working: [ProjectWorking]
    /// The newest conversation that can be reopened: where the person left off.
    var resume: ProjectWorkRow?
    var proposed: [ProjectConversationRow]
    var partial: Bool

    init(project: String, total: Int = 0, conversations: Int = 0, days: [ProjectActivityDay] = [],
         rows: [ProjectWorkRow] = [], nextBefore: String? = nil, working: [ProjectWorking] = [],
         resume: ProjectWorkRow? = nil,
         proposed: [ProjectConversationRow] = [], partial: Bool = false) {
        self.project = project
        self.total = total
        self.conversations = conversations
        self.days = days
        self.rows = rows
        self.nextBefore = nextBefore
        self.working = working
        self.resume = resume
        self.proposed = proposed
        self.partial = partial
    }

    enum CodingKeys: String, CodingKey {
        case project, total, conversations, days, rows, nextBefore, working, resume, proposed, partial
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        project = c.lenient(.project, "")
        total = c.lenient(.total, 0)
        conversations = c.lenient(.conversations, 0)
        days = c.lenient(.days, [])
        rows = c.lenient(.rows, [])
        nextBefore = c.lenient(.nextBefore)
        working = c.lenient(.working, [])
        resume = c.lenient(.resume)
        proposed = c.lenient(.proposed, [])
        partial = c.lenient(.partial, false)
    }
}

/// A session at work now (ruling 119): its app and when its last prompt came in, never the prompt. Its conversation is
/// there once a first reply was kept.
struct ProjectWorking: Decodable, Equatable, Sendable {
    var app: String
    var since: String
    var conversation: ProjectConversation?

    enum CodingKeys: String, CodingKey { case app, since, conversation }

    init(app: String, since: String, conversation: ProjectConversation? = nil) {
        self.app = app
        self.since = since
        self.conversation = conversation
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        app = c.lenient(.app, "")
        since = c.lenient(.since, "")
        conversation = c.lenient(.conversation)
    }

    /// Itself as a line of Work, on top. Today's own line of the same conversation gives it its words and its id, so the
    /// list shows it once and the keyboard's place holds when the turn ends; else the conversation's name, else its app's.
    func row(today: String, among rows: [ProjectWorkRow]) -> ProjectWorkRow {
        var out = rows.first { $0.day == today && $0.kind == "conversation" && !$0.folds && conversation != nil
            && $0.conversation?.episodeId == conversation?.episodeId }
            ?? ProjectWorkRow(id: "working:\(conversation?.episodeId ?? since)", day: today, text: conversation?.title ?? "",
                              conversation: conversation)
        out.kind = "working"
        out.app = app
        out.at = since
        return out
    }
}

/// A goal set, moved or reached in a conversation: the app words it, so the days read in the viewer's language.
struct ProjectWorkGoal: Decodable, Equatable, Sendable {
    var name: String
    var status: String
    var target: String?
    var was: String?

    enum CodingKeys: String, CodingKey { case name, status, target, was }

    init(name: String, status: String = "planned", target: String? = nil, was: String? = nil) {
        self.name = name
        self.status = status
        self.target = target
        self.was = was
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = c.lenient(.name, "")
        status = c.lenient(.status, "planned")
        target = c.lenient(.target)
        was = c.lenient(.was)
    }
}

struct ProjectWorkRow: Decodable, Equatable, Identifiable, Sendable {
    var id: String
    /// `conversation`, `line` (the person's own) or `happening` (told on another day than it happened).
    var kind: String
    var day: String
    var at: String?
    /// When Cicada kept it: what "new since you last looked" is measured by.
    var kept: String?
    var text: String
    /// Whose words `text` is: `sleep`, `person`, or `title` while the conversation is unread.
    var said: String
    var app: String?
    var chat: String?
    /// How many conversations this row folds.
    var conversations: Int
    var lines: Int
    var minutes: Int
    var conversation: ProjectConversation?
    var claimId: String?
    var goal: ProjectWorkGoal?
    /// `done` or `dropped`: the person's answer about something under way, whose line `text` is.
    var settled: String?
    var why: [String]
    var manual: Bool
    var by: String?
    var reason: String?

    var isPersons: Bool { said == "person" }
    var folds: Bool { conversations > 1 }

    init(id: String, kind: String = "conversation", day: String, at: String? = nil, kept: String? = nil, text: String,
         said: String = "sleep", app: String? = nil, chat: String? = nil, conversations: Int = 1, lines: Int = 1,
         minutes: Int = 0, conversation: ProjectConversation? = nil, claimId: String? = nil,
         goal: ProjectWorkGoal? = nil, settled: String? = nil) {
        self.id = id
        self.kind = kind
        self.day = day
        self.at = at
        self.kept = kept
        self.text = text
        self.said = said
        self.app = app
        self.chat = chat
        self.conversations = conversations
        self.lines = lines
        self.minutes = minutes
        self.conversation = conversation
        self.claimId = claimId
        self.goal = goal
        self.settled = settled
        why = []
        manual = false
        by = nil
        reason = nil
    }

    enum CodingKeys: String, CodingKey {
        case id, kind, day, at, kept, text, said, app, chat, conversations, lines, minutes, conversation, claimId, goal
        case settled, why, manual, by, reason
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.lenient(.id, "")
        kind = c.lenient(.kind, "conversation")
        day = c.lenient(.day, "")
        at = c.lenient(.at)
        kept = c.lenient(.kept)
        text = c.lenient(.text, "")
        said = c.lenient(.said, "title")
        app = c.lenient(.app)
        chat = c.lenient(.chat)
        conversations = c.lenient(.conversations, 0)
        lines = c.lenient(.lines, 1)
        minutes = c.lenient(.minutes, 0)
        conversation = c.lenient(.conversation)
        claimId = c.lenient(.claimId)
        goal = c.lenient(.goal)
        settled = c.lenient(.settled)
        why = c.lenient(.why, [])
        manual = c.lenient(.manual, false)
        by = c.lenient(.by)
        reason = c.lenient(.reason)
    }
}

/// The Work rows under their days, in the order they came.
struct ProjectWorkDay: Equatable, Identifiable {
    let day: String
    var rows: [ProjectWorkRow]
    var id: String { day }

    static func group(_ rows: [ProjectWorkRow]) -> [ProjectWorkDay] {
        var out: [ProjectWorkDay] = []
        for row in rows {
            if out.last?.day == row.day { out[out.count - 1].rows.append(row) } else { out.append(.init(day: row.day, rows: [row])) }
        }
        return out
    }

    /// Whole days until at least `count` rows are there, never more than half as many again: Now's share of the list.
    static func first(_ count: Int, of rows: [ProjectWorkRow]) -> [ProjectWorkRow] {
        guard rows.count > count else { return rows }
        let day = rows[count - 1].day
        let end = rows[count...].prefix { $0.day == day }.count
        return Array(rows.prefix(end > count / 2 ? count : count + end))
    }
}
