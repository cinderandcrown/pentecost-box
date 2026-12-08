import Foundation

/// Spoken voice for the native Mac app.
///
/// Kokoro-82M (Apache-2.0 weights) runs in sherpa-onnx 2.0.3, which removed espeak-ng.
/// The helper program ships inside the app as a separate program. It is not linked into this app.
/// English pronunciations come from Misaki's US gold list (Apache-2.0).
/// Spanish and Brazilian Portuguese are rules written here. They do not call espeak.
public enum KokoroVoice {
    public static let termsNote = "Kokoro weights are Apache-2.0. sherpa-onnx 2.0.3 is Apache-2.0 and does not contain espeak-ng. Misaki's English word list is Apache-2.0."
    public static let sampleRate = 24000

    public struct Runtime: Equatable {
        public var id: String
        public var license: String
        public var gpl: Bool
        public var linkedIntoApp: Bool
        public var note: String
    }

    public static let runtime = Runtime(
        id: "sherpa-onnx",
        license: "Apache-2.0",
        gpl: false,
        linkedIntoApp: false,
        note: "Version 2.0.3. A separate program. espeak-ng was removed in 2.0.0. The macOS build is not linked into the app."
    )

    /// What the Kokoro archive contains that this app must not keep.
    public static let discardedArchiveEntries = ["espeak-ng-data"]
    public static let keptModelFiles = ["model.onnx", "voices.bin", "tokens.txt"]

    public struct Fetch: Equatable {
        public var id: String
        public var url: String
        public var bytes: Int64
        public var sha256: String
        public var license: String
        public var relativePath: String
    }

    /// Checked on 2026-12-08 against the files themselves.
    public static let modelArchive = Fetch(
        id: "kokoro-multi-lang-v1_0",
        url: "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_0.tar.bz2",
        bytes: 349_886_476,
        sha256: "60703707bc05ccd48d60e1eb723f38b07d6e474795a0b6a588d7220400e0f7a4",
        license: "Apache-2.0 (Kokoro-82M weights). The archive also carries an espeak-ng-data folder. This app deletes that folder and does not use it.",
        relativePath: "models/kokoro"
    )
    public static let englishLexicon = Fetch(
        id: "misaki-us-gold",
        url: "https://raw.githubusercontent.com/hexgrad/misaki/main/misaki/data/us_gold.json",
        bytes: 3_000_469,
        sha256: "dc414872a49a28ae6c141463d502fd945f3b2fde040484fdc47d00cc4612686f",
        license: "Apache-2.0 (hexgrad/misaki)",
        relativePath: "models/kokoro/us_gold.json"
    )
    /// SHA-256 is the line for this asset in sherpa-onnx v2.0.3 checksum.txt.
    public static let macRuntime = Fetch(
        id: "sherpa-onnx-2.0.3-osx-arm64",
        url: "https://github.com/k2-fsa/sherpa-onnx/releases/download/v2.0.3/sherpa-onnx-v2.0.3-osx-arm64-shared.tar.bz2",
        bytes: 21_914_267,
        sha256: "14afb4ed15dc4f376c69be5a795039824e47f5ffcfc2488556f796ecaf420d07",
        license: "Apache-2.0",
        relativePath: "bin/sherpa"
    )

    public static let keptModelBytes: [String: Int64] = [
        "model.onnx": 325_560_556,
        "voices.bin": 28_200_960,
        "tokens.txt": 687,
    ]

    /// Voices this build will speak. Other languages stay captions.
    public static let speakers: [String: (name: String, sid: Int)] = [
        "en": ("af_heart", 3),
        "es": ("ef_dora", 28),
        "es-ES": ("ef_dora", 28),
        "pt-BR": ("pf_dora", 42),
    ]

    public static func speaks(_ code: String) -> Bool { speakers[code] != nil }

    public static func modelDirectory(_ dataDirectory: URL) -> URL {
        dataDirectory.appendingPathComponent("models/kokoro", isDirectory: true)
    }

    public static func binaryDirectory(_ dataDirectory: URL) -> URL {
        dataDirectory.appendingPathComponent("bin/sherpa", isDirectory: true)
    }

    /// The bundled program, or bin/sherpa in the data folder when no bundle is set.
    public static func executable(_ dataDirectory: URL) -> URL {
        HelperPrograms.url("sherpa-onnx-offline-tts", dataDirectory: dataDirectory)
    }

    /// Model files and program are both present.
    public static func ready(_ dataDirectory: URL) -> Bool {
        guard FileManager.default.isExecutableFile(atPath: executable(dataDirectory).path) else { return false }
        return modelReady(dataDirectory)
    }

    /// The downloaded voice files are all present with the expected sizes, and espeak-ng data is not.
    public static func modelReady(_ dataDirectory: URL) -> Bool {
        let model = modelDirectory(dataDirectory)
        let lexicon = dataDirectory.appendingPathComponent(englishLexicon.relativePath)
        if ModelStore.fileSize(lexicon) != englishLexicon.bytes { return false }
        for (name, bytes) in keptModelBytes {
            let url = model.appendingPathComponent(name)
            let size = (try? url.resourceValues(forKeys: [.fileSizeKey]))?.fileSize ?? -1
            if Int64(size) != bytes { return false }
        }
        let espeak = model.appendingPathComponent("espeak-ng-data")
        if FileManager.default.fileExists(atPath: espeak.path) { return false }
        return true
    }

    /// Copy only the model, the voices, and the token list. Never the espeak-ng data.
    public static func copyKeptFiles(from extractedRoot: URL, to destination: URL) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: destination, withIntermediateDirectories: true)
        for name in keptModelFiles {
            let source = extractedRoot.appendingPathComponent(name)
            let target = destination.appendingPathComponent(name)
            if fm.fileExists(atPath: target.path) { try fm.removeItem(at: target) }
            try fm.copyItem(at: source, to: target)
        }
        for banned in discardedArchiveEntries {
            let leftover = destination.appendingPathComponent(banned)
            if fm.fileExists(atPath: leftover.path) { try fm.removeItem(at: leftover) }
        }
    }

    public struct Command: Equatable {
        public var executable: String
        public var arguments: [String]
        public var libraryDirectory: String
    }

    public static func command(dataDirectory: URL, lexicon: URL, wav: URL, text: String, language: String) -> Command? {
        guard let speaker = speakers[language] else { return nil }
        let root = modelDirectory(dataDirectory)
        let program = executable(dataDirectory)
        let binDir = program.deletingLastPathComponent()
        let libraries = HelperPrograms.directory != nil
            ? binDir.deletingLastPathComponent().appendingPathComponent("Frameworks")
            : binDir.appendingPathComponent("lib")
        let arguments = [
            "--kokoro-model=\(root.appendingPathComponent("model.onnx").path)",
            "--kokoro-voices=\(root.appendingPathComponent("voices.bin").path)",
            "--kokoro-tokens=\(root.appendingPathComponent("tokens.txt").path)",
            "--kokoro-lexicon=\(lexicon.path)",
            "--num-threads=2",
            "--sid=\(speaker.sid)",
            "--output-filename=\(wav.path)",
            text,
        ]
        return Command(executable: program.path, arguments: arguments, libraryDirectory: libraries.path)
    }

    /// Place the sherpa-onnx program and its libraries under bin/sherpa. Does not copy espeak data.
    public static func installRuntime(from extractedRoot: URL, to destination: URL) throws {
        let fm = FileManager.default
        guard let executable = findFile(named: "sherpa-onnx-offline-tts", under: extractedRoot) else {
            throw CocoaError(.fileNoSuchFile)
        }
        try fm.createDirectory(at: destination, withIntermediateDirectories: true)
        let target = destination.appendingPathComponent("sherpa-onnx-offline-tts")
        if fm.fileExists(atPath: target.path) { try fm.removeItem(at: target) }
        try fm.copyItem(at: executable, to: target)
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: target.path)
        let libSource = executable.deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("lib")
        let libDest = destination.appendingPathComponent("lib", isDirectory: true)
        if fm.fileExists(atPath: libDest.path) { try fm.removeItem(at: libDest) }
        if fm.fileExists(atPath: libSource.path) { try fm.copyItem(at: libSource, to: libDest) }
        for banned in discardedArchiveEntries {
            let leftover = destination.appendingPathComponent(banned)
            if fm.fileExists(atPath: leftover.path) { try fm.removeItem(at: leftover) }
        }
    }

    public static func sha256Hex(_ data: Data) -> String {
        Digest.sha256(data).map { String(format: "%02x", $0) }.joined()
    }

    private static func findFile(named name: String, under root: URL) -> URL? {
        guard let items = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil) else { return nil }
        for case let url as URL in items where url.lastPathComponent == name {
            return url
        }
        return nil
    }
}
