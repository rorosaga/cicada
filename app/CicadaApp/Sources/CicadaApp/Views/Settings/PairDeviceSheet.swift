import CoreImage
import CoreImage.CIFilterBuiltins
import SwiftUI
import CicadaUI

/// G212 — *Pair a device*: a one-time code from `POST /devices/pairing`, drawn here as a QR (CoreImage, correction
/// level H with the pixel bookworm's head in the middle, ruling 51g; inside a ring — never a shadow, DR-9) beside the code itself for typing (DR-19: it is copied, so mono), a
/// countdown, and a poll every 2 s until the other device redeems it (`POST /pair` on that device). Paired closes the
/// sheet; expired offers a new code; closing while it waits cancels the code (`DELETE /devices/pairing/{id}`). The
/// master token's alone — a server's client never shows the button (`DevicesPageModel.canManage`).
///
/// The address in the QR is the backend's to fill (owner 2026-10-22: this machine's Tailscale name for the backend
/// port, when the backend can tell it); the app sends none. `POST /pair` is served on the backend's own port, which
/// binds 127.0.0.1 (G181) — the G135 listener's public address does not serve it, so the app never guesses one. With an
/// address the sheet says it and "Scan with Cicada on your phone"; without one, one line says which address to type.
struct PairDeviceSheet: View {
    /// The paired device's id when a device redeemed the code, nil when the sheet closed without one.
    var onClose: (_ pairedDeviceId: String?) -> Void

    @State private var created: PairingCreated?
    /// Ruling 111c: asked once per sheet, not again when the kind changes.
    @State private var confirmed = false
    /// #432: Phone (the default) mints a capture-only token; Computer a full device token.
    @State private var kind: PairingKind = .capture
    @State private var state = "waiting"
    @State private var problem: String?
    /// G132 ruling 51f, owner D4: the first add-device click asks for Local Network here, before any code is made.
    @State private var step = LocalNetworkStep.due()

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            Text(Copy.DevicesPage.pairTitle).font(CicadaTheme.titleFont).foregroundStyle(CicadaTheme.textPrimary)
            if step {
                LocalNetworkStepBody(onCancel: { onClose(nil) }) {
                    step = false
                    Task { await start() }
                }
            } else {
                pairing
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(480))
        .background(CicadaTheme.background)
        .task { if !step { await start() } }
        .task(id: created?.pairing.id) { await poll() }
    }

    @ViewBuilder private var pairing: some View {
        Picker(Copy.DevicesPage.kindLabel, selection: $kind) {
            Text(Copy.DevicesPage.kindPhone).tag(PairingKind.capture)
            Text(Copy.DevicesPage.kindComputer).tag(PairingKind.full)
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .fixedSize()
        .onChange(of: kind) { _, _ in Task { await restart() } }
        if let created {
            HStack(alignment: .center, spacing: CicadaTheme.spacingXL) {
                PairingQRImage(payload: PairingPayload.json(created.qr))
                    .frame(width: CicadaTheme.scaled(168), height: CicadaTheme.scaled(168))
                    .padding(CicadaTheme.spacingSM)
                    .background(CicadaTheme.shape(CicadaTheme.cornerRadius).fill(CicadaTheme.qrGround))
                    .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
                    .opacity(state == "waiting" ? 1 : 0.3)
                    .accessibilityLabel(Copy.DevicesPage.pairTitle)
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    Text(created.code)
                        .font(CicadaTheme.font(size: 28, weight: .semibold).monospacedDigit())
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .textSelection(.enabled)
                    // The QR carries this machine's tailnet address when the backend could tell it (the agent-API
                    // worker's change); then the address is said and scanning is enough. Else one line says
                    // which address to type.
                    if let url = created.qr.url {
                        Text(url)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .textSelection(.enabled)
                    } else if created.reach?.shownServeCommand == nil {
                        Text(Copy.DevicesPage.noAddress)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    if state == "waiting", let expires = created.pairing.expiresAt.flatMap(ISODate.parse) {
                        Text(Copy.DevicesPage.expires(expires))
                            .font(CicadaTheme.captionFont.monospacedDigit())
                            .foregroundStyle(CicadaTheme.textTertiary)
                    }
                    if state == "expired" {
                        Text(Copy.DevicesPage.expired)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                        NeutralButton(title: Copy.DevicesPage.newCode, size: .compact) { Task { await start() } }
                    }
                }
            }
            if created.qr.url != nil {
                Text(Copy.DevicesPage.pairScan)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
            } else if let command = created.reach?.shownServeCommand {
                // #432: the tailnet-only serve of the backend port the person would run (Cicada never runs it).
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    Text(Copy.DevicesPage.serveLead)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                    CommandBox(command: command)
                }
            }
        } else if problem == nil {
            ProgressView().controlSize(.small)
        }
        if kind == .capture {
            Text(Copy.DevicesPage.phoneCan)
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        if let problem {
            Text(problem).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
                .fixedSize(horizontal: false, vertical: true)
        }
        HStack {
            Spacer()
            TextButton(title: Copy.DevicesPage.cancel) { close() }
        }
    }

    private func start() async {
        if !confirmed {
            confirmed = await AppLock.shared.confirm(Copy.AppLock.pairReason)
            guard confirmed else { return close() }
        }
        problem = nil
        state = "waiting"
        do {
            created = try await APIClient.shared.createPairing(url: nil, kind: kind)
        } catch {
            let answer = ConnectionModelText.detail(error)
            problem = answer?.code == 409 ? Copy.DevicesPage.tooMany : (answer?.text ?? error.localizedDescription)
        }
    }

    /// The kind changed: the waiting code is cancelled and a new one made for the chosen kind.
    private func restart() async {
        if state == "waiting", let id = created?.pairing.id { try? await APIClient.shared.cancelPairing(id) }
        created = nil
        await start()
    }

    private func poll() async {
        guard let id = created?.pairing.id else { return }
        while !Task.isCancelled, state == "waiting" {
            try? await Task.sleep(for: .seconds(2))
            guard !Task.isCancelled, let answer = try? await APIClient.shared.pairingState(id) else { continue }
            state = answer.pairing.state
            if state == "paired" { onClose(answer.pairing.deviceId); return }
        }
    }

    private func close() {
        if state == "waiting", let id = created?.pairing.id {
            Task { try? await APIClient.shared.cancelPairing(id) }
        }
        onClose(nil)
    }
}

/// The QR's payload and address rule, pure (tested).
enum PairingPayload {
    /// Compact JSON `{"v":1,"url":…,"code":…,"home":…}` with sorted keys, so the same code always draws the same QR.
    static func json(_ qr: PairingQR) -> String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        return (try? encoder.encode(qr)).flatMap { String(data: $0, encoding: .utf8) } ?? qr.code
    }

    /// The backend's address rule (https, or http to loopback only); anything else is no address.
    static func address(_ raw: String?) -> String? {
        guard let raw, let url = URL(string: raw), let host = url.host else { return nil }
        if url.scheme == "https" { return raw.hasSuffix("/") ? String(raw.dropLast()) : raw }
        if url.scheme == "http", ["127.0.0.1", "localhost", "::1"].contains(host) { return raw }
        return nil
    }
}

/// A QR drawn on this Mac with CoreImage, no service sees the code. Ruling 51g (owner 2026-12-04: "i want our qr code
/// to have the cicada bookworm head pixelated version in the middle of the qr"): error correction H, the pixel
/// bookworm's head (`bookworm-small`, frame 0, the menu bar's own sprite) on a white square in the middle. H recovers
/// 30% of the symbol; the square covers under 10% of it, finder patterns untouched, and `PairingQRTests` decodes every
/// drawn code with Vision, at the sheet's size and smaller.
struct PairingQRImage: View {
    let payload: String

    var body: some View {
        if let image = Self.image(payload) {
            Image(nsImage: image).interpolation(.none).resizable().scaledToFit()
        } else {
            Image(systemName: "qrcode").resizable().scaledToFit().foregroundStyle(CicadaTheme.textTertiary)
        }
    }

    static func image(_ payload: String) -> NSImage? {
        guard let cg = PairingQRArt.render(payload, head: PairingQRArt.head()) else { return nil }
        return NSImage(cgImage: cg, size: NSSize(width: cg.width, height: cg.height))
    }
}

/// The pairing QR's pixels, pure (tested): CoreImage's modules at level H, then the head in the middle.
enum PairingQRArt {
    /// Pixels per module. Whole pixels so every module and every sprite pixel stays square.
    static let modulePixels = 8
    /// The middle square's side as a share of the symbol's side (quiet zone excluded): under 10% of its area.
    static let headShare = 0.30

    /// The pixel bookworm's head: frame 0 of the menu bar's sprite sheet (18 × 18).
    static func head(in bundle: Bundle = .cicadaResources) -> CGImage? {
        SpriteSheets.sheet(named: "bookworm-small", in: bundle)?.frameImage(0)
    }

    /// The symbol's module matrix at level H, true for dark, with CoreImage's quiet zone around it.
    static func modules(_ payload: String) -> [[Bool]]? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(payload.utf8)
        filter.correctionLevel = "H"
        guard let output = filter.outputImage else { return nil }
        let context = CIContext(options: [.useSoftwareRenderer: true])
        guard let cg = context.createCGImage(output, from: output.extent) else { return nil }
        let w = cg.width, h = cg.height
        var bytes = [UInt8](repeating: 0, count: w * h)
        guard let gray = CGContext(data: &bytes, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w,
                                   space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)
        else { return nil }
        gray.interpolationQuality = .none
        gray.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
        // Row 0 of `bytes` is the image's top row (a bitmap context's memory runs top-down).
        return (0..<h).map { y in (0..<w).map { x in bytes[y * w + x] < 128 } }
    }

    /// The finished code: modules, a white square of whole modules in the middle (centred), the head in it.
    static func render(_ payload: String, head: CGImage?) -> CGImage? {
        guard let grid = modules(payload) else { return nil }
        let n = grid.count, px = modulePixels, side = n * px
        guard let ctx = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        ctx.interpolationQuality = .none
        ctx.setFillColor(CGColor(gray: 1, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: side, height: side))
        ctx.setFillColor(CGColor(gray: 0, alpha: 1))
        for (row, line) in grid.enumerated() {
            for (col, dark) in line.enumerated() where dark {
                // CoreGraphics counts y from the bottom.
                ctx.fill(CGRect(x: col * px, y: (n - 1 - row) * px, width: px, height: px))
            }
        }
        guard let head else { return ctx.makeImage() }
        let clear = clearModules(symbolModules: n - 2 * quietModules(grid))
        let origin = (n - clear) / 2
        let box = CGRect(x: origin * px, y: origin * px, width: clear * px, height: clear * px)
        ctx.setFillColor(CGColor(gray: 1, alpha: 1))
        ctx.fill(box)
        // The head at a whole multiple of its own pixels, as large as fits inside the square with a module's margin.
        let room = (clear - 2) * px
        let scale = max(1, room / max(head.width, head.height))
        let w = head.width * scale, h = head.height * scale
        ctx.draw(head, in: CGRect(x: Int(box.midX) - w / 2, y: Int(box.midY) - h / 2, width: w, height: h))
        return ctx.makeImage()
    }

    /// How many whole modules the middle square spans: at least 7, of the symbol's parity so it centres exactly.
    static func clearModules(symbolModules: Int) -> Int {
        var clear = max(7, Int((Double(symbolModules) * headShare).rounded()))
        if clear % 2 != symbolModules % 2 { clear += 1 }
        return clear
    }

    /// CoreImage's quiet zone, in modules: the light rows above the first dark module.
    static func quietModules(_ grid: [[Bool]]) -> Int {
        grid.firstIndex(where: { $0.contains(true) }) ?? 0
    }
}
