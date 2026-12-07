import AppKit
import AVFoundation
import SwiftUI

@main
struct PentecostBoxApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var supervisor = ServerSupervisor.shared

    var body: some Scene {
        MenuBarExtra {
            MenuContent(supervisor: supervisor)
        } label: {
            // Template glyph (Assets: MenuBarFlame). macOS tints it black or white
            // to match the menu bar; we keep that for normal states and only
            // color it on a problem. Opacity shows starting / stopped.
            Image("MenuBarFlame")
                .renderingMode(.template)
                .foregroundStyle(supervisor.menuBarTint)
                .opacity(supervisor.menuBarOpacity)
                .accessibilityLabel("Pentecost Box, \(supervisor.statusText)")
        }
        .menuBarExtraStyle(.menu)
    }
}

struct MenuContent: View {
    @ObservedObject var supervisor: ServerSupervisor
    @ObservedObject private var setup = ModelSetup.shared

    var body: some View {
        Text("Pentecost Box: \(supervisor.statusText)")
            .foregroundStyle(supervisor.statusColor)

        Divider()

        Button("Open Console in Browser") { NSWorkspace.shared.open(supervisor.consoleURL) }
            .disabled(!supervisor.isRunning)
        Button("Open Listener Page") { NSWorkspace.shared.open(supervisor.localURL) }
            .disabled(!supervisor.isRunning)

        if let lan = supervisor.lanURL {
            Text("Phones join at: \(lan.absoluteString)")
            Button("Copy Phone Address") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(lan.absoluteString, forType: .string)
            }
        } else {
            Text("Not on a Wi-Fi or Ethernet network")
        }
        Text("This Mac: \(supervisor.localURL.absoluteString)")

        Divider()

        Button("Start Server") { supervisor.start() }.disabled(!supervisor.canStart)
        Button("Restart Server") { supervisor.restart() }.disabled(supervisor.state == .stopped || supervisor.state == .stopping)
        Button("Stop Server") { supervisor.stop() }.disabled(supervisor.state == .stopped || supervisor.state == .stopping)

        Divider()

        Text(setup.statusText)
        Button(setup.needsSetup ? "Download Models (first run)..." : "Re-run Model Download...") { setup.start() }
            .disabled(setup.isRunning)
        if setup.isRunning {
            Button("Show Download Log") { NSWorkspace.shared.open(AppPaths.firstRunLog) }
        }

        Button("Show Logs") { reveal(AppPaths.logsDir) }
        Button("Open Models Folder") { reveal(AppPaths.modelsDir) }
        Button(microphoneMenuTitle()) { MicrophoneAccess.requestOrOpenSettings() }

        Divider()

        Button("About Pentecost Box") {
            NSApplication.shared.orderFrontStandardAboutPanel(options: [
                .applicationName: "Pentecost Box",
                .credits: NSAttributedString(string: "Fire from Heaven.\nOffline live sermon translation."),
            ])
        }

        Button("Quit Pentecost Box") { NSApplication.shared.terminate(nil) }
            .keyboardShortcut("q")
    }

    private func reveal(_ url: URL) {
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        NSWorkspace.shared.open(url)
    }

    private func microphoneMenuTitle() -> String {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return "Microphone: allowed"
        case .notDetermined: return "Allow Microphone..."
        default: return "Microphone: blocked (open Settings)"
        }
    }
}

enum MicrophoneAccess {
    /// First time: show the macOS prompt. After a "Don't Allow": open System Settings, because macOS will not ask twice.
    static func requestOrOpenSettings() {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
        case .authorized:
            break
        default:
            if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone") {
                NSWorkspace.shared.open(url)
            }
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var signalSources: [DispatchSourceSignal] = []

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Only one copy at a time: two copies would fight over the same port.
        if let id = Bundle.main.bundleIdentifier,
           NSRunningApplication.runningApplications(withBundleIdentifier: id).count > 1 {
            NSApplication.shared.terminate(nil)
            return
        }

        // Ctrl-C or "kill" should still stop the child server cleanly.
        for sig in [SIGTERM, SIGINT] {
            signal(sig, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: sig, queue: .main)
            source.setEventHandler { NSApplication.shared.terminate(nil) }
            source.resume()
            signalSources.append(source)
        }

        // Ask for the microphone once, up front, so the prompt does not surprise anyone during a service.
        if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
        }

        Task { @MainActor in
            ServerSupervisor.shared.refreshAddresses()
            ServerSupervisor.shared.start()
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        // Runs on the main thread: stop the child and wait for it, so no server is left running.
        MainActor.assumeIsolated { ServerSupervisor.shared.stopSynchronously() }
        MainActor.assumeIsolated { ModelSetup.shared.stopSynchronously() }
    }
}
