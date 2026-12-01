import Foundation

/// G155 — Apple Mail, read by the APP through Mail's own AppleScript and parsed by the backend (the `~/Library` rail:
/// Mail's files are never opened — no Full Disk Access, no path under `~/Library/Mail`). `osascript` is Cicada's child, so
/// the one Automation prompt names Cicada (`NSAppleEventsUsageDescription` in `bundle.sh`) and appears only when the
/// person turns the reader on. Read-only: every script only reads properties.
///
/// Three scripts, each an `on run argv` so no account, mailbox or id is ever part of the script text:
/// 1. the accounts (id, name, addresses, mailbox paths) — what the picker lists;
/// 2. one mailbox's HEADERS in a window (`date received` newer than N seconds): id, sender, subject, time, junk, flag and
///    the header block. The window is bounded twice: a cap on how many (over it the script answers only the count and the
///    reader narrows the window), and a timeout on the whole run;
/// 3. the words of the kept messages of one mailbox, by Mail's id.
///
/// Bodies are fetched only for messages the backend kept (`mail_importance`), so a newsletter's words never leave Mail.
///
/// Tests never run a script: `AppleScriptMailStore` takes the runner as its seam.
enum AppleMailReader {
    /// ASCII Unit, Record and Group Separators — never typed into a header or a body.
    static let unitSeparator = "\u{1F}"
    static let fieldSeparator = "\u{1E}"
    static let recordSeparator = "\u{1D}"

    static let overMark = "cicada-over"
    static let totalMark = "cicada-total"
    static let changedMark = "cicada-changed"

    /// Mail's slow on a big mailbox; the whole run is bounded.
    static let timeout: TimeInterval = 150
    static let accountsTimeout: TimeInterval = 60

    static let accountsScript = """
    set FS to (ASCII character 30)
    set RS to (ASCII character 29)
    set US to (ASCII character 31)
    set outList to {}
    tell application "Mail"
        repeat with acc in accounts
            try
                if enabled of acc is true then
                    set accId to id of acc as string
                    set accName to name of acc as string
                    set addrText to ""
                    try
                        set addrList to email addresses of acc
                        set AppleScript's text item delimiters to US
                        set addrText to addrList as string
                        set AppleScript's text item delimiters to ""
                    end try
                    set boxText to ""
                    try
                        set boxNames to {}
                        repeat with mb in mailboxes of acc
                            set mbName to name of mb as string
                            set end of boxNames to mbName
                            try
                                repeat with child in mailboxes of mb
                                    set end of boxNames to mbName & "/" & (name of child as string)
                                end repeat
                            end try
                        end repeat
                        set AppleScript's text item delimiters to US
                        set boxText to boxNames as string
                        set AppleScript's text item delimiters to ""
                    end try
                    set end of outList to accId & FS & accName & FS & addrText & FS & boxText
                end if
            end try
        end repeat
    end tell
    set AppleScript's text item delimiters to RS
    set out to outList as string
    set AppleScript's text item delimiters to ""
    return out
    """

    /// Arguments: account id, mailbox path, seconds back, cap. Every property is one bulk event over the same `whose`
    /// (the way `AppleNotesReader` does it); the ids are read again last and a mismatch (a message arrived or moved
    /// meanwhile) answers `changedMark` rather than risk one message's headers under another's id.
    static let headersScript = """
    on run argv
        set accId to item 1 of argv
        set mbPath to item 2 of argv
        set secondsBack to (item 3 of argv) as integer
        set capN to (item 4 of argv) as integer
        set FS to (ASCII character 30)
        set RS to (ASCII character 29)
        set cutoff to (current date) - secondsBack
        set outList to {}
        tell application "Mail"
            set acc to first account whose id is accId
            set mb to mailbox mbPath of acc
            set ids to id of (messages of mb whose date received > cutoff)
            set total to count of ids
            if total > capN then return "\(overMark)" & FS & (total as string)
            if total = 0 then return "\(totalMark)" & FS & "0"
            set senders to sender of (messages of mb whose date received > cutoff)
            set subjects to subject of (messages of mb whose date received > cutoff)
            set dates to date received of (messages of mb whose date received > cutoff)
            set junks to junk mail status of (messages of mb whose date received > cutoff)
            set flags to flagged status of (messages of mb whose date received > cutoff)
            set heads to all headers of (messages of mb whose date received > cutoff)
            set idsAfter to id of (messages of mb whose date received > cutoff)
            if idsAfter is not equal to ids then return "\(changedMark)" & FS & (total as string)
            repeat with i from 1 to total
                try
                    set end of outList to (item i of ids as string) & FS & (item i of senders as string) & FS & (item i of subjects as string) & FS & ((item i of dates) as «class isot» as string) & FS & (item i of junks as string) & FS & (item i of flags as string) & FS & (item i of heads as string)
                end try
            end repeat
        end tell
        set end of outList to "\(totalMark)" & FS & (total as string)
        set AppleScript's text item delimiters to RS
        set out to outList as string
        set AppleScript's text item delimiters to ""
        return out
    end run
    """

    /// Arguments: account id, mailbox path, Mail ids joined by commas. Each body is read on its own, in its own `try`.
    static let bodiesScript = """
    on run argv
        set accId to item 1 of argv
        set mbPath to item 2 of argv
        set idText to item 3 of argv
        set FS to (ASCII character 30)
        set RS to (ASCII character 29)
        set outList to {}
        set AppleScript's text item delimiters to ","
        set wanted to text items of idText
        set AppleScript's text item delimiters to ""
        tell application "Mail"
            set acc to first account whose id is accId
            set mb to mailbox mbPath of acc
            repeat with wantedId in wanted
                try
                    set msg to first message of mb whose id is (wantedId as integer)
                    set txt to content of msg as string
                    if (count of txt) > \(bodyCap) then set txt to text 1 thru \(bodyCap) of txt
                    set end of outList to (wantedId as string) & FS & txt
                end try
            end repeat
        end tell
        set AppleScript's text item delimiters to RS
        set out to outList as string
        set AppleScript's text item delimiters to ""
        return out
    end run
    """

    /// The most of one message's words that is read; the backend cuts quoted text and caps each turn again.
    static let bodyCap = 20_000

    // MARK: Parsing

    /// `accountsScript`'s output. A record with no id or name is dropped.
    static func parseAccounts(_ raw: String) -> [MailAccountInfo] {
        raw.components(separatedBy: recordSeparator).compactMap { record in
            let fields = record.components(separatedBy: fieldSeparator)
            guard fields.count >= 3 else { return nil }
            let id = fields[0].trimmingCharacters(in: .whitespacesAndNewlines)
            let name = fields[1].trimmingCharacters(in: .whitespacesAndNewlines)
            guard !id.isEmpty, !name.isEmpty else { return nil }
            let addresses = fields[2].components(separatedBy: unitSeparator)
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { $0.contains("@") }
            let boxes = fields.count > 3
                ? fields[3].components(separatedBy: unitSeparator)
                    .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
                : []
            return MailAccountInfo(id: id, name: name, addresses: addresses, mailboxes: boxes)
        }
    }

    /// `headersScript`'s output: the records, and whether the mailbox held more than the cap or changed under the read.
    static func parseHeaders(_ raw: String) -> MailHeadersRead {
        var out = MailHeadersRead()
        for record in raw.components(separatedBy: recordSeparator) where !record.isEmpty {
            let fields = record.components(separatedBy: fieldSeparator)
            if fields.count == 2, fields[0] == overMark {
                out.over = true
                out.total = Int(fields[1]) ?? 0
                return out
            }
            if fields.count == 2, fields[0] == changedMark {
                out.changed = true
                out.total = Int(fields[1]) ?? 0
                return out
            }
            if fields.count == 2, fields[0] == totalMark {
                out.total = Int(fields[1]) ?? out.records.count
                continue
            }
            guard fields.count == 7 else { continue }
            let id = fields[0].trimmingCharacters(in: .whitespacesAndNewlines)
            guard !id.isEmpty else { continue }
            out.records.append(MailHeaderRecord(
                mailId: id, sender: fields[1], subject: fields[2],
                localISO: fields[3].trimmingCharacters(in: .whitespacesAndNewlines),
                junk: fields[4].trimmingCharacters(in: .whitespacesAndNewlines) == "true",
                flagged: fields[5].trimmingCharacters(in: .whitespacesAndNewlines) == "true",
                allHeaders: fields[6]))
        }
        return out
    }

    /// `bodiesScript`'s output, by Mail id.
    static func parseBodies(_ raw: String) -> [String: String] {
        var out: [String: String] = [:]
        for record in raw.components(separatedBy: recordSeparator) where !record.isEmpty {
            let parts = record.components(separatedBy: fieldSeparator)
            guard parts.count >= 2 else { continue }
            let id = parts[0].trimmingCharacters(in: .whitespacesAndNewlines)
            if !id.isEmpty { out[id] = parts.dropFirst().joined(separator: fieldSeparator) }
        }
        return out
    }

    // MARK: Running

    struct Output: Equatable, Sendable {
        let status: Int32
        let stdout: String
        let stderr: String
        let timedOut: Bool
    }

    typealias Runner = @Sendable (_ arguments: [String], _ timeout: TimeInterval) async -> Output

    /// `/usr/bin/osascript` as a child `Process` (never a shell), through `ChildProcess`.
    static let runOsascript: Runner = { arguments, timeout in
        let out = await ChildProcess.run(URL(fileURLWithPath: "/usr/bin/osascript"), arguments: arguments, timeout: timeout)
        return Output(status: out.status, stdout: out.stdout, stderr: out.stderr, timedOut: out.timedOut)
    }

    /// The arguments of one run: the script, then its `argv` (`osascript -e <script> -- args`).
    static func arguments(script: String, _ args: [String] = []) -> [String] {
        ["-e", script] + args
    }

    /// Pure, so the mapping is tested without a real `osascript`. -1743 is `errAEEventNotPermitted`: the person said
    /// Don't Allow (or turned Cicada off under Automation).
    static func outcome(_ output: Output) -> Result<String, MailReadError> {
        if output.timedOut { return .failure(.timedOut) }
        guard output.status == 0 else {
            return .failure(output.stderr.contains("-1743") ? .notAllowed : .failed)
        }
        var text = output.stdout
        if text.hasSuffix("\n") { text.removeLast() }
        return .success(text)
    }
}

/// The real store: Mail's AppleScript through `osascript`.
struct AppleScriptMailStore: MailStore {
    let run: AppleMailReader.Runner

    init(run: @escaping AppleMailReader.Runner = AppleMailReader.runOsascript) { self.run = run }

    func accounts() async throws -> [MailAccountInfo] {
        let text = try AppleMailReader.outcome(await run(AppleMailReader.arguments(script: AppleMailReader.accountsScript),
                                                         AppleMailReader.accountsTimeout)).get()
        return AppleMailReader.parseAccounts(text)
    }

    func headers(account: MailAccountInfo, mailbox: String, secondsBack: Int, cap: Int) async throws -> MailHeadersRead {
        let args = AppleMailReader.arguments(script: AppleMailReader.headersScript,
                                             [account.id, mailbox, String(secondsBack), String(cap)])
        return AppleMailReader.parseHeaders(try AppleMailReader.outcome(await run(args, AppleMailReader.timeout)).get())
    }

    func bodies(account: MailAccountInfo, mailbox: String, ids: [String]) async throws -> [String: String] {
        let args = AppleMailReader.arguments(script: AppleMailReader.bodiesScript,
                                             [account.id, mailbox, ids.joined(separator: ",")])
        return AppleMailReader.parseBodies(try AppleMailReader.outcome(await run(args, AppleMailReader.timeout)).get())
    }
}

/// Pure pieces of shaping what Mail answered for the wire.
enum MailMapper {
    /// The few headers the backend's importance rule reads; every other header stays in Mail.
    static let wireHeaders = ["list-id", "list-unsubscribe", "list-post", "precedence", "auto-submitted"]

    /// The mailboxes worth reading, by what they are called in the languages Mail is used in: the inbox, the sent mail, an
    /// archive, and Gmail's Important folder (read for its marks only). `[Gmail]/All Mail` is never read: every message in
    /// it is already in the inbox or an archive. nil is a mailbox that is never read (junk, trash, drafts, outbox, notes and every other folder).
    static func classify(_ path: String) -> MailboxKind? {
        let leaf = (path.split(separator: "/").last.map(String.init) ?? path)
            .trimmingCharacters(in: .whitespaces).lowercased()
        if ["inbox", "bandeja de entrada", "posteingang", "boîte de réception", "boite de reception"].contains(leaf) { return .inbox }
        if leaf.hasPrefix("sent") || leaf.contains("enviado") || leaf.contains("gesendet") || leaf.contains("envoy") {
            return leaf.contains("draft") ? nil : .sent
        }
        if leaf == "important", path.lowercased().hasPrefix("[gmail]/") || path.lowercased().hasPrefix("[google mail]/") {
            return .important
        }
        if ["archive", "archivo", "archiv", "archives"].contains(leaf) { return .other }
        return nil
    }

    /// The mailboxes of an account to read, inbox and sent first.
    static func readable(_ account: MailAccountInfo) -> [(path: String, kind: MailboxKind)] {
        let picked = account.mailboxes.compactMap { path in classify(path).map { (path: path, kind: $0) } }
        let order: [MailboxKind] = [.sent, .inbox, .other, .important]
        return picked.sorted { (order.firstIndex(of: $0.kind) ?? 9) < (order.firstIndex(of: $1.kind) ?? 9) }
    }

    /// A header block with its folded lines joined; each name's first value, names lower-cased.
    static func unfold(_ block: String) -> [String: String] {
        var out: [String: String] = [:]
        var name: String?
        var value = ""
        func flush() {
            if let name, out[name] == nil { out[name] = value.trimmingCharacters(in: .whitespaces) }
        }
        for rawLine in block.replacingOccurrences(of: "\r\n", with: "\n").replacingOccurrences(of: "\r", with: "\n")
            .components(separatedBy: "\n") {
            if rawLine.isEmpty { break }                       // the blank line that ends a header block
            if rawLine.first == " " || rawLine.first == "\t" {
                value += " " + rawLine.trimmingCharacters(in: .whitespaces)
                continue
            }
            flush()
            guard let colon = rawLine.firstIndex(of: ":") else { name = nil; value = ""; continue }
            name = rawLine[..<colon].trimmingCharacters(in: .whitespaces).lowercased()
            value = String(rawLine[rawLine.index(after: colon)...])
        }
        flush()
        return out
    }

    /// `2026-11-20T09:00:00` (Mail's local time) → ISO-8601 with this Mac's offset at that moment; nil when it does not parse.
    static func iso(local: String, timeZone: TimeZone = .current) -> String? {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = timeZone
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        guard let date = f.date(from: local) else { return nil }
        return CalendarEventMapper.iso(date, timeZone: timeZone)
    }

    /// A Message-ID with its brackets off and case folded: how Gmail's Important folder and the other folders are matched.
    static func normalisedId(_ raw: String) -> String {
        raw.trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "<>")).lowercased()
    }

    static func messageId(of record: MailHeaderRecord) -> String? {
        let id = normalisedId(unfold(record.allHeaders)["message-id"] ?? "")
        return id.isEmpty ? nil : id
    }

    static func key(account: String, mailbox: String, mailId: String) -> String { "\(account)|\(mailbox)|\(mailId)" }

    /// One header record as the headers pass sends it; nil when it carries no usable time.
    static func wire(_ record: MailHeaderRecord, account: MailAccountInfo, mailbox: String, kind: MailboxKind,
                     timeZone: TimeZone = .current) -> MailWireMessage? {
        guard let date = iso(local: record.localISO, timeZone: timeZone) else { return nil }
        let all = unfold(record.allHeaders)
        let kept = all.filter { wireHeaders.contains($0.key) }
        return MailWireMessage(
            key: key(account: account.id, mailbox: mailbox, mailId: record.mailId), account: account.name,
            mailboxKind: kind.rawValue, messageId: all["message-id"] ?? "", inReplyTo: all["in-reply-to"] ?? "",
            references: all["references"] ?? "", sender: record.sender,
            to: all["to"].map { [$0] } ?? [], cc: all["cc"].map { [$0] } ?? [], subject: record.subject, date: date,
            junk: record.junk, flagged: record.flagged, headers: kept, body: nil)
    }

    /// Sent mail first: a thread he answered is known before the replies that depend on it are decided.
    static func ordered(_ messages: [MailWireMessage]) -> [MailWireMessage] {
        messages.enumerated().sorted { a, b in
            let ra = a.element.mailboxKind == MailboxKind.sent.rawValue ? 0 : 1
            let rb = b.element.mailboxKind == MailboxKind.sent.rawValue ? 0 : 1
            return ra != rb ? ra < rb : a.offset < b.offset
        }.map(\.element)
    }

    static func chunks<T>(_ items: [T], size: Int) -> [[T]] {
        guard size > 0, !items.isEmpty else { return [] }
        return stride(from: 0, to: items.count, by: size).map { Array(items[$0..<min($0 + size, items.count)]) }
    }

    /// The first read looks back this far; a later one starts where the last one began (with an hour's overlap).
    static let firstWindowDays = 14
    static let longestWindowDays = 30
    static let overlapSeconds = 3600

    static func secondsBack(since: Date?, now: Date) -> Int {
        let longest = longestWindowDays * 86_400
        guard let since else { return firstWindowDays * 86_400 }
        let back = Int(now.timeIntervalSince(since)) + overlapSeconds
        return min(max(back, overlapSeconds), longest)
    }
}
