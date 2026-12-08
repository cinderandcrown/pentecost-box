import Foundation

/// Every file and folder the app touches, in one place.
///
/// Nothing the server needs at run time lives inside the app bundle: the bundle is signed and read-only
/// in practice. Models, the database, certificates and settings live in Application Support, so updating
/// the app never touches the church's data.
enum AppPaths {
    /// ~/Library/Application Support/PentecostBox  (becomes PBOX_DATA_DIR for the server)
    /// The server derives models/, bin/, tls/, bibles.db, pentecost.db and site.toml from this folder.
    static var appSupport: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("PentecostBox", isDirectory: true)
    }

    /// Where model files go: ~/Library/Application Support/PentecostBox/models
    static var modelsDir: URL { appSupport.appendingPathComponent("models", isDirectory: true) }

    /// ~/Library/Logs/PentecostBox
    static var logsDir: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/PentecostBox", isDirectory: true)
    }

    static var serverLog: URL { logsDir.appendingPathComponent("server.log") }
    static var firstRunLog: URL { logsDir.appendingPathComponent("first-run.log") }

    /// Remembers the child's process id so a crashed app cannot leave an orphan server holding the port.
    static var pidFile: URL { appSupport.appendingPathComponent("server.pid") }

    static func ensureDirectories() throws {
        let fm = FileManager.default
        for dir in [appSupport, modelsDir, logsDir] {
            try fm.createDirectory(at: dir, withIntermediateDirectories: true)
        }
    }

    /// The bundled interpreter: PentecostBox.app/Contents/Resources/python/bin/python3.12
    /// For development without a bundle, set PBOX_PYTHON to any python that can import pentecost_box.
    static func pythonExecutable() -> URL? {
        let fm = FileManager.default
        if let override = ProcessInfo.processInfo.environment["PBOX_PYTHON"], fm.isExecutableFile(atPath: override) {
            return URL(fileURLWithPath: override)
        }
        guard let res = Bundle.main.resourceURL else { return nil }
        let bin = res.appendingPathComponent("python/bin", isDirectory: true)
        for name in ["python3.12", "python3"] {
            let candidate = bin.appendingPathComponent(name)
            if fm.isExecutableFile(atPath: candidate.path) { return candidate }
        }
        return nil
    }
}
