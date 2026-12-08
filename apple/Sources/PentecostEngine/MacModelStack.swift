import Foundation

/// The Mac model stack. These are the same files the Python `mac-apple-silicon` profile downloads.
/// Nothing here is a model weight. Weights are fetched on first run into Application Support.
public enum MacModelStack {
    public struct File: Equatable {
        public var id: String
        public var url: String
        public var relativePath: String
        public var bytes: Int64
        public var license: String
        /// True when the file may be redistributed. Gemma weights are "terms": allowed only with the Gemma terms.
        public var redistribute: String
        public var role: String
    }

    public struct Runtime: Equatable {
        public var id: String
        public var license: String
        public var gpl: Bool
        /// GPL code is never compiled into this app. A GPL tool may only be a program the operator installs themselves.
        public var linkedIntoApp: Bool
        public var loads: String
        public var note: String
    }

    /// Speech, translation, and the small assistant. About 4.6 GB together.
    public static let requiredModels: [File] = [
        File(
            id: "whisper-large-v3-turbo-q5",
            url: "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
            relativePath: "models/whisper/ggml-large-v3-turbo-q5_0.bin",
            bytes: 574_041_195,
            license: "MIT (OpenAI Whisper weights)",
            redistribute: "yes",
            role: "speech"
        ),
        File(
            id: "translategemma-4b-q4km",
            url: "https://huggingface.co/mradermacher/translategemma-4b-it-GGUF/resolve/main/translategemma-4b-it.Q4_K_M.gguf",
            relativePath: "models/mt/translategemma-4b-it.Q4_K_M.gguf",
            bytes: 2_489_909_760,
            license: "Gemma Terms of Use (https://ai.google.dev/gemma/terms); quantized by mradermacher",
            redistribute: "terms",
            role: "translation"
        ),
        File(
            id: "qwen3-1.7b-q8",
            url: "https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q8_0.gguf",
            relativePath: "models/llm/Qwen3-1.7B-Q8_0.gguf",
            bytes: 1_834_426_016,
            license: "Apache 2.0",
            redistribute: "yes",
            role: "assistant"
        ),
    ]

    public static var requiredBytes: Int64 { requiredModels.reduce(0) { $0 + $1.bytes } }

    /// How each model is run. Piper is listed so the license is visible. It is not linked.
    public static let runtimes: [Runtime] = [
        Runtime(
            id: "whisper.cpp",
            license: "MIT",
            gpl: false,
            linkedIntoApp: false,
            loads: "ggml-large-v3-turbo-q5_0.bin",
            note: "Metal whisper-server built from tag v1.9.6 as a static program and shipped inside the app in Contents/Helpers. A separate program. Not linked into the app."
        ),
        Runtime(
            id: "llama.cpp",
            license: "MIT",
            gpl: false,
            linkedIntoApp: false,
            loads: "translategemma-4b-it.Q4_K_M.gguf and Qwen3-1.7B-Q8_0.gguf",
            note: "Metal llama-server from the pinned llama.cpp macOS arm64 release (b13046), shipped inside the app in Contents/Helpers. A separate program. Not linked into the app."
        ),
        Runtime(
            id: "sherpa-onnx",
            license: "Apache-2.0",
            gpl: false,
            linkedIntoApp: false,
            loads: "Kokoro-82M ONNX, with a lexicon. espeak-ng is not included.",
            note: "Version 2.0.3 macOS arm64 build, shipped inside the app in Contents/Helpers and started as its own program. Not linked into the app."
        ),
        Runtime(
            id: "piper",
            license: "GPL-3.0-or-later (engine and espeak-ng). Voice files have their own licenses.",
            gpl: true,
            linkedIntoApp: false,
            loads: "Piper ONNX voices",
            note: "Not included. Shipping it would link GPL code into the app. An operator may install the piper program separately."
        ),
        Runtime(
            id: "chatterbox",
            license: "MIT (model). No native runner.",
            gpl: false,
            linkedIntoApp: false,
            loads: "ResembleAI/chatterbox PyTorch weights",
            note: "Those weights are a Python model. Nothing we found loads them on Metal without Python."
        ),
    ]

    public static var linkedGPLRuntimes: [Runtime] { runtimes.filter { $0.gpl && $0.linkedIntoApp } }

    /// llama.cpp binary archive. SHA-256 checked against the pin in packaging/macos/scripts/fetch-runtimes.sh.
    public static let llamaRuntimeURL = "https://github.com/ggml-org/llama.cpp/releases/download/b13046/llama-b13046-bin-macos-arm64.tar.gz"
    public static let llamaRuntimeSHA256 = "ea79f109ac189c22f4da4fdc398875770480bdd53193074aa0b9a82fcf7db076"
    public static let whisperTag = "v1.9.6"
    public static let whisperCommit = "00c1630c14fc8fc187aa4c5ae3975d81ac2e6517"

    public static let whisperPort = 8178
    public static let translatorPort = 8180
    public static let assistantPort = 8182

    public static func fileURL(dataDirectory: URL, relativePath: String) -> URL? {
        let cleaned = relativePath.replacingOccurrences(of: "\\", with: "/")
        if cleaned.contains("..") || cleaned.hasPrefix("/") { return nil }
        return dataDirectory.appendingPathComponent(cleaned)
    }

    public static func installed(_ file: File, dataDirectory: URL) -> Bool {
        guard let url = fileURL(dataDirectory: dataDirectory, relativePath: file.relativePath) else { return false }
        guard let size = (try? url.resourceValues(forKeys: [.fileSizeKey]))?.fileSize else { return false }
        return Int64(size) == file.bytes
    }

    public static func missingModels(dataDirectory: URL) -> [File] {
        requiredModels.filter { !installed($0, dataDirectory: dataDirectory) }
    }

    public struct Launch: Equatable {
        public var name: String
        public var executable: String
        public var arguments: [String]
        public var healthURL: String
    }

    /// The original three-model stack, as a selection.
    public static let classicSelection = ModelSelection(
        speech: "whisper-large-v3-turbo-q5", translation: "translategemma-4b-q4km", assistant: "qwen3-1.7b-q8", voice: "kokoro-82m")

    /// Command lines for the helper programs with the original stack. They listen on 127.0.0.1 only.
    public static func launches(dataDirectory: URL) -> [Launch] {
        launches(dataDirectory: dataDirectory, selection: classicSelection)
    }

    /// Command lines for the models picked in the app. Apple and Off stages start nothing.
    public static func launches(dataDirectory: URL, selection: ModelSelection) -> [Launch] {
        let whisper = HelperPrograms.url("whisper-server", dataDirectory: dataDirectory).path
        let llama = HelperPrograms.url("llama-server", dataDirectory: dataDirectory).path
        func modelPath(_ stage: ModelStage, _ runner: ModelRunner) -> String? {
            guard let option = selection.option(for: stage), option.runner == runner, let file = option.files.first else { return nil }
            return fileURL(dataDirectory: dataDirectory, relativePath: file.relativePath)?.path
        }
        var out: [Launch] = []
        if let model = modelPath(.speech, .whisperServer) {
            out.append(Launch(
                name: "speech",
                executable: whisper,
                arguments: ["-m", model, "--host", "127.0.0.1", "--port", "\(whisperPort)", "-t", "4"],
                healthURL: "http://127.0.0.1:\(whisperPort)/"
            ))
        }
        if let model = modelPath(.translation, .llamaServer) {
            out.append(Launch(
                name: "translator",
                executable: llama,
                arguments: ["-m", model, "--host", "127.0.0.1", "--port", "\(translatorPort)", "-ngl", "99", "-c", "4096", "-np", "2"],
                healthURL: "http://127.0.0.1:\(translatorPort)/health"
            ))
        }
        if let model = modelPath(.assistant, .llamaServer) {
            out.append(Launch(
                name: "assistant",
                executable: llama,
                arguments: ["-m", model, "--host", "127.0.0.1", "--port", "\(assistantPort)", "-ngl", "99", "-c", "4096", "-np", "1"],
                healthURL: "http://127.0.0.1:\(assistantPort)/health"
            ))
        }
        return out
    }

    /// Which model file a launch needs, so the app can skip a launch whose file is not downloaded.
    public static func option(forLaunch name: String, selection: ModelSelection) -> ModelOption? {
        switch name {
        case "speech": return selection.option(for: .speech)
        case "translator": return selection.option(for: .translation)
        case "assistant": return selection.option(for: .assistant)
        default: return nil
        }
    }
}

/// TranslateGemma's chat prompt, copied from the server's renderer so the GGUF model sees the same text.
public enum TranslateGemmaPrompt {
    public static let names: [String: String] = [
        "en": "English", "es": "Spanish", "es-MX": "Spanish", "es-ES": "Spanish", "pt": "Portuguese",
        "pt-BR": "Portuguese", "pt-PT": "Portuguese", "fr": "French", "fr-FR": "French", "de": "German",
        "de-DE": "German", "it-IT": "Italian", "ru-RU": "Russian", "uk-UA": "Ukrainian", "pl-PL": "Polish",
        "ro-RO": "Romanian", "nl-NL": "Dutch", "ar": "Arabic", "fa-IR": "Persian", "he-IL": "Hebrew",
        "tr-TR": "Turkish", "zh": "Chinese", "zh-Hans": "Chinese", "zh-Hant": "Chinese",
        "ja-JP": "Japanese", "ko-KR": "Korean", "vi-VN": "Vietnamese", "th-TH": "Thai", "id-ID": "Indonesian",
        "ms": "Malay", "tl": "Tagalog", "hi-IN": "Hindi", "ur-PK": "Urdu", "bn": "Bengali", "ta-IN": "Tamil",
        "te-IN": "Telugu", "ne": "Nepali", "my": "Burmese", "km": "Central Khmer", "sw-KE": "Swahili",
        "sw": "Swahili", "am": "Amharic", "ha": "Hausa", "yo": "Yoruba", "so": "Somali", "ps": "Pashto",
        "ku": "Kurdish", "ht": "Haitian", "qu": "Quechua",
    ]
    public static let stop = ["<end_of_turn>", "<start_of_turn>"]

    public static func render(text: String, source: String, target: String, extra: String = "") -> String {
        let sourceName = names[source] ?? source
        let targetName = names[target] ?? target
        var body = "You are a professional \(sourceName) (\(source)) to \(targetName) (\(target)) translator. Your goal is to accurately convey the meaning and nuances of the original \(sourceName) text while adhering to \(targetName) grammar, vocabulary, and cultural sensitivities.\n"
        if !extra.isEmpty { body += extra.trimmingCharacters(in: .whitespacesAndNewlines) + "\n" }
        body += "Produce only the \(targetName) translation, without any additional explanations or commentary. Please translate the following \(sourceName) text into \(targetName):\n\n\n\(text.trimmingCharacters(in: .whitespacesAndNewlines))"
        return "<start_of_turn>user\n\(body)<end_of_turn>\n<start_of_turn>model\n"
    }

    public static func clean(_ output: String) -> String {
        var out = output.trimmingCharacters(in: .whitespacesAndNewlines)
        for marker in stop {
            if let range = out.range(of: marker) { out = String(out[..<range.lowerBound]) }
        }
        out = out.trimmingCharacters(in: .whitespacesAndNewlines)
        if out.lowercased().hasPrefix("translation:") {
            out = String(out.dropFirst("translation:".count))
        }
        return out.trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "\""))
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    public static func completionBody(prompt: String, maxTokens: Int) -> [String: Any] {
        [
            "prompt": prompt,
            "n_predict": maxTokens,
            "temperature": 0.0,
            "stop": stop,
            "cache_prompt": true,
        ]
    }
}

/// What whisper-server's POST /inference expects, besides the WAV file.
public enum WhisperRequest {
    public static func fields(language: String, prompt: String) -> [String: String] {
        var fields = [
            "response_format": "verbose_json",
            "temperature": "0.0",
            "language": language.isEmpty ? "auto" : language,
        ]
        if !prompt.isEmpty { fields["prompt"] = prompt }
        return fields
    }

    public static func text(fromJSON object: [String: Any]) -> (text: String, language: String) {
        let text = (object["text"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let language = object["language"] as? String ?? ""
        return (text, language)
    }
}

public enum AudioWAV {
    /// 16-bit mono WAV at 16 kHz, which is what whisper-server is sent.
    public static func pcm16Mono(samples: [Float], sampleRate: Int = 16_000) -> Data {
        var data = Data()
        let bytesPerSample = 2
        let dataSize = samples.count * bytesPerSample
        data.append(contentsOf: [UInt8]("RIFF".utf8))
        appendU32(&data, UInt32(36 + dataSize))
        data.append(contentsOf: [UInt8]("WAVE".utf8))
        data.append(contentsOf: [UInt8]("fmt ".utf8))
        appendU32(&data, 16)
        appendU16(&data, 1)
        appendU16(&data, 1)
        appendU32(&data, UInt32(sampleRate))
        appendU32(&data, UInt32(sampleRate * bytesPerSample))
        appendU16(&data, UInt16(bytesPerSample))
        appendU16(&data, 16)
        data.append(contentsOf: [UInt8]("data".utf8))
        appendU32(&data, UInt32(dataSize))
        for sample in samples {
            let clipped = max(-1, min(1, sample))
            var value = Int16(clipped * 32767).littleEndian
            withUnsafeBytes(of: &value) { data.append(contentsOf: $0) }
        }
        return data
    }

    private static func appendU16(_ data: inout Data, _ value: UInt16) {
        var little = value.littleEndian
        withUnsafeBytes(of: &little) { data.append(contentsOf: $0) }
    }

    private static func appendU32(_ data: inout Data, _ value: UInt32) {
        var little = value.littleEndian
        withUnsafeBytes(of: &little) { data.append(contentsOf: $0) }
    }
}
