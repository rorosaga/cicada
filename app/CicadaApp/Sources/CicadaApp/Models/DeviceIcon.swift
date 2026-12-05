import Foundation

/// A machine's picture (owner 2026-12-04: "use the icons that rex uses for computer, machines"): Rex's Edit Host
/// picker, in its order and with its words, then a phone and a tablet for the paired phones. The raw value is the SF
/// Symbol and the wire value (`device_tokens.ICONS` on the backend; the phone draws the same name).
enum DeviceIcon: String, CaseIterable, Identifiable {
    case globe
    case server = "server.rack"
    case cloud
    case macBook = "macbook"
    case macMini = "macmini"
    case macStudio = "macstudio"
    case desktop = "desktopcomputer"
    case iPhone = "iphone"
    case iPad = "ipad"

    var id: String { rawValue }
    var symbol: String { rawValue }

    var label: String {
        switch self {
        case .globe: "Globe"
        case .server: "Server"
        case .cloud: "Cloud"
        case .macBook: "MacBook"
        case .macMini: "Mac mini"
        case .macStudio: "Mac Studio"
        case .desktop: "Desktop"
        case .iPhone: "iPhone"
        case .iPad: "iPad"
        }
    }

    /// What a row shows: the backend's word (the person's pick, or its default), else, from an older backend, a guess
    /// from the row itself: this machine a desktop, a phone's name a phone, anything else a MacBook.
    static func of(_ row: DeviceStatusRow) -> DeviceIcon {
        if let icon = row.icon.flatMap(DeviceIcon.init(rawValue:)) { return icon }
        if row.isServer { return .desktop }
        let name = row.name.lowercased()
        if name.contains("ipad") { return .iPad }
        if row.kind == "capture" || name.contains("iphone") || name.contains("phone") { return .iPhone }
        return .macBook
    }
}

/// `PATCH /devices/{id}`'s answer: what the row now shows.
struct DeviceLabel: Decodable, Equatable {
    var name: String
    var icon: String
}
