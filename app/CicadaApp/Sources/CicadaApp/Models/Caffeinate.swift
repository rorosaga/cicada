import Foundation

/// `GET /sleep/caffeinate` (G243, ROR-161): whether the machine that runs Sleep is kept awake for Sleep, in one state
/// and one line of plain words. The words are the backend's and are shown as sent. The switch itself is `keepAwake`
/// on `/sleep/run-options`.
struct CaffeinateStatus: Decodable, Equatable {
    var on: Bool
    /// off | ready | holding | on_battery | waits_power | cooling | not_needed | unavailable. One this build does not
    /// know reads as `ready`: the words still say what is happening.
    var state: String
    /// `warn` only when Sleep cannot be kept awake as things stand.
    var level: String
    var words: String
    var until: String?
    var lines: [String]
    /// With the lid closed and an external display, the display sleeps while it holds (`keepAwakeScreenOff`). On by
    /// default; an older server has no such field.
    var screenOff: Bool

    init(on: Bool = false, state: String = "off", level: String = "ok", words: String = "", until: String? = nil,
         lines: [String] = [], screenOff: Bool = true) {
        self.on = on; self.state = state; self.level = level; self.words = words; self.until = until; self.lines = lines
        self.screenOff = screenOff
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        on = ((try? c.decodeIfPresent(Bool.self, forKey: .on)) ?? nil) ?? false
        state = ((try? c.decodeIfPresent(String.self, forKey: .state)) ?? nil) ?? "off"
        level = ((try? c.decodeIfPresent(String.self, forKey: .level)) ?? nil) ?? "ok"
        words = ((try? c.decodeIfPresent(String.self, forKey: .words)) ?? nil) ?? ""
        until = (try? c.decodeIfPresent(String.self, forKey: .until)) ?? nil
        lines = ((try? c.decodeIfPresent([String].self, forKey: .lines)) ?? nil) ?? []
        screenOff = ((try? c.decodeIfPresent(Bool.self, forKey: .screenOff)) ?? nil) ?? true
    }

    enum CodingKeys: String, CodingKey { case on, state, level, words, until, lines, screenOff }

    var warns: Bool { level == "warn" }
    /// A machine that never sleeps by itself (a server) has nothing to switch: the button is not drawn.
    var applies: Bool { state != "not_needed" && state != "unavailable" }
}

/// The mug button and its popover read one status, so they never disagree. Not a Store domain: fetched when the
/// button appears and after the switch is written, kept in memory.
@MainActor
@Observable
final class CaffeinateModel {
    static let shared = CaffeinateModel()

    private(set) var status: CaffeinateStatus?
    private(set) var writing = false
    private(set) var writeFailed = false

    private let fetch: () async throws -> CaffeinateStatus
    private let write: (Bool) async throws -> Void
    private let writeScreenOff: (Bool) async throws -> Void

    init(fetch: @escaping () async throws -> CaffeinateStatus = { try await APIClient.shared.fetchCaffeinate() },
         write: @escaping (Bool) async throws -> Void = { on in
             _ = try await APIClient.shared.updateRunOptions(.keepAwake(on))
         },
         writeScreenOff: @escaping (Bool) async throws -> Void = { on in
             _ = try await APIClient.shared.updateRunOptions(.keepAwakeScreenOff(on))
         }) {
        self.fetch = fetch
        self.write = write
        self.writeScreenOff = writeScreenOff
    }

    func load() async {
        if let next = try? await fetch() { status = next }
    }

    /// Writes the switch, then reads the status again: the backend decides at once whether it holds.
    func set(_ on: Bool) async {
        await change({ $0?.on = on }) { try await self.write(on) }
    }

    /// The screen-off switch (lid closed, an external display): the same optimistic write.
    func setScreenOff(_ on: Bool) async {
        await change({ $0?.screenOff = on }) { try await self.writeScreenOff(on) }
    }

    private func change(_ apply: (inout CaffeinateStatus?) -> Void, _ send: () async throws -> Void) async {
        guard !writing else { return }
        writing = true; writeFailed = false
        defer { writing = false }
        let before = status
        apply(&status)                        // optimistic; rolled back below
        do {
            try await send()
            await load()
        } catch {
            status = before
            writeFailed = true
        }
    }
}
