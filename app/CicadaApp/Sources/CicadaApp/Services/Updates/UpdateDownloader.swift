import Foundation

/// G182 — the zip's download, straight to `UpdatePartial`'s file as the bytes arrive (a 230 MB body never sits in
/// memory), continuing from what is already there. An ephemeral session: no cookies, nothing cached. Only
/// `UpdateInstaller` calls it, after the person's switch or click.
///
/// **Why HTTP Range and a file of its own, not `URLSession`'s resume data (2026-12-21).** Measured on a published
/// release: GitHub's address redirects to a signed one that expires, and the storage behind it answers 206 whatever
/// `If-Range` says. So every try starts at GitHub's own address, which signs a new link, and the ETag, the start and
/// the total of the answer are compared here before a byte is added. Resume data keeps the expired link, leaves that
/// comparison to the server, and is lost when the app is killed.
final class UpdateDownloader: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private enum Outcome {
        case whole
        /// The server's file isn't the one on disk, or it won't continue it.
        case startOver
        case expiredLink
    }

    static let configuration: @Sendable () -> URLSessionConfiguration = {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.httpCookieAcceptPolicy = .never
        config.urlCache = nil
        config.timeoutIntervalForRequest = 60
        return config
    }

    /// Returns true when the file holds bytes from an earlier try.
    static func download(configuration: @escaping @Sendable () -> URLSessionConfiguration = UpdateDownloader.configuration)
        -> UpdateInstaller.Download {
        { manifest, partial, progress in
            var mayRenewLink = true
            while true {
                let offset = partial.bytes(of: manifest)
                if offset == manifest.size { return true }
                let attempt = UpdateDownloader(manifest: manifest, partial: partial, offset: offset,
                                               mayRenewLink: mayRenewLink, progress: progress)
                switch try await attempt.run(configuration()) {
                case .whole: return attempt.joined
                case .startOver: partial.discard()   // the next turn asks for the whole file, which can't end here again
                case .expiredLink: mayRenewLink = false
                }
            }
        }
    }

    private let manifest: UpdateManifest
    private let partial: UpdatePartial
    private let offset: Int64
    private let mayRenewLink: Bool
    private let progress: @Sendable (Double) -> Void
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Outcome, Error>?
    // Only the session's serial delegate queue touches these until the continuation has resumed.
    private var result: Result<Outcome, Error>?
    private var handle: FileHandle?
    private var written: Int64
    private var shown = -1
    private var redirected = false
    private var answered = false
    private(set) var joined = false

    private init(manifest: UpdateManifest, partial: UpdatePartial, offset: Int64, mayRenewLink: Bool,
                 progress: @escaping @Sendable (Double) -> Void) {
        self.manifest = manifest
        self.partial = partial
        self.offset = offset
        self.mayRenewLink = mayRenewLink
        self.progress = progress
        written = offset
    }

    private func run(_ config: URLSessionConfiguration) async throws -> Outcome {
        var request = UpdateChecker.request(manifest.url, version: nil)
        request.timeoutInterval = config.timeoutIntervalForRequest
        // The bytes on disk are the file's own, so the server mustn't compress what it sends.
        request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        if offset > 0 { request.setValue(range, forHTTPHeaderField: "Range") }
        let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        let task = session.dataTask(with: request)
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (c: CheckedContinuation<Outcome, Error>) in
                lock.withLock { continuation = c }
                task.resume()
            }
        } onCancel: {
            task.cancel()
        }
    }

    private var range: String { "bytes=\(offset)-" }

    /// Whole percents only, so a long download repaints the row a hundred times, not thousands.
    private func report() {
        let percent = manifest.size > 0 ? Int(written * 100 / manifest.size) : 0
        guard percent != shown else { return }
        shown = percent
        progress(Double(written) / Double(max(manifest.size, 1)))
    }

    // MARK: URLSessionDataDelegate

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        guard manifest.url.scheme != "https" || request.url?.scheme == "https" else {
            result = .failure(UpdateInstaller.Failure.insecureRedirect)
            return completionHandler(nil)
        }
        redirected = true
        var next = request
        if offset > 0 { next.setValue(range, forHTTPHeaderField: "Range") }
        completionHandler(next)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        guard result == nil, let http = response as? HTTPURLResponse else { return completionHandler(.cancel) }
        do {
            result = try accept(http).map { .success($0) }
        } catch {
            result = .failure(error)
        }
        answered = result == nil
        completionHandler(result == nil ? .allow : .cancel)
    }

    /// Opens the file for this answer's bytes, or says what to do instead.
    private func accept(_ http: HTTPURLResponse) throws -> Outcome? {
        let validator = UpdatePartial.validator(of: http)
        switch http.statusCode {
        case 206 where offset > 0:
            guard http.value(forHTTPHeaderField: "Content-Range") == "bytes \(offset)-\(manifest.size - 1)/\(manifest.size)",
                  validator != nil, validator == partial.note?.validator else { return .startOver }
            handle = try opening { try partial.append() }
            joined = true
        case 200:
            // The whole file: the first try, or a server that ignores Range.
            let length = http.expectedContentLength
            guard length < 0 || length == manifest.size else {
                throw UpdateInstaller.Failure.verify(.wrongSize(expected: manifest.size, actual: length))
            }
            handle = try opening { try partial.begin(manifest, validator: validator) }
            written = 0
        case 416 where offset > 0:
            return .startOver
        case 401 where redirected && mayRenewLink, 403 where redirected && mayRenewLink:
            return .expiredLink
        case let status:
            guard let problem = UpdateNetworkProblem(status: status) else { throw UpdateInstaller.Failure.http(status) }
            let seconds = http.value(forHTTPHeaderField: "Retry-After").flatMap(Int.init)
            throw UpdateInstaller.Failure.network(problem, retryAfter: seconds.map { .seconds($0) })
        }
        report()
        return nil
    }

    private func opening(_ open: () throws -> FileHandle) throws -> FileHandle {
        do { return try open() } catch { throw writeFailure(error) }
    }

    /// A full disk gets its space back at once: everything else on the Mac needs it more than this does.
    private func writeFailure(_ error: Error) -> UpdateInstaller.Failure {
        guard UpdateDisk.isFull(error) else { return .cannotWrite }
        partial.discard()
        return .diskFull(needed: manifest.size)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard result == nil, let handle else { return }
        do {
            guard written + Int64(data.count) <= manifest.size else {
                throw UpdateInstaller.Failure.verify(.wrongSize(expected: manifest.size, actual: written + Int64(data.count)))
            }
            do { try handle.write(contentsOf: data) } catch { throw writeFailure(error) }
            written += Int64(data.count)
            report()
        } catch {
            result = .failure(error)
            dataTask.cancel()
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        try? handle?.close()
        let outcome: Result<Outcome, Error>
        if let result {
            outcome = result
        } else if let error {
            outcome = .failure(UpdateNetworkProblem(error, answered: answered)
                .map { UpdateInstaller.Failure.network($0, retryAfter: nil) } ?? .download(error.localizedDescription))
        } else {
            // An answer that never said its length can end early without an error.
            outcome = written == manifest.size ? .success(.whole)
                : .failure(UpdateInstaller.Failure.network(.dropped, retryAfter: nil))
        }
        let c = lock.withLock { () -> CheckedContinuation<Outcome, Error>? in
            defer { continuation = nil }
            return continuation
        }
        c?.resume(with: outcome)
    }
}

enum UpdateDisk {
    static let freeSpace: @Sendable (URL) -> Int64? = { folder in
        let keys: Set<URLResourceKey> = [.volumeAvailableCapacityForImportantUsageKey, .volumeAvailableCapacityKey]
        guard let values = try? folder.resourceValues(forKeys: keys) else { return nil }
        // Some external volumes answer 0 to the first one, which counts what macOS could clear.
        if let usable = values.volumeAvailableCapacityForImportantUsage, usable > 0 { return usable }
        return values.volumeAvailableCapacity.map(Int64.init)
    }

    static func isFull(_ error: Error) -> Bool {
        let e = error as NSError
        switch (e.domain, e.code) {
        case (NSCocoaErrorDomain, NSFileWriteOutOfSpaceError), (NSPOSIXErrorDomain, Int(ENOSPC)),
             (NSPOSIXErrorDomain, Int(EDQUOT)): return true
        default: return (e.userInfo[NSUnderlyingErrorKey] as? Error).map(isFull) ?? false
        }
    }
}
