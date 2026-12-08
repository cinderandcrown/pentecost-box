import Foundation

/// Byte-mode QR codes, error correction M, versions 1 to 6.
/// Phones scan these for the listener page and the Wi-Fi card. No third-party library.
public enum QRCode {
    public static func wifiPayload(ssid: String, password: String = "", hidden: Bool = false) -> String {
        func esc(_ s: String) -> String {
            var out = ""
            for ch in s {
                if "\\;,:\"".contains(ch) { out.append("\\") }
                out.append(ch)
            }
            return out
        }
        let kind = password.isEmpty ? "nopass" : "WPA"
        var payload = "WIFI:T:\(kind);S:\(esc(ssid));"
        if !password.isEmpty { payload += "P:\(esc(password));" }
        if hidden { payload += "H:true;" }
        return payload + ";"
    }

    public static func svg(_ text: String, dark: String = "#111", light: String = "#fff", scale: Int = 8) -> String {
        let modules = matrix(text)
        let n = modules.count
        let quiet = 4
        let size = (n + quiet * 2) * scale
        var body = "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 \(size) \(size)\" shape-rendering=\"crispEdges\">"
        body += "<rect width=\"100%\" height=\"100%\" fill=\"\(light)\"/>"
        for y in 0..<n {
            for x in 0..<n where modules[y][x] {
                let px = (x + quiet) * scale
                let py = (y + quiet) * scale
                body += "<rect x=\"\(px)\" y=\"\(py)\" width=\"\(scale)\" height=\"\(scale)\" fill=\"\(dark)\"/>"
            }
        }
        body += "</svg>"
        return body
    }

    static func matrix(_ text: String) -> [[Bool]] {
        let bytes = Array(text.utf8)
        let version = chooseVersion(bytes.count)
        let spec = specs[version - 1]
        let data = encode(bytes, version: version, dataCodewords: spec.data)
        let blocks = spec.blocks
        let dataPer = spec.data / blocks
        let eccPer = spec.ecc
        var dataBlocks: [[UInt8]] = []
        var eccBlocks: [[UInt8]] = []
        for i in 0..<blocks {
            let start = i * dataPer
            let block = Array(data[start..<(start + dataPer)])
            dataBlocks.append(block)
            eccBlocks.append(reedSolomon(block, eccCount: eccPer))
        }
        var stream: [UInt8] = []
        for i in 0..<dataPer {
            for b in 0..<blocks { stream.append(dataBlocks[b][i]) }
        }
        for i in 0..<eccPer {
            for b in 0..<blocks { stream.append(eccBlocks[b][i]) }
        }
        // Versions 2 through 6 need 7 remainder bits so the bit stream fills the symbol.
        let remainderBits = (2...6).contains(version) ? 7 : 0
        let size = 17 + 4 * version
        var grid = Array(repeating: Array(repeating: false, count: size), count: size)
        var reserved = Array(repeating: Array(repeating: false, count: size), count: size)
        drawFunctionPatterns(&grid, reserved: &reserved, version: version, size: size)
        var bits: [Bool] = []
        for byte in stream {
            for shift in stride(from: 7, through: 0, by: -1) {
                bits.append(((byte >> shift) & 1) == 1)
            }
        }
        for _ in 0..<remainderBits { bits.append(false) }
        _ = placeData(&grid, reserved: reserved, bits: bits, size: size)
        return applyBestMask(grid, reserved: reserved, size: size)
    }

    private struct Spec { var data: Int; var ecc: Int; var blocks: Int }
    // Error correction level M.
    private static let specs: [Spec] = [
        Spec(data: 16, ecc: 10, blocks: 1),
        Spec(data: 28, ecc: 16, blocks: 1),
        Spec(data: 44, ecc: 26, blocks: 1),
        Spec(data: 64, ecc: 18, blocks: 2),
        Spec(data: 86, ecc: 24, blocks: 2),
        Spec(data: 108, ecc: 16, blocks: 4),
    ]
    private static let align: [[Int]] = [
        [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34],
    ]

    private static func chooseVersion(_ count: Int) -> Int {
        let capacity = [14, 26, 42, 62, 84, 106]
        for (i, cap) in capacity.enumerated() where count <= cap { return i + 1 }
        return 6
    }

    private static func encode(_ bytes: [UInt8], version: Int, dataCodewords: Int) -> [UInt8] {
        var bits: [Bool] = []
        func add(_ value: Int, _ width: Int) {
            for shift in stride(from: width - 1, through: 0, by: -1) {
                bits.append(((value >> shift) & 1) == 1)
            }
        }
        add(0b0100, 4)
        add(bytes.count, 8)
        for byte in bytes { add(Int(byte), 8) }
        let capacity = dataCodewords * 8
        for _ in 0..<min(4, max(0, capacity - bits.count)) { bits.append(false) }
        while bits.count % 8 != 0 { bits.append(false) }
        var out: [UInt8] = []
        var i = 0
        while i + 8 <= bits.count {
            var byte: UInt8 = 0
            for bit in 0..<8 {
                if bits[i + bit] { byte |= 1 << (7 - bit) }
            }
            out.append(byte)
            i += 8
        }
        var pad = 0xEC
        while out.count < dataCodewords {
            out.append(UInt8(pad))
            pad = pad == 0xEC ? 0x11 : 0xEC
        }
        return out
    }

    private static func reedSolomon(_ data: [UInt8], eccCount: Int) -> [UInt8] {
        var gen = [UInt8(1)]
        for i in 0..<eccCount {
            gen = polyMul(gen, [1, gfExp(i)])
        }
        var result = data + Array(repeating: 0, count: eccCount)
        for i in 0..<data.count {
            let factor = result[i]
            if factor == 0 { continue }
            for j in 1..<gen.count {
                result[i + j] ^= gfMul(gen[j], factor)
            }
        }
        return Array(result.suffix(eccCount))
    }

    private static func polyMul(_ a: [UInt8], _ b: [UInt8]) -> [UInt8] {
        var out = [UInt8](repeating: 0, count: a.count + b.count - 1)
        for i in 0..<a.count {
            for j in 0..<b.count {
                out[i + j] ^= gfMul(a[i], b[j])
            }
        }
        return out
    }

    private static let expTable: [UInt8] = {
        var table = [UInt8](repeating: 0, count: 512)
        var x = 1
        for i in 0..<255 {
            table[i] = UInt8(x)
            x <<= 1
            if x >= 256 { x ^= 0x11D }
        }
        for i in 255..<512 { table[i] = table[i - 255] }
        return table
    }()

    private static let logTable: [Int] = {
        var table = [Int](repeating: 0, count: 256)
        for i in 0..<255 { table[Int(expTable[i])] = i }
        return table
    }()

    private static func gfExp(_ n: Int) -> UInt8 { expTable[n % 255] }
    private static func gfMul(_ a: UInt8, _ b: UInt8) -> UInt8 {
        if a == 0 || b == 0 { return 0 }
        return expTable[logTable[Int(a)] + logTable[Int(b)]]
    }

    private static func drawFunctionPatterns(_ grid: inout [[Bool]], reserved: inout [[Bool]], version: Int, size: Int) {
        func finder(_ r: Int, _ c: Int) {
            for y in -1...7 {
                for x in -1...7 {
                    let yy = r + y, xx = c + x
                    if yy < 0 || xx < 0 || yy >= size || xx >= size { continue }
                    let on = (0...6).contains(x) && (0...6).contains(y) && (x == 0 || x == 6 || y == 0 || y == 6 || (2...4).contains(x) && (2...4).contains(y))
                    grid[yy][xx] = on
                    reserved[yy][xx] = true
                }
            }
        }
        finder(0, 0)
        finder(0, size - 7)
        finder(size - 7, 0)
        for i in 0..<size {
            if !reserved[6][i] { grid[6][i] = i % 2 == 0; reserved[6][i] = true }
            if !reserved[i][6] { grid[i][6] = i % 2 == 0; reserved[i][6] = true }
        }
        let positions = align[version - 1]
        for r in positions {
            for c in positions {
                if reserved[r][c] { continue }
                for y in -2...2 {
                    for x in -2...2 {
                        let on = max(abs(x), abs(y)) != 1
                        grid[r + y][c + x] = on
                        reserved[r + y][c + x] = true
                    }
                }
            }
        }
        grid[size - 8][8] = true
        reserved[size - 8][8] = true
        // Format information. These cells are not data, including where they cross the timing pattern.
        for i in 0..<9 {
            reserved[i][8] = true
            reserved[8][i] = true
        }
        for i in 0..<8 {
            reserved[size - 1 - i][8] = true
            reserved[8][size - 1 - i] = true
        }
    }

    @discardableResult
    private static func placeData(_ grid: inout [[Bool]], reserved: [[Bool]], bits: [Bool], size: Int) -> Int {
        var i = 0
        var right = size - 1
        while right > 0 {
            var pair = right
            if pair <= 6 { pair -= 1 }
            for vert in 0..<size {
                for z in 0..<2 {
                    let column = pair - z
                    // Left of the timing pattern the up/down direction flips.
                    var upward = (pair & 2) == 0
                    if column < 6 { upward.toggle() }
                    let row = upward ? size - 1 - vert : vert
                    if row < 0 || column < 0 || row >= size || column >= size { continue }
                    if reserved[row][column] { continue }
                    let bit = i < bits.count ? bits[i] : false
                    grid[row][column] = bit
                    i += 1
                }
            }
            right -= 2
        }
        return i
    }

    private static func applyBestMask(_ grid: [[Bool]], reserved: [[Bool]], size: Int) -> [[Bool]] {
        var best = grid
        var bestScore = Int.max
        for mask in 0..<8 {
            var masked = grid
            for y in 0..<size {
                for x in 0..<size where !reserved[y][x] {
                    if maskBit(mask, y, x) { masked[y][x].toggle() }
                }
            }
            drawFormat(&masked, mask: mask, size: size)
            let score = penalty(masked)
            if score < bestScore {
                bestScore = score
                best = masked
            }
        }
        return best
    }

    private static func maskBit(_ mask: Int, _ y: Int, _ x: Int) -> Bool {
        switch mask {
        case 0: return (y + x) % 2 == 0
        case 1: return y % 2 == 0
        case 2: return x % 3 == 0
        case 3: return (y + x) % 3 == 0
        case 4: return (y / 2 + x / 3) % 2 == 0
        case 5: return (y * x) % 2 + (y * x) % 3 == 0
        case 6: return ((y * x) % 2 + (y * x) % 3) % 2 == 0
        default: return ((y + x) % 2 + (y * x) % 3) % 2 == 0
        }
    }

    /// Two copies of the 15 format bits. The low bit sits at the top of column 8.
    private static func drawFormat(_ grid: inout [[Bool]], mask: Int, size: Int) {
        let bits = formatBits(mask: mask)
        var voffset = 0
        var hoffset = 0
        for i in 0..<8 {
            let vbit = ((bits >> i) & 1) == 1
            let hbit = ((bits >> (14 - i)) & 1) == 1
            if i == 6 {
                voffset += 1
                hoffset = 1
            }
            grid[i + voffset][8] = vbit
            grid[8][i + hoffset] = hbit
            grid[8][size - 1 - i] = vbit
            grid[size - 1 - i][8] = hbit
        }
        grid[size - 8][8] = true
    }

    /// 15 format bits, error correction level M, mask 0...7. Bit 14 is the highest.
    private static func formatBits(mask: Int) -> Int {
        let data = mask // EC level M is 00, so the 5-bit value is the mask.
        var rem = data << 10
        let gen = 0b10100110111
        for i in stride(from: 14, through: 10, by: -1) {
            if ((rem >> i) & 1) == 1 {
                rem ^= gen << (i - 10)
            }
        }
        return ((data << 10) | (rem & 0x3FF)) ^ 0b101010000010010
    }

    private static func penalty(_ grid: [[Bool]]) -> Int {
        let n = grid.count
        var score = 0
        for y in 0..<n {
            var run = 1
            for x in 1..<n {
                if grid[y][x] == grid[y][x - 1] { run += 1 } else { if run >= 5 { score += run - 2 }; run = 1 }
            }
            if run >= 5 { score += run - 2 }
        }
        for x in 0..<n {
            var run = 1
            for y in 1..<n {
                if grid[y][x] == grid[y - 1][x] { run += 1 } else { if run >= 5 { score += run - 2 }; run = 1 }
            }
            if run >= 5 { score += run - 2 }
        }
        return score
    }
}
