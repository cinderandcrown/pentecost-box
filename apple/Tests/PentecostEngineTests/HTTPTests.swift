import XCTest
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
@testable import PentecostEngine

final class HTTPTests: XCTestCase {
    func testHealthStatusLanguagesAndPreacherLanguage() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("pbox-http-\(UUID().uuidString)")
        let web = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("WebAssets")
        let runtime = BoxRuntime(dataDirectory: root, webRoot: web)
        runtime.settings.box.httpPort = 0
        runtime.settings.box.https = false
        let port = try runtime.start()
        defer { runtime.stop() }
        let base = "http://127.0.0.1:\(port)"

        let health = try authedString("\(base)/healthz", token: nil)
        XCTAssertEqual(health, "ok")

        let setup = try postJSON("\(base)/api/auth/setup", ["pin": "123456"])
        let token = setup["token"] as? String
        XCTAssertFalse(token?.isEmpty ?? true)

        let status = try getJSON("\(base)/api/status", token: token)
        let preacher = status["preacher_language"] as? [String: Any]
        XCTAssertEqual(preacher?["mode"] as? String, "auto")
        XCTAssertEqual(preacher?["current"] as? String, "")
        XCTAssertEqual(status["profile"] as? String, "mac-native")
        let enabled = status["enabled"] as? [String] ?? []
        XCTAssertTrue(enabled.contains("en"))
        XCTAssertTrue(enabled.contains("pt-BR"))

        let languages = try getJSON("\(base)/api/languages", token: token)
        XCTAssertEqual(languages["source"] as? String, "auto")
        let choices = languages["source_choices"] as? [[String: Any]] ?? []
        XCTAssertTrue(choices.contains { ($0["code"] as? String) == "pt-BR" })

        let patched = try postJSON("\(base)/api/settings", ["box": ["source_language": "pt-BR"]], token: token)
        XCTAssertEqual((patched["applied"] as? [String: Any])?["box"] as? [String: Any] != nil, true)
        let again = try getJSON("\(base)/api/status", token: token)
        let preacher2 = again["preacher_language"] as? [String: Any]
        XCTAssertEqual(preacher2?["mode"] as? String, "pt-BR")

        let info = try getJSON("\(base)/api/public/info", token: nil)
        let infoLangs = info["languages"] as? [[String: Any]] ?? []
        XCTAssertTrue(infoLangs.contains { ($0["code"] as? String) == "pt-BR" })

        let listener = try authedString("\(base)/", token: nil)
        XCTAssertTrue(listener.contains("Pentecost"))
        let console = try authedString("\(base)/console", token: token)
        XCTAssertTrue(console.contains("src-lang") || console.contains("Preacher"))
    }

    private func getJSON(_ url: String, token: String?) throws -> [String: Any] {
        var request = URLRequest(url: URL(string: url)!)
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        let (body, _) = try sessionData(request)
        return try JSONSerialization.jsonObject(with: body) as? [String: Any] ?? [:]
    }

    private func postJSON(_ url: String, _ object: [String: Any], token: String? = nil) throws -> [String: Any] {
        var request = URLRequest(url: URL(string: url)!)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        request.httpBody = try JSONSerialization.data(withJSONObject: object)
        let (body, response) = try sessionData(request)
        let http = response as? HTTPURLResponse
        let json = (try? JSONSerialization.jsonObject(with: body) as? [String: Any]) ?? [:]
        if http?.statusCode ?? 500 >= 400 {
            XCTFail("\(url) -> \(http?.statusCode ?? 0) \(json)")
        }
        return json
    }

    private func authedString(_ url: String, token: String?) throws -> String {
        var request = URLRequest(url: URL(string: url)!)
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        let (body, _) = try sessionData(request)
        return String(data: body, encoding: .utf8) ?? ""
    }

    private func sessionData(_ request: URLRequest) throws -> (Data, URLResponse) {
        let exp = expectation(description: request.url?.absoluteString ?? "request")
        var result: Result<(Data, URLResponse), Error>?
        URLSession.shared.dataTask(with: request) { data, response, error in
            if let error { result = .failure(error) }
            else if let data, let response { result = .success((data, response)) }
            else { result = .failure(URLError(.badServerResponse)) }
            exp.fulfill()
        }.resume()
        wait(for: [exp], timeout: 10)
        return try result!.get()
    }
}
