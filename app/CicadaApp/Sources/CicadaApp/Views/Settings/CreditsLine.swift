import SwiftUI
import CicadaUI

/// G268 — the sponsors who agreed to be named in the app, read once from the app's own bundle
/// (`Resources/credits/sponsors.txt`, the file `scripts/sponsors.py` writes the README's section from). Never fetched.
enum SponsorCredits {
    static let names: [String] = {
        guard let url = Bundle.cicadaResources.cicadaResource("sponsors", ext: "txt", in: "credits"),
              let text = try? String(contentsOf: url, encoding: .utf8) else { return [] }
        return parse(text)
    }()

    /// `<github-name> <places>` a line; `api/tests/test_sponsors.py` holds the format, so a line this can't read is skipped.
    static func parse(_ text: String) -> [String] {
        text.split(whereSeparator: \.isNewline).compactMap { line in
            let words = line.split(separator: " ")
            guard let name = words.first, !name.hasPrefix("#"), words.dropFirst().contains("app") else { return nil }
            return String(name)
        }
    }
}

/// The Credits line under the version in Settings → General. Draws nothing when there is nobody to name.
struct CreditsLine: View {
    let names: [String]

    var body: some View {
        if !names.isEmpty {
            Text(Copy.credits(names))
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textTertiary)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .settingsRow(.credits)
        }
    }
}
