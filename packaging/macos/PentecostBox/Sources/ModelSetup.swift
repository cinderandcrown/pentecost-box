import Foundation

/// Runs the first-run model download (scripts/first-run-models.sh, copied into the app by assemble-app.sh)
/// with the bundled Python, as a child process of this app, and restarts the server when it finishes.
///
/// The script downloads the speech and translation models and the helper programs into
/// ~/Library/Application Support/PentecostBox, checks every file, and writes site.toml so the server uses the
/// real Mac profile. It needs the internet once, plus git, cmake and the Xcode command line tools
/// (whisper.cpp is built from source). Which languages are fetched is decided by the server's own
/// defaults (the script passes a language list only if one is given to it); this app never hardcodes one.
///
/// STATUS: written without a Mac or Xcode. It has not been compiled or run.
@MainActor
final class ModelSetup: ObservableObject {
    static let shared = ModelSetup()

    enum State: Equatable {
        case idle
        case running
        case done
        case failed(String)
    }

    @Published private(set) var state: State = .idle
    private var process: Process?

    /// first-run-models.sh writes site.toml at its last step; no site.toml means models were never set up.
    /// (Someone who wrote their own site.toml, for example from site.toml.example, is treated as set up.)
    var needsSetup: Bool {
        !FileManager.default.fileExists(atPath: AppPaths.appSupport.appendingPathComponent("site.toml").path)
    }

    var isRunning: Bool { state == .running }

    var statusText: String {
        switch state {
        case .idle: return needsSetup ? "Models not downloaded yet" : "Models set up"
        case .running: return "Downloading models... (several GB; see the download log)"
        case .done: return "Models set up"
        case .failed(let why): return "Model download problem: \(why)"
        }
    }

    func start() {
        guard !isRunning else { return }
        do {
            try AppPaths.ensureDirectories()
        } catch {
            state = .failed("cannot create folders")
            return
        }
        guard let script = Bundle.main.resourceURL?.appendingPathComponent("scripts/first-run-models.sh"),
              FileManager.default.fileExists(atPath: script.path) else {
            state = .failed("script missing from the app")
            return
        }
        guard let python = AppPaths.pythonExecutable() else {
            state = .failed("bundled Python not found")
            return
        }

        let fm = FileManager.default
        if !fm.fileExists(atPath: AppPaths.firstRunLog.path) {
            fm.createFile(atPath: AppPaths.firstRunLog.path, contents: nil, attributes: [.posixPermissions: 0o600])
        }
        guard let log = try? FileHandle(forWritingTo: AppPaths.firstRunLog) else {
            state = .failed("cannot open the download log")
            return
        }
        _ = try? log.seekToEnd()

        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        p.arguments = [script.path]                       // run through bash, so no execute bit is needed
        p.currentDirectoryURL = AppPaths.appSupport
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = log
        p.standardError = log
        var env = ProcessInfo.processInfo.environment
        env["PBOX_DATA_DIR"] = AppPaths.appSupport.path
        env["PBOX_PYTHON"] = python.path
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONHOME"] = nil
        env["PYTHONPATH"] = nil
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
        p.environment = env
        p.terminationHandler = { [weak self] finished in
            let code = finished.terminationStatus
            try? log.close()
            Task { @MainActor in self?.finished(code: code) }
        }
        do {
            try p.run()
        } catch {
            state = .failed("could not start the download")
            return
        }
        process = p
        state = .running
    }

    private func finished(code: Int32) {
        process = nil
        if code == 0 {
            state = .done
            ServerSupervisor.shared.restart()               // pick up site.toml and the new models
        } else {
            state = .failed("it stopped (code \(code)); see the download log")
        }
    }

    /// Called when the app quits: do not leave a download running.
    func stopSynchronously() {
        if let p = process, p.isRunning { p.terminate() }
        process = nil
    }
}
