import CryptoKit
import Foundation

/// G268 — an offline licence key: a small JSON payload and an Ed25519 signature over its exact bytes, made with the
/// licence key whose private half lives only in the owner's keychain (`scripts/release/licence.py`) and whose public
/// half `bundle.sh` stamps into Info.plist (`CicadaLicencePublicKey`, the raw 32 bytes in base64), the same shape as
/// the updater's `UpdateVerifier`. Checking a key needs no account and no network: nothing is sent anywhere.
///
/// Text form: `CICADA1-<payload>.<signature>`, both base64url without padding. The payload holds no email or name,
/// only what the check needs: `{"v":1,"id":"<order id>","ed":"<edition>","iat":"yyyy-MM-dd","upd":"yyyy-MM-dd"}`,
/// where `upd` (optional) is the last day of updates the key covers; without it the key covers every version.
struct LicenceKey: Equatable, Sendable {
    static let prefix = "CICADA1-"

    let id: String
    let edition: String
    let issued: String
    let updatesUntil: String?
    /// The key as the person pasted it, whitespace removed: what the keychain keeps.
    let text: String

    enum Failure: Error, Equatable {
        case noPublicKey
        case malformed
        case badSignature
    }

    private struct Payload: Decodable {
        let v: Int
        let id: String
        let ed: String?
        let iat: String
        let upd: String?
    }

    /// Parses and verifies `raw`. Whitespace and line breaks anywhere in it are ignored, so a key that wrapped in an
    /// email still reads.
    static func verify(_ raw: String, publicKeyBase64: String?) throws -> LicenceKey {
        let key = try publicKey(base64: publicKeyBase64)
        let text = raw.filter { !$0.isWhitespace }
        guard text.hasPrefix(prefix) else { throw Failure.malformed }
        let parts = text.dropFirst(prefix.count).split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 2, let payload = base64URL(parts[0]), let signature = base64URL(parts[1]),
              signature.count == 64 else { throw Failure.malformed }
        guard key.isValidSignature(signature, for: payload) else { throw Failure.badSignature }
        guard let body = try? JSONDecoder().decode(Payload.self, from: payload), body.v == 1,
              !body.id.isEmpty, isDay(body.iat), body.upd.map(isDay) ?? true else { throw Failure.malformed }
        return LicenceKey(id: body.id, edition: body.ed ?? "personal", issued: body.iat, updatesUntil: body.upd,
                          text: text)
    }

    /// Whether this key covers a build made on `buildDate` (`yyyy-MM-dd`). A build with no date, or a key with no
    /// last day of updates, is covered.
    func covers(buildDate: String?) -> Bool {
        guard let updatesUntil, let buildDate, Self.isDay(buildDate) else { return true }
        return buildDate <= updatesUntil
    }

    static func publicKey(base64: String?) throws -> Curve25519.Signing.PublicKey {
        guard let raw = base64?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty,
              let data = Data(base64Encoded: raw), data.count == 32,
              let key = try? Curve25519.Signing.PublicKey(rawRepresentation: data) else { throw Failure.noPublicKey }
        return key
    }

    /// `yyyy-MM-dd`, which also orders correctly as a string.
    static func isDay(_ s: String) -> Bool {
        s.range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil
    }

    private static func base64URL<S: StringProtocol>(_ s: S) -> Data? {
        var b64 = s.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        guard !b64.contains("=") else { return nil }
        b64 += String(repeating: "=", count: (4 - b64.count % 4) % 4)
        return Data(base64Encoded: b64)
    }
}
