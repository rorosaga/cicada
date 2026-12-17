import Foundation

/// G132 phase 3b — the words for the relay and for pairing a computer through it (Settings → Devices). DR-59: sentence
/// case, plain verbs. Provider-neutral: "the relay" is the step, never a company's name; the person's own relay
/// address is the only name shown. No key, slot, path or variable is shown.
extension Copy {
    public enum Relay {
        public static let title = "Relay"
        public static let detailOff = "For when your devices can't reach each other directly."
        public static let detailOn = "Used only when no direct route answers. It carries sealed messages it can't read."
        public static let addressTitle = "Relay address"
        public static let addressPlaceholder = "wss://relay.example.net"
        public static let save = "Use this relay"
        public static let turnOff = "Turn off"
        public static let badAddress = "A relay address starts with wss://."
        public static let notReachable = "The relay isn't reachable from this computer right now. Pair on your network "
            + "instead, or try again in a moment."

        // The home's sheet
        public static let pairButton = "Pair a computer through the relay"
        public static let pairTitle = "Pair a computer through the relay"
        public static let pairLead = "On the other computer, open Cicada → Settings → Devices, choose Join with a code, and "
            + "type this code with this computer's relay address."
        public static func asks(_ name: String) -> String { "\(name) wants to keep a copy of your memory." }
        public static let compare = "Check that the same six digits show on both screens."
        public static let confirm = "They match, add it"
        public static let confirmScanned = "Add it"
        public static let waiting = "Waiting for the other computer…"
        public static let added = "Added. It makes its copy through the relay now."
        public static let voided = "Two devices answered this code, so neither was added. Start again with a new code."
        public static let expired = "This code ran out. Start again with a new code."
        public static let newCode = "New code"
        public static let close = "Close"
        public static let cancel = "Cancel"

        // The new computer's form
        public static let joinTitle = "Join with a code"
        public static let joinDetail = "Keep a copy of the memory another of your computers holds, through its relay."
        public static let codeTitle = "Code"
        public static let codePlaceholder = "The code the other computer shows"
        public static let join = "Join"
        public static let joinFailed = "That didn't work. Nothing was changed."
        public static let joinConfirm = "They match"
    }
}
