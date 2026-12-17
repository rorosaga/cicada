// cicada-enclave: keeps one small secret behind a key that never leaves this Mac's Secure Enclave (G281, ruling 111d).
//
//   cicada-enclave available        exit 0 when this Mac has a Secure Enclave, 6 when it has none
//   cicada-enclave make < secret    a new Enclave key, and the secret locked by it: one JSON line on stdout
//   cicada-enclave open < json      the secret, on stdout
//
// Nothing here is a design of its own: Apple's CryptoKit makes the key and its HPKE (RFC 9180, DHKEM P-256,
// HKDF-SHA256, AES-256-GCM) locks the secret. `key` is CryptoKit's own `dataRepresentation`, which only this chip can
// use. No keychain is read or written and no prompt is ever raised: the key asks for no person, and it opens from the
// first unlock after a restart on, also while the screen is locked (`AfterFirstUnlock`), so a read at night works.
//
// What it does not do: any program in this account on this Mac can run it, or use the same JSON itself.
// The secret travels by pipe only, never as an argument, and nothing is logged.
import CryptoKit
import Foundation
import Security

let suite = HPKE.Ciphersuite.P256_SHA256_AES_GCM_256
let info = Data("cicada/enclave/v1".utf8)

struct Locked: Codable {
    var v: Int
    var key: Data
    var enc: Data
    var sealed: Data
}

func stop(_ code: Int32, _ word: String) -> Never {
    FileHandle.standardError.write(Data((word + "\n").utf8))
    exit(code)
}

func input() -> Data {
    let data = FileHandle.standardInput.readDataToEndOfFile()
    guard !data.isEmpty, data.count <= 64 * 1024 else { stop(5, "input") }
    return data
}

guard CommandLine.arguments.count == 2 else { stop(2, "usage") }
guard SecureEnclave.isAvailable else { stop(6, "no-enclave") }

switch CommandLine.arguments[1] {
case "available":
    exit(0)
case "make":
    let secret = input()
    do {
        guard let access = SecAccessControlCreateWithFlags(
            nil, kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly, .privateKeyUsage, nil) else { stop(4, "make") }
        let key = try SecureEnclave.P256.KeyAgreement.PrivateKey(accessControl: access)
        var sender = try HPKE.Sender(recipientKey: key.publicKey, ciphersuite: suite, info: info)
        let sealed = try sender.seal(secret)
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        FileHandle.standardOutput.write(try encoder.encode(
            Locked(v: 1, key: key.dataRepresentation, enc: sender.encapsulatedKey, sealed: sealed)))
    } catch { stop(4, "make") }
case "open":
    guard let locked = try? JSONDecoder().decode(Locked.self, from: input()), locked.v == 1 else { stop(5, "input") }
    do {
        let key = try SecureEnclave.P256.KeyAgreement.PrivateKey(dataRepresentation: locked.key)
        var recipient = try HPKE.Recipient(privateKey: key, ciphersuite: suite, info: info, encapsulatedKey: locked.enc)
        FileHandle.standardOutput.write(try recipient.open(locked.sealed))
    } catch { stop(4, "open") }
default:
    stop(2, "usage")
}
