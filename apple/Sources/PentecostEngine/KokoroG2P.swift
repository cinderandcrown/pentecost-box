import Foundation

/// Turns sermon text into a Kokoro lexicon. No espeak, no GPL phonemizer.
public enum KokoroG2P {
    /// Characters Kokoro's vocabulary contains. The model uses "ɡ", not plain "g".
    public static let tokenCharacters = ";:,.!?—…\"()“” ̃ʣʥʦʨᵝꭧAIOQSTWYᵊabcdefhijklmnopqrstuvwxyzɑɐɒæβɔɕçɖðʤəɚɛɜɟɡɥɨɪʝɯɰŋɳɲɴøɸθœɹɾɻʁɽʂʃʈʧʊʋʌɣɤχʎʒʔˈˌːʰʲ↓→↗↘ᵻ"

    public static func phonemes(word: String, language: String, english: [String: String] = [:]) -> String {
        let key = word.lowercased()
        switch language {
        case "en":
            if let known = english[key] { return keep(known) }
            return keep(englishLetters(key))
        case "es":
            return spanish(key, distinction: false)
        case "es-ES":
            return spanish(key, distinction: true)
        case "pt-BR":
            return portuguese(key)
        default:
            return ""
        }
    }

    /// One lexicon line per word, in the shape sherpa-onnx reads: word p h o n e m e s
    public static func lexicon(text: String, language: String, english: [String: String] = [:]) -> String {
        var seen = Set<String>()
        var lines: [String] = []
        for word in words(in: text, language: language) {
            let key = word.lowercased()
            if seen.contains(key) { continue }
            seen.insert(key)
            let phones = phonemes(word: key, language: language, english: english)
            if phones.isEmpty { continue }
            let spaced = phones.unicodeScalars.map { String($0) }.joined(separator: " ")
            lines.append("\(key) \(spaced)")
        }
        return lines.joined(separator: "\n")
    }

    public static func englishLexicon(from data: Data) -> [String: String] {
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        var out: [String: String] = [:]
        for (key, value) in object {
            if let phones = value as? String {
                out[key.lowercased()] = phones
            } else if let row = value as? [String: Any], let phones = row["DEFAULT"] as? String {
                out[key.lowercased()] = phones
            }
        }
        return out
    }

    static func words(in text: String, language: String) -> [String] {
        var out: [String] = []
        var current = ""
        func flush() {
            if current.isEmpty { return }
            out.append(contentsOf: expand(current, language: language))
            current = ""
        }
        for ch in text {
            if ch.isLetter || ch == "'" || ch.isNumber {
                current.append(ch)
            } else {
                flush()
            }
        }
        flush()
        return out
    }

    private static func expand(_ token: String, language: String) -> [String] {
        guard token.allSatisfy({ $0.isNumber }), let n = Int(token), (0...99).contains(n) else { return [token] }
        let table = language == "en" ? englishNumbers : (language == "pt-BR" ? portugueseNumbers : spanishNumbers)
        if n < 20 { return [table[n]] }
        let ten = table[18 + n / 10]
        if n % 10 == 0 { return [ten] }
        return [ten, table[n % 10]]
    }

    private static let englishNumbers = [
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
        "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
    ]
    private static let spanishNumbers = [
        "cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
        "diez", "once", "doce", "trece", "catorce", "quince", "dieciseis", "diecisiete", "dieciocho", "diecinueve",
        "veinte", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa",
    ]
    private static let portugueseNumbers = [
        "zero", "um", "dois", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove",
        "dez", "onze", "doze", "treze", "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove",
        "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa",
    ]

    private static func keep(_ phones: String) -> String {
        let allowed = Set(tokenCharacters.unicodeScalars)
        var out = ""
        for scalar in phones.unicodeScalars where allowed.contains(scalar) {
            out.unicodeScalars.append(scalar)
        }
        return out
    }

    private static func englishLetters(_ word: String) -> String {
        var out = ""
        var stressed = false
        for ch in word {
            let piece: String
            switch ch {
            case "a": piece = "æ"
            case "e": piece = "ɛ"
            case "i": piece = "ɪ"
            case "o": piece = "ɑ"
            case "u": piece = "ʌ"
            case "g": piece = "ɡ"
            case "c": piece = "k"
            case "y": piece = "i"
            case "b", "d", "f", "h", "j", "k", "l", "m", "n", "p", "r", "s", "t", "v", "w", "z": piece = String(ch)
            default: continue
            }
            let vowel = "aeiouy".contains(ch)
            if vowel && !stressed {
                out.append("ˈ")
                stressed = true
            }
            out.append(piece)
        }
        return out
    }

    private struct Piece {
        var text: String
        var vowel: Bool
        var accented: Bool
    }

    private static func spanish(_ word: String, distinction: Bool) -> String {
        let chars = Array(word)
        var pieces: [Piece] = []
        var i = 0
        func vowelPiece(_ ch: Character) -> Piece {
            let accented = "áéíóú".contains(ch)
            let base: Character
            switch ch {
            case "á": base = "a"
            case "é": base = "e"
            case "í": base = "i"
            case "ó": base = "o"
            case "ú", "ü": base = "u"
            default: base = ch
            }
            return Piece(text: String(base), vowel: true, accented: accented)
        }
        while i < chars.count {
            let ch = chars[i]
            let next = i + 1 < chars.count ? chars[i + 1] : "\0"
            if ch == "c" && next == "h" { pieces.append(Piece(text: "ʧ", vowel: false, accented: false)); i += 2; continue }
            if ch == "l" && next == "l" { pieces.append(Piece(text: "ʝ", vowel: false, accented: false)); i += 2; continue }
            if ch == "r" && next == "r" { pieces.append(Piece(text: "r", vowel: false, accented: false)); i += 2; continue }
            if ch == "q" && next == "u" { pieces.append(Piece(text: "k", vowel: false, accented: false)); i += 2; continue }
            if ch == "g" && next == "ü" { pieces.append(Piece(text: "ɡw", vowel: false, accented: false)); i += 2; continue }
            if ch == "g" && next == "u" && i + 2 < chars.count && "eéií".contains(chars[i + 2]) {
                pieces.append(Piece(text: "ɡ", vowel: false, accented: false)); i += 2; continue
            }
            if ch == "h" { i += 1; continue }
            if ch == "ñ" { pieces.append(Piece(text: "ɲ", vowel: false, accented: false)); i += 1; continue }
            if ch == "c" && "eéií".contains(next) {
                pieces.append(Piece(text: distinction ? "θ" : "s", vowel: false, accented: false)); i += 1; continue
            }
            if ch == "z" { pieces.append(Piece(text: distinction ? "θ" : "s", vowel: false, accented: false)); i += 1; continue }
            if ch == "g" && "eéií".contains(next) { pieces.append(Piece(text: "x", vowel: false, accented: false)); i += 1; continue }
            if ch == "j" { pieces.append(Piece(text: "x", vowel: false, accented: false)); i += 1; continue }
            if ch == "v" { pieces.append(Piece(text: "β", vowel: false, accented: false)); i += 1; continue }
            if ch == "y" {
                let afterVowel = pieces.last?.vowel == true
                if afterVowel { pieces.append(vowelPiece("i")) } else { pieces.append(Piece(text: "ʝ", vowel: false, accented: false)) }
                i += 1; continue
            }
            if "aeiouáéíóúü".contains(ch) { pieces.append(vowelPiece(ch)); i += 1; continue }
            if ch == "r" { pieces.append(Piece(text: "ɾ", vowel: false, accented: false)); i += 1; continue }
            let map: [Character: String] = ["b": "b", "d": "d", "f": "f", "g": "ɡ", "k": "k", "l": "l", "m": "m", "n": "n", "p": "p", "s": "s", "t": "t", "w": "w", "x": "ks", "c": "k"]
            if let mapped = map[ch] { pieces.append(Piece(text: mapped, vowel: false, accented: false)) }
            i += 1
        }
        for index in pieces.indices where pieces[index].text == "ɾ" {
            let afterVowel = index > 0 && pieces[index - 1].vowel
            if !afterVowel { pieces[index].text = "r" }
        }
        return keep(stressed(pieces, word: word))
    }

    private static func portuguese(_ word: String) -> String {
        let chars = Array(word)
        var pieces: [Piece] = []
        var i = 0
        func bare(_ text: String, vowel: Bool, accented: Bool = false) {
            pieces.append(Piece(text: text, vowel: vowel, accented: accented))
        }
        while i < chars.count {
            let ch = chars[i]
            let next = i + 1 < chars.count ? chars[i + 1] : "\0"
            if ch == "n" && next == "h" { bare("ɲ", vowel: false); i += 2; continue }
            if ch == "l" && next == "h" { bare("ʎ", vowel: false); i += 2; continue }
            if ch == "c" && next == "h" { bare("ʃ", vowel: false); i += 2; continue }
            if ch == "r" && next == "r" { bare("x", vowel: false); i += 2; continue }
            if ch == "ã" && next == "o" { bare("ɐ̃w", vowel: true, accented: true); i += 2; continue }
            if ch == "ã" && next == "e" { bare("ɐ̃j", vowel: true, accented: true); i += 2; continue }
            if ch == "õ" && next == "e" { bare("õj", vowel: true, accented: true); i += 2; continue }
            if ch == "q" && next == "u" { bare("k", vowel: false); i += 2; continue }
            if ch == "ç" { bare("s", vowel: false); i += 1; continue }
            if ch == "h" { i += 1; continue }
            if ch == "c" && "eéií".contains(next) { bare("s", vowel: false); i += 1; continue }
            if ch == "g" && "eéií".contains(next) { bare("ʒ", vowel: false); i += 1; continue }
            if ch == "j" { bare("ʒ", vowel: false); i += 1; continue }
            if ch == "x" { bare("ʃ", vowel: false); i += 1; continue }
            if "áéíóúâêô".contains(ch) || "aeiouãõ".contains(ch) {
                let accented = "áéíóúâêôãõ".contains(ch)
                let base: String
                switch ch {
                case "á", "â", "ã": base = ch == "ã" ? "ɐ̃" : "a"
                case "é", "ê": base = "e"
                case "í": base = "i"
                case "ó", "ô", "õ": base = ch == "õ" ? "õ" : "o"
                case "ú": base = "u"
                default: base = String(ch)
                }
                bare(base, vowel: true, accented: accented)
                i += 1
                continue
            }
            if ch == "r" { bare("ɾ", vowel: false); i += 1; continue }
            let map: [Character: String] = ["b": "b", "d": "d", "f": "f", "g": "ɡ", "k": "k", "l": "l", "m": "m", "n": "n", "p": "p", "s": "s", "t": "t", "v": "v", "z": "z", "c": "k"]
            if let mapped = map[ch] { bare(mapped, vowel: false) }
            i += 1
        }
        for index in pieces.indices where pieces[index].text == "ɾ" {
            if index == 0 { pieces[index].text = "x" }
        }
        return keep(stressed(pieces, word: word))
    }

    private static func stressed(_ pieces: [Piece], word: String) -> String {
        let vowels = pieces.indices.filter { pieces[$0].vowel }
        guard !vowels.isEmpty else { return pieces.map(\.text).joined() }
        let stressed: Int
        if let accented = vowels.first(where: { pieces[$0].accented }) {
            stressed = accented
        } else {
            let ending = word.last ?? " "
            let penultimate = "aeiouáéíóúãõâêôyn s".contains(ending)
            if penultimate && vowels.count >= 2 {
                stressed = vowels[vowels.count - 2]
            } else {
                stressed = vowels[vowels.count - 1]
            }
        }
        var out = ""
        for (index, piece) in pieces.enumerated() {
            if index == stressed { out.append("ˈ") }
            out.append(piece.text)
        }
        return out
    }
}

/// Speaks with the downloaded sherpa-onnx program when the model is on disk.
/// Captions are sent by the engine whether or not this returns audio.
public final class KokoroSpeaker: Speaking {
    public let dataDirectory: URL
    private var english: [String: String]?

    public init(dataDirectory: URL) {
        self.dataDirectory = dataDirectory
    }

    public func supports(_ code: String) -> Bool {
        KokoroVoice.speaks(code) && KokoroVoice.ready(dataDirectory)
    }

    public func synthesize(_ text: String, language: String) -> [Float] {
        guard supports(language) else { return [] }
        let trimmed = String(text.prefix(400)).trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { return [] }
        let body = KokoroG2P.lexicon(text: trimmed, language: language, english: loadEnglish())
        if body.isEmpty { return [] }
        let scratch = dataDirectory.appendingPathComponent("tmp", isDirectory: true)
        try? FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: true)
        let lexicon = scratch.appendingPathComponent("utterance-lexicon.txt")
        let wav = scratch.appendingPathComponent("utterance.wav")
        guard let command = KokoroVoice.command(dataDirectory: dataDirectory, lexicon: lexicon, wav: wav, text: trimmed, language: language) else {
            return []
        }
        do {
            try body.write(to: lexicon, atomically: true, encoding: .utf8)
        } catch {
            return []
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: command.executable)
        process.arguments = command.arguments
        var environment = ProcessInfo.processInfo.environment
        environment["LD_LIBRARY_PATH"] = command.libraryDirectory
        environment["DYLD_LIBRARY_PATH"] = command.libraryDirectory
        process.environment = environment
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            return []
        }
        process.waitUntilExit()
        guard process.terminationStatus == 0, let data = try? Data(contentsOf: wav), let decoded = AudioMath.pcm16(fromWAV: data) else {
            return []
        }
        return AudioMath.resampleLinear(decoded.samples, from: decoded.rate, to: AudioMath.sampleRate)
    }

    private func loadEnglish() -> [String: String] {
        if let english { return english }
        let url = KokoroVoice.modelDirectory(dataDirectory).appendingPathComponent("us_gold.json")
        let parsed = (try? Data(contentsOf: url)).map { KokoroG2P.englishLexicon(from: $0) } ?? [:]
        english = parsed
        return parsed
    }
}
