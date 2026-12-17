import Foundation
import CicadaUI

extension Copy {
    static func mediaAdded(_ outcomes: [MediaFileIndexer.AddOutcome]) -> String {
        let photos = outcomes.filter { $0 == .addedPhoto }.count
        if photos > 0, photos == outcomes.count { return photos == 1 ? "Added to search." : "\(photos) added to search." }
        let added = outcomes.filter { if case .added = $0 { return true }; return false }.count
        let words = outcomes.compactMap { o -> String? in if case .noWords(let r) = o { return r }; return nil }
        if added == 0, let reason = words.first { return reason }
        if outcomes.contains(.failed) && added == 0 { return "That recording couldn't be read." }
        let base = added == 1 ? "Added to search. Its words are the recording's, not yours."
            : "\(added) added to search. Their words are the recordings', not yours."
        return words.isEmpty ? base : base + " " + (words.first ?? "")
    }
}
