import AppKit
import AVFoundation
import PentecostEngine
import SwiftUI

@main
struct PentecostBoxNativeApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var host = NativeHost.shared

    var body: some Scene {
        MenuBarExtra {
            NativeMenu(host: host)
        } label: {
            Image("MenuBarFlame")
                .renderingMode(.template)
                .foregroundStyle(host.menuBarTint)
                .opacity(host.menuBarOpacity)
                .accessibilityLabel("Pentecost Box, \(host.statusText)")
        }
        .menuBarExtraStyle(.menu)
    }
}

struct NativeMenu: View {
    @ObservedObject var host: NativeHost
    @ObservedObject private var models = AppleModelSetup.shared

    var body: some View {
        Text("Pentecost Box: \(host.statusText)")
            .foregroundStyle(host.statusColor)
        Text("Native engine · no Python")
            .font(.caption)
            .foregroundStyle(.secondary)

        Divider()

        Button("Open Console in Browser") { NSWorkspace.shared.open(host.consoleURL) }
            .disabled(!host.isRunning)
        Button("Open Listener Page") { NSWorkspace.shared.open(host.localURL) }
            .disabled(!host.isRunning)

        if let lan = host.lanURL {
            Text("Phones join at: \(lan.absoluteString)")
            Button("Copy Phone Address") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(lan.absoluteString, forType: .string)
            }
        } else {
            Text("Not on a Wi-Fi or Ethernet network")
        }
        Text("This Mac: \(host.localURL.absoluteString)")

        Divider()

        Button("Start") { host.start() }.disabled(!host.canStart)
        Button("Restart") { host.restart() }.disabled(!host.isRunning)
        Button("Stop") { host.stop() }.disabled(!host.isRunning)

        Divider()

        Text(models.statusText)
        Button(models.needsSetup ? "Download Speech & Translation..." : "Check Speech & Translation...") {
            models.start()
        }
        .disabled(models.isRunning)

        Button("Show Logs") { reveal(AppPaths.logsDir) }
        Button("Open Data Folder") { reveal(AppPaths.appSupport) }
        Button(microphoneTitle()) { MicrophoneAccess.requestOrOpenSettings() }

        Divider()

        Button("About Pentecost Box") {
            NSApplication.shared.orderFrontStandardAboutPanel(options: [
                .applicationName: "Pentecost Box",
                .credits: NSAttributedString(string: "Fire from Heaven.\nOffline live sermon translation.\nNative Apple engine."),
            ])
        }
        Button("Quit Pentecost Box") { NSApplication.shared.terminate(nil) }
            .keyboardShortcut("q")
    }

    private func reveal(_ url: URL) {
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        NSWorkspace.shared.open(url)
    }

    private func microphoneTitle() -> String {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return "Microphone: allowed"
        case .notDetermined: return "Allow Microphone..."
        default: return "Microphone: blocked (open Settings)"
        }
    }
}

enum MicrophoneAccess {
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
    func applicationDidFinishLaunching(_ notification: Notification) {
        if ProcessInfo.processInfo.environment["PBOX_SELF_TEST"] == "1" {
            let code = NativeSelfTest.run()
            exit(code)
        }
        if let id = Bundle.main.bundleIdentifier,
           NSRunningApplication.runningApplications(withBundleIdentifier: id).count > 1 {
            NSApplication.shared.terminate(nil)
            return
        }
        if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
        }
        Task { @MainActor in
            NativeHost.shared.refreshAddresses()
            NativeHost.shared.start()
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        MainActor.assumeIsolated { NativeHost.shared.stop() }
    }
}
