import Foundation

public struct Glossary {
    public var lang: String
    public var terms: [String: [String]]

    public init(lang: String, terms: [String: [String]] = [:]) {
        self.lang = lang
        self.terms = terms
    }

    public static func load(lang: String, dataDirectory: URL, builtinDirectory: URL?) -> Glossary {
        var terms: [String: [String]] = [:]
        if let builtin = builtinDirectory {
            terms = read(builtin.appendingPathComponent("\(lang).json"))
        }
        let church = dataDirectory.appendingPathComponent("glossary").appendingPathComponent("\(lang).json")
        let extra = read(church)
        for (key, value) in extra { terms[key] = value }
        return Glossary(lang: lang, terms: terms)
    }

    public static func saveChurch(lang: String, dataDirectory: URL, terms: [String: [String]]) throws {
        let dir = dataDirectory.appendingPathComponent("glossary")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let body: [String: Any] = ["lang": lang, "terms": terms]
        let data = try JSONSerialization.data(withJSONObject: body, options: [.prettyPrinted])
        try data.write(to: dir.appendingPathComponent("\(lang).json"), options: .atomic)
    }

    private static func read(_ url: URL) -> [String: [String]] {
        guard let data = try? Data(contentsOf: url),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let raw = obj["terms"] as? [String: Any] else { return [:] }
        var terms: [String: [String]] = [:]
        for (key, value) in raw {
            if let list = value as? [String] {
                terms[key] = list
            } else if let one = value as? String {
                terms[key] = [one]
            }
        }
        return terms
    }
}

public enum BuiltinGlossary {
    public static func directory() -> URL? {
        #if SWIFT_PACKAGE
        return Bundle.module.resourceURL?.appendingPathComponent("Glossary")
        #else
        return nil
        #endif
    }
}
