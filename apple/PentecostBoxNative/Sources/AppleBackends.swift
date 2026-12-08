import AVFoundation
import Foundation
import NaturalLanguage
import PentecostEngine
import Speech
import Translation

/// On-device speech. SpeechTranscriber is locale-scoped, so automatic language
/// identification still uses the words (NLLanguageRecognizer), the same path the
/// server uses when Whisper does not name the language.
///
/// Documented API (macOS 26): SpeechTranscriber, SpeechAnalyzer, AssetInventory,
/// AnalyzerInputConverter. This file has not been compiled here; the first
/// Codemagic build is the compile check.
final class AppleSpeechRecognizer: SpeechRecognizing {
    func transcribe(samples: [Float], whisperLanguage: String, segmentID: Int) -> Recognition {
        let box = LockedValue(Recognition(text: "", language: "", confidence: 0))
        let sem = DispatchSemaphore(value: 0)
        Task {
            let value = await Self.recognize(samples: samples, whisperLanguage: whisperLanguage)
            box.set(value)
            sem.signal()
        }
        _ = sem.wait(timeout: .now() + 12)
        return box.get()
    }

    private static func recognize(samples: [Float], whisperLanguage: String) async -> Recognition {
        let locale = speechLocale(whisperLanguage)
        guard let supported = await SpeechTranscriber.supportedLocale(equivalentTo: locale) else {
            return Recognition(text: "", language: "", confidence: 0)
        }
        let transcriber = SpeechTranscriber(locale: supported, preset: .transcription)
        do {
            if let request = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
                try await request.downloadAndInstall()
            }
            let (stream, continuation) = AsyncStream.makeStream(of: AnalyzerInput.self)
            let analyzer = SpeechAnalyzer(modules: [transcriber])
            // Official sample uses this value directly (not optional).
            // https://developer.apple.com/documentation/speech/speechanalyzer
            // bestAvailableAudioFormat returns AVAudioFormat?; nil means the module assets are not installed.
            guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [transcriber]) else {
                return Recognition(text: "", language: "", confidence: 0)
            }
            let audioFormat = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 1, interleaved: false)
            guard let audioFormat, let buffer = AVAudioPCMBuffer(pcmFormat: audioFormat, frameCapacity: AVAudioFrameCount(samples.count)) else {
                return Recognition(text: "", language: "", confidence: 0)
            }
            buffer.frameLength = AVAudioFrameCount(samples.count)
            if let channel = buffer.floatChannelData?.pointee {
                samples.withUnsafeBufferPointer { src in
                    if let base = src.baseAddress { channel.update(from: base, count: samples.count) }
                }
            }
            // AnalyzerInputConverter is a macOS 27 type. On macOS 26 the buffer has to be
            // converted with AVAudioConverter and wrapped in AnalyzerInput.
            guard let audioConverter = AVAudioConverter(from: audioFormat, to: format) else {
                return Recognition(text: "", language: "", confidence: 0)
            }
            let ratio = format.sampleRate / audioFormat.sampleRate
            let outCapacity = AVAudioFrameCount((Double(buffer.frameLength) * ratio).rounded(.up)) + 1
            guard let converted = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: max(outCapacity, 1)) else {
                return Recognition(text: "", language: "", confidence: 0)
            }
            var didProvide = false
            var convertError: NSError?
            let status = audioConverter.convert(to: converted, error: &convertError) { _, outStatus in
                if didProvide {
                    outStatus.pointee = .noDataNow
                    return nil
                }
                didProvide = true
                outStatus.pointee = .haveData
                return buffer
            }
            if status == .error || convertError != nil {
                return Recognition(text: "", language: "", confidence: 0)
            }
            continuation.yield(AnalyzerInput(buffer: converted))
            continuation.finish()
            var text = ""
            let reader = Task {
                for try await result in transcriber.results where result.isFinal {
                    text = String(result.text.characters)
                }
            }
            let last = try await analyzer.analyzeSequence(stream)
            if let last {
                try await analyzer.finalizeAndFinish(through: last)
            }
            try await reader.value
            // Empty language lets the engine name it from the words when the operator chose Auto.
            let reported = whisperLanguage.isEmpty ? "" : whisperLanguage
            return Recognition(text: text, language: reported, confidence: text.isEmpty ? 0 : 0.8)
        } catch {
            return Recognition(text: "", language: "", confidence: 0)
        }
    }

    private static func speechLocale(_ whisper: String) -> Locale {
        switch whisper {
        case "", "en": return Locale(identifier: "en_US")
        case "pt": return Locale(identifier: "pt_BR")
        case "zh": return Locale(identifier: "zh_Hans")
        default: return Locale(identifier: whisper)
        }
    }
}

/// On-device translation. macOS 26: TranslationSession(installedSource:target:).
/// Languages that are not installed yet throw; the caller then shows the original words.
final class AppleTranslator: Translating {
    func translate(_ text: String, from fromCode: String, to toCode: String) -> String {
        let box = LockedValue(text)
        let sem = DispatchSemaphore(value: 0)
        Task {
            let value = await Self.translate(text, from: fromCode, to: toCode)
            box.set(value)
            sem.signal()
        }
        _ = sem.wait(timeout: .now() + 8)
        return box.get()
    }

    private static func translate(_ text: String, from fromCode: String, to toCode: String) async -> String {
        let source = Locale.Language(identifier: fromCode)
        let target = Locale.Language(identifier: toCode)
        let session = TranslationSession(installedSource: source, target: target)
        do {
            let response = try await session.translate(text)
            return response.targetText
        } catch {
            return text
        }
    }
}

final class AppleLanguageID: LanguageIdentifying {
    private let fallback = HeuristicLanguageID()

    func identify(_ text: String, minProbability: Double) -> (code: String, probability: Double) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.count < 4 { return ("", 0) }
        let recognizer = NLLanguageRecognizer()
        recognizer.processString(trimmed)
        guard let language = recognizer.dominantLanguage else {
            return fallback.identify(text, minProbability: minProbability)
        }
        let probability = recognizer.languageHypotheses(withMaximum: 1)[language] ?? 0
        if probability < minProbability {
            return ("", probability)
        }
        return (Self.whisperCode(language), probability)
    }

    private static func whisperCode(_ language: NLLanguage) -> String {
        switch language {
        case .english: return "en"
        case .spanish: return "es"
        case .portuguese: return "pt"
        case .french: return "fr"
        case .german: return "de"
        case .italian: return "it"
        case .russian: return "ru"
        case .ukrainian: return "uk"
        case .polish: return "pl"
        case .romanian: return "ro"
        case .dutch: return "nl"
        case .arabic: return "ar"
        case .persian: return "fa"
        case .hebrew: return "he"
        case .turkish: return "tr"
        case .simplifiedChinese, .traditionalChinese: return "zh"
        case .japanese: return "ja"
        case .korean: return "ko"
        case .vietnamese: return "vi"
        case .thai: return "th"
        case .indonesian: return "id"
        case .malay: return "ms"
        case .hindi: return "hi"
        case .urdu: return "ur"
        case .bengali: return "bn"
        case .tamil: return "ta"
        case .telugu: return "te"
        case .burmese: return "my"
        case .khmer: return "km"
        default:
            // Swahili and any newer language come through the identifier, not a named case.
            return language.rawValue.split(separator: "-").first.map(String.init) ?? ""
        }
    }
}

final class AppleSpeaker: Speaking {
    func supports(_ code: String) -> Bool {
        let base = LanguageCatalog.base(code)
        return AVSpeechSynthesisVoice.speechVoices().contains { voice in
            voice.language == code || voice.language.hasPrefix(base)
        }
    }

    func synthesize(_ text: String, language: String) -> [Float] {
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = AVSpeechSynthesisVoice(language: language) ?? AVSpeechSynthesisVoice(language: LanguageCatalog.base(language))
        let box = LockedValue<[Float]>([])
        let sem = DispatchSemaphore(value: 0)
        let synth = AVSpeechSynthesizer()
        synth.write(utterance) { buffer in
            guard let pcm = buffer as? AVAudioPCMBuffer else {
                sem.signal()
                return
            }
            if pcm.frameLength == 0 {
                sem.signal()
                return
            }
            guard let channel = pcm.floatChannelData?.pointee else { return }
            let count = Int(pcm.frameLength)
            var samples = [Float](repeating: 0, count: count)
            samples.withUnsafeMutableBufferPointer { dst in
                if let base = dst.baseAddress { base.update(from: channel, count: count) }
            }
            let rate = Int(pcm.format.sampleRate)
            let converted = AudioMath.linearResample(samples, from: rate, to: 16_000)
            box.set(box.get() + converted)
        }
        _ = sem.wait(timeout: .now() + 8)
        return box.get()
    }
}

final class AppleAudioMeter: AudioMetering {
    func measure(seconds: Double) -> (averageDB: Double, peakDB: Double, error: String?) {
        let engine = AVAudioEngine()
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        var levels: [Double] = []
        let lock = NSLock()
        input.installTap(onBus: 0, bufferSize: 2048, format: format) { buffer, _ in
            let floats = MicCapture.monoFloats(buffer)
            let db = AudioMath.rmsDB(floats)
            lock.lock()
            levels.append(db)
            lock.unlock()
        }
        do {
            try engine.start()
        } catch {
            return (averageDB: -120, peakDB: -120, error: error.localizedDescription)
        }
        Thread.sleep(forTimeInterval: seconds)
        engine.stop()
        input.removeTap(onBus: 0)
        if levels.isEmpty { return (averageDB: -120, peakDB: -120, error: "no audio") }
        let avg = levels.reduce(0, +) / Double(levels.count)
        let peak = levels.max() ?? -120
        return (averageDB: avg, peakDB: peak, error: nil)
    }
}

final class MicCapture {
    private let engine = AVAudioEngine()

    func start(_ onSamples: @escaping ([Float]) -> Void) throws {
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0, format.channelCount > 0 else {
            throw MicError.noInput
        }
        input.installTap(onBus: 0, bufferSize: 2048, format: format) { buffer, _ in
            let floats = Self.monoFloats(buffer)
            let rate = Int(format.sampleRate)
            onSamples(AudioMath.linearResample(floats, from: rate, to: 16_000))
        }
        engine.prepare()
        try engine.start()
    }

    func stop() {
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
    }

    static func monoFloats(_ buffer: AVAudioPCMBuffer) -> [Float] {
        guard let channels = buffer.floatChannelData else { return [] }
        let frames = Int(buffer.frameLength)
        let count = Int(buffer.format.channelCount)
        if count <= 1 {
            return Array(UnsafeBufferPointer(start: channels[0], count: frames))
        }
        var mixed = [Float](repeating: 0, count: frames)
        for frame in 0..<frames {
            var sum: Float = 0
            for channel in 0..<count { sum += channels[channel][frame] }
            mixed[frame] = sum / Float(count)
        }
        return mixed
    }

    enum MicError: LocalizedError {
        case noInput
        var errorDescription: String? { "This Mac has no microphone input." }
    }
}

private final class LockedValue<T> {
    private var value: T
    private let lock = NSLock()
    init(_ value: T) { self.value = value }
    func get() -> T { lock.lock(); defer { lock.unlock() }; return value }
    func set(_ value: T) { lock.lock(); self.value = value; lock.unlock() }
}
