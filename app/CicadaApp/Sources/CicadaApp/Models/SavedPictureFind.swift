import AppKit
import Foundation

/// G260 S8 — `POST /saved/find`: the saves, from every source, that look like a picture the person dropped or pasted
/// into the Saved find. The same body an agent reads through `cicada_find_saved`. The picture is sent once, embedded
/// on the Mac and never kept: nothing here stores it, and the answer is never cached.
struct SavedFound: Decodable, Equatable, Sendable {
    let by: String
    let items: [LookAlike]
    /// `picture_model` (the encoder is not installed here) or `unreadable` (the picture could not be read); nil otherwise.
    let unavailable: String?
}

/// On a protocol so a test or an offscreen render fakes it.
protocol SavedPictureFindAPI: Sendable {
    func findSaved(picture: Data) async throws -> SavedFound
}

extension APIClient: SavedPictureFindAPI {
    func findSaved(picture: Data) async throws -> SavedFound {
        let body = try JSONSerialization.data(withJSONObject: ["image_base64": picture.base64EncodedString(), "k": 24])
        return try await postSavedFind(body)
    }
}

/// What the Saved find shows for a picture, beside its words.
enum PictureFind: Equatable, Sendable {
    case none
    case searching
    case found([LookAlike])
    /// The picture model is not on this Mac yet.
    case needsModel
    /// The picture could not be read, or the read failed.
    case failed
}

enum PictureQuery {
    /// The longest side sent: a look-alike read needs no more, and a screenshot stays far under the 4 MB cap.
    static let longestSide: CGFloat = 1024

    /// A picture as PNG bytes, its longest side at most ``longestSide``; nil when it has no pixels.
    static func png(from image: NSImage) -> Data? {
        // A bitmap's own pixels, else (a drawn or vector image has no pixel size) its point size.
        let best = image.representations.max(by: { $0.pixelsWide < $1.pixelsWide })
        let w = CGFloat(best.map { $0.pixelsWide > 0 ? $0.pixelsWide : Int(image.size.width) } ?? Int(image.size.width))
        let h = CGFloat(best.map { $0.pixelsHigh > 0 ? $0.pixelsHigh : Int(image.size.height) } ?? Int(image.size.height))
        guard w > 0, h > 0 else { return nil }
        let scale = min(1, longestSide / max(w, h))
        let size = NSSize(width: max(1, (w * scale).rounded()), height: max(1, (h * scale).rounded()))
        guard let out = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size.width), pixelsHigh: Int(size.height),
                                         bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                         colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
              let context = NSGraphicsContext(bitmapImageRep: out) else { return nil }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        image.draw(in: NSRect(origin: .zero, size: size), from: .zero, operation: .copy, fraction: 1)
        NSGraphicsContext.restoreGraphicsState()
        return out.representation(using: .png, properties: [:])
    }

    /// The picture on a pasteboard, when it holds one and no text (a copied word still pastes as a word).
    static func png(from pasteboard: NSPasteboard) -> Data? {
        guard pasteboard.string(forType: .string) == nil,
              let image = pasteboard.readObjects(forClasses: [NSImage.self])?.first as? NSImage else { return nil }
        return png(from: image)
    }
}
