import Foundation

/// Every model the native app can download, one list per stage.
///
/// Sizes and SHA-256 values were read from the Hugging Face file listings on 2026-12-08.
/// Only models whose licenses allow commercial use are listed. A test checks that.
/// Weights are never in the app bundle. They download at runtime into the app's data folder.
public enum ModelStage: String, CaseIterable, Codable {
    case speech
    case translation
    case assistant
    case voice

    public var title: String {
        switch self {
        case .speech: return "Speech recognition"
        case .translation: return "Translation"
        case .assistant: return "Helper assistant (summaries, Forge)"
        case .voice: return "Spoken voice"
        }
    }
}

/// What runs a model. Helper programs are bundled with the app and are not linked into it.
public enum ModelRunner: String, Codable {
    case whisperServer
    case llamaServer
    case kokoro
    case apple
    case off
}

public struct ModelFile: Equatable {
    public var url: String
    public var relativePath: String
    public var bytes: Int64
    public var sha256: String

    public init(url: String, relativePath: String, bytes: Int64, sha256: String) {
        self.url = url
        self.relativePath = relativePath
        self.bytes = bytes
        self.sha256 = sha256
    }
}

public struct ModelOption: Equatable, Identifiable {
    public var id: String
    public var stage: ModelStage
    public var name: String
    public var detail: String
    public var runner: ModelRunner
    /// Files saved as-is. Empty for Apple, Off, and Kokoro (Kokoro is an archive, see KokoroVoice).
    public var files: [ModelFile]
    public var license: String
    public var licenseURL: String
    /// True only when the license allows use in a paid or commercial product.
    public var commercialUse: Bool
    /// Our rule of thumb for the smallest Mac memory that runs this well beside the other stages.
    public var minimumMemoryGB: Int

    /// Bytes fetched from the internet.
    public var downloadBytes: Int64 {
        if runner == .kokoro { return KokoroVoice.modelArchive.bytes + KokoroVoice.englishLexicon.bytes }
        return files.reduce(0) { $0 + $1.bytes }
    }

    /// Bytes kept on disk once installed.
    public var diskBytes: Int64 {
        if runner == .kokoro { return KokoroVoice.keptModelBytes.values.reduce(0, +) + KokoroVoice.englishLexicon.bytes }
        return files.reduce(0) { $0 + $1.bytes }
    }

    public var needsDownload: Bool { runner == .whisperServer || runner == .llamaServer || runner == .kokoro }
}

public enum ModelCatalog {
    static let whisperLicense = "MIT (OpenAI Whisper weights, ggml conversion by ggerganov/whisper.cpp)"
    static let whisperLicenseURL = "https://huggingface.co/ggerganov/whisper.cpp"
    static let gemmaLicense = "Gemma Terms of Use (commercial use allowed under the terms). Accepted by the owner on Dec 7, 2026. Quantized by mradermacher."
    static let gemmaLicenseURL = "https://ai.google.dev/gemma/terms"
    static let qwenLicense = "Apache-2.0 (Qwen3)"
    static let qwenLicenseURL = "https://huggingface.co/Qwen/Qwen3-1.7B-GGUF"

    private static func whisper(_ id: String, _ name: String, _ detail: String, file: String, bytes: Int64, sha: String, memory: Int) -> ModelOption {
        ModelOption(
            id: id, stage: .speech, name: name, detail: detail, runner: .whisperServer,
            files: [ModelFile(url: "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/\(file)",
                              relativePath: "models/whisper/\(file)", bytes: bytes, sha256: sha)],
            license: whisperLicense, licenseURL: whisperLicenseURL, commercialUse: true, minimumMemoryGB: memory
        )
    }

    private static func llama(_ id: String, _ stage: ModelStage, _ name: String, _ detail: String, url: String, folder: String,
                              bytes: Int64, sha: String, license: String, licenseURL: String, memory: Int) -> ModelOption {
        let file = String(url.split(separator: "/").last ?? "")
        return ModelOption(
            id: id, stage: stage, name: name, detail: detail, runner: .llamaServer,
            files: [ModelFile(url: url, relativePath: "models/\(folder)/\(file)", bytes: bytes, sha256: sha)],
            license: license, licenseURL: licenseURL, commercialUse: true, minimumMemoryGB: memory
        )
    }

    public static let all: [ModelOption] = [
        // Speech. Multilingual models only, because the preacher's language can change.
        whisper("whisper-base-q8", "Whisper Base", "Fastest and smallest. Least accurate. For 8 GB Macs that also translate.",
                file: "ggml-base-q8_0.bin", bytes: 81_768_585, sha: "c577b9a86e7e048a0b7eada054f4dd79a56bbfa911fbdacf900ac5b567cbb7d9", memory: 8),
        whisper("whisper-small-q8", "Whisper Small", "Good balance for 8 GB Macs.",
                file: "ggml-small-q8_0.bin", bytes: 264_464_607, sha: "49c8fb02b65e6049d5fa6c04f81f53b867b5ec9540406812c643f177317f779f", memory: 8),
        whisper("whisper-medium-q5", "Whisper Medium", "More accurate than Small, slower than Large v3 Turbo.",
                file: "ggml-medium-q5_0.bin", bytes: 539_212_467, sha: "19fea4b380c3a618ec4723c3eef2eb785ffba0d0538cf43f8f235e7b3b34220f", memory: 12),
        whisper("whisper-large-v3-turbo-q5", "Whisper Large v3 Turbo (Q5)", "The default. Near Large v3 accuracy at live speed.",
                file: "ggml-large-v3-turbo-q5_0.bin", bytes: 574_041_195, sha: "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2", memory: 12),
        whisper("whisper-large-v3-turbo-q8", "Whisper Large v3 Turbo (Q8)", "Slightly better than Q5. Needs more memory.",
                file: "ggml-large-v3-turbo-q8_0.bin", bytes: 874_188_075, sha: "317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1", memory: 24),
        whisper("whisper-large-v3-q5", "Whisper Large v3 (Q5)", "Most accurate. Slower, so captions can lag on smaller Macs.",
                file: "ggml-large-v3-q5_0.bin", bytes: 1_081_140_203, sha: "d75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1", memory: 32),
        ModelOption(id: "apple-speech", stage: .speech, name: "Apple on-device speech", detail: "Built into macOS. No download here. Fewer languages than Whisper.",
                    runner: .apple, files: [], license: "Apple macOS frameworks", licenseURL: "https://www.apple.com/legal/sla/",
                    commercialUse: true, minimumMemoryGB: 8),

        // Translation.
        llama("translategemma-4b-q4km", .translation, "TranslateGemma 4B (Q4_K_M)", "The default. Good quality, fits 8 GB Macs.",
              url: "https://huggingface.co/mradermacher/translategemma-4b-it-GGUF/resolve/main/translategemma-4b-it.Q4_K_M.gguf", folder: "mt",
              bytes: 2_489_909_760, sha: "81200d03e843d2ec1ece6eeafe7d13cb6e5211e1fcd336ade55790b683a08330",
              license: gemmaLicense, licenseURL: gemmaLicenseURL, memory: 8),
        llama("translategemma-4b-q8", .translation, "TranslateGemma 4B (Q8_0)", "Same model, less compression. A little better, about 1.6 GB bigger.",
              url: "https://huggingface.co/mradermacher/translategemma-4b-it-GGUF/resolve/main/translategemma-4b-it.Q8_0.gguf", folder: "mt",
              bytes: 4_130_417_920, sha: "f5006ddf207becaace1668113a61b31cf8b2e03f0f0baa0d1ca37eb8371d4bc1",
              license: gemmaLicense, licenseURL: gemmaLicenseURL, memory: 24),
        llama("translategemma-12b-q4km", .translation, "TranslateGemma 12B (Q4_K_M)", "Best translations. For Macs with 48 GB of memory or more.",
              url: "https://huggingface.co/mradermacher/translategemma-12b-it-GGUF/resolve/main/translategemma-12b-it.Q4_K_M.gguf", folder: "mt",
              bytes: 7_300_794_112, sha: "b7aac4b4be7ab0c49b6556c29c4467e74313df7f1e95d9f9676bb2adf0afa528",
              license: gemmaLicense, licenseURL: gemmaLicenseURL, memory: 48),
        ModelOption(id: "apple-translation", stage: .translation, name: "Apple Translation", detail: "Built into macOS. Language packs download through System Settings.",
                    runner: .apple, files: [], license: "Apple macOS frameworks", licenseURL: "https://www.apple.com/legal/sla/",
                    commercialUse: true, minimumMemoryGB: 8),

        // Helper assistant.
        llama("qwen3-0.6b-q8", .assistant, "Qwen3 0.6B (Q8_0)", "Smallest helper. Short answers only.",
              url: "https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q8_0.gguf", folder: "llm",
              bytes: 639_446_688, sha: "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031",
              license: qwenLicense, licenseURL: "https://huggingface.co/Qwen/Qwen3-0.6B-GGUF", memory: 8),
        llama("qwen3-1.7b-q8", .assistant, "Qwen3 1.7B (Q8_0)", "The default helper for summaries and sermon packs.",
              url: "https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q8_0.gguf", folder: "llm",
              bytes: 1_834_426_016, sha: "061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a",
              license: qwenLicense, licenseURL: qwenLicenseURL, memory: 16),
        llama("qwen3-4b-q4km", .assistant, "Qwen3 4B (Q4_K_M)", "Better summaries. Needs more memory.",
              url: "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf", folder: "llm",
              bytes: 2_497_280_256, sha: "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5",
              license: qwenLicense, licenseURL: "https://huggingface.co/Qwen/Qwen3-4B-GGUF", memory: 24),
        ModelOption(id: "assistant-off", stage: .assistant, name: "No helper", detail: "Turns the helper off and saves memory. Captions and translation still work.",
                    runner: .off, files: [], license: "", licenseURL: "", commercialUse: true, minimumMemoryGB: 0),

        // Spoken voice.
        ModelOption(id: "kokoro-82m", stage: .voice, name: "Kokoro voice", detail: "Natural voice for English, Spanish, and Brazilian Portuguese.",
                    runner: .kokoro, files: [], license: "Apache-2.0 (Kokoro-82M weights, Misaki word list, sherpa-onnx)",
                    licenseURL: "https://huggingface.co/hexgrad/Kokoro-82M", commercialUse: true, minimumMemoryGB: 8),
        ModelOption(id: "apple-voice", stage: .voice, name: "Apple system voice", detail: "Built into macOS. No download here.",
                    runner: .apple, files: [], license: "Apple macOS frameworks", licenseURL: "https://www.apple.com/legal/sla/",
                    commercialUse: true, minimumMemoryGB: 0),
        ModelOption(id: "voice-off", stage: .voice, name: "Captions only", detail: "No spoken audio. Phones still get captions.",
                    runner: .off, files: [], license: "", licenseURL: "", commercialUse: true, minimumMemoryGB: 0),
    ]

    public static func option(_ id: String) -> ModelOption? { all.first { $0.id == id } }

    public static func options(for stage: ModelStage) -> [ModelOption] { all.filter { $0.stage == stage } }

    /// Recommended picks for a Mac with this much memory. These are our defaults, not measurements.
    public static func recommended(memoryBytes: UInt64) -> ModelSelection {
        let gb = Double(memoryBytes) / 1_073_741_824
        if gb < 12 {
            return ModelSelection(speech: "whisper-small-q8", translation: "translategemma-4b-q4km", assistant: "assistant-off", voice: "kokoro-82m")
        }
        if gb < 24 {
            return ModelSelection(speech: "whisper-large-v3-turbo-q5", translation: "translategemma-4b-q4km", assistant: "qwen3-1.7b-q8", voice: "kokoro-82m")
        }
        if gb < 48 {
            return ModelSelection(speech: "whisper-large-v3-turbo-q8", translation: "translategemma-4b-q8", assistant: "qwen3-4b-q4km", voice: "kokoro-82m")
        }
        return ModelSelection(speech: "whisper-large-v3-turbo-q8", translation: "translategemma-12b-q4km", assistant: "qwen3-4b-q4km", voice: "kokoro-82m")
    }
}

/// The model picked for each stage. Saved as models.json in the data folder.
public struct ModelSelection: Codable, Equatable {
    public var speech: String
    public var translation: String
    public var assistant: String
    public var voice: String

    public init(speech: String, translation: String, assistant: String, voice: String) {
        self.speech = speech
        self.translation = translation
        self.assistant = assistant
        self.voice = voice
    }

    public static let fileName = "models.json"

    public func id(for stage: ModelStage) -> String {
        switch stage {
        case .speech: return speech
        case .translation: return translation
        case .assistant: return assistant
        case .voice: return voice
        }
    }

    public mutating func set(_ id: String, for stage: ModelStage) {
        guard let option = ModelCatalog.option(id), option.stage == stage else { return }
        switch stage {
        case .speech: speech = id
        case .translation: translation = id
        case .assistant: assistant = id
        case .voice: voice = id
        }
    }

    public func option(for stage: ModelStage) -> ModelOption? { ModelCatalog.option(id(for: stage)) }

    /// Reads models.json. Unknown or wrong-stage ids fall back to the recommendation for this Mac.
    /// With no file, a box that used the old "apple" engine setting keeps Apple speech, translation, and voice.
    public static func load(dataDirectory: URL, memoryBytes: UInt64, legacyEngine: String = "models") -> ModelSelection {
        let recommended = ModelCatalog.recommended(memoryBytes: memoryBytes)
        let url = dataDirectory.appendingPathComponent(fileName)
        guard let data = try? Data(contentsOf: url),
              let saved = try? JSONDecoder().decode(ModelSelection.self, from: data) else {
            var out = recommended
            if legacyEngine == "apple" { out.useApple() }
            return out
        }
        var out = recommended
        for stage in ModelStage.allCases {
            out.set(saved.id(for: stage), for: stage)
        }
        return out
    }

    public func save(dataDirectory: URL) throws {
        try FileManager.default.createDirectory(at: dataDirectory, withIntermediateDirectories: true)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try encoder.encode(self).write(to: dataDirectory.appendingPathComponent(Self.fileName), options: .atomic)
    }

    public mutating func useApple() {
        speech = "apple-speech"
        translation = "apple-translation"
        voice = "apple-voice"
    }

    public var dictionary: [String: String] {
        ["speech": speech, "translation": translation, "assistant": assistant, "voice": voice]
    }
}

/// Checks and removes downloaded model files. Downloading is done by the app.
public enum ModelStore {
    public enum Status: String {
        case builtIn = "built_in"
        case installed
        case partial
        case missing
    }

    public static func status(_ option: ModelOption, dataDirectory: URL) -> Status {
        switch option.runner {
        case .apple, .off: return .builtIn
        case .kokoro:
            if KokoroVoice.modelReady(dataDirectory) { return .installed }
            let any = FileManager.default.fileExists(atPath: KokoroVoice.modelDirectory(dataDirectory).path)
            return any ? .partial : .missing
        case .whisperServer, .llamaServer:
            var present = 0
            var complete = 0
            for file in option.files {
                guard let url = MacModelStack.fileURL(dataDirectory: dataDirectory, relativePath: file.relativePath),
                      FileManager.default.fileExists(atPath: url.path) else { continue }
                present += 1
                if fileSize(url) == file.bytes { complete += 1 }
            }
            if complete == option.files.count && !option.files.isEmpty { return .installed }
            return present > 0 ? .partial : .missing
        }
    }

    public static func isReady(_ option: ModelOption, dataDirectory: URL) -> Bool {
        let s = status(option, dataDirectory: dataDirectory)
        return s == .installed || s == .builtIn
    }

    public static func installedBytes(_ option: ModelOption, dataDirectory: URL) -> Int64 {
        var urls: [URL] = []
        if option.runner == .kokoro {
            let dir = KokoroVoice.modelDirectory(dataDirectory)
            urls = ((try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? [])
        } else {
            urls = option.files.compactMap { MacModelStack.fileURL(dataDirectory: dataDirectory, relativePath: $0.relativePath) }
        }
        return urls.reduce(0) { $0 + max(0, fileSize($1)) }
    }

    /// Deletes the option's files. Built-in options have nothing to delete.
    public static func delete(_ option: ModelOption, dataDirectory: URL) throws {
        let fm = FileManager.default
        switch option.runner {
        case .apple, .off:
            return
        case .kokoro:
            let dir = KokoroVoice.modelDirectory(dataDirectory)
            if fm.fileExists(atPath: dir.path) { try fm.removeItem(at: dir) }
        case .whisperServer, .llamaServer:
            for file in option.files {
                guard let url = MacModelStack.fileURL(dataDirectory: dataDirectory, relativePath: file.relativePath) else { continue }
                if fm.fileExists(atPath: url.path) { try fm.removeItem(at: url) }
            }
        }
    }

    /// Compares each file's SHA-256 with the catalog. The hasher is passed in so the app can use CryptoKit.
    public static func verify(_ option: ModelOption, dataDirectory: URL, sha256: (URL) throws -> String) rethrows -> Bool {
        switch option.runner {
        case .apple, .off:
            return true
        case .kokoro:
            guard KokoroVoice.modelReady(dataDirectory) else { return false }
            let lexicon = dataDirectory.appendingPathComponent(KokoroVoice.englishLexicon.relativePath)
            return try sha256(lexicon) == KokoroVoice.englishLexicon.sha256
        case .whisperServer, .llamaServer:
            for file in option.files {
                guard let url = MacModelStack.fileURL(dataDirectory: dataDirectory, relativePath: file.relativePath),
                      fileSize(url) == file.bytes else { return false }
                if try sha256(url).lowercased() != file.sha256.lowercased() { return false }
            }
            return !option.files.isEmpty
        }
    }

    /// The catalog with what is on disk, for the console and the app.
    public static func report(dataDirectory: URL, selection: ModelSelection, memoryBytes: UInt64) -> [String: Any] {
        let recommended = ModelCatalog.recommended(memoryBytes: memoryBytes)
        var stages: [[String: Any]] = []
        for stage in ModelStage.allCases {
            let options: [[String: Any]] = ModelCatalog.options(for: stage).map { option in
                [
                    "id": option.id, "name": option.name, "detail": option.detail,
                    "runner": option.runner.rawValue, "download_bytes": option.downloadBytes,
                    "disk_bytes": option.diskBytes, "license": option.license, "license_url": option.licenseURL,
                    "status": status(option, dataDirectory: dataDirectory).rawValue,
                    "selected": selection.id(for: stage) == option.id,
                    "recommended": recommended.id(for: stage) == option.id,
                    "min_memory_gb": option.minimumMemoryGB,
                ]
            }
            stages.append(["stage": stage.rawValue, "title": stage.title, "options": options])
        }
        return [
            "memory_gb": Int((Double(memoryBytes) / 1_073_741_824).rounded()),
            "selection": selection.dictionary,
            "recommended": recommended.dictionary,
            "stages": stages,
        ]
    }

    public static func fileSize(_ url: URL) -> Int64 {
        guard let attributes = try? FileManager.default.attributesOfItem(atPath: url.path),
              let size = attributes[.size] as? NSNumber else { return -1 }
        return size.int64Value
    }
}

/// Where the bundled helper programs live. The app sets this to Contents/Helpers.
/// When it is nil (tests, Linux), the old data-folder location bin/ is used.
public enum HelperPrograms {
    public static var directory: URL?

    public static func url(_ name: String, dataDirectory: URL) -> URL {
        if let directory { return directory.appendingPathComponent(name) }
        if name == "sherpa-onnx-offline-tts" {
            return KokoroVoice.binaryDirectory(dataDirectory).appendingPathComponent(name)
        }
        return dataDirectory.appendingPathComponent("bin").appendingPathComponent(name)
    }
}
