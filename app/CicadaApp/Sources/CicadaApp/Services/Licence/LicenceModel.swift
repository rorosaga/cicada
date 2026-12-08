import Foundation
import Observation

/// G268 — the licence card's state: the key in the keychain checked against this build, and the trial's first day,
/// set the first time a licensing build looks. Off (no public key in Info.plist), it reads and writes nothing.
@MainActor @Observable
final class LicenceModel {
    static let trialStartedKey = "cicada.licence.trialStarted"

    private(set) var status: LicenceStatus = .off
    /// Why the last pasted key was refused; nil once a key is accepted or the field changes.
    var entryError: LicenceKey.Failure?

    let config: LicenceConfig
    private let store: LicenceKeyStore
    private let defaults: UserDefaults
    private let now: () -> Date

    init(config: LicenceConfig = .current(), store: LicenceKeyStore = KeychainLicenceStore(),
         defaults: UserDefaults = .standard, now: @escaping () -> Date = Date.init) {
        self.config = config
        self.store = store
        self.defaults = defaults
        self.now = now
        refresh()
    }

    func refresh() {
        guard config.enabled else { status = .off; return }
        if defaults.object(forKey: Self.trialStartedKey) == nil { defaults.set(now(), forKey: Self.trialStartedKey) }
        // A stored key that no longer verifies (another build's public key) reads as no key, and stays in the
        // keychain untouched: the right build will read it again.
        let key = store.read().flatMap { try? LicenceKey.verify($0, publicKeyBase64: config.publicKeyBase64) }
        status = .evaluate(enabled: true, key: key, trialStarted: defaults.object(forKey: Self.trialStartedKey) as? Date,
                           now: now(), buildDate: config.buildDate, trialDays: config.trialDays)
    }

    /// Verifies and keeps `text`. Returns whether it was accepted.
    @discardableResult
    func enter(_ text: String) -> Bool {
        do {
            let key = try LicenceKey.verify(text, publicKeyBase64: config.publicKeyBase64)
            try store.write(key.text)
            entryError = nil
            refresh()
            return true
        } catch let failure as LicenceKey.Failure {
            entryError = failure
        } catch {
            entryError = .malformed
        }
        return false
    }

    func remove() {
        store.remove()
        refresh()
    }
}
