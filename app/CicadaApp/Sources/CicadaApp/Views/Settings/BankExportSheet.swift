import CicadaUI
import SwiftUI

/// What an export's password must be before the button works, pure (tested). The backend holds the same rule
/// (`sealed_export.clean_password`).
enum BankExport {
    static let minimum = 12

    /// Why this password can't be used yet, or nil. Nothing is said about an empty field.
    static func problem(_ password: String, again: String) -> String? {
        if password.isEmpty { return nil }
        if password.precomposedStringWithCanonicalMapping.unicodeScalars.count < minimum { return Copy.BankExport.tooShort(minimum) }
        return again.isEmpty || again == password ? nil : Copy.BankExport.different
    }

    static func ready(protected: Bool, _ password: String, again: String) -> Bool {
        !protected || (!password.isEmpty && password == again && problem(password, again: again) == nil)
    }

    static func fileName(_ bank: String, sealed: Bool) -> String { "cicada-\(bank).zip\(sealed ? ".age" : "")" }
}

/// Plain or password-protected (ruling 111d), with what the file holds said the same for both. The password lives in
/// this sheet's own state and goes when it closes.
struct BankExportSheet: View {
    let bank: MemoryBank
    let onCancel: () -> Void
    let onExport: (String?) -> Void
    @State private var protected = false
    @State private var password = ""
    @State private var again = ""

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.BankExport.title(bank.name)).font(CicadaTheme.headingFont)
            line(Copy.BankExport.contents)
            Toggle(Copy.BankExport.protect, isOn: $protected)
            if protected {
                SecureField(Copy.BankExport.password, text: $password).textFieldStyle(.roundedBorder)
                SecureField(Copy.BankExport.again, text: $again).textFieldStyle(.roundedBorder)
                if let problem = BankExport.problem(password, again: again) {
                    Text(problem).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
                }
                Text(Copy.BankExport.warning).font(CicadaTheme.bodyFont).fixedSize(horizontal: false, vertical: true)
                line(Copy.BankExport.opensWith)
            }
            HStack {
                Spacer()
                Button(Copy.cancelAction, role: .cancel, action: onCancel).keyboardShortcut(.cancelAction)
                Button(Copy.BankExport.export) { onExport(protected ? password : nil) }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!BankExport.ready(protected: protected, password, again: again))
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(420))
    }

    private func line(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.bodyFont)
            .foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}
