import Foundation
import Darwin

/// Finds this Mac's local-network (LAN) IPv4 addresses so the menu can show where phones should connect.
enum NetworkInfo {
    /// Wi-Fi / Ethernet addresses, private ranges first. Skips loopback and link-local (169.254.x.x).
    static func lanIPv4Addresses() -> [String] {
        var found: [String] = []
        var head: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&head) == 0, let first = head else { return [] }
        defer { freeifaddrs(head) }

        var cursor: UnsafeMutablePointer<ifaddrs>? = first
        while let current = cursor {
            let entry = current.pointee
            cursor = entry.ifa_next

            guard let addr = entry.ifa_addr, addr.pointee.sa_family == UInt8(AF_INET) else { continue }
            let flags = Int32(entry.ifa_flags)
            guard (flags & IFF_UP) != 0, (flags & IFF_LOOPBACK) == 0 else { continue }
            let name = String(cString: entry.ifa_name)
            // en0, en1... are Wi-Fi and Ethernet. Skip VPN tunnels (utun) and virtual interfaces.
            guard name.hasPrefix("en") else { continue }

            var host = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            let rc = getnameinfo(addr, socklen_t(addr.pointee.sa_len), &host, socklen_t(host.count),
                                 nil, 0, NI_NUMERICHOST)
            guard rc == 0 else { continue }
            let ip = String(cString: host)
            if ip.hasPrefix("169.254.") || found.contains(ip) { continue }
            found.append(ip)
        }
        return found.sorted { lhs, rhs in
            let l = isPrivate(lhs), r = isPrivate(rhs)
            return l != r ? l : lhs < rhs
        }
    }

    private static func isPrivate(_ ip: String) -> Bool {
        if ip.hasPrefix("10.") || ip.hasPrefix("192.168.") { return true }
        let parts = ip.split(separator: ".").compactMap { Int($0) }
        return parts.count == 4 && parts[0] == 172 && (16...31).contains(parts[1])
    }
}
