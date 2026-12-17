import Foundation
import Observation
import CicadaUI

/// G282 — `GET /backup`: where the memory is backed up, the last good backup, the versions kept and any restore.
struct BackupState: Decodable, Equatable, Sendable {
    struct Candidate: Decodable, Equatable, Sendable, Identifiable {
        let id: String
        let name: String
    }

    struct Version: Decodable, Equatable, Sendable, Identifiable {
        let stamp: String
        let at: String?
        let files: Int?
        var id: String { stamp }
    }

    struct Bank: Decodable, Equatable, Sendable {
        let id: String
        let name: String
        let versions: [Version]
    }

    struct Restore: Decodable, Equatable, Sendable, Identifiable {
        let id: String
        let bank: String
        let version: String
        let state: String
        var memory: String?
        var problem: String?
    }

    /// `home` (this computer holds the memory) or `backup` (this computer keeps the versions).
    let mode: String
    let on: Bool
    var device: String?
    var deviceName: String?
    var candidates: [Candidate]?
    var banks: [Bank]?
    var lastGood: String?
    var problem: String?
    var nowAsked: String?
    var restores: [Restore]?
}

@MainActor
@Observable
final class BackupModel {
    var state: BackupState?
    var busy = false
    var error: String?

    /// Shown only where the memory lives: a backup computer says what it keeps through `cicada backup status`.
    var shown: Bool { state?.mode == "home" }

    /// A failed read keeps what the card last showed.
    func refresh() async {
        if let fresh = try? await APIClient.shared.fetchBackup() { state = fresh }
    }

    func choose(_ device: String?) async {
        await act { self.state = try await APIClient.shared.setBackupPlace(device) }
    }

    func now() async {
        await act { self.state = try await APIClient.shared.backupNow() }
    }

    func restore(bank: String, version: String) async {
        await act {
            _ = try await APIClient.shared.restoreBackup(bank: bank, version: version)
            await self.refresh()
        }
    }

    func dismiss(_ id: String) async {
        await act {
            try await APIClient.shared.dismissBackupRestore(id)
            await self.refresh()
        }
    }

    private func act(_ body: @escaping () async throws -> Void) async {
        busy = true
        error = nil
        defer { busy = false }
        do { try await body() } catch { self.error = Copy.Backup.failed }
    }

    /// The versions of the memory open now, newest first: matched by its server id, or by name from an older backend.
    nonisolated static func versions(_ state: BackupState?, bankId: String?, bankName: String?) -> (String, [BackupState.Version])? {
        guard let banks = state?.banks else { return nil }
        let bank = banks.first { $0.id == bankId } ?? banks.first { $0.name == bankName }
        guard let bank else { return nil }
        return (bank.id, bank.versions)
    }

    /// "today 05:02", "yesterday 05:02", "12 Dec 05:02": the stamp in this Mac's own time.
    nonisolated static func when(_ stamp: String, now: Date = Date()) -> String {
        let parser = DateFormatter()
        parser.locale = Locale(identifier: "en_US_POSIX")
        parser.timeZone = TimeZone(identifier: "UTC")
        parser.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
        guard let date = parser.date(from: stamp) else { return stamp }
        let time = date.formatted(date: .omitted, time: .shortened)
        let calendar = Calendar.current
        if calendar.isDate(date, inSameDayAs: now) { return "today \(time)" }
        if let y = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(date, inSameDayAs: y) {
            return "yesterday \(time)"
        }
        return date.formatted(.dateTime.day().month(.abbreviated)) + " " + time
    }

    /// The ISO time the backend reports, as `when` shows it.
    nonisolated static func when(iso: String, now: Date = Date()) -> String {
        let f = ISO8601DateFormatter()
        guard let date = f.date(from: iso) else { return iso }
        let parser = DateFormatter()
        parser.locale = Locale(identifier: "en_US_POSIX")
        parser.timeZone = TimeZone(identifier: "UTC")
        parser.dateFormat = "yyyyMMdd'T'HHmmss'Z'"
        return when(parser.string(from: date), now: now)
    }
}
