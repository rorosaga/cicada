import SwiftUI
import CicadaUI

// G252 (owner 2026-11-30): "may run tests here" — on THIS computer's own detail only, off by default; turned on here
// and nowhere else (`GET`/`PUT /sync/jobs-allowed`, this server's own token). Off stops a running test at once. The
// line under it says the limits in words. Not a Store domain: read when the detail opens, kept here.
//
// DR-47 (meta type for the switch's label), DR-50 (its limits said in words), DR-71 (theme tokens only).

struct TestsAllowedSwitch: View {
    let machine: MachineStatus
    @State private var model = TestsAllowedModel()

    var body: some View {
        if machine.current, !machine.isPhone {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Toggle(Copy.Machines.testsAllowed, isOn: Binding(
                    get: { model.test?.on ?? false },
                    set: { on in Task { await model.set(on) } }))
                    .toggleStyle(.switch)
                    .controlSize(.small)
                    .font(CicadaTheme.metaFont)
                    .disabled(model.test == nil)
                    .help(Copy.Machines.testsAllowedHelp)
                if let test = model.test {
                    Text(Copy.Machines.testsAllowedLine(test))
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
                if let problem = model.problem {
                    Text(problem).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .task { await model.load() }
        }
    }
}
