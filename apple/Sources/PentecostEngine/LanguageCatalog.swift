import Foundation

/// One language the box can show or listen for.
///
/// The table matches the server's language list (the `languages.py` snapshot on origin/main).
/// `tg` is the code the Python translator prompt uses. `asr` is the Whisper language code.
/// The native app does not run Whisper; `asr` is still the code we ask a recognizer for,
/// and the code `fromASR` maps back into this table. Brazilian Portuguese wins for plain "pt",
/// and Simplified Chinese wins for plain "zh", because those rows are listed first.
public struct Language: Equatable, Sendable {
    public var code: String
    public var name: String
    public var native: String
    public var tg: String
    public var asr: String
    public var rtl: Bool
    public var tier: String

    public init(code: String, name: String, native: String, tg: String, asr: String, rtl: Bool, tier: String) {
        self.code = code
        self.name = name
        self.native = native
        self.tg = tg
        self.asr = asr
        self.rtl = rtl
        self.tier = tier
    }
}

public enum LanguageCatalog {
    public static let all: [Language] = [
        Language(code: "en", name: "English", native: "English", tg: "en", asr: "en", rtl: false, tier: "launch"),
        Language(code: "es", name: "Spanish", native: "Español", tg: "es-MX", asr: "es", rtl: false, tier: "launch"),
        Language(code: "es-ES", name: "Spanish (Spain)", native: "Español (España)", tg: "es-ES", asr: "es", rtl: false, tier: "launch"),
        Language(code: "pt-BR", name: "Portuguese (Brazil)", native: "Português", tg: "pt-BR", asr: "pt", rtl: false, tier: "launch"),
        Language(code: "fr", name: "French", native: "Français", tg: "fr-FR", asr: "fr", rtl: false, tier: "launch"),
        Language(code: "de", name: "German", native: "Deutsch", tg: "de-DE", asr: "de", rtl: false, tier: "launch"),
        Language(code: "it", name: "Italian", native: "Italiano", tg: "it-IT", asr: "it", rtl: false, tier: "launch"),
        Language(code: "ru", name: "Russian", native: "Русский", tg: "ru-RU", asr: "ru", rtl: false, tier: "launch"),
        Language(code: "uk", name: "Ukrainian", native: "Українська", tg: "uk-UA", asr: "uk", rtl: false, tier: "launch"),
        Language(code: "pl", name: "Polish", native: "Polski", tg: "pl-PL", asr: "pl", rtl: false, tier: "launch"),
        Language(code: "ro", name: "Romanian", native: "Română", tg: "ro-RO", asr: "ro", rtl: false, tier: "launch"),
        Language(code: "nl", name: "Dutch", native: "Nederlands", tg: "nl-NL", asr: "nl", rtl: false, tier: "launch"),
        Language(code: "ar", name: "Arabic", native: "العربية", tg: "ar", asr: "ar", rtl: true, tier: "launch"),
        Language(code: "fa", name: "Persian (Farsi)", native: "فارسی", tg: "fa-IR", asr: "fa", rtl: true, tier: "launch"),
        Language(code: "he", name: "Hebrew", native: "עברית", tg: "he-IL", asr: "he", rtl: true, tier: "launch"),
        Language(code: "tr", name: "Turkish", native: "Türkçe", tg: "tr-TR", asr: "tr", rtl: false, tier: "launch"),
        Language(code: "zh-Hans", name: "Chinese (Simplified)", native: "简体中文", tg: "zh-Hans", asr: "zh", rtl: false, tier: "launch"),
        Language(code: "zh-Hant", name: "Chinese (Traditional)", native: "繁體中文", tg: "zh-Hant", asr: "zh", rtl: false, tier: "launch"),
        Language(code: "ja", name: "Japanese", native: "日本語", tg: "ja-JP", asr: "ja", rtl: false, tier: "launch"),
        Language(code: "ko", name: "Korean", native: "한국어", tg: "ko-KR", asr: "ko", rtl: false, tier: "launch"),
        Language(code: "vi", name: "Vietnamese", native: "Tiếng Việt", tg: "vi-VN", asr: "vi", rtl: false, tier: "launch"),
        Language(code: "th", name: "Thai", native: "ไทย", tg: "th-TH", asr: "th", rtl: false, tier: "launch"),
        Language(code: "id", name: "Indonesian", native: "Bahasa Indonesia", tg: "id-ID", asr: "id", rtl: false, tier: "launch"),
        Language(code: "ms", name: "Malay", native: "Bahasa Melayu", tg: "ms", asr: "ms", rtl: false, tier: "launch"),
        Language(code: "tl", name: "Tagalog", native: "Tagalog", tg: "tl", asr: "tl", rtl: false, tier: "launch"),
        Language(code: "hi", name: "Hindi", native: "हिन्दी", tg: "hi-IN", asr: "hi", rtl: false, tier: "launch"),
        Language(code: "ur", name: "Urdu", native: "اردو", tg: "ur-PK", asr: "ur", rtl: true, tier: "launch"),
        Language(code: "bn", name: "Bengali", native: "বাংলা", tg: "bn", asr: "bn", rtl: false, tier: "launch"),
        Language(code: "ta", name: "Tamil", native: "தமிழ்", tg: "ta-IN", asr: "ta", rtl: false, tier: "launch"),
        Language(code: "te", name: "Telugu", native: "తెలుగు", tg: "te-IN", asr: "te", rtl: false, tier: "launch"),
        Language(code: "ne", name: "Nepali", native: "नेपाली", tg: "ne", asr: "ne", rtl: false, tier: "launch"),
        Language(code: "my", name: "Burmese", native: "မြန်မာ", tg: "my", asr: "my", rtl: false, tier: "beta"),
        Language(code: "km", name: "Khmer", native: "ខ្មែរ", tg: "km", asr: "km", rtl: false, tier: "beta"),
        Language(code: "sw", name: "Swahili", native: "Kiswahili", tg: "sw-KE", asr: "sw", rtl: false, tier: "launch"),
        Language(code: "am", name: "Amharic", native: "አማርኛ", tg: "am", asr: "am", rtl: false, tier: "beta"),
        Language(code: "ha", name: "Hausa", native: "Hausa", tg: "ha", asr: "ha", rtl: false, tier: "beta"),
        Language(code: "yo", name: "Yoruba", native: "Yorùbá", tg: "yo", asr: "yo", rtl: false, tier: "beta"),
        Language(code: "so", name: "Somali", native: "Soomaali", tg: "so", asr: "so", rtl: false, tier: "beta"),
        Language(code: "ps", name: "Pashto", native: "پښتو", tg: "ps", asr: "ps", rtl: true, tier: "beta"),
        Language(code: "ku", name: "Kurdish", native: "Kurdî", tg: "ku", asr: "", rtl: false, tier: "captions"),
        Language(code: "ht", name: "Haitian Creole", native: "Kreyòl ayisyen", tg: "ht", asr: "ht", rtl: false, tier: "beta"),
        Language(code: "qu", name: "Quechua", native: "Runa Simi", tg: "qu", asr: "", rtl: false, tier: "captions"),
    ]

    private static let byCode: [String: Language] = {
        var map: [String: Language] = [:]
        for lang in all { map[lang.code] = lang }
        return map
    }()

    /// Whisper code -> first box code that uses it. "pt" is Brazilian Portuguese. "zh" is Simplified.
    private static let asrToBox: [String: String] = {
        var map: [String: String] = [:]
        for lang in all where !lang.asr.isEmpty {
            if map[lang.asr] == nil { map[lang.asr] = lang.code }
        }
        return map
    }()

    private static let nameToASR: [String: String] = {
        var map: [String: String] = [:]
        for lang in all where !lang.asr.isEmpty {
            let short = lang.name.split(separator: "(").first.map { String($0).trimmingCharacters(in: .whitespaces) } ?? lang.name
            map[short.lowercased()] = lang.asr
        }
        let extra = [
            "persian": "fa", "myanmar": "my", "chinese": "zh", "haitian creole": "ht", "haitian": "ht",
            "tagalog": "tl", "filipino": "tl", "moldavian": "ro", "moldovan": "ro", "castilian": "es",
            "norwegian": "no", "latin": "la",
        ]
        for (k, v) in extra { map[k] = v }
        return map
    }()

    public static func get(_ code: String) -> Language? {
        if let hit = byCode[code] { return hit }
        let base = code.split(separator: "-").first.map(String.init) ?? code
        return byCode[base]
    }

    public static func base(_ code: String) -> String {
        code.split(separator: "-").first.map { String($0).lowercased() } ?? ""
    }

    /// A listener who picked `listener` can read words spoken in `spoken` without a translation.
    /// Spanish and Spanish (Spain) share words. Simplified and Traditional Chinese do not.
    public static func sameLanguage(_ spoken: String, _ listener: String) -> Bool {
        if spoken.isEmpty || listener.isEmpty { return false }
        if spoken == listener { return true }
        let b = base(spoken)
        return b == base(listener) && b != "zh"
    }

    /// Whisper's answer ("es", "Spanish", "zh") -> the box code, or "" when we cannot preach from it.
    public static func fromASR(_ raw: String) -> String {
        var r = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if r.isEmpty || r == "auto" || r == "unknown" || r == "none" { return "" }
        r = nameToASR[r] ?? r
        if let dash = r.firstIndex(of: "-") { r = String(r[..<dash]) }
        if let under = r.firstIndex(of: "_") { r = String(r[..<under]) }
        return asrToBox[r] ?? ""
    }

    /// The code a recognizer wants. "pt-BR" becomes "pt". Empty when the code is unknown or has no speech code.
    public static func whisperCode(_ boxCode: String) -> String {
        guard let lang = get(boxCode) else { return "" }
        return lang.asr
    }

    public static func publicList() -> [[String: Any]] {
        all.map { lang in
            ["code": lang.code, "name": lang.name, "native": lang.native, "rtl": lang.rtl, "tier": lang.tier]
        }
    }

    public static func sourceChoices() -> [[String: Any]] {
        all.filter { !$0.asr.isEmpty }.map { lang in
            ["code": lang.code, "name": lang.name, "native": lang.native]
        }
    }

    /// Every language the server can offer a listener, including captions-only ones.
    public static var listenerCodes: [String] { all.map(\.code) }
}
