import Foundation
import PentecostEngine

/// Starts whisper-server and llama-server when their files are already on disk.
/// They are separate programs. They are not linked into this app.
final class ModelHelpers {
    private var processes: [Process] = []

    func start(dataDirectory: URL) {
        stop()
        for launch in MacModelStack.launches(dataDirectory: dataDirectory) {
            guard FileManager.default.isExecutableFile(atPath: launch.executable) else { continue }
            guard modelFor(launch.name, dataDirectory: dataDirectory) else { continue }
            let process = Process()
            process.executableURL = URL(fileURLWithPath: launch.executable)
            process.arguments = launch.arguments
            process.standardOutput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
            do {
                try process.run()
                processes.append(process)
            } catch {
                continue
            }
        }
    }

    func stop() {
        for process in processes where process.isRunning {
            process.terminate()
        }
        processes.removeAll()
    }

    private func modelFor(_ name: String, dataDirectory: URL) -> Bool {
        let role: String
        switch name {
        case "speech": role = "speech"
        case "translator": role = "translation"
        case "assistant": role = "assistant"
        default: return false
        }
        guard let file = MacModelStack.requiredModels.first(where: { $0.role == role }) else { return false }
        return MacModelStack.installed(file, dataDirectory: dataDirectory)
    }
}
