import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

public struct HTTPRequest {
    public var method: String
    public var path: String
    public var query: [String: String]
    public var headers: [String: String]
    public var body: Data
    public var clientIP: String
}

public struct HTTPResult {
    public var status: Int
    public var headers: [String: String]
    public var body: Data

    public static func text(_ status: Int, _ body: String, type: String = "text/plain; charset=utf-8",
                            headers: [String: String] = [:]) -> HTTPResult {
        var h = headers
        h["Content-Type"] = type
        return HTTPResult(status: status, headers: h, body: Data(body.utf8))
    }

    public static func json(_ status: Int, _ object: Any, headers: [String: String] = [:]) -> HTTPResult {
        let data = (try? JSONSerialization.data(withJSONObject: object, options: [])) ?? Data("{}".utf8)
        return text(status, String(data: data, encoding: .utf8) ?? "{}", type: "application/json; charset=utf-8", headers: headers)
    }

    public static func error(_ status: Int, _ detail: String) -> HTTPResult {
        json(status, ["detail": detail])
    }
}

public final class ClientSocket {
    let fd: Int32
    private let writeLock = NSLock()
    private var stash = Data()

    init(fd: Int32) { self.fd = fd }

    func readSome(max: Int) -> Data? {
        if !stash.isEmpty {
            let n = min(max, stash.count)
            let out = Data(stash.prefix(n))
            stash.removeFirst(n)
            return out
        }
        var buf = [UInt8](repeating: 0, count: max)
        let n = buf.withUnsafeMutableBytes { ptr -> Int in
            guard let base = ptr.baseAddress else { return -1 }
            return recv(fd, base, ptr.count, 0)
        }
        if n <= 0 { return nil }
        return Data(buf.prefix(n))
    }

    func unread(_ data: Data) {
        if data.isEmpty { return }
        stash.insert(contentsOf: data, at: 0)
    }

    func sendAll(_ data: Data) {
        writeLock.lock()
        defer { writeLock.unlock() }
        data.withUnsafeBytes { raw in
            guard let base = raw.baseAddress else { return }
            var sent = 0
            while sent < data.count {
                let n = send(fd, base.advanced(by: sent), data.count - sent, 0)
                if n <= 0 { return }
                sent += n
            }
        }
    }

    func readExact(_ count: Int) -> Data? {
        var out = Data()
        while out.count < count {
            guard let chunk = readSome(max: count - out.count) else { return nil }
            out.append(chunk)
        }
        return out
    }

    func closeSocket() { _ = close(fd) }

    func sendWebSocket(opcode: UInt8, payload: Data) {
        var frame = Data()
        frame.append(0x80 | opcode)
        let n = payload.count
        if n < 126 {
            frame.append(UInt8(n))
        } else if n <= 0xFFFF {
            frame.append(126)
            frame.append(UInt8((n >> 8) & 0xFF))
            frame.append(UInt8(n & 0xFF))
        } else {
            frame.append(127)
            var len = UInt64(n).bigEndian
            withUnsafeBytes(of: &len) { frame.append(contentsOf: $0) }
        }
        frame.append(payload)
        sendAll(frame)
    }

    func readWebSocketFrame() -> (opcode: UInt8, payload: Data)? {
        guard let head = readExact(2) else { return nil }
        let b0 = head[0]
        let b1 = head[1]
        let opcode = b0 & 0x0F
        var length = Int(b1 & 0x7F)
        let masked = (b1 & 0x80) != 0
        if length == 126 {
            guard let ext = readExact(2) else { return nil }
            length = Int(ext[0]) << 8 | Int(ext[1])
        } else if length == 127 {
            guard let ext = readExact(8) else { return nil }
            length = 0
            for byte in ext { length = (length << 8) | Int(byte) }
        }
        if length < 0 || length > 8_000_000 { return nil }
        var mask = [UInt8](repeating: 0, count: 4)
        if masked {
            guard let m = readExact(4) else { return nil }
            mask = [UInt8](m)
        }
        guard var payload = readExact(length) else { return nil }
        if masked {
            for i in 0..<payload.count { payload[i] ^= mask[i % 4] }
        }
        _ = opcode
        return (b0 & 0x0F, payload)
    }
}

public final class HTTPServer {
    public private(set) var port: Int = 0
    private var listenFD: Int32 = -1
    private var thread: Thread?
    weak var runtime: BoxRuntime?
    private var running = false

    public init() {}

    public func start(port: Int) throws -> Int {
        #if canImport(Darwin)
        let fd = socket(AF_INET, SOCK_STREAM, 0) // Darwin's SOCK_STREAM is already Int32
        #else
        let fd = socket(AF_INET, Int32(SOCK_STREAM.rawValue), 0)
        #endif
        if fd < 0 { throw POSIXError(.ENOENT) }
        var yes: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        var addr = sockaddr_in()
        addr.sin_family = sa_family_t(AF_INET)
        addr.sin_port = in_port_t(UInt16(port).bigEndian)
        addr.sin_addr.s_addr = in_addr_t(0)
        let bound = withUnsafePointer(to: &addr) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        if bound != 0 {
            _ = close(fd)
            throw POSIXError(.EADDRINUSE)
        }
        if listen(fd, 128) != 0 {
            _ = close(fd)
            throw POSIXError(.ENOENT)
        }
        var got = sockaddr_in()
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        _ = withUnsafeMutablePointer(to: &got) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                getsockname(fd, $0, &len)
            }
        }
        listenFD = fd
        self.port = Int(UInt16(bigEndian: got.sin_port))
        running = true
        let t = Thread { [weak self] in self?.acceptLoop() }
        t.name = "pentecost-http"
        thread = t
        t.start()
        return self.port
    }

    public func stop() {
        running = false
        if listenFD >= 0 {
            _ = close(listenFD)
            listenFD = -1
        }
    }

    private func acceptLoop() {
        while running {
            var storage = sockaddr_storage()
            var len = socklen_t(MemoryLayout<sockaddr_storage>.size)
            let fd = withUnsafeMutablePointer(to: &storage) {
                $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                    accept(self.listenFD, $0, &len)
                }
            }
            if fd < 0 { continue }
            var timeout = timeval(tv_sec: 60, tv_usec: 0)
            setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, socklen_t(MemoryLayout<timeval>.size))
            let ip = Self.ipString(&storage)
            let client = ClientSocket(fd: fd)
            Thread.detachNewThread { [weak self] in
                self?.handle(client: client, ip: ip)
                client.closeSocket()
            }
        }
    }

    private func handle(client: ClientSocket, ip: String) {
        guard let runtime, let request = Self.readRequest(client: client, ip: ip) else { return }
        let upgrade = request.headers["upgrade"]?.lowercased() ?? ""
        if upgrade == "websocket" {
            runtime.serveWebSocket(request: request, client: client)
            return
        }
        let result = runtime.handle(request)
        client.sendAll(Self.encode(result))
    }

    static func readRequest(client: ClientSocket, ip: String) -> HTTPRequest? {
        var buffer = Data()
        let marker = Data([13, 10, 13, 10])
        while buffer.range(of: marker) == nil {
            guard let chunk = client.readSome(max: 4096) else { return nil }
            buffer.append(chunk)
            if buffer.count > 1024 * 256 { return nil }
        }
        guard let headerEnd = buffer.range(of: Data([13, 10, 13, 10])) else { return nil }
        let headerText = String(data: buffer.subdata(in: 0..<headerEnd.lowerBound), encoding: .utf8) ?? ""
        let lines = headerText.components(separatedBy: "\r\n")
        guard let first = lines.first else { return nil }
        let parts = first.split(separator: " ")
        guard parts.count >= 2 else { return nil }
        let method = String(parts[0])
        let target = String(parts[1])
        var headers: [String: String] = [:]
        for line in lines.dropFirst() {
            guard let colon = line.firstIndex(of: ":") else { continue }
            let name = line[..<colon].trimmingCharacters(in: .whitespaces).lowercased()
            let value = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces)
            headers[name] = value
        }
        let length = Int(headers["content-length"] ?? "") ?? 0
        var body = Data()
        let already = buffer.count - (headerEnd.upperBound)
        if already > 0 {
            body.append(buffer.subdata(in: headerEnd.upperBound..<buffer.count))
        }
        if body.count < length {
            if let rest = client.readExact(length - body.count) {
                body.append(rest)
            }
        }
        if body.count > length {
            let extra = body.subdata(in: length..<body.count)
            body = body.prefix(length)
            client.unread(extra)
        }
        let split = target.split(separator: "?", maxSplits: 1, omittingEmptySubsequences: false)
        let path = String(split[0])
        var query: [String: String] = [:]
        if split.count == 2 {
            for pair in split[1].split(separator: "&") {
                let kv = pair.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
                if kv.isEmpty { continue }
                let key = percentDecode(String(kv[0]))
                let value = kv.count > 1 ? percentDecode(String(kv[1])) : ""
                query[key] = value
            }
        }
        return HTTPRequest(method: method, path: path, query: query, headers: headers, body: body, clientIP: ip)
    }

    static func encode(_ result: HTTPResult) -> Data {
        let reason: String
        switch result.status {
        case 200: reason = "OK"
        case 101: reason = "Switching Protocols"
        case 302: reason = "Found"
        case 400: reason = "Bad Request"
        case 401: reason = "Unauthorized"
        case 403: reason = "Forbidden"
        case 404: reason = "Not Found"
        case 409: reason = "Conflict"
        case 429: reason = "Too Many Requests"
        case 503: reason = "Service Unavailable"
        default: reason = "Error"
        }
        var head = "HTTP/1.1 \(result.status) \(reason)\r\n"
        var headers = result.headers
        headers["Content-Length"] = String(result.body.count)
        headers["Connection"] = headers["Connection"] ?? "close"
        headers["Cache-Control"] = headers["Cache-Control"] ?? "no-store"
        for (k, v) in headers { head += "\(k): \(v)\r\n" }
        head += "\r\n"
        var data = Data(head.utf8)
        data.append(result.body)
        return data
    }

    static func percentDecode(_ s: String) -> String {
        var out = ""
        var bytes = [UInt8]()
        let chars = Array(s)
        var i = 0
        func flush() {
            if !bytes.isEmpty, let t = String(bytes: bytes, encoding: .utf8) { out += t }
            bytes.removeAll()
        }
        while i < chars.count {
            if chars[i] == "+" {
                flush(); out += " "; i += 1; continue
            }
            if chars[i] == "%", i + 2 < chars.count, let v = UInt8(String(chars[i + 1...i + 2]), radix: 16) {
                bytes.append(v); i += 3; continue
            }
            flush(); out.append(chars[i]); i += 1
        }
        flush()
        return out
    }

    private static func ipString(_ storage: inout sockaddr_storage) -> String {
        if storage.ss_family == sa_family_t(AF_INET) {
            var addr = sockaddr_in()
            memcpy(&addr, &storage, MemoryLayout<sockaddr_in>.size)
            var buffer = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
            var ip = addr.sin_addr
            inet_ntop(AF_INET, &ip, &buffer, socklen_t(INET_ADDRSTRLEN))
            return String(cString: buffer)
        }
        return ""
    }
}
