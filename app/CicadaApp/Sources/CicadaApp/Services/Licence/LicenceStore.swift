import Foundation
import Security

/// G268 — where the person's licence key is kept. The rail "Credentials only in `~/.cicada/secrets.env` or the
/// keychain" puts it in the login keychain, as a generic password of Cicada's own; the backend never sees it.
protocol LicenceKeyStore {
    func read() -> String?
    func write(_ text: String) throws
    func remove()
}

struct KeychainLicenceStore: LicenceKeyStore {
    var service = "Cicada licence"
    var account = "licence-key"

    private var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
         kSecAttrAccount as String: account]
    }

    func read() -> String? {
        var q = query
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    func write(_ text: String) throws {
        let data = Data(text.utf8)
        let status = SecItemUpdate(query as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        if status == errSecItemNotFound {
            var add = query
            add[kSecValueData as String] = data
            add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
            let added = SecItemAdd(add as CFDictionary, nil)
            guard added == errSecSuccess else { throw NSError(domain: NSOSStatusErrorDomain, code: Int(added)) }
        } else if status != errSecSuccess {
            throw NSError(domain: NSOSStatusErrorDomain, code: Int(status))
        }
    }

    func remove() { SecItemDelete(query as CFDictionary) }
}

/// For tests and previews.
final class MemoryLicenceStore: LicenceKeyStore {
    private(set) var text: String?
    init(_ text: String? = nil) { self.text = text }
    func read() -> String? { text }
    func write(_ text: String) throws { self.text = text }
    func remove() { text = nil }
}
