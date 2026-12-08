import Foundation

/// G92, ruling 51h — how many people would want an off-Mac backup, asked with no server and no telemetry: the row opens
/// a new message to the release's own address (`ProblemReport.reportEmail`), and the person sends it or does not. Cicada
/// sends nothing and records nothing; the count is the mail that arrives under this subject.
enum BackupInterest {
    static let subject = "Cicada: off-Mac backup"
    static let body = "Tell me when Cicada can back up my memory off this Mac."

    /// `mailto:<address>?subject=…&body=…`; nil when the build carries no address (the row is then not drawn).
    static func mailURL(email: String?) -> URL? {
        guard let email else { return nil }
        var parts = URLComponents()
        parts.scheme = "mailto"
        parts.path = email
        parts.queryItems = [URLQueryItem(name: "subject", value: subject), URLQueryItem(name: "body", value: body)]
        return parts.url
    }
}
