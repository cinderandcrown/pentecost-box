import AppKit
import Foundation
import Darwin
import SwiftUI

/// Starts the bundled Python server as a CHILD PROCESS of this app, watches it, restarts it, and stops it on quit.
///
/// Why a child Process and not launchd: macOS asks for microphone permission in the name of the "responsible"
/// app. A launchd job would be its own responsible process with no usage text and no prompt. A child of this app
/// inherits this app's identity, so the one Microphone prompt appears for "Pentecost Box".
///
/// STATUS: written without a Mac or Xcode. It has not been compiled or run.
@MainActor
final class ServerSupervisor: ObservableObject {
    static let shared = ServerSupervisor()

    enum State: Equatable {
        case stopped
        case starting
        case running
        case restarting(attempt: Int)
        case stopping
        case failed(String)
    }

    @Published private(set) var state: State = .stopped
    @Published private(set) var lanAddresses: [String] = []

    /// The server's own port. Set the PBOX_PORT environment variable before launching to change it.
    let httpPort: Int = Int(ProcessInfo.processInfo.environment["PBOX_PORT"] ?? "") ?? 8080

    private var process: Process?
    private var logHandle: FileHandle?
    private var healthTask: Task<Void, Never>?
    private var wantsRunning = false
    private var recentStarts: [Date] = []

    private let maxStartsPerMinute = 5
    private let maxLogBytes: UInt64 = 5 * 1024 * 1024

    // MARK: - What the menu shows

    var statusText: String {
        switch state {
        case .stopped: return "Server stopped"
        case .starting: return "Starting... (loading models can take a minute)"
        case .running: return "Running"
        case .restarting(let n): return "Restarting (try \(n))..."
        case .stopping: return "Stopping..."
        case .failed(let why): return "Problem: \(why)"
        }
    }

    /// Menu-bar template tint. Stays system primary (black/white) except when failed.
    var menuBarTint: Color {
        switch state {
        case .failed: return PBoxColor.flameOrange
        default: return .primary
        }
    }

    /// Dim the glyph while the server is starting, stopping, or stopped.
    var menuBarOpacity: Double {
        switch state {
        case .running, .failed: return 1
        case .starting, .restarting, .stopping: return 0.75
        case .stopped: return 0.45
        }
    }

    /// Color for the status line in the menu. Gold = running; orange = problem.
    var statusColor: Color {
        switch state {
        case .running: return PBoxColor.gold
        case .starting, .restarting, .stopping: return .primary
        case .stopped: return .secondary
        case .failed: return PBoxColor.flameOrange
        }
    }

    var isRunning: Bool { state == .running }
    var canStart: Bool {
        switch state {
        case .stopped, .failed: return true
        default: return false
        }
    }

    var localURL: URL { URL(string: "http://127.0.0.1:\(httpPort)/")! }
    var consoleURL: URL { URL(string: "http://127.0.0.1:\(httpPort)/console")! }

    /// The address phones should use, e.g. http://192.168.1.20:8080/
    var lanURL: URL? {
        guard let ip = lanAddresses.first else { return nil }
        return URL(string: "http://\(ip):\(httpPort)/")
    }

    // MARK: - Start / stop

    func start() {
        guard canStart else { return }
        wantsRunning = true
        launch()
    }

    func stop() {
        wantsRunning = false
        healthTask?.cancel()
        guard let p = process else {
            state = .stopped
            return
        }
        state = .stopping
        Task.detached { Self.terminateAndWait(p, grace: 8) }
        // The termination handler moves the state to .stopped.
    }

    func restart() {
        wantsRunning = true
        guard let p = process else {
            launch()
            return
        }
        healthTask?.cancel()
        state = .stopping
        Task {
            await Task.detached { Self.terminateAndWait(p, grace: 8) }.value
            if self.wantsRunning { self.launch() }
        }
    }

    /// Called when the app quits. Blocks briefly so the child is really gone before we exit.
    func stopSynchronously() {
        wantsRunning = false
        healthTask?.cancel()
        if let p = process { Self.terminateAndWait(p, grace: 6) }
        process = nil
        try? FileManager.default.removeItem(at: AppPaths.pidFile)
        try? logHandle?.close()
        logHandle = nil
    }

    // MARK: - Launching

    private func launch() {
        do {
            try AppPaths.ensureDirectories()
        } catch {
            state = .failed("cannot create folders: \(error.localizedDescription)")
            return
        }
        guard let python = AppPaths.pythonExecutable() else {
            state = .failed("bundled Python not found (reinstall the app)")
            return
        }
        Self.killOrphanFromPreviousRun()
        rotateLogIfNeeded()
        guard openLog() else {
            state = .failed("cannot open the log file")
            return
        }

        let p = Process()
        p.executableURL = python
        p.arguments = ["-m", "pentecost_box", "serve"]
        p.currentDirectoryURL = AppPaths.appSupport
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = logHandle
        p.standardError = logHandle

        var env = ProcessInfo.processInfo.environment
        env["PBOX_DATA_DIR"] = AppPaths.appSupport.path        // models/, bin/, tls/, databases, site.toml
        env["PBOX_PORT"] = String(httpPort)
        env["PYTHONNOUSERSITE"] = "1"                          // never import from ~/Library/Python
        env["PYTHONDONTWRITEBYTECODE"] = "1"                   // do not write into the signed bundle
        env["PYTHONUNBUFFERED"] = "1"                          // log lines appear immediately
        env["PYTHONHOME"] = nil                                // use the bundled stdlib only
        env["PYTHONPATH"] = nil
        // Apps started from Finder get a tiny PATH. Add the usual places for ffmpeg, ollama, llama.cpp.
        let extra = "/opt/homebrew/bin:/usr/local/bin"
        env["PATH"] = extra + ":" + (env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
        p.environment = env

        p.terminationHandler = { [weak self] finished in
            let code = finished.terminationStatus
            let reason = finished.terminationReason
            Task { @MainActor in self?.processExited(finished, code: code, reason: reason) }
        }

        appendLog("--- starting server \(Date()) : \(python.path) -m pentecost_box serve (port \(httpPort))\n")
        do {
            try p.run()
        } catch {
            appendLog("--- could not start: \(error.localizedDescription)\n")
            state = .failed("could not start the server")
            return
        }
        process = p
        recentStarts.append(Date())
        try? String(p.processIdentifier).write(to: AppPaths.pidFile, atomically: true, encoding: .utf8)
        state = .starting
        startHealthLoop(for: p)
    }

    private func processExited(_ p: Process, code: Int32, reason: Process.TerminationReason) {
        guard p === process else { return }                     // an old process we already replaced
        process = nil
        try? FileManager.default.removeItem(at: AppPaths.pidFile)
        healthTask?.cancel()
        let how = reason == .uncaughtSignal ? "signal \(code)" : "exit code \(code)"
        appendLog("--- server ended (\(how)) \(Date())\n")

        guard wantsRunning else {
            state = .stopped
            return
        }
        // It died while we wanted it running: restart with backoff, but give up on a crash loop.
        let cutoff = Date().addingTimeInterval(-60)
        recentStarts = recentStarts.filter { $0 > cutoff }
        if recentStarts.count >= maxStartsPerMinute {
            wantsRunning = false
            state = .failed("keeps stopping. Open the log, fix it, then choose Start")
            return
        }
        let attempt = recentStarts.count
        state = .restarting(attempt: attempt)
        let delay = min(UInt64(1 << attempt), 30)
        Task {
            try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
            if self.wantsRunning, self.process == nil { self.launch() }
        }
    }

    // MARK: - Health and network

    private func startHealthLoop(for p: Process) {
        healthTask?.cancel()
        healthTask = Task { [weak self] in
            var ticks = 0
            while !Task.isCancelled {
                guard let self else { return }
                let ok = await Self.checkHealth(port: self.httpPort)
                if Task.isCancelled { return }
                if self.process === p {
                    if ok, self.state == .starting || self.state == .running { self.state = .running }
                    if !ok, self.state == .running { self.state = .starting }   // lost it; supervisor decides next
                }
                if ticks % 5 == 0 { self.lanAddresses = NetworkInfo.lanIPv4Addresses() }
                ticks += 1
                try? await Task.sleep(nanoseconds: 2_000_000_000)
            }
        }
    }

    func refreshAddresses() {
        lanAddresses = NetworkInfo.lanIPv4Addresses()
    }

    nonisolated private static func checkHealth(port: Int) async -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(port)/healthz") else { return false }
        var req = URLRequest(url: url)
        req.timeoutInterval = 1.5
        req.cachePolicy = .reloadIgnoringLocalCacheData
        do {
            let (_, resp) = try await URLSession.shared.data(for: req)
            return (resp as? HTTPURLResponse)?.statusCode == 200
        } catch {
            return false
        }
    }

    // MARK: - Logging (~/Library/Logs/PentecostBox/server.log)

    private func rotateLogIfNeeded() {
        let fm = FileManager.default
        let url = AppPaths.serverLog
        guard let attrs = try? fm.attributesOfItem(atPath: url.path),
              let size = attrs[.size] as? UInt64, size > maxLogBytes else { return }
        let old = AppPaths.logsDir.appendingPathComponent("server.log.1")
        try? fm.removeItem(at: old)
        try? fm.moveItem(at: url, to: old)
    }

    private func openLog() -> Bool {
        let fm = FileManager.default
        let url = AppPaths.serverLog
        if !fm.fileExists(atPath: url.path) {
            guard fm.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600]) else { return false }
        }
        try? logHandle?.close()
        guard let h = try? FileHandle(forWritingTo: url) else { return false }
        _ = try? h.seekToEnd()
        logHandle = h
        return true
    }

    private func appendLog(_ line: String) {
        guard let data = line.data(using: .utf8) else { return }
        try? logHandle?.write(contentsOf: data)
    }

    // MARK: - Stopping and cleanup helpers

    /// Polite stop (SIGTERM, so the server can shut its own model servers down), then force after the grace period.
    nonisolated private static func terminateAndWait(_ p: Process, grace: TimeInterval) {
        guard p.isRunning else { return }
        p.terminate()
        let deadline = Date().addingTimeInterval(grace)
        while p.isRunning, Date() < deadline { usleep(100_000) }
        if p.isRunning {
            killChildren(of: p.processIdentifier)
            kill(p.processIdentifier, SIGKILL)
        }
    }

    /// The server may have started helper model servers (llama.cpp, whisper.cpp). Take them down with it.
    nonisolated private static func killChildren(of pid: pid_t) {
        let t = Process()
        t.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
        t.arguments = ["-KILL", "-P", String(pid)]
        try? t.run()
        t.waitUntilExit()
    }

    /// If this app crashed or was force-quit, its server may still be running. Stop it, but only if it
    /// really is our bundled python (never kill an unrelated process that reused the number).
    nonisolated private static func killOrphanFromPreviousRun() {
        guard let text = try? String(contentsOf: AppPaths.pidFile, encoding: .utf8),
              let pid = pid_t(text.trimmingCharacters(in: .whitespacesAndNewlines)), pid > 1 else { return }
        var buffer = [CChar](repeating: 0, count: 4096)      // PROC_PIDPATHINFO_MAXSIZE
        let n = proc_pidpath(pid, &buffer, UInt32(buffer.count))
        defer { try? FileManager.default.removeItem(at: AppPaths.pidFile) }
        guard n > 0 else { return }                          // not running any more
        let path = String(cString: buffer)
        guard path.contains("PentecostBox.app/Contents/Resources/python/bin/") else { return }
        kill(pid, SIGTERM)
        for _ in 0..<30 {
            usleep(100_000)
            if kill(pid, 0) != 0 { return }
        }
        killChildren(of: pid)
        kill(pid, SIGKILL)
    }
}
