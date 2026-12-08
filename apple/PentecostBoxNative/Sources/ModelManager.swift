import CryptoKit
import Foundation
import PentecostEngine

/// Downloads, checks, and deletes models, one catalog option at a time.
/// Files go into the app's data folder (inside the sandbox container on a Mac App Store build).
/// Nothing executable is downloaded: the helper programs ship inside the app.
@MainActor
final class ModelManager: ObservableObject {
    static let shared = ModelManager()

    enum Job: Equatable {
        case downloading(Double)
        case verifying
        case unpacking
        case failed(String)
        case checked(Bool)
    }

    @Published private(set) var jobs: [String: Job] = [:]
    @Published private(set) var selection: ModelSelection
    /// Bumped after any change on disk so the window redraws statuses.
    @Published private(set) var revision = 0

    let memoryBytes = ProcessInfo.processInfo.physicalMemory
    private var tasks: [String: Task<Void, Never>] = [:]

    private init() {
        let legacy = BoxSettings.load(dataDirectory: AppPaths.appSupport).box.engine
        selection = ModelSelection.load(dataDirectory: AppPaths.appSupport,
                                        memoryBytes: ProcessInfo.processInfo.physicalMemory,
                                        legacyEngine: legacy)
    }

    var dataDirectory: URL { AppPaths.appSupport }
    var recommended: ModelSelection { ModelCatalog.recommended(memoryBytes: memoryBytes) }
    var memoryGB: Int { Int((Double(memoryBytes) / 1_073_741_824).rounded()) }

    func status(_ option: ModelOption) -> ModelStore.Status {
        _ = revision
        return ModelStore.status(option, dataDirectory: dataDirectory)
    }

    func isBusy(_ option: ModelOption) -> Bool { tasks[option.id] != nil }

    /// Selected options that still need a download.
    var missingSelected: [ModelOption] {
        ModelStage.allCases.compactMap { selection.option(for: $0) }
            .filter { $0.needsDownload && status($0) != .installed }
    }

    var menuSummary: String {
        let missing = missingSelected
        if missing.isEmpty { return "Models: ready" }
        let bytes = missing.reduce(Int64(0)) { $0 + $1.downloadBytes }
        return "Models: \(missing.count) to download (\(Self.size(bytes)))"
    }

    var diskUsed: Int64 {
        _ = revision
        return ModelCatalog.all.reduce(Int64(0)) { $0 + ModelStore.installedBytes($1, dataDirectory: dataDirectory) }
    }

    var freeDisk: Int64 {
        let values = try? dataDirectory.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        return values?.volumeAvailableCapacityForImportantUsage ?? 0
    }

    func select(_ option: ModelOption) {
        selection.set(option.id, for: option.stage)
        NativeHost.shared.selectModel(option.id, for: option.stage)
        revision += 1
    }

    func useRecommended() {
        for stage in ModelStage.allCases {
            if let option = recommended.option(for: stage) { select(option) }
        }
    }

    /// Re-reads models.json, for when the console changed it.
    func reload() {
        let legacy = BoxSettings.load(dataDirectory: dataDirectory).box.engine
        selection = ModelSelection.load(dataDirectory: dataDirectory, memoryBytes: memoryBytes, legacyEngine: legacy)
        revision += 1
    }

    func downloadSelected() {
        for option in missingSelected { download(option) }
    }

    func download(_ option: ModelOption) {
        guard option.needsDownload, tasks[option.id] == nil else { return }
        jobs[option.id] = .downloading(0)
        tasks[option.id] = Task { [weak self] in
            guard let self else { return }
            do {
                try self.checkFreeSpace(for: option)
                if option.runner == .kokoro {
                    try await self.installKokoro(option)
                } else {
                    try await self.installFiles(option)
                }
                self.jobs[option.id] = nil
                NativeHost.shared.modelsChanged()
            } catch is CancellationError {
                self.jobs[option.id] = nil
            } catch let error as URLError where error.code == .cancelled {
                self.jobs[option.id] = nil
            } catch {
                self.jobs[option.id] = .failed(error.localizedDescription)
            }
            self.tasks[option.id] = nil
            self.revision += 1
        }
    }

    func cancel(_ option: ModelOption) {
        tasks[option.id]?.cancel()
    }

    func verify(_ option: ModelOption) {
        guard tasks[option.id] == nil else { return }
        jobs[option.id] = .verifying
        let directory = dataDirectory
        tasks[option.id] = Task { [weak self] in
            let ok = await Task.detached(priority: .utility) {
                (try? ModelStore.verify(option, dataDirectory: directory, sha256: ModelManager.sha256Hex)) ?? false
            }.value
            guard let self else { return }
            self.jobs[option.id] = .checked(ok)
            self.tasks[option.id] = nil
            self.revision += 1
        }
    }

    func delete(_ option: ModelOption) {
        guard tasks[option.id] == nil else { return }
        do {
            try ModelStore.delete(option, dataDirectory: dataDirectory)
            jobs[option.id] = nil
        } catch {
            jobs[option.id] = .failed("Could not delete: \(error.localizedDescription)")
        }
        revision += 1
        NativeHost.shared.modelsChanged()
    }

    // MARK: - Work

    private func checkFreeSpace(for option: ModelOption) throws {
        // Kokoro is unpacked next to its archive, so it needs about twice its size while installing.
        let need = option.runner == .kokoro ? option.downloadBytes * 2 : option.downloadBytes
        let free = freeDisk
        if free > 0 && free < need + 500_000_000 {
            throw ModelError("Not enough free disk space. \(option.name) needs \(Self.size(need)) and \(Self.size(free)) is free.")
        }
    }

    private func installFiles(_ option: ModelOption) async throws {
        let directory = dataDirectory
        for file in option.files {
            guard let remote = URL(string: file.url),
                  let destination = MacModelStack.fileURL(dataDirectory: directory, relativePath: file.relativePath) else {
                throw ModelError("A model path was rejected.")
            }
            if ModelStore.fileSize(destination) == file.bytes { continue }
            let staging = directory.appendingPathComponent("tmp/\(option.id).part")
            try await fetch(remote, to: staging, optionID: option.id)
            try await check(staging, bytes: file.bytes, sha256: file.sha256, name: option.name, optionID: option.id)
            try FileManager.default.createDirectory(at: destination.deletingLastPathComponent(), withIntermediateDirectories: true)
            if FileManager.default.fileExists(atPath: destination.path) { try FileManager.default.removeItem(at: destination) }
            try FileManager.default.moveItem(at: staging, to: destination)
        }
    }

    private func installKokoro(_ option: ModelOption) async throws {
        let root = dataDirectory
        let archive = KokoroVoice.modelArchive
        let tar = root.appendingPathComponent("tmp/kokoro.tar.bz2")
        try await fetch(URL(string: archive.url)!, to: tar, optionID: option.id, share: (0, 0.95))
        try await check(tar, bytes: archive.bytes, sha256: archive.sha256, name: "Kokoro voice", optionID: option.id)
        jobs[option.id] = .unpacking
        let extract = root.appendingPathComponent("tmp/kokoro-extract", isDirectory: true)
        try? FileManager.default.removeItem(at: extract)
        try FileManager.default.createDirectory(at: extract, withIntermediateDirectories: true)
        defer {
            try? FileManager.default.removeItem(at: extract)
            try? FileManager.default.removeItem(at: tar)
        }
        try await Task.detached { try ModelManager.untar(tar, into: extract) }.value
        guard let modelRoot = Self.findDirectory(containing: "model.onnx", under: extract) else {
            throw ModelError("The Kokoro archive did not contain model.onnx.")
        }
        // Only model.onnx, voices.bin, and tokens.txt are kept. The espeak-ng data is not copied.
        try KokoroVoice.copyKeptFiles(from: modelRoot, to: KokoroVoice.modelDirectory(root))
        let lexicon = KokoroVoice.englishLexicon
        let lexiconStaging = root.appendingPathComponent("tmp/us_gold.json.part")
        try await fetch(URL(string: lexicon.url)!, to: lexiconStaging, optionID: option.id, share: (0.95, 0.05))
        try await check(lexiconStaging, bytes: lexicon.bytes, sha256: lexicon.sha256, name: "English word list", optionID: option.id)
        let lexiconDestination = root.appendingPathComponent(lexicon.relativePath)
        if FileManager.default.fileExists(atPath: lexiconDestination.path) { try FileManager.default.removeItem(at: lexiconDestination) }
        try FileManager.default.moveItem(at: lexiconStaging, to: lexiconDestination)
        guard KokoroVoice.modelReady(root) else {
            throw ModelError("The voice files are on disk but the sizes do not match.")
        }
    }

    private func fetch(_ remote: URL, to destination: URL, optionID: String, share: (Double, Double) = (0, 1)) async throws {
        try FileManager.default.createDirectory(at: destination.deletingLastPathComponent(), withIntermediateDirectories: true)
        let downloader = FileDownloader(destination: destination) { [weak self] written, expected in
            guard expected > 0 else { return }
            let fraction = share.0 + share.1 * Double(written) / Double(expected)
            Task { @MainActor in
                guard let self else { return }
                if case .downloading? = self.jobs[optionID] {
                    self.jobs[optionID] = .downloading(min(1, fraction))
                }
            }
        }
        jobs[optionID] = .downloading(share.0)
        try await downloader.download(remote)
    }

    private func check(_ file: URL, bytes: Int64, sha256: String, name: String, optionID: String) async throws {
        jobs[optionID] = .verifying
        let size = ModelStore.fileSize(file)
        guard size == bytes else {
            try? FileManager.default.removeItem(at: file)
            throw ModelError("\(name) was \(size) bytes. Expected \(bytes). The file was not kept.")
        }
        let digest = try await Task.detached(priority: .utility) { try ModelManager.sha256Hex(file) }.value
        guard digest == sha256.lowercased() else {
            try? FileManager.default.removeItem(at: file)
            throw ModelError("\(name) failed its SHA-256 check. The file was not kept.")
        }
        jobs[optionID] = .downloading(1)
    }

    nonisolated static func sha256Hex(_ url: URL) throws -> String {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var hasher = SHA256()
        while true {
            let chunk = try autoreleasepool { try handle.read(upToCount: 8 << 20) } ?? Data()
            if chunk.isEmpty { break }
            hasher.update(data: chunk)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    nonisolated static func untar(_ archive: URL, into directory: URL) throws {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/tar")
        process.arguments = ["-xjf", archive.path, "-C", directory.path]
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        try process.run()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { throw ModelError("Could not unpack \(archive.lastPathComponent).") }
    }

    nonisolated static func findDirectory(containing name: String, under root: URL) -> URL? {
        guard let items = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil) else { return nil }
        for case let url as URL in items where url.lastPathComponent == name {
            return url.deletingLastPathComponent()
        }
        return nil
    }

    nonisolated static func size(_ bytes: Int64) -> String {
        ByteCountFormatter.string(fromByteCount: bytes, countStyle: .file)
    }
}

struct ModelError: LocalizedError {
    var message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

/// One file download with progress. The finished file is moved to the destination before the
/// system deletes its temporary copy.
final class FileDownloader: NSObject, URLSessionDownloadDelegate {
    private let destination: URL
    private let progress: (Int64, Int64) -> Void
    private var continuation: CheckedContinuation<Void, Error>?
    private var task: URLSessionDownloadTask?
    private var moveError: Error?
    private let lock = NSLock()

    init(destination: URL, progress: @escaping (Int64, Int64) -> Void) {
        self.destination = destination
        self.progress = progress
    }

    func download(_ remote: URL) async throws {
        try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
                self.lock.lock()
                self.continuation = continuation
                let session = URLSession(configuration: .default, delegate: self, delegateQueue: nil)
                let task = session.downloadTask(with: remote)
                self.task = task
                self.lock.unlock()
                task.resume()
                session.finishTasksAndInvalidate()
            }
        } onCancel: {
            self.lock.lock()
            let task = self.task
            self.lock.unlock()
            task?.cancel()
        }
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
                    totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        progress(totalBytesWritten, totalBytesExpectedToWrite)
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        if let http = downloadTask.response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            moveError = ModelError("The download returned HTTP \(http.statusCode).")
            return
        }
        do {
            if FileManager.default.fileExists(atPath: destination.path) { try FileManager.default.removeItem(at: destination) }
            try FileManager.default.moveItem(at: location, to: destination)
        } catch {
            moveError = error
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        self.lock.lock()
        let continuation = self.continuation
        self.continuation = nil
        self.lock.unlock()
        if let error {
            continuation?.resume(throwing: error)
        } else if let moveError {
            continuation?.resume(throwing: moveError)
        } else {
            continuation?.resume()
        }
    }
}
