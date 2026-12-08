import Foundation

/// One finished sentence ready to translate.
public struct SpokenSentence: Equatable {
    public var id: Int
    public var text: String
    public var lang: String
    public var confidence: Double
}

/// Joins recognizer phrases into sentences.
///
/// Phrases are cut at pauses. Translation wants a sentence, or at least a clause.
/// Text is released at sentence punctuation, at a length limit, or when `flush` is called
/// because the preacher paused.
public final class SentenceAssembler {
    public let lang: String
    public var maxWords: Int
    public var minWords: Int
    public var idleSeconds: Double
    private let nospace: Bool
    private var buffer = ""
    private var confidences: [Double] = []
    private let emit: (SpokenSentence) -> Void
    private static let lock = NSLock()
    private static var nextID = 1

    private static let endPattern: NSRegularExpression = {
        let pattern = "([.!?؟۔।॥։።။]+[\"'”’)»]*)(\\s+|$)|([。！？｡]+[」』”’）)]*)"
        return try! NSRegularExpression(pattern: pattern, options: [])
    }()

    private static let softCuts: Set<Character> = [",", ";", "،", "؛", "，", "、", "；"]
    private static let noSpaceBases: Set<String> = ["zh", "ja", "th", "km", "my", "lo"]

    public init(lang: String, maxWords: Int = 28, minWords: Int = 3, idleSeconds: Double = 1.2,
                emit: @escaping (SpokenSentence) -> Void) {
        self.lang = lang
        self.maxWords = maxWords
        self.minWords = minWords
        self.idleSeconds = idleSeconds
        self.emit = emit
        let base = LanguageCatalog.base(lang)
        self.nospace = Self.noSpaceBases.contains(base) || Self.noSpaceBases.contains(lang)
    }

    /// Length in words. Spaced scripts count words. Chinese and Japanese count about two
    /// characters per word; Thai, Khmer and Burmese count about four.
    public static func units(_ text: String, lang: String) -> Int {
        let base = LanguageCatalog.base(lang.isEmpty ? "en" : lang)
        if !Self.noSpaceBases.contains(base) {
            return text.split { $0.isWhitespace }.count
        }
        let scalars = text.unicodeScalars.filter { !$0.properties.isWhitespace }
        if scalars.isEmpty { return 0 }
        let per = (base == "zh" || base == "ja") ? 2.2 : 4.0
        return max(1, Int((Double(scalars.count) / per).rounded(.toNearestOrEven)))
    }

    public static func characterUnits(_ text: String, lang: String) -> Int {
        units(text, lang: lang)
    }

    public func feed(_ text: String, confidence: Double) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { return }
        if buffer.isEmpty {
            buffer = trimmed
        } else if nospace {
            buffer += trimmed
        } else {
            buffer += " " + trimmed
        }
        confidences.append(confidence)
        drain()
    }

    public func flush() {
        if !buffer.isEmpty {
            out(buffer)
            buffer = ""
        }
    }

    private func drain() {
        while true {
            let ns = buffer as NSString
            let range = NSRange(location: 0, length: ns.length)
            guard let match = Self.endPattern.firstMatch(in: buffer, options: [], range: range) else {
                if Self.characterUnits(buffer, lang: lang) >= maxWords {
                    cutLong()
                    continue
                }
                break
            }
            let headEnd: Int
            if match.range(at: 1).location != NSNotFound {
                headEnd = match.range(at: 1).location + match.range(at: 1).length
            } else if match.range(at: 3).location != NSNotFound {
                headEnd = match.range(at: 3).location + match.range(at: 3).length
            } else {
                break
            }
            let head = ns.substring(with: NSRange(location: 0, length: headEnd))
            if Self.characterUnits(head, lang: lang) < minWords {
                if Self.characterUnits(buffer, lang: lang) >= maxWords {
                    cutLong()
                    continue
                }
                break
            }
            let restStart = match.range.location + match.range.length
            let rest = restStart < ns.length ? ns.substring(from: restStart) : ""
            buffer = rest.trimmingCharacters(in: .whitespacesAndNewlines)
            out(head.trimmingCharacters(in: .whitespacesAndNewlines))
        }
    }

    private func cutLong() {
        let chars = Array(buffer)
        let half = chars.count / 2
        var cut = -1
        for i in 0..<chars.count {
            if Self.softCuts.contains(chars[i]) { cut = i }
        }
        if cut > half {
            let head = String(chars[0...cut])
            buffer = String(chars[(cut + 1)...]).trimmingCharacters(in: .whitespacesAndNewlines)
            out(head.trimmingCharacters(in: .whitespacesAndNewlines))
            return
        }
        if nospace {
            let base = LanguageCatalog.base(lang)
            let per = (base == "zh" || base == "ja") ? 2.2 : 4.0
            let n = Int(Double(maxWords) * per)
            let limit = min(n, chars.count)
            var at = limit
            if limit < chars.count {
                for i in stride(from: limit - 1, through: 0, by: -1) {
                    if chars[i] == " " && i > limit / 2 {
                        at = i
                        break
                    }
                }
            }
            let head = String(chars[0..<at])
            buffer = String(chars[at...]).trimmingCharacters(in: .whitespacesAndNewlines)
            out(head.trimmingCharacters(in: .whitespacesAndNewlines))
            return
        }
        let words = buffer.split { $0.isWhitespace }.map(String.init)
        let take = min(maxWords, words.count)
        let head = words.prefix(take).joined(separator: " ")
        buffer = words.dropFirst(take).joined(separator: " ")
        out(head)
    }

    private func out(_ text: String) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { return }
        let conf = confidences.min() ?? 1
        confidences = buffer.isEmpty ? [] : (confidences.last.map { [$0] } ?? [])
        Self.lock.lock()
        let id = Self.nextID
        Self.nextID += 1
        Self.lock.unlock()
        emit(SpokenSentence(id: id, text: trimmed, lang: lang, confidence: conf))
    }
}
