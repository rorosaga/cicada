import Foundation

/// Report a problem (tester readiness, 2026-10-26) — the sheet's words. Provider-neutral; no price or account words.
extension Copy {
    public enum ReportProblem {
        public static let title = "Report a problem"
        public static let menuItem = "Report a Problem…"
        public static let settingsButton = "Report a problem…"
        public static let settingsDetail = "Shows what a report holds before anything is sent."
        public static let lead = "Read it first. It holds versions, which sources are on, and recent log lines with names, "
            + "links and paths taken out. It never holds your memory's pages or conversations."
        /// A release that carries the report address: Send opens a private message.
        public static let sendNote = "Send copies this report and opens a new email to Cicada's author. Nothing is sent "
            + "until you send that email."
        /// No address in this build: no Send button, only this.
        public static let noSendNote = "Send this to the person who gave you Cicada: copy it or save it as a file."
        /// Ad-hoc signing (until a Developer ID): each update can make macOS forget the app's permissions.
        public static let permissionsAfterUpdate = "after an update, macOS may ask again for permissions you gave Cicada "
            + "(Full Disk Access, Contacts, Calendar…); grant them again."
        public static let loading = "Gathering the report…"
        public static let backendUnreachable = "(The memory service did not answer, so this report has no logs.)"
        public static let copy = "Copy"
        public static let copied = "Copied"
        public static let save = "Save…"
        public static let send = "Send"
        public static let close = "Close"
        public static let sendHelp = "Copies the report and opens a new email to paste it in. Nothing is sent by itself."

        public static var labels: [String] { [title, menuItem, settingsButton, copy, copied, save, send, close] }
    }
}
