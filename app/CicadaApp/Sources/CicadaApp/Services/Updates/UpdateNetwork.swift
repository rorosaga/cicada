import Foundation
import Network
import CicadaUI

/// Why the update server couldn't be used just now (G182). Every case can pass by itself, so a download keeps what it
/// has and goes on later; anything that can't pass by itself is a failure, not one of these.
enum UpdateNetworkProblem: Error, Equatable, Sendable {
    /// This Mac has no connection at all, as macOS says, not as one broken download suggests.
    case offline
    /// The server had answered and the connection ended before the file did.
    case dropped
    case noAnswer
    /// 403 or 429: too many requests, or refused for now.
    case refused(Int)
    case server(Int)

    init?(status: Int) {
        switch status {
        case 403, 429: self = .refused(status)
        case 500...599: self = .server(status)
        default: return nil
        }
    }

    /// `answered`: the server had begun to answer, so whatever ended the connection cut it midway.
    init?(_ error: Error, answered: Bool = false) {
        guard let code = (error as? URLError)?.code else { return nil }
        switch code {
        case .notConnectedToInternet, .dataNotAllowed, .internationalRoamingOff: self = .offline
        case .networkConnectionLost: self = .dropped
        case .timedOut, .cannotConnectToHost, .cannotFindHost, .dnsLookupFailed, .secureConnectionFailed, .zeroByteResource,
             .badServerResponse, .cannotParseResponse:
            self = answered ? .dropped : .noAnswer
        default: return nil
        }
    }

    /// A phrase that follows a colon.
    var message: String {
        switch self {
        case .offline: Copy.Updates.reasonOffline
        case .dropped: Copy.Updates.reasonDropped
        case .noAnswer: Copy.Updates.reasonUnreachable
        case .refused(let code): Copy.Updates.reasonRefused(code)
        case .server(let code): Copy.Updates.reasonServer(code)
        }
    }
}

/// How long to wait before the next try, and when to stop trying (G182): five tries, further and further apart. A try
/// that brought at least a megabyte starts the count again, so a link that drops often still finishes, and one that
/// brings nothing ends. While the Mac is offline nothing is sent, so nothing is counted.
struct UpdateBackoff: Equatable {
    static let delays: [Duration] = [.seconds(5), .seconds(30), .seconds(120), .seconds(600), .seconds(1800)]
    static let refusedAtLeast: Duration = .seconds(120)
    static let longestAskedWait: Duration = .seconds(3600)
    static let realGain: Int64 = 1_000_000

    private(set) var tries = 0

    /// nil once the tries are used up.
    mutating func next(after problem: UpdateNetworkProblem, online: Bool, gained: Int64 = 0,
                       retryAfter: Duration? = nil) -> Duration? {
        if gained >= Self.realGain { tries = 0 }
        guard online else { return Self.delays[0] }
        guard tries < Self.delays.count else { return nil }
        var delay = Self.delays[tries]
        tries += 1
        if case .refused = problem { delay = max(delay, Self.refusedAtLeast) }
        if let retryAfter { delay = max(delay, min(retryAfter, Self.longestAskedWait)) }
        return delay
    }
}

/// What macOS says about the connection. It is told, never polled: a wait costs nothing until something changes.
enum UpdateNetwork {
    /// While macOS says offline, one try an hour goes ahead anyway, in case it is wrong (some VPNs).
    static let offlineLimit: Duration = .seconds(3600)
    static let settle: Duration = .seconds(3)

    static let isOnline: @Sendable () async -> Bool = {
        for await path in NWPathMonitor() { return path.status == .satisfied }
        return true
    }

    /// Returns after `delay` once the Mac is online, or sooner when `endsOnReconnect` and the connection comes back.
    static let wait: @Sendable (_ delay: Duration, _ endsOnReconnect: Bool) async -> Void = { delay, endsOnReconnect in
        await withTaskGroup(of: Void.self) { group in
            group.addTask {
                try? await Task.sleep(for: delay)
                for await path in NWPathMonitor() where path.status == .satisfied { return }
            }
            group.addTask { try? await Task.sleep(for: max(delay, offlineLimit)) }
            if endsOnReconnect {
                group.addTask {
                    var wasOffline = false
                    for await path in NWPathMonitor() {
                        if path.status != .satisfied { wasOffline = true } else if wasOffline { break }
                    }
                    try? await Task.sleep(for: settle)
                }
            }
            await group.next()
            group.cancelAll()
        }
    }
}
