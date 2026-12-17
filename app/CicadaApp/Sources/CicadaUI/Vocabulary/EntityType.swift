import Foundation

public enum EntityType: String, Codable, CaseIterable, Identifiable {
    case person, project, company, concept, tool, deadline, skill, location
    case media, hub, directory
    // Catch-all for any type the backend emits that this build doesn't know
    // yet (forward compat). Excluded from `selectableCases` so it never appears
    // as a filter checkbox, but it keeps unknown nodes on the graph instead of
    // dropping them when decoding fails.
    case unknown

    public var id: String { rawValue }

    /// Types a user can filter by in the UI. `unknown` is intentionally omitted —
    /// it's an internal forward-compat bucket, not a real category.
    public static var selectableCases: [EntityType] {
        allCases.filter { $0 != .unknown }
    }

    public var label: String {
        rawValue.capitalized
    }

    public var icon: String {
        switch self {
        case .person: "person.fill"
        case .project: "folder.fill"
        case .company: "building.2.fill"
        case .concept: "lightbulb.fill"
        case .tool: "wrench.and.screwdriver.fill"
        case .deadline: "calendar.badge.clock"
        case .skill: "star.fill"
        case .location: "mappin.circle.fill"
        case .media: "photo.on.rectangle.angled"
        case .hub: "circle.hexagongrid.fill"
        case .directory: "folder.badge.gearshape"
        case .unknown: "questionmark.circle"
        }
    }
}
