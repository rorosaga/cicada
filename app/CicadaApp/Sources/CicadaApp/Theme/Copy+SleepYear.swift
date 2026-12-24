import Foundation
import CicadaUI

extension Copy {
    /// The Sleep page's year (owner 2026-12-22).
    enum SleepYear {
        static let all = "All"
        static let days = "The year, day by day"
        static let keysHint = "Arrow keys go through the days, Escape closes one"
        static let less = "Less"
        static let more = "More"
        static let sleepRan = "Sleep ran"
        static let lastTwelve = "Last 12 months"
        static let otherSources = "Other sources"
        static let cameIn = "Came in"
        static let sleep = "Sleep"
        static let previousDay = "The day before"
        static let nextDay = "The day after"
        static let everySleep = "Every sleep"
        static let nothingCameIn = "Nothing is from this day."
        static let didNotRun = "Sleep did not run this day."
        static let notYet = "Sleep has not run yet today."
        static let savedNothing = "Sleep started this day but saved nothing."
        static let unavailable = "This day could not be read. Try again in a moment."
        static let yearUnavailable = "The year could not be read. Try again in a moment."

        static func notKnown(began: String?) -> String {
            began.map { "This memory began on \($0), so what Sleep did before is not known." } ?? "What Sleep did is not known."
        }
        static func showMore(_ n: Int) -> String { "\(UsageFormat.count(n)) more" }

        /// "December 8th: 698 things came in, Sleep ran twice".
        static func spoken(_ day: String, count: Int, runs: Int, known: Bool, isToday: Bool) -> String {
            let came = count == 0 ? "nothing came in" : count == 1 ? "1 thing came in" : "\(UsageFormat.count(count)) things came in"
            let ran: String? = switch runs {
            case 0: known ? (isToday ? "Sleep has not run yet" : "Sleep did not run") : nil
            case 1: "Sleep ran"
            case 2: "Sleep ran twice"
            default: "Sleep ran \(UsageFormat.count(runs)) times"
            }
            return "\(day): " + [came, ran].compactMap { $0 }.joined(separator: ", ")
        }

        /// Each Sleep's own line, for the pointer: how much of the plan it used (owner 2026-10-16), or its charge.
        static func costHelp(_ history: [SleepHistoryEntry], locale: Locale = .autoupdatingCurrent) -> String {
            RunCardModel.cards(history).compactMap { card in
                card.usage.flatMap { CycleUsageText.summaryLine(kind: "sleep", summary: $0, locale: locale) }
                    .map { "\(card.timeText(locale: locale)): \($0)" }
            }.joined(separator: "\n")
        }

        /// What Sleep cost that day. A plan has no price per call, so none is said.
        static func cost(_ cost: SleepDay.Cost?, slept: Bool, locale: Locale = .autoupdatingCurrent) -> String? {
            guard let cost else { return slept ? "Cost not recorded" : nil }
            let charged = cost.chargedUsd.flatMap { $0 > 0 ? UsageFormat.currency($0, locale: locale) : nil }
            let plan = cost.onPlan ? (charged == nil ? "On your plan" : "the rest on your plan") : nil
            let mac = cost.onThisMac && charged == nil && plan == nil ? "Ran on this Mac" : nil
            let parts = [charged, plan, mac].compactMap { $0 }
            if cost.unpriced > 0 { return parts.isEmpty ? "Cost not recorded" : (parts + ["partly recorded"]).joined(separator: ", ") }
            return parts.isEmpty ? nil : parts.joined(separator: ", ")
        }
    }
}
