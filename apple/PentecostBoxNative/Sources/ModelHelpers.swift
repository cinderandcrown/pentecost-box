import Foundation
import PentecostEngine

/// Starts whisper-server and llama-server for the picked models when their files are on disk.
/// They ship inside the app in Contents/Helpers. They are separate programs, not linked into this app.
/// Each one inherits the app's sandbox and listens on 127.0.0.1 only.
final class ModelHelpers {
    private var processes: [Process] = []

    func start(dataDirectory: URL, selection: ModelSelection) {
        stop()
        try? FileManager.default.createDirectory(at: AppPaths.logsDir, withIntermediateDirectories: true)
        for launch in MacModelStack.launches(dataDirectory: dataDirectory, selection: selection) {
            guard FileManager.default.isExecutableFile(atPath: launch.executable) else { continue }
            guard let option = MacModelStack.option(forLaunch: launch.name, selection: selection),
                  ModelStore.status(option, dataDirectory: dataDirectory) == .installed else { continue }
            let process = Process()
            process.executableURL = URL(fileURLWithPath: launch.executable)
            process.arguments = launch.arguments
            let log = AppPaths.logsDir.appendingPathComponent("\(launch.name).log")
            FileManager.default.createFile(atPath: log.path, contents: nil)
            let handle = try? FileHandle(forWritingTo: log)
            process.standardOutput = handle ?? FileHandle.nullDevice
            process.standardError = handle ?? FileHandle.nullDevice
            do {
                try process.run()
                processes.append(process)
            } catch {
                continue
            }
        }
    }

    var runningNames: [String] { processes.filter(\.isRunning).compactMap { $0.executableURL?.lastPathComponent } }

    func stop() {
        for process in processes where process.isRunning {
            process.terminate()
        }
        processes.removeAll()
    }
}
