import Foundation
import PentecostEngine
import SwiftUI

/// Runs the Swift engine inside this process. Nothing is launched with Python.
@MainActor
final class NativeHost: ObservableObject {
    static let shared = NativeHost()

    enum State: Equatable {
        case stopped
        case starting
        case running
        case stopping
        case failed(String)
    }

    @Published private(set) var state: State = .stopped
    @Published private(set) var lanAddresses: [String] = []

    private var runtime: BoxRuntime?
    private var capture: MicCapture?
    private var helpers = ModelHelpers()
    let httpPort: Int = Int(ProcessInfo.processInfo.environment["PBOX_PORT"] ?? "") ?? 8080

    var statusText: String {
        switch state {
        case .stopped: return "Stopped"
        case .starting: return "Starting..."
        case .running: return "Running"
        case .stopping: return "Stopping..."
        case .failed(let why): return "Problem: \(why)"
        }
    }

    var menuBarTint: Color {
        switch state {
        case .failed: return PBoxColor.flameOrange
        default: return .primary
        }
    }

    var menuBarOpacity: Double {
        switch state {
        case .running, .failed: return 1
        case .starting, .stopping: return 0.75
        case .stopped: return 0.45
        }
    }

    var statusColor: Color {
        switch state {
        case .running: return PBoxColor.gold
        case .failed: return PBoxColor.flameOrange
        case .stopped: return .secondary
        default: return .primary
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
    var lanURL: URL? {
        guard let ip = lanAddresses.first else { return nil }
        return URL(string: "http://\(ip):\(httpPort)/")
    }

    func refreshAddresses() {
        lanAddresses = NetworkInfo.lanIPv4Addresses()
    }

    func start() {
        guard canStart else { return }
        state = .starting
        do {
            try AppPaths.ensureDirectories()
            let runtime = BoxRuntime(dataDirectory: AppPaths.appSupport, webRoot: Self.webRoot())
            runtime.settings.box.httpPort = httpPort
            if runtime.settings.box.engine == "apple" {
                runtime.engine.speech = AppleSpeechRecognizer()
                runtime.engine.translator = AppleTranslator()
                runtime.engine.speaker = AppleSpeaker()
                runtime.engine.languageID = AppleLanguageID()
                runtime.audioMeter = AppleAudioMeter()
            } else {
                runtime.applyEngineBackends()
                helpers.start(dataDirectory: AppPaths.appSupport)
            }
            _ = try runtime.start()
            self.runtime = runtime
            let capture = MicCapture()
            try capture.start { [weak runtime] samples in
                guard let runtime, runtime.engine.running else { return }
                runtime.engine.appendAudio(samples)
            }
            self.capture = capture
            refreshAddresses()
            state = .running
        } catch {
            state = .failed(error.localizedDescription)
        }
    }

    var usesAppleFallback: Bool {
        (runtime?.settings.box.engine ?? BoxSettings.load(dataDirectory: AppPaths.appSupport).box.engine) == "apple"
    }

    func setAppleFallback(_ on: Bool) {
        var settings = BoxSettings.load(dataDirectory: AppPaths.appSupport)
        settings.box.engine = on ? "apple" : "models"
        try? settings.save(patch: ["box": ["engine": settings.box.engine]], dataDirectory: AppPaths.appSupport)
        if isRunning { restart() }
    }

    func stop() {
        capture?.stop()
        capture = nil
        helpers.stop()
        runtime?.stop()
        runtime = nil
        state = .stopped
    }

    func restart() {
        stop()
        start()
    }

    private static func webRoot() -> URL {
        if let bundled = Bundle.main.resourceURL?.appendingPathComponent("WebAssets"),
           FileManager.default.fileExists(atPath: bundled.path) {
            return bundled
        }
        return AppPaths.appSupport.appendingPathComponent("web")
    }
}

enum NativeSelfTest {
    static func run() -> Int32 {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("pbox-selftest-\(UUID().uuidString)")
        let web = FileManager.default.temporaryDirectory.appendingPathComponent("pbox-empty-web")
        try? FileManager.default.createDirectory(at: web, withIntermediateDirectories: true)
        let runtime = BoxRuntime(dataDirectory: root, webRoot: web)
        runtime.settings.box.httpPort = 0
        runtime.settings.box.https = false
        guard let port = try? runtime.start() else { return 1 }
        defer { runtime.stop() }
        if !healthOK(port: port) { return 5 }
        if runtime.settings.box.sourceLanguage != "auto" { return 2 }
        if !runtime.settings.languages.enabled.contains("en") { return 3 }
        if !runtime.settings.languages.enabled.contains("pt-BR") { return 4 }
        return 0
    }

    private static func healthOK(port: Int) -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(port)/healthz") else { return false }
        let sem = DispatchSemaphore(value: 0)
        var ok = false
        URLSession.shared.dataTask(with: url) { data, response, _ in
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            ok = code == 200 && String(data: data ?? Data(), encoding: .utf8) == "ok"
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 5)
        return ok
    }
}
