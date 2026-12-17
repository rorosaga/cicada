import Foundation

/// G268 — where this copy of Cicada stands with its licence. Computed, never stored, from the build's Info.plist,
/// the key in the keychain and the day the trial began.
///
/// Nothing here locks, hides or blanks anything: what an ended trial or an uncovered build changes is the owner's
/// call, still open (G268). Today the states only choose what Settings → General says.
enum LicenceStatus: Equatable {
    /// This build carries no licence public key: licensing is not part of it, and Settings shows nothing.
    case off
    case trial(daysLeft: Int)
    case trialEnded
    case licensed(LicenceKey)
    /// A real key whose year of updates ended before this build was made.
    case notCovered(LicenceKey)

    /// The fallback when a licensing build names no length (`CicadaTrialDays`). A draft: the trial is the owner's call.
    static let trialDays = 30

    static func evaluate(enabled: Bool, key: LicenceKey?, trialStarted: Date?, now: Date, buildDate: String?,
                         trialDays: Int = trialDays) -> LicenceStatus {
        guard enabled else { return .off }
        if let key { return key.covers(buildDate: buildDate) ? .licensed(key) : .notCovered(key) }
        let elapsed = max(0, now.timeIntervalSince(trialStarted ?? now))
        let left = trialDays - Int(elapsed / 86_400)
        return left > 0 ? .trial(daysLeft: left) : .trialEnded
    }
}

/// What a build says about licensing, from the Info.plist `bundle.sh` writes. Only a build made with
/// `CICADA_LICENSING=1` and a committed public key has `CicadaLicencePublicKey`; every other build is `.off`.
struct LicenceConfig: Equatable {
    static let publicKeyInfoKey = "CicadaLicencePublicKey"
    static let buildDateInfoKey = "CicadaBuildDate"
    static let buyURLInfoKey = "CicadaBuyURL"
    static let trialDaysInfoKey = "CicadaTrialDays"

    let publicKeyBase64: String?
    let buildDate: String?
    let buyURL: URL?
    var trialDays: Int = LicenceStatus.trialDays

    var enabled: Bool { (try? LicenceKey.publicKey(base64: publicKeyBase64)) != nil }

    static func current(info: [String: Any]? = Bundle.main.infoDictionary) -> LicenceConfig {
        func value(_ key: String) -> String? {
            guard let s = (info?[key] as? String)?.trimmingCharacters(in: .whitespaces), !s.isEmpty else { return nil }
            return s
        }
        let buy = value(buyURLInfoKey).flatMap(URL.init(string:)).flatMap { $0.scheme == "https" ? $0 : nil }
        let days = value(trialDaysInfoKey).flatMap(Int.init).flatMap { $0 > 0 ? $0 : nil } ?? LicenceStatus.trialDays
        return LicenceConfig(publicKeyBase64: value(publicKeyInfoKey), buildDate: value(buildDateInfoKey), buyURL: buy,
                             trialDays: days)
    }
}
