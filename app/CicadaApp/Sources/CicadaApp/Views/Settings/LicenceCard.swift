import SwiftUI
import CicadaUI

/// G268 — Settings → General's licence card: the trial or the licence, a Buy link and a field for the key. Built
/// but unreleased: a build without `CicadaLicencePublicKey` (every build today) renders nothing, and the row has no
/// Settings search entry until the owner turns licensing on.
struct LicenceCard: View {
    @State private var model = LicenceModel()
    @State private var entering = false
    @State private var draft = ""
    @Environment(\.openURL) private var openURL

    var body: some View {
        if model.status != .off {
            SettingsGroupCard {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    HStack(alignment: .center, spacing: CicadaTheme.spacingSM) {
                        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                            Text(Copy.Licence.title).font(CicadaTheme.bodyFont)
                            Text(statusLine)
                                .font(CicadaTheme.captionFont)
                                .foregroundStyle(CicadaTheme.textSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer(minLength: CicadaTheme.spacingSM)
                        actions
                    }
                    if entering { entry }
                }
                .padding(CicadaTheme.spacingMD)
            }
        }
    }

    private var statusLine: String {
        switch model.status {
        case .off: ""
        case .trial(let days): Copy.Licence.trial(daysLeft: days)
        case .trialEnded: Copy.Licence.trialEnded
        case .licensed(let key): key.updatesUntil.map { Copy.Licence.licensed(until: $0) } ?? Copy.Licence.licensedForever
        case .notCovered(let key): Copy.Licence.notCovered(until: key.updatesUntil ?? "")
        }
    }

    private var licensed: Bool {
        if case .licensed = model.status { return true }
        return false
    }

    @ViewBuilder private var actions: some View {
        if licensed {
            TextButton(title: Copy.Licence.remove, help: Copy.Licence.removeHelp) { model.remove() }
        } else {
            if !entering {
                TextButton(title: Copy.Licence.enter, help: Copy.Licence.checkedHere) { entering = true }
            }
            if let url = model.config.buyURL {
                NeutralButton(title: Copy.Licence.buy, size: .compact, help: Copy.Licence.buyHelp) { openURL(url) }
            }
        }
    }

    private var entry: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
            HStack(spacing: CicadaTheme.spacingSM) {
                TextField(Copy.Licence.placeholder, text: $draft)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit(save)
                    .onChange(of: draft) { model.entryError = nil }
                NeutralButton(title: Copy.Licence.save, size: .compact,
                              isDisabled: draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty) { save() }
                TextButton(title: Copy.Licence.cancel) { entering = false; draft = "" }
            }
            Text(model.entryError.map(Copy.Licence.error) ?? Copy.Licence.checkedHere)
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textSecondary)
        }
    }

    private func save() {
        if model.enter(draft) {
            entering = false
            draft = ""
        }
    }
}
