import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

/// Skips the local server when the model file is not downloaded yet, so a missing file does not wait on the network.
public final class FileGatedSpeech: SpeechRecognizing {
    public var inner: SpeechRecognizing
    public var ready: () -> Bool
    public init(inner: SpeechRecognizing, ready: @escaping () -> Bool) {
        self.inner = inner
        self.ready = ready
    }
    public func transcribe(samples: [Float], whisperLanguage: String, segmentID: Int) -> Recognition {
        guard ready() else { return Recognition(text: "", language: "", confidence: 0) }
        return inner.transcribe(samples: samples, whisperLanguage: whisperLanguage, segmentID: segmentID)
    }
}

public final class FileGatedTranslator: Translating {
    public var inner: Translating
    public var ready: () -> Bool
    public init(inner: Translating, ready: @escaping () -> Bool) {
        self.inner = inner
        self.ready = ready
    }
    public func translate(_ text: String, from fromCode: String, to toCode: String) -> String {
        guard ready() else { return text }
        return inner.translate(text, from: fromCode, to: toCode)
    }
}

/// Talks to the local whisper-server. If it is not running, recognition comes back empty
/// instead of pretending Apple transcribed the audio.
public final class WhisperServerSpeech: SpeechRecognizing {
    public var endpoint: URL
    public var timeout: TimeInterval

    public init(endpoint: URL = URL(string: "http://127.0.0.1:8178/inference")!, timeout: TimeInterval = 12) {
        self.endpoint = endpoint
        self.timeout = timeout
    }

    public func transcribe(samples: [Float], whisperLanguage: String, segmentID: Int) -> Recognition {
        if samples.isEmpty { return Recognition(text: "", language: "", confidence: 0) }
        let wav = AudioWAV.pcm16Mono(samples: samples)
        let fields = WhisperRequest.fields(language: whisperLanguage, prompt: "")
        guard let body = Self.postMultipart(url: endpoint, fields: fields, file: wav, timeout: timeout),
              let object = try? JSONSerialization.jsonObject(with: body) as? [String: Any] else {
            return Recognition(text: "", language: "", confidence: 0)
        }
        let parsed = WhisperRequest.text(fromJSON: object)
        let language = whisperLanguage.isEmpty ? parsed.language : whisperLanguage
        return Recognition(text: parsed.text, language: language, confidence: parsed.text.isEmpty ? 0 : 0.8)
    }

    static func postMultipart(url: URL, fields: [String: String], file: Data, timeout: TimeInterval) -> Data? {
        let boundary = "pbox-\(UUID().uuidString)"
        var body = Data()
        for (key, value) in fields {
            body.append(utf8: "--\(boundary)\r\n")
            body.append(utf8: "Content-Disposition: form-data; name=\"\(key)\"\r\n\r\n")
            body.append(utf8: "\(value)\r\n")
        }
        body.append(utf8: "--\(boundary)\r\n")
        body.append(utf8: "Content-Disposition: form-data; name=\"file\"; filename=\"chunk.wav\"\r\n")
        body.append(utf8: "Content-Type: audio/wav\r\n\r\n")
        body.append(file)
        body.append(utf8: "\r\n--\(boundary)--\r\n")
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        request.timeoutInterval = timeout
        return syncData(request)
    }
}

/// Talks to the local llama-server that has TranslateGemma loaded.
public final class GemmaServerTranslator: Translating {
    public var endpoint: URL
    public var timeout: TimeInterval

    public init(endpoint: URL = URL(string: "http://127.0.0.1:8180/completion")!, timeout: TimeInterval = 20) {
        self.endpoint = endpoint
        self.timeout = timeout
    }

    public func translate(_ text: String, from fromCode: String, to toCode: String) -> String {
        let prompt = TranslateGemmaPrompt.render(text: text, source: fromCode, target: toCode)
        let payload = TranslateGemmaPrompt.completionBody(prompt: prompt, maxTokens: 200)
        guard let data = try? JSONSerialization.data(withJSONObject: payload) else { return text }
        var request = URLRequest(url: endpoint)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = data
        request.timeoutInterval = timeout
        guard let response = syncData(request),
              let object = try? JSONSerialization.jsonObject(with: response) as? [String: Any],
              let content = object["content"] as? String else {
            return text
        }
        let cleaned = TranslateGemmaPrompt.clean(content)
        return cleaned.isEmpty ? text : cleaned
    }
}

/// The assistant request the Python server sends to llama-server for Qwen3.
public enum AssistantRequest {
    public static let path = "/v1/chat/completions"

    public static func body(question: String, maxTokens: Int = 512) -> [String: Any] {
        [
            "model": "qwen3",
            "messages": [
                ["role": "system", "content": "Answer briefly for a church operator. /no_think"],
                ["role": "user", "content": question],
            ],
            "max_tokens": maxTokens,
            "temperature": 0.2,
        ]
    }

    public static func text(fromJSON object: [String: Any]) -> String {
        guard let choices = object["choices"] as? [[String: Any]],
              let message = choices.first?["message"] as? [String: Any],
              let content = message["content"] as? String else {
            return ""
        }
        return stripThink(content)
    }

    public static func stripThink(_ text: String) -> String {
        var out = text
        while let start = out.range(of: "<think>"),
              let end = out.range(of: "</think>", range: start.upperBound..<out.endIndex) {
            out.removeSubrange(start.lowerBound..<end.upperBound)
        }
        return out.trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

/// Calls the local Qwen server. Callers must skip this when the model file is not on disk.
public enum AssistantClient {
    public static var endpoint = URL(string: "http://127.0.0.1:8182/v1/chat/completions")!

    public static func ask(_ question: String, timeout: TimeInterval = 20) -> String? {
        let payload = AssistantRequest.body(question: question)
        guard let data = try? JSONSerialization.data(withJSONObject: payload) else { return nil }
        var request = URLRequest(url: endpoint)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = data
        request.timeoutInterval = timeout
        guard let response = syncData(request),
              let object = try? JSONSerialization.jsonObject(with: response) as? [String: Any] else {
            return nil
        }
        let text = AssistantRequest.text(fromJSON: object)
        return text.isEmpty ? nil : text
    }
}

func syncData(_ request: URLRequest) -> Data? {
    let sem = DispatchSemaphore(value: 0)
    var result: Data?
    URLSession.shared.dataTask(with: request) { data, response, _ in
        if let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) {
            result = data
        }
        sem.signal()
    }.resume()
    _ = sem.wait(timeout: .now() + request.timeoutInterval + 1)
    return result
}

private extension Data {
    mutating func append(utf8 string: String) {
        append(contentsOf: string.utf8)
    }
}
