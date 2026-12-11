import CoreImage
import ImageIO
import Vision
import XCTest
@testable import CicadaApp

/// Ruling 51g: the pairing QR at error correction H with the pixel bookworm's head in the middle still scans. Every code
/// here is drawn by the app's own renderer and read back by Vision (the camera's own decoder on Apple devices), at the
/// full size, at the size the sheet shows and smaller, blurred, and with the longest address a tailnet name gives.
final class PairingQRTests: XCTestCase {
    private let payloads = [
        #"{"code":"ABCD-EFGH","url":"https://cicada-mac.tail1a2b3c.ts.net","v":1}"#,
        #"{"code":"ABCD-EFGH","url":"https://cicada-server-2.a-rather-long-tailnet-name.ts.net","v":1}"#,
        #"{"code":"ABCD-EFGH","url":null,"v":1}"#,
        // G279: with the home's key, at the longest address.
        #"{"code":"ABCD-EFGH","home":"q7X0n4bT9sVbLw2Zr8Kp1Dm5Hc6Fy3Gj0Ue-Ao_Ni7M","url":"https://cicada-server-2.a-rather-long-tailnet-name.ts.net","v":1}"#,
    ]

    func testTheHeadIsTheMenuBarSprite() throws {
        let head = try XCTUnwrap(PairingQRArt.head())
        XCTAssertEqual(head.width, 18)
        XCTAssertEqual(head.height, 18)
    }

    func testTheCodeIsLevelHAndTheSquareStaysWellInsideWhatHRecovers() throws {
        for payload in payloads {
            let grid = try XCTUnwrap(PairingQRArt.modules(payload))
            let symbol = grid.count - 2 * PairingQRArt.quietModules(grid)
            let clear = PairingQRArt.clearModules(symbolModules: symbol)
            XCTAssertEqual((symbol - clear) % 2, 0, "the square centres on whole modules")
            let share = Double(clear * clear) / Double(symbol * symbol)
            XCTAssertLessThan(share, 0.12, "H recovers about 30%; the square must stay far below it")
            // The three finder patterns (7 modules plus a separator from each corner) are never covered.
            XCTAssertLessThan(clear, symbol - 2 * 8)
        }
    }

    func testEveryDrawnCodeDecodesWithVision() throws {
        let head = try XCTUnwrap(PairingQRArt.head())
        for payload in payloads {
            let image = try XCTUnwrap(PairingQRArt.render(payload, head: head))
            XCTAssertEqual(try decode(image), payload, "full size")
            for side in [336, 200, 160] {     // the sheet draws it 168 pt wide: 336 px on a Retina screen
                XCTAssertEqual(try decode(scaled(image, to: side)), payload, "\(side) px")
            }
            XCTAssertEqual(try decode(blurred(scaled(image, to: 336), radius: 1.2)), payload, "blurred")
        }
    }

    /// `CICADA_QR_DUMP=<dir>` writes each drawn code as a PNG, for a decode by another reader and a real scan.
    func testDumpForAnOutsideDecoder() throws {
        let env = ProcessInfo.processInfo.environment
        guard let dir = env["CICADA_QR_DUMP"] else { return }
        // `CICADA_QR_PAYLOAD`: a real pairing's payload, e.g. from a scratch backend's `POST /devices/pairing`.
        let chosen = env["CICADA_QR_PAYLOAD"].map { [$0] } ?? payloads
        for (i, payload) in chosen.enumerated() {
            let image = try XCTUnwrap(PairingQRArt.render(payload, head: PairingQRArt.head()))
            let url = URL(fileURLWithPath: dir).appendingPathComponent("pairing-qr-\(i).png")
            let dest = try XCTUnwrap(CGImageDestinationCreateWithURL(url as CFURL, "public.png" as CFString, 1, nil))
            CGImageDestinationAddImage(dest, image, nil)
            XCTAssertTrue(CGImageDestinationFinalize(dest))
        }
    }

    func testTheHeadIsActuallyDrawnInTheMiddle() throws {
        let image = try XCTUnwrap(PairingQRArt.render(payloads[0], head: PairingQRArt.head()))
        let plain = try XCTUnwrap(PairingQRArt.render(payloads[0], head: nil))
        XCTAssertNotEqual(pixel(image, image.width / 2, image.height / 2), pixel(plain, plain.width / 2, plain.height / 2),
                          "the middle of the code shows the head, not modules")
        // The head is green somewhere in the middle (the sprite's body colour), never only black and white.
        let middle = (image.width / 2 - 40)...(image.width / 2 + 40)
        let coloured = middle.contains { x in
            let rgb = pixel(image, x, image.height / 2)
            return rgb[1] > rgb[0] + 30 && rgb[1] > rgb[2] + 30
        }
        XCTAssertTrue(coloured)
    }

    // MARK: - helpers

    private func decode(_ image: CGImage) throws -> String? {
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
        return request.results?.first?.payloadStringValue
    }

    private func scaled(_ image: CGImage, to side: Int) -> CGImage {
        let ctx = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0,
                            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        ctx.interpolationQuality = .high
        ctx.draw(image, in: CGRect(x: 0, y: 0, width: side, height: side))
        return ctx.makeImage()!
    }

    private func blurred(_ image: CGImage, radius: Double) -> CGImage {
        let input = CIImage(cgImage: image)
        let output = input.clampedToExtent().applyingGaussianBlur(sigma: radius).cropped(to: input.extent)
        return CIContext(options: [.useSoftwareRenderer: true]).createCGImage(output, from: input.extent)!
    }

    private func pixel(_ image: CGImage, _ x: Int, _ y: Int) -> [Int] {
        var px = [UInt8](repeating: 0, count: 4)
        let ctx = CGContext(data: &px, width: 1, height: 1, bitsPerComponent: 8, bytesPerRow: 4,
                            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        ctx.draw(image, in: CGRect(x: -x, y: -(image.height - 1 - y), width: image.width, height: image.height))
        return [Int(px[0]), Int(px[1]), Int(px[2])]
    }
}
