import Foundation

/// What to do with one phrase the preacher just said.
public struct SourceDecision: Equatable {
    public var lang: String
    public var switched: Bool
    public var retry: Bool
    public var previous: String

    public init(lang: String, switched: Bool = false, retry: Bool = false, previous: String = "") {
        self.lang = lang
        self.switched = switched
        self.retry = retry
        self.previous = previous
    }
}

/// Which language the preacher is speaking.
///
/// A single phrase can be wrong (a name, "amen", a quoted word), so the locked language
/// changes only when the evidence is clear:
/// the first clear phrase locks it; a different language must be heard twice in a row,
/// or once in a long clear phrase, before the lock moves.
/// A church can lock a language by hand (`mode` is a language code). Then nothing is detected.
public final class SourceTracker {
    public let confirm: Int
    public let strongSeconds: Double
    public let strongUnits: Int
    public private(set) var mode: String
    public private(set) var current: String
    public private(set) var candidate: String
    public private(set) var candidateCount: Int

    public init(mode: String = "auto", confirm: Int = 2, strongSeconds: Double = 4.0, strongUnits: Int = 8) {
        self.confirm = max(1, confirm)
        self.strongSeconds = strongSeconds
        self.strongUnits = strongUnits
        self.mode = "auto"
        self.current = ""
        self.candidate = ""
        self.candidateCount = 0
        setMode(mode)
    }

    public var isAuto: Bool { mode == "auto" }

    public func setMode(_ mode: String) {
        self.mode = mode.isEmpty ? "auto" : mode
        candidate = ""
        candidateCount = 0
        if self.mode != "auto" {
            current = self.mode
        }
    }

    public func decide(detectedRaw: String, text: String, audioSeconds: Double, confidence: Double) -> SourceDecision {
        if !isAuto {
            return SourceDecision(lang: current)
        }
        let detected = LanguageCatalog.fromASR(detectedRaw)
        let count = SentenceAssembler.units(text, lang: detected.isEmpty ? "en" : detected)
        if detected.isEmpty {
            return SourceDecision(lang: current, retry: !current.isEmpty)
        }
        if current.isEmpty {
            if count >= 2 && !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                current = detected
                return SourceDecision(lang: detected, switched: true)
            }
            return SourceDecision(lang: "")
        }
        if LanguageCatalog.base(detected) == LanguageCatalog.base(current)
            && (detected == current || LanguageCatalog.base(detected) != "zh") {
            candidate = ""
            candidateCount = 0
            return SourceDecision(lang: current)
        }
        if detected == current {
            candidate = ""
            candidateCount = 0
            return SourceDecision(lang: current)
        }
        let chars = text.unicodeScalars.filter { !$0.properties.isWhitespace }.count
        let strong = confidence >= 0.6 && (count >= strongUnits || chars >= 24) && audioSeconds >= 2.5
        if detected == candidate {
            candidateCount += 1
        } else {
            candidate = detected
            candidateCount = 1
        }
        if strong || candidateCount >= confirm {
            let previous = current
            current = detected
            candidate = ""
            candidateCount = 0
            return SourceDecision(lang: detected, switched: true, previous: previous)
        }
        return SourceDecision(lang: current, retry: true)
    }
}
