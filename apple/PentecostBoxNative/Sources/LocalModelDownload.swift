import Foundation
import PentecostEngine

/// Downloads the same model files the Python Mac profile uses, into Application Support.
/// Then runs the existing helper-program script for whisper-server and llama-server.
@MainActor
final class LocalModelDownload: ObservableObject {
    static let shared = LocalModelDownload()

    enum State: Equatable {
        case idle
        case running(String)
        case done
        case failed(String)
    }

    @Published private(set) var state: State = .idle

    var isRunning: Bool {
        if case .running = state { return true }
        return false
    }

    var needsSetup: Bool {
        !MacModelStack.missingModels(dataDirectory: AppPaths.appSupport).isEmpty
    }

    var statusText: String {
        switch state {
        case .idle:
            let missing = MacModelStack.missingModels(dataDirectory: AppPaths.appSupport)
            if missing.isEmpty { return "Whisper, TranslateGemma, and Qwen are on this Mac" }
            let gigabytes = Double(missing.reduce(0) { $0 + $1.bytes }) / 1_073_741_824
            return String(format: "Models to download: %.1f GB", gigabytes)
        case .running(let label): return label
        case .done: return "Models and helper programs are ready"
        case .failed(let why): return why
        }
    }

    func start() {
        guard !isRunning else { return }
        state = .running("Starting the download...")
        Task {
            do {
                try await Self.downloadMissingModels { label in
                    Task { @MainActor in self.state = .running(label) }
                }
                try await Self.ensureHelperPrograms { label in
                    Task { @MainActor in self.state = .running(label) }
                }
                state = .done
            } catch {
                state = .failed(error.localizedDescription)
            }
        }
    }

    private static func downloadMissingModels(_ progress: @escaping (String) -> Void) async throws {
        let root = AppPaths.appSupport
        for file in MacModelStack.requiredModels where !MacModelStack.installed(file, dataDirectory: root) {
            guard let remote = URL(string: file.url),
                  let dest = MacModelStack.fileURL(dataDirectory: root, relativePath: file.relativePath) else {
                throw DownloadError("A model path was rejected.")
            }
            progress("Downloading \(file.id)...")
            let (temporary, response) = try await URLSession.shared.download(from: remote)
            if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
                throw DownloadError("\(file.id) download returned \(http.statusCode).")
            }
            let size = (try? temporary.resourceValues(forKeys: [.fileSizeKey]).fileSize).map(Int64.init) ?? -1
            guard size == file.bytes else {
                throw DownloadError("\(file.id) was \(size) bytes. Expected \(file.bytes). The file was not kept.")
            }
            try FileManager.default.createDirectory(at: dest.deletingLastPathComponent(), withIntermediateDirectories: true)
            if FileManager.default.fileExists(atPath: dest.path) {
                try FileManager.default.removeItem(at: dest)
            }
            try FileManager.default.moveItem(at: temporary, to: dest)
        }
    }

    /// The script is the one the Python Mac build already uses. It downloads llama.cpp (checked SHA-256) and builds whisper.cpp with Metal.
    private static func ensureHelperPrograms(_ progress: @escaping (String) -> Void) async throws {
        let bin = AppPaths.appSupport.appendingPathComponent("bin", isDirectory: true)
        try FileManager.default.createDirectory(at: bin, withIntermediateDirectories: true)
        let llama = bin.appendingPathComponent("llama-server").path
        let whisper = bin.appendingPathComponent("whisper-server").path
        if FileManager.default.isExecutableFile(atPath: llama), FileManager.default.isExecutableFile(atPath: whisper) {
            return
        }
        guard let script = Bundle.main.url(forResource: "fetch-runtimes", withExtension: "sh") else {
            throw DownloadError("The helper-program script is missing from the app.")
        }
        progress("Getting whisper-server and llama-server. Whisper is compiled on this Mac, so this step takes a while.")
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/bash")
        process.arguments = [script.path, bin.path]
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        try process.run()
        process.waitUntilExit()
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        guard process.terminationStatus == 0 else {
            let tail = output.split(separator: "\n").suffix(4).joined(separator: " ")
            throw DownloadError("Helper programs did not install. \(tail)")
        }
    }
}

private struct DownloadError: LocalizedError {
    var message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}
