import Foundation
import Security

/// G182 — who signed an app, as Apple vouches for it. The Ed25519 key says an update came from Cicada's release
/// workflow; this says it came from the same Apple developer team as the copy that is running, so a stolen release key
/// is not enough on its own.
///
/// The team is read from the running app's own signature, never from a setting or the manifest: nothing to keep in
/// step, and nothing a download can change.
enum AppleTeam {
    /// What the running app's signature says about it.
    enum Signer: Equatable, Sendable {
        /// Signed by this Apple team: every update must be too.
        case team(String)
        /// Signed by no Apple team (ad hoc or self-signed: a build made without a Developer ID). It has no team to
        /// hold an update to; the Ed25519 signature still decides.
        case noTeam
        /// The signature could not be read. Never read as `noTeam`: that would open the door this check closes.
        case unreadable
    }

    /// Ten capital letters and digits: the only thing that may enter a requirement's text.
    static func isTeamID(_ raw: String) -> Bool {
        raw.utf8.count == 10 && raw.utf8.allSatisfy { (48...57).contains($0) || (65...90).contains($0) }
    }

    /// A Developer ID Application signature of `team`: Apple's root, the Developer ID intermediate, the Developer ID
    /// leaf, the team. The same requirement `codesign` writes into a Developer ID app. nil for a malformed team.
    static func requirement(team: String) -> String? {
        guard isTeamID(team) else { return nil }
        return "anchor apple generic and certificate 1[field.1.2.840.113635.100.6.2.6] exists "
            + "and certificate leaf[field.1.2.840.113635.100.6.1.13] exists and certificate leaf[subject.OU] = \"\(team)\""
    }

    /// This process's own signer.
    static func running() -> Signer {
        var code: SecCode?
        guard SecCodeCopySelf([], &code) == errSecSuccess, let code else { return .unreadable }
        var staticCode: SecStaticCode?
        guard SecCodeCopyStaticCode(code, [], &staticCode) == errSecSuccess, let staticCode else { return .unreadable }
        return signer(of: staticCode)
    }

    static func signer(ofAppAt url: URL) -> Signer {
        var code: SecStaticCode?
        guard SecStaticCodeCreateWithPath(url as CFURL, [], &code) == errSecSuccess, let code else { return .unreadable }
        return signer(of: code)
    }

    private static func signer(of code: SecStaticCode) -> Signer {
        var info: CFDictionary?
        guard SecCodeCopySigningInformation(code, SecCSFlags(rawValue: kSecCSSigningInformation), &info) == errSecSuccess,
              let facts = info as? [String: Any] else { return .unreadable }
        guard let team = facts[kSecCodeInfoTeamIdentifier as String] else { return .noTeam }
        guard let team = team as? String, isTeamID(team) else { return .unreadable }
        return .team(team)
    }

    /// Whether `app` carries a Developer ID signature of `team`. Asks about the signature itself, not every file it
    /// seals (`codesign --verify --strict --deep` does that when an update is staged), so it is quick enough for launch.
    static func signed(_ app: URL, by team: String) -> Bool {
        guard let text = requirement(team: team) else { return false }
        var requirement: SecRequirement?
        guard SecRequirementCreateWithString(text as CFString, [], &requirement) == errSecSuccess, let requirement else {
            return false
        }
        var code: SecStaticCode?
        guard SecStaticCodeCreateWithPath(app as CFURL, [], &code) == errSecSuccess, let code else { return false }
        return SecStaticCodeCheckValidity(code, SecCSFlags(rawValue: kSecCSBasicValidateOnly), requirement) == errSecSuccess
    }
}
