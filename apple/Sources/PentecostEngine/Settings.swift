import Foundation

/// Settings for the native Mac box.
///
/// The preacher's language defaults to "auto". The listener list includes every language
/// the server knows, and always includes English and Brazilian Portuguese.
/// A church's changes are stored in overrides.json, the same file the Python console writes.
public struct BoxSettings: Codable {
    public struct Box: Codable {
        public var name: String = "Pentecost Box"
        public var profile: String = "mac-native"
        public var rig: String = "mac"
        public var mode: String = "church"
        public var host: String = "0.0.0.0"
        public var httpPort: Int = 8080
        public var httpsPort: Int = 8443
        public var https: Bool = true
        public var hostname: String = "pentecost.box"
        public var sourceLanguage: String = "auto"
        public var uiLanguage: String = "en"
        public var consoleLan: Bool = true
        public var publicURL: String = ""
        public var networkMode: String = "field"
        public var wizardDone: Bool = false
        /// "models" runs Whisper, TranslateGemma, and Qwen on this Mac. "apple" is the optional fallback.
        public var engine: String = "models"
    }

    public struct Audio: Codable {
        public var input: String = "default"
        public var channel: Int = -1
        public var gainDB: Double = 0
        public var vad: String = "energy"
    }

    public struct Languages: Codable {
        public var enabled: [String] = LanguageCatalog.listenerCodes
        public var maxLive: Int = LanguageCatalog.listenerCodes.count
    }

    public struct Privacy: Codable {
        public var memoryOnly: Bool = false
        public var keepDays: Int = 30
        public var noTraceListener: Bool = false
        public var neutralSSID: String = "Guest-Network"
    }

    public struct Net: Codable {
        public var ssid: String = "PentecostBox"
        public var wifiPassword: String = ""
    }

    public var box = Box()
    public var audio = Audio()
    public var languages = Languages()
    public var privacy = Privacy()
    public var net = Net()

    public init() {
        // English and Brazilian Portuguese are always on, plus every other language the server supports.
        var enabled = LanguageCatalog.listenerCodes
        if !enabled.contains("en") { enabled.insert("en", at: 0) }
        if !enabled.contains("pt-BR") { enabled.append("pt-BR") }
        languages.enabled = enabled
        languages.maxLive = enabled.count
    }

    public static func load(dataDirectory: URL) -> BoxSettings {
        var settings = BoxSettings()
        let overrides = dataDirectory.appendingPathComponent("overrides.json")
        guard let data = try? Data(contentsOf: overrides),
              let patch = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            applyEnvironment(&settings)
            return settings
        }
        settings.apply(patch)
        applyEnvironment(&settings)
        return settings
    }

    public func save(patch: [String: Any], dataDirectory: URL) throws {
        try FileManager.default.createDirectory(at: dataDirectory, withIntermediateDirectories: true)
        let url = dataDirectory.appendingPathComponent("overrides.json")
        var current: [String: Any] = [:]
        if let data = try? Data(contentsOf: url),
           let existing = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            current = existing
        }
        current = JSONMerge.merge(current, patch)
        let data = try JSONSerialization.data(withJSONObject: current, options: [.prettyPrinted])
        try data.write(to: url, options: .atomic)
    }

    public mutating func apply(_ patch: [String: Any]) {
        if let boxPatch = patch["box"] as? [String: Any] {
            if let v = boxPatch["name"] as? String { box.name = v }
            if let v = boxPatch["mode"] as? String { box.mode = v }
            if let v = boxPatch["ui_language"] as? String { box.uiLanguage = v }
            if let v = boxPatch["console_lan"] as? Bool { box.consoleLan = v }
            if let v = boxPatch["public_url"] as? String { box.publicURL = v }
            if let v = boxPatch["source_language"] as? String { box.sourceLanguage = v }
            if let v = boxPatch["wizard_done"] as? Bool { box.wizardDone = v }
            if let v = boxPatch["network_mode"] as? String { box.networkMode = v }
            if let v = boxPatch["engine"] as? String, v == "models" || v == "apple" { box.engine = v }
        }
        if let audioPatch = patch["audio"] as? [String: Any] {
            if let v = audioPatch["input"] as? String { audio.input = v }
            if let v = audioPatch["channel"] as? Int { audio.channel = v }
            if let v = audioPatch["channel"] as? Double { audio.channel = Int(v) }
            if let v = audioPatch["gain_db"] as? Double { audio.gainDB = v }
            if let v = audioPatch["vad"] as? String { audio.vad = v }
        }
        if let langPatch = patch["languages"] as? [String: Any] {
            if let v = langPatch["enabled"] as? [String] { languages.enabled = v }
            if let v = langPatch["bibles"] as? [String: String] { /* stored only in the patch file */ _ = v }
        }
        if let privacyPatch = patch["privacy"] as? [String: Any] {
            if let v = privacyPatch["memory_only"] as? Bool { privacy.memoryOnly = v }
            if let v = privacyPatch["keep_days"] as? Int { privacy.keepDays = v }
            if let v = privacyPatch["keep_days"] as? Double { privacy.keepDays = Int(v) }
            if let v = privacyPatch["no_trace_listener"] as? Bool { privacy.noTraceListener = v }
            if let v = privacyPatch["neutral_ssid"] as? String { privacy.neutralSSID = v }
        }
        if let netPatch = patch["net"] as? [String: Any] {
            if let v = netPatch["ssid"] as? String { net.ssid = v }
            if let v = netPatch["wifi_password"] as? String { net.wifiPassword = v }
        }
    }

    private static func applyEnvironment(_ settings: inout BoxSettings) {
        if let port = ProcessInfo.processInfo.environment["PBOX_PORT"], let value = Int(port), value > 0 {
            settings.box.httpPort = value
        }
    }
}

enum JSONMerge {
    static func merge(_ base: [String: Any], _ patch: [String: Any]) -> [String: Any] {
        var out = base
        for (key, value) in patch {
            if let patchDict = value as? [String: Any], let baseDict = out[key] as? [String: Any] {
                out[key] = merge(baseDict, patchDict)
            } else {
                out[key] = value
            }
        }
        return out
    }
}
