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
            HelperPrograms.directory = Self.helpersDirectory()
            let runtime = BoxRuntime(dataDirectory: AppPaths.appSupport, webRoot: Self.webRoot())
            runtime.settings.box.httpPort = httpPort
            runtime.platformBackends = { runtime in NativeHost.installAppleBackends(runtime) }
            runtime.applyEngineBackends()
            helpers.start(dataDirectory: AppPaths.appSupport, selection: runtime.modelSelection)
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

    /// Apple speech, translation, and voice, for the stages where they are picked.
    nonisolated static func installAppleBackends(_ runtime: BoxRuntime) {
        let pick = runtime.modelSelection
        if pick.option(for: .speech)?.runner == .apple {
            runtime.engine.speech = AppleSpeechRecognizer()
            runtime.engine.languageID = AppleLanguageID()
            runtime.audioMeter = AppleAudioMeter()
        }
        if pick.option(for: .translation)?.runner == .apple {
            runtime.engine.translator = AppleTranslator()
        }
        if pick.option(for: .voice)?.runner == .apple {
            runtime.engine.speaker = AppleSpeaker()
        }
    }

    /// Contents/Helpers inside the app, when the build put the helper programs there.
    nonisolated static func helpersDirectory() -> URL? {
        let url = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers", isDirectory: true)
        return FileManager.default.fileExists(atPath: url.path) ? url : nil
    }

    var usesAppleModels: Bool {
        let pick = ModelManager.shared.selection
        return pick.option(for: .speech)?.runner == .apple || pick.option(for: .translation)?.runner == .apple
    }

    /// Called by the Models window. Saves the pick and restarts the helper programs if the box is running.
    func selectModel(_ id: String, for stage: ModelStage) {
        if let runtime {
            runtime.selectModel(id, for: stage)
            helpers.start(dataDirectory: AppPaths.appSupport, selection: runtime.modelSelection)
        } else {
            var pick = ModelSelection.load(dataDirectory: AppPaths.appSupport, memoryBytes: ProcessInfo.processInfo.physicalMemory,
                                           legacyEngine: BoxSettings.load(dataDirectory: AppPaths.appSupport).box.engine)
            pick.set(id, for: stage)
            try? pick.save(dataDirectory: AppPaths.appSupport)
        }
    }

    /// A model was downloaded or deleted. Restart the helper programs so they load what is on disk now.
    func modelsChanged() {
        guard let runtime else { return }
        runtime.applyEngineBackends()
        helpers.start(dataDirectory: AppPaths.appSupport, selection: runtime.modelSelection)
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

/// PBOX_SELF_TEST=1 runs these checks and exits. CI runs it on the built app, inside the sandbox.
/// Exit codes: 0 ok, 1 server did not start, 2-4 default settings wrong, 5 /healthz failed,
/// 6 data folder not writable, 7 helper program missing, 8 helper program crashed or was blocked,
/// 9 not sandboxed when PBOX_SELF_TEST_EXPECT_SANDBOX=1, 10 model catalog has a non-commercial license.
enum NativeSelfTest {
    static func run() -> Int32 {
        let env = ProcessInfo.processInfo.environment
        let sandboxed = env["APP_SANDBOX_CONTAINER_ID"] != nil
        say("sandboxed: \(sandboxed)")
        say("data folder: \(AppPaths.appSupport.path)")
        if env["PBOX_SELF_TEST_EXPECT_SANDBOX"] == "1" && !sandboxed { return 9 }
        if !ModelCatalog.all.allSatisfy(\.commercialUse) { return 10 }

        // Models are saved here at runtime, so the folder must be writable inside the sandbox.
        do {
            try AppPaths.ensureDirectories()
            let probe = AppPaths.modelsDir.appendingPathComponent(".selftest-\(UUID().uuidString)")
            try Data("ok".utf8).write(to: probe)
            try FileManager.default.removeItem(at: probe)
            say("models folder writable: yes")
        } catch {
            say("models folder writable: no (\(error.localizedDescription))")
            return 6
        }

        // The phone page server binds every interface, like it does in church.
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("pbox-selftest-\(UUID().uuidString)")
        let web = FileManager.default.temporaryDirectory.appendingPathComponent("pbox-empty-web")
        try? FileManager.default.createDirectory(at: web, withIntermediateDirectories: true)
        let runtime = BoxRuntime(dataDirectory: root, webRoot: web)
        runtime.settings.box.httpPort = 0
        runtime.settings.box.https = false
        guard let port = try? runtime.start() else { return 1 }
        defer { runtime.stop() }
        say("listener server port: \(port)")
        if !healthOK(port: port) { return 5 }
        if runtime.settings.box.sourceLanguage != "auto" { return 2 }
        if !runtime.settings.languages.enabled.contains("en") { return 3 }
        if !runtime.settings.languages.enabled.contains("pt-BR") { return 4 }

        if env["PBOX_SELF_TEST_HELPERS"] == "1" {
            guard let helpers = NativeHost.helpersDirectory() else {
                say("helpers folder: missing")
                return 7
            }
            for (name, args) in [("whisper-server", ["--help"]), ("llama-server", ["--version"]), ("sherpa-onnx-offline-tts", ["--help"])] {
                let url = helpers.appendingPathComponent(name)
                guard FileManager.default.isExecutableFile(atPath: url.path) else {
                    say("\(name): missing")
                    return 7
                }
                let result = runHelper(url, args)
                say("\(name): \(result.summary)")
                if !result.ok { return 8 }
            }
        }
        say("self-test passed")
        return 0
    }

    private struct HelperResult {
        var ok: Bool
        var summary: String
    }

    /// The helper must start and end on its own. A dyld or sandbox failure ends it with a signal or a launch error.
    private static func runHelper(_ url: URL, _ args: [String]) -> HelperResult {
        let process = Process()
        process.executableURL = url
        process.arguments = args
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            return HelperResult(ok: false, summary: "could not start (\(error.localizedDescription))")
        }
        let deadline = Date().addingTimeInterval(30)
        while process.isRunning && Date() < deadline { Thread.sleep(forTimeInterval: 0.1) }
        if process.isRunning {
            process.terminate()
            return HelperResult(ok: true, summary: "started and was still running after 30 s")
        }
        if process.terminationReason == .uncaughtSignal {
            return HelperResult(ok: false, summary: "ended by signal \(process.terminationStatus)")
        }
        return HelperResult(ok: true, summary: "ran, exit status \(process.terminationStatus)")
    }

    private static func say(_ line: String) {
        FileHandle.standardOutput.write(Data("pbox-self-test: \(line)\n".utf8))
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
