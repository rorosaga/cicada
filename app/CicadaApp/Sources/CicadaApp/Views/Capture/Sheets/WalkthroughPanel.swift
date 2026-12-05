import AVKit
import AppKit
import SwiftUI
import CicadaUI


struct WalkthroughPanel: View {
    /// The vendors this panel may offer — supplied by the tile, never
    /// `WalkthroughVendor.allCases`.
    let vendors: [WalkthroughVendor]
    @Binding var vendor: WalkthroughVendor
    let onChooseFile: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Picker("Export from", selection: $vendor) {
                ForEach(vendors) { v in
                    Text(v.title).tag(v)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .accessibilityLabel("Choose which service to export from")

            Text(vendor.summary)
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textSecondary)

            Text(vendor.stepPath)
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textTertiary)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityLabel("Where to click in \(vendor.title): \(vendor.stepPath)")

            stage

            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                ForEach(Array(vendor.steps.enumerated()), id: \.offset) { index, step in
                    HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                        Text("\(index + 1)")
                            .font(CicadaTheme.font(size: 10, weight: .semibold).monospacedDigit())
                            .foregroundStyle(CicadaTheme.accent)
                            .frame(width: 14, alignment: .trailing)
                        Text(step)
                            .font(CicadaTheme.bodyFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }

            HStack(spacing: CicadaTheme.spacingMD) {
                Button {
                    NSWorkspace.shared.open(vendor.exportURL)
                } label: {
                    Label("Open \(vendor.title) export settings", systemImage: "arrow.up.forward.app")
                        .font(CicadaTheme.font(size: 12, weight: .semibold))
                }
                .buttonStyle(.borderedProminent)
                .accessibilityLabel("Open \(vendor.title) export settings in your browser")

                Button("Choose file…", action: onChooseFile)
                    .buttonStyle(.bordered)
                    .accessibilityLabel("Choose the exported file to import")
            }
        }
    }

    /// Reserved 16:9 area: the recording when it ships, a labelled placeholder
    /// until then. Sized by aspect ratio so the panel doesn't jump when a video
    /// is dropped in later.
    @ViewBuilder
    private var stage: some View {
        ZStack {
            CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                .fill(CicadaTheme.surfaceElevated)
            if let url = Self.videoURL(for: vendor) {
                LoopingVideo(url: url)
                    .clipShape(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            } else {
                VStack(spacing: CicadaTheme.spacingXS) {
                    Image(systemName: "play.rectangle")
                        .font(CicadaTheme.font(size: 22))
                        .foregroundStyle(CicadaTheme.textTertiary)
                    Text("Walkthrough video coming soon")
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
            }
        }
        .aspectRatio(16.0 / 9.0, contentMode: .fit)
        .frame(maxWidth: .infinity)
        .accessibilityLabel("\(vendor.title) export walkthrough")
    }

    static func videoURL(for vendor: WalkthroughVendor) -> URL? {
        // Same both-layouts rule as the marks (`Bundle.cicadaResource`): the
        // `Resources/` prefix this used to carry resolves only in the flat
        // SwiftPM bundle, never in the re-nested one a built Cicada.app ships.
        Bundle.cicadaResources.cicadaResource(vendor.videoName, ext: "mp4", in: "walkthroughs")
    }
}

/// Muted, looping, chrome-less player for a bundled walkthrough clip.
private struct LoopingVideo: NSViewRepresentable {
    let url: URL

    func makeNSView(context: Context) -> AVPlayerView {
        let item = AVPlayerItem(url: url)
        let queue = AVQueuePlayer(items: [item])
        queue.isMuted = true
        context.coordinator.looper = AVPlayerLooper(player: queue, templateItem: item)
        let view = AVPlayerView()
        view.controlsStyle = .none
        view.videoGravity = .resizeAspect
        view.player = queue
        queue.play()
        return view
    }

    func updateNSView(_ nsView: AVPlayerView, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator() }

    final class Coordinator {
        var looper: AVPlayerLooper?
    }
}
