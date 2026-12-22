import CicadaUI
import Foundation

/// G283, ruling 115: Settings, Privacy & data, the training record. It says what is kept and that it holds the person's own words
/// before they turn it on. No provider or model is named (owner 2026-09-30).
extension Copy {
    enum TrainingRecord {
        static let title = "Keep a training record"
        static let delete = "Delete"
        static let confirmTitle = "Delete the training record?"
        static let confirm = "Delete it all"
        static let confirmBody = "Every call kept so far goes for good, and nothing more is kept until you turn it on again."

        static func detail(_ state: TrainingRecordState) -> String {
            let size = { ByteCountFormatter.string(fromByteCount: $0, countStyle: .file) }
            switch state.stopped {
            case "full": return "Full at \(size(state.maxBytes)). Nothing new is kept until you delete it."
            case "disk": return "This Mac is almost out of space, so nothing new is kept."
            case "key": return "Its key is missing, so nothing new is kept. Delete it to start again."
            default: break
            }
            guard state.records > 0 else {
                return "Everything Cicada asks its models and what they answer, your conversations' words included, to train a "
                    + "model of your own later. Sealed on this Mac, never synced or backed up."
            }
            let calls = "\(state.records.formatted()) \(state.records == 1 ? "call" : "calls"), \(size(state.bytes))"
            guard let day = state.firstDay else { return calls }
            return calls + ", since " + day.formatted(.dateTime.day().month(.wide))
        }
    }
}
