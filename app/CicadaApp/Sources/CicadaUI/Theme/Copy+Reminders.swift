import Foundation

/// G272 (ruling 108 amended 2026-12-17) — Home's quiet reminders block. Quiet by design: it lists, it never alerts, so
/// no line here promises a notification on this Mac; the phone stays the one place a reminder comes back.
extension Copy {
    public enum HomeReminders {
        public static let title = "Reminders"
        public static let done = "Done"
        public static let later = "In an hour"
        public static let drop = "Drop"
        public static func deliveredBy(_ name: String) -> String { "\(name) reminds you" }
        public static func before(_ day: String) -> String { "before \(day)" }
        public static let overdue = "Overdue"
        /// What a reminder was about, always with whose words it is: the assistant's, or the conversation's title.
        public static func named(_ about: String, by name: String?) -> String { name.map { "\($0): \(about)" } ?? about }
        public static func inConversation(_ title: String) -> String { "in “\(title)”" }
    }
}

extension Copy.HomeReminders {
    public static func tomorrow(_ time: String) -> String { "Tomorrow \(time)" }
    public static func overdueAt(_ when: String) -> String { "Overdue, \(when)" }
}
