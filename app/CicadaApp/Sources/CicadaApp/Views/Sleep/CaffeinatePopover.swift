import SwiftUI

/// Caffeinate's door (G243, ROR-161; owner 2026-11-30: "a coffee mug icon button that opens the feature's settings").
/// A mug: plain when off, filled when on (the selected fill, never the accent — DR-5), with an amber dot when Sleep
/// cannot be kept awake as things stand. Drawn only where it applies: a machine that never sleeps has no button.
/// It reads `CaffeinateModel.shared`, so it needs no wiring — the Sleep page's run bar and the home machine's chip
/// in the Devices row place the same button.
struct CaffeinateButton: View {
    var model: CaffeinateModel = .shared
    @State private var presented = false

    var body: some View {
        Group {
            if let status = model.status, status.applies {
                IconButton(systemName: status.on ? "mug.fill" : "mug",
                           help: Copy.caffeinateLabel(on: status.on, words: status.words),
                           isOn: status.on) { presented = true }
                    .overlay(alignment: .topTrailing) {
                        if status.on && status.warns {
                            Circle().fill(CicadaTheme.warning)
                                .frame(width: CicadaTheme.scaled(6), height: CicadaTheme.scaled(6))
                                .padding(CicadaTheme.scaled(4))
                                .accessibilityHidden(true)
                        }
                    }
                    .accessibilityHint(Copy.caffeinateHint)
                    .popover(isPresented: $presented, arrowEdge: .bottom) { CaffeinatePopover(model: model) }
            }
        }
        .task { await model.load() }
        .onChange(of: presented) { _, open in if !open { Task { await model.load() } } }
    }
}

/// The feature's settings: one switch, one status line in the backend's own words, and what it does. No fold, no
/// sheet (DR-81); a warning is one quiet line, never a banner.
struct CaffeinatePopover: View {
    var model: CaffeinateModel = .shared

    var body: some View {
        let status = model.status ?? CaffeinateStatus()
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Image(systemName: status.on ? "mug.fill" : "mug")
                    .font(CicadaTheme.font(size: 13))
                    .foregroundStyle(status.on ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
                Text(Copy.caffeinate)
                    .font(CicadaTheme.font(size: 13, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                Spacer(minLength: CicadaTheme.spacingMD)
                Toggle(Copy.caffeinateSwitch, isOn: Binding(
                    get: { status.on },
                    set: { on in Task { await model.set(on) } }))
                    .labelsHidden()
                    .toggleStyle(.switch)
                    .controlSize(.small)
                    .disabled(model.writing)
                    .accessibilityLabel(Copy.caffeinateSwitch)
            }
            if status.on, !status.words.isEmpty {
                Text(status.words)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(status.warns ? CicadaTheme.warning : CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(status.on ? status.lines : [], id: \.self) { line in
                Text(line)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Text(model.writeFailed ? Copy.caffeinateWriteFailed : "\(Copy.caffeinateCaption) \(Copy.caffeinateLidNote)")
                .font(CicadaTheme.captionFont)
                .foregroundStyle(model.writeFailed ? CicadaTheme.danger : CicadaTheme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(CicadaTheme.spacingLG)
        .frame(width: 320, alignment: .leading)
        .background(CicadaTheme.surface)
        .task { await model.load() }
    }
}
