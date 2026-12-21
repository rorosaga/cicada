import Foundation

/// A one-file HTTP server on 127.0.0.1 for the updater's tests: every answer is the test's own closure, and a reply
/// can stop partway through its body, which is what a dropped connection looks like to the client.
final class LocalFileServer: @unchecked Sendable {
    struct Request: Equatable {
        let path: String
        let range: String?
        /// The first byte asked for, 0 without a Range.
        var start: Int { range.flatMap { Int($0.dropFirst("bytes=".count).prefix(while: \.isNumber)) } ?? 0 }
    }

    struct Reply {
        var status = 200
        var headers: [String: String] = [:]
        var body = Data()
        /// Close the connection after this many body bytes, with the whole length promised.
        var cutAfter: Int?
        /// Leave Content-Length out, so the client can't tell how much is coming.
        var hidesLength = false

        /// The bytes from `request`'s start, as a 206 when it asked for a range.
        static func file(_ bytes: Data, for request: Request, etag: String? = "\"a\"", cutAfter: Int? = nil) -> Reply {
            var reply = Reply(body: Data(bytes.dropFirst(request.start)), cutAfter: cutAfter)
            if let etag { reply.headers["ETag"] = etag }
            if request.range != nil {
                reply.status = 206
                reply.headers["Content-Range"] = "bytes \(request.start)-\(bytes.count - 1)/\(bytes.count)"
            }
            return reply
        }

        static func redirect(to url: URL) -> Reply { Reply(status: 302, headers: ["Location": url.absoluteString]) }
    }

    private let socketFD: Int32
    private let port: UInt16
    private let lock = NSLock()
    private var seen: [Request] = []
    private var answer: @Sendable (Request) -> Reply

    var requests: [Request] { lock.withLock { seen } }
    func url(_ path: String = "/dl") -> URL { URL(string: "http://127.0.0.1:\(port)\(path)")! }
    /// What every later request gets.
    func respond(_ next: @escaping @Sendable (Request) -> Reply) { lock.withLock { answer = next } }

    init(_ answer: @escaping @Sendable (Request) -> Reply) throws {
        self.answer = answer
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        var address = sockaddr_in()
        address.sin_family = sa_family_t(AF_INET)
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        var length = socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound = withUnsafeMutablePointer(to: &address) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(fd, $0, length) == 0 && listen(fd, 8) == 0 && getsockname(fd, $0, &length) == 0
            }
        }
        guard fd >= 0, bound else { throw POSIXError(.EADDRNOTAVAIL) }
        socketFD = fd
        port = UInt16(bigEndian: address.sin_port)
        Thread.detachNewThread { [weak self] in
            while true {
                let client = accept(fd, nil, nil)
                guard client >= 0 else { return }
                guard let self else { close(client); return }
                self.serve(client)
            }
        }
    }

    func stop() {
        shutdown(socketFD, SHUT_RDWR)
        close(socketFD)
    }

    private func serve(_ client: Int32) {
        defer { close(client) }
        var on: Int32 = 1
        setsockopt(client, SOL_SOCKET, SO_NOSIGPIPE, &on, socklen_t(MemoryLayout<Int32>.size))
        var head = Data()
        var buffer = [UInt8](repeating: 0, count: 4096)
        while head.range(of: Data("\r\n\r\n".utf8)) == nil {
            let n = read(client, &buffer, buffer.count)
            guard n > 0 else { return }
            head.append(contentsOf: buffer[0..<n])
        }
        let lines = String(decoding: head, as: UTF8.self).components(separatedBy: "\r\n")
        let range = lines.first { $0.lowercased().hasPrefix("range:") }?
            .dropFirst("range:".count).trimmingCharacters(in: .whitespaces)
        let request = Request(path: String(lines[0].split(separator: " ")[1]), range: range)
        let reply = lock.withLock { seen.append(request); return answer }(request)
        var text = "HTTP/1.1 \(reply.status) X\r\nConnection: close\r\n"
        if !reply.hidesLength { text += "Content-Length: \(reply.body.count)\r\n" }
        for (name, value) in reply.headers { text += "\(name): \(value)\r\n" }
        send(Data((text + "\r\n").utf8), to: client)
        send(reply.cutAfter.map { reply.body.prefix($0) } ?? reply.body, to: client)
        // URLSession drops bytes it hasn't handed over when a connection ends, so a cut comes a moment after them, as it
        // does partway through a long download.
        if reply.cutAfter != nil { usleep(200_000) }
        shutdown(client, SHUT_WR)
        while read(client, &buffer, buffer.count) > 0 {}
    }

    private func send(_ data: Data, to client: Int32) {
        [UInt8](data).withUnsafeBytes { raw in
            var sent = 0
            while sent < raw.count {
                let n = write(client, raw.baseAddress! + sent, raw.count - sent)
                guard n > 0 else { return }
                sent += n
            }
        }
    }
}
