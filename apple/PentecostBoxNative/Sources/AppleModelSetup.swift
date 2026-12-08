import AppKit
import Foundation
import Speech
import SwiftUI
import Translation

/// Asks macOS to download the on-device speech models. Translation languages are
/// downloaded from the setup window, which is the documented way to call
/// TranslationSession.prepareTranslation().
@MainActor
final class AppleModelSetup: ObservableObject {
    static let shared = AppleModelSetup()

    enum State: Equatable {
        case idle
        case running
        case done
        case failed(String)
    }

    @Published private(set) var state: State = .idle
    @Published var showTranslationDownload = false
    private var downloadWindow: NSWindow?

    var isRunning: Bool { state == .running }
    var needsSetup: Bool {
        state != .done
    }

    var statusText: String {
        switch state {
        case .idle: return "Optional fallback: Apple's on-device speech and translation"
        case .running: return "Checking Apple's speech models..."
        case .done: return "Speech models are ready on this Mac"
        case .failed(let why): return "Model setup: \(why)"
        }
    }

    func start() {
        guard !isRunning else { return }
        state = .running
        openTranslationWindow()
        Task {
            do {
                try await Self.installSpeechAssets()
                state = .done
            } catch {
                state = .failed(error.localizedDescription)
            }
        }
    }

    private func openTranslationWindow() {
        let view = TranslationDownloadWindow(isPresented: Binding(
            get: { self.showTranslationDownload },
            set: { self.showTranslationDownload = $0; if !$0 { self.downloadWindow?.close() } }
        ))
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 480, height: 220),
            styleMask: [.titled, .closable],
            backing: .buffered,
            defer: false
        )
        window.title = "Pentecost Box"
        window.contentView = NSHostingView(rootView: view)
        window.center()
        window.makeKeyAndOrderFront(nil)
        downloadWindow = window
        showTranslationDownload = true
    }

    /// SpeechAnalyzer asset download. Documented: AssetInventory.assetInstallationRequest(supporting:).
    private static func installSpeechAssets() async throws {
        let codes = ["en_US", "pt_BR", "es_ES", "es_MX", "fr_FR", "de_DE", "zh_Hans", "ko_KR", "ar", "fa"]
        var transcribers: [SpeechTranscriber] = []
        for code in codes {
            let locale = Locale(identifier: code)
            guard let supported = await SpeechTranscriber.supportedLocale(equivalentTo: locale) else { continue }
            transcribers.append(SpeechTranscriber(locale: supported, preset: .transcription))
        }
        guard !transcribers.isEmpty else { return }
        if let request = try await AssetInventory.assetInstallationRequest(supporting: transcribers) {
            try await request.downloadAndInstall()
        }
    }
}

/// A small window whose only job is to let Translation.prepareTranslation() ask
/// for the language downloads. The system sheet is Apple's UI, not ours.
struct TranslationDownloadWindow: View {
    @Binding var isPresented: Bool
    private let pairs: [(String, String)] = [
        ("en", "pt-BR"), ("en", "es"), ("pt-BR", "en"), ("es", "en"), ("en", "fr"),
    ]
    @State private var index = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Download translation languages")
                .font(.title2)
            Text("macOS will ask before each download. These languages stay on this Mac and work with Wi-Fi off afterwards. This does not send sermon text anywhere.")
                .foregroundStyle(.secondary)
            Text(index < pairs.count ? "Next: \(pairs[index].0) to \(pairs[index].1)" : "Finished asking.")
            HStack {
                Button("Ask for the next language") {
                    if index < pairs.count { index += 1 }
                }
                .disabled(index >= pairs.count)
                Button("Close") { isPresented = false }
            }
        }
        .padding(24)
        .frame(width: 460)
        .translationTask(
            source: Locale.Language(identifier: index < pairs.count ? pairs[index].0 : "en"),
            target: Locale.Language(identifier: index < pairs.count ? pairs[index].1 : "pt-BR")
        ) { session in
            try? await session.prepareTranslation()
        }
    }
}
