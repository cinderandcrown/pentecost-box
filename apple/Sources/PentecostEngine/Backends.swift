import Foundation

public struct Recognition: Equatable {
    public var text: String
    public var language: String
    public var confidence: Double

    public init(text: String, language: String, confidence: Double) {
        self.text = text
        self.language = language
        self.confidence = confidence
    }
}

/// Turns one phrase of 16 kHz audio into words.
/// `whisperLanguage` is empty when the preacher's language is being detected.
/// `segmentID` lets a second read of the same phrase return the same words.
public protocol SpeechRecognizing: AnyObject {
    func transcribe(samples: [Float], whisperLanguage: String, segmentID: Int) -> Recognition
}

public protocol Translating: AnyObject {
    func translate(_ text: String, from fromCode: String, to toCode: String) -> String
}

public protocol LanguageIdentifying: AnyObject {
    func identify(_ text: String, minProbability: Double) -> (code: String, probability: Double)
}

public protocol Speaking: AnyObject {
    func supports(_ code: String) -> Bool
    func synthesize(_ text: String, language: String) -> [Float]
}

public protocol AudioMetering: AnyObject {
    func measure(seconds: Double) -> (averageDB: Double, peakDB: Double, error: String?)
}

/// Stand-in translator used by tests and until Apple's Translation framework is connected.
/// It tags the line with the target code. It does not translate.
public final class TagTranslator: Translating {
    public init() {}
    public func translate(_ text: String, from fromCode: String, to toCode: String) -> String {
        "[\(toCode)] \(text)"
    }
}

/// Names a language from the words when the recognizer does not.
/// This is the offline stand-in for the server's text language detector.
/// On a Mac the app prefers NLLanguageRecognizer and falls back to this.
public final class HeuristicLanguageID: LanguageIdentifying {
    public init() {}

    public func identify(_ text: String, minProbability: Double = 0.55) -> (code: String, probability: Double) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.count < 4 { return ("", 0) }
        let folded = trimmed.lowercased()
        if folded.unicodeScalars.contains(where: { (0xAC00...0xD7AF).contains($0.value) }) {
            return ("ko", 0.9)
        }
        if folded.unicodeScalars.contains(where: { (0x3040...0x30FF).contains($0.value) }) {
            return ("ja", 0.9)
        }
        if folded.unicodeScalars.contains(where: { (0x4E00...0x9FFF).contains($0.value) }) {
            return ("zh", 0.9)
        }
        if folded.unicodeScalars.contains(where: { (0x0600...0x06FF).contains($0.value) }) {
            if folded.contains("است") || folded.contains(" را ") || folded.contains("گ") || folded.contains("پ") {
                return ("fa", 0.9)
            }
            return ("ar", 0.9)
        }
        if trimmed.count < 12 || trimmed.split(whereSeparator: { $0.isWhitespace }).count < 3 {
            return ("", 0)
        }
        let scores: [(String, [String])] = [
            ("pt", ["igreja", "hoje", "vocês", "voce", "não", "nao", "obrigado", "irmãos", "palavra", "voces", "deus", "abençoe"]),
            ("es", ["iglesia", "hoy", "ustedes", "dios", "hermanos", "bendiga", "palabra"]),
            ("fr", ["vous", "dieu", "aujourd", "église", "eglise", "bonjour"]),
            ("en", ["the", "you", "today", "church", "morning", "god", "forgotten"]),
            ("sw", ["mungu", "leo", "ninyi", "nyote"]),
        ]
        var best = ("", 0)
        for (code, words) in scores {
            let hits = words.reduce(0) { $0 + (folded.contains($1) ? 1 : 0) }
            if hits > best.1 { best = (code, hits) }
        }
        if best.1 == 0 { return ("", 0) }
        let probability = min(0.95, 0.55 + Double(best.1) * 0.1)
        if probability < minProbability { return ("", probability) }
        return (best.0, probability)
    }
}

public final class EmptySpeech: SpeechRecognizing {
    public init() {}
    public func transcribe(samples: [Float], whisperLanguage: String, segmentID: Int) -> Recognition {
        Recognition(text: "", language: whisperLanguage, confidence: 0)
    }
}

public final class SilentSpeaker: Speaking {
    public var voiced: Set<String>
    public init(voiced: Set<String> = []) { self.voiced = voiced }
    public func supports(_ code: String) -> Bool { voiced.contains(code) }
    public func synthesize(_ text: String, language: String) -> [Float] { [] }
}

public enum AudioLevel {
    /// Same rough confidence the server uses when a recognizer gives no score.
    public static func heuristicConfidence(_ text: String, audioSeconds: Double) -> Double {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { return 0 }
        let words = trimmed.split { $0.isWhitespace }
        let wps = Double(words.count) / max(audioSeconds, 0.3)
        var conf = 0.85
        if wps > 6 || wps < 0.3 { conf -= 0.3 }
        if words.count >= 6 {
            let unique = Set(words.map { $0.lowercased() }).count
            if Double(unique) / Double(words.count) < 0.4 { conf -= 0.4 }
        }
        if trimmed.hasPrefix("[") || trimmed.hasPrefix("(") { conf -= 0.4 }
        return min(1, max(0, conf))
    }

    public static func verdict(peakDB: Double) -> String {
        if peakDB < -60 { return "silent" }
        if peakDB < -30 { return "quiet" }
        if peakDB > -3 { return "too loud" }
        return "good"
    }
}
