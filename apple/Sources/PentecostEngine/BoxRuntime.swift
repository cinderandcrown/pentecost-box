import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

/// The native box: settings, PIN, live engine, and the HTTP API phones and the console already use.
public final class BoxRuntime {
    public static let version = "0.1.0-native"
    public let dataDirectory: URL
    public let webRoot: URL
    public var settings: BoxSettings
    public let engine: LiveEngine
    public var audioMeter: AudioMetering?
    /// The model picked for each stage. Saved in models.json.
    public private(set) var modelSelection: ModelSelection
    public var memoryBytes: UInt64 = ProcessInfo.processInfo.physicalMemory
    /// The Mac app installs Apple speech, translation, and voice here when they are picked.
    /// It runs at the end of every applyEngineBackends().
    public var platformBackends: ((BoxRuntime) -> Void)?
    public var audioDevices: () -> [[String: Any]] = {
        [["index": 0, "name": "Default input", "inputs": 1, "outputs": 0, "hdmi": false]]
    }
    public private(set) var httpPort: Int = 0
    private let server: HTTPServer
    private let lock = NSRecursiveLock()
    private var tokens: [String: TimeInterval] = [:]
    private var failures: [String: [TimeInterval]] = [:]
    private var recentCaptions: [String: [[String: Any]]] = [:]
    private var notice: String?
    private var hubState = "idle"
    private var listeners: [ListenerSlot] = []
    private var session: SessionRecord?
    private var sessions: [SessionRecord] = []
    private var audioChecked = false
    private var testDone = false
    private var qrViewed = false
    private var tls = TLSMaterial.none
    private let builtinGlossary: URL?

    public init(dataDirectory: URL, webRoot: URL) {
        self.dataDirectory = dataDirectory
        self.webRoot = webRoot
        self.builtinGlossary = BuiltinGlossary.directory()
        self.settings = BoxSettings.load(dataDirectory: dataDirectory)
        self.modelSelection = ModelSelection.load(dataDirectory: dataDirectory,
                                                  memoryBytes: ProcessInfo.processInfo.physicalMemory,
                                                  legacyEngine: settings.box.engine)
        self.engine = LiveEngine(mode: settings.box.sourceLanguage, enabled: settings.languages.enabled)
        self.server = HTTPServer()
        self.server.runtime = self
        engine.onCaption = { [weak self] lang, text, sid in
            self?.rememberCaption(lang: lang, text: text, sid: sid)
        }
        engine.onEvent = { [weak self] event in
            self?.forward(event)
        }
        applyEngineBackends()
        try? FileManager.default.createDirectory(at: dataDirectory, withIntermediateDirectories: true)
        if settings.box.https {
            tls = TLSMaterial.ensure(directory: dataDirectory.appendingPathComponent("tls"),
                                     hostname: settings.box.hostname)
        }
    }

    /// Connects each stage to the model picked for it. Whisper and llama.cpp stages talk to the bundled
    /// helper programs. Apple stages are installed by the app through platformBackends.
    public func applyEngineBackends() {
        let directory = dataDirectory
        if let speech = modelSelection.option(for: .speech), speech.runner == .whisperServer {
            engine.speech = FileGatedSpeech(inner: WhisperServerSpeech(), ready: {
                ModelStore.status(speech, dataDirectory: directory) == .installed
            })
        }
        if let translation = modelSelection.option(for: .translation), translation.runner == .llamaServer {
            engine.translator = FileGatedTranslator(inner: GemmaServerTranslator(), ready: {
                ModelStore.status(translation, dataDirectory: directory) == .installed
            })
        }
        switch modelSelection.option(for: .voice)?.runner {
        case .kokoro?: engine.speaker = KokoroSpeaker(dataDirectory: directory)
        case .off?: engine.speaker = SilentSpeaker()
        default: break
        }
        platformBackends?(self)
    }

    /// Picks a model for one stage, saves models.json, and reconnects the stages.
    /// The app restarts the helper programs afterwards.
    @discardableResult
    public func selectModel(_ id: String, for stage: ModelStage) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        guard let option = ModelCatalog.option(id), option.stage == stage else { return false }
        modelSelection.set(id, for: stage)
        try? modelSelection.save(dataDirectory: dataDirectory)
        applyEngineBackends()
        return true
    }

    public func modelsReport() -> [String: Any] {
        ModelStore.report(dataDirectory: dataDirectory, selection: modelSelection, memoryBytes: memoryBytes)
    }

    private func stageReady(_ stage: ModelStage) -> Bool {
        guard let option = modelSelection.option(for: stage) else { return false }
        if option.runner == .kokoro { return KokoroVoice.ready(dataDirectory) }
        return ModelStore.isReady(option, dataDirectory: dataDirectory)
    }

    public func start() throws -> Int {
        let port = try server.start(port: settings.box.httpPort)
        httpPort = port
        return port
    }

    public func stop() {
        engine.stop()
        server.stop()
    }

    // MARK: HTTP

    func handle(_ request: HTTPRequest) -> HTTPResult {
        lock.lock()
        defer { lock.unlock() }
        let path = request.path
        if request.method == "GET", Self.captive.contains(path) {
            return HTTPResult(status: 302, headers: ["Location": "/"], body: Data())
        }
        switch (request.method, path) {
        case ("GET", "/healthz"):
            return .text(200, "ok")
        case ("GET", "/"):
            return file(webRoot.appendingPathComponent("listener/index.html"), type: "text/html; charset=utf-8")
        case ("GET", "/console"):
            if let denied = localOnly(request) { return denied }
            return file(webRoot.appendingPathComponent("console/index.html"), type: "text/html; charset=utf-8")
        case ("GET", "/pulpit"):
            if let denied = localOnly(request) { return denied }
            return file(webRoot.appendingPathComponent("pulpit/index.html"), type: "text/html; charset=utf-8")
        case ("GET", "/setup"):
            return file(webRoot.appendingPathComponent("setup/index.html"), type: "text/html; charset=utf-8")
        case ("GET", "/setup/ca.crt"):
            guard let der = tls.der else { return .error(404, "HTTPS is turned off on this box") }
            return HTTPResult(status: 200, headers: [
                "Content-Type": "application/x-x509-ca-cert",
                "Content-Disposition": "attachment; filename=\"PentecostBox-CA.crt\"",
            ], body: der)
        case ("GET", "/setup/ca.pem"):
            guard let pem = tls.pem else { return .error(404, "HTTPS is turned off on this box") }
            return HTTPResult(status: 200, headers: [
                "Content-Type": "application/x-pem-file",
                "Content-Disposition": "attachment; filename=\"PentecostBox-CA.pem\"",
            ], body: pem)
        case ("GET", "/api/public/info"):
            return .json(200, publicInfo())
        case ("GET", "/api/public/setup"):
            return .json(200, publicSetup(host: request.headers["host"] ?? "127.0.0.1"))
        case ("GET", "/api/qr/text.svg"):
            let data = request.query["data"] ?? ""
            if !data.hasPrefix("http://") && !data.hasPrefix("https://") {
                return .error(400, "only http(s) links")
            }
            return .text(200, QRCode.svg(data, dark: "#0d1320", light: "#ffffff"), type: "image/svg+xml")
        case ("GET", "/api/qr/wifi.svg"):
            qrViewed = true
            let ssid = settings.box.mode == "field" ? settings.privacy.neutralSSID : settings.net.ssid
            return .text(200, QRCode.svg(QRCode.wifiPayload(ssid: ssid, password: settings.net.wifiPassword)), type: "image/svg+xml")
        case ("GET", "/api/qr/listen.svg"):
            qrViewed = true
            return .text(200, QRCode.svg(publicURL()), type: "image/svg+xml")
        case ("GET", "/api/auth/state"):
            if let denied = localOnly(request) { return denied }
            return .json(200, ["initialized": pinIsSet, "signed_in": tokenValid(token(from: request))])
        case ("POST", "/api/auth/setup"):
            if let denied = localOnly(request) { return denied }
            return authSetup(request)
        case ("POST", "/api/auth/login"):
            if let denied = localOnly(request) { return denied }
            return authLogin(request)
        default:
            break
        }
        if path.hasPrefix("/static/") {
            let rel = String(path.dropFirst("/static/".count))
            if rel.contains("..") { return .error(404, "not found") }
            return file(webRoot.appendingPathComponent(rel), type: Self.mime(rel))
        }
        if path.hasPrefix("/audio/") && path.hasSuffix(".mp3") {
            return .error(503, "Pocket MP3 audio is not generated by the native engine. Use Listen for live audio.")
        }
        if let denied = requireAuth(request) { return denied }
        return authorized(request)
    }

    func serveWebSocket(request: HTTPRequest, client: ClientSocket) {
        let key = request.headers["sec-websocket-key"] ?? ""
        let accept = Data(Digest.sha1(Data((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").utf8))).base64EncodedString()
        if request.path == "/ws/console" || request.path == "/ws/pulpit" {
            let tok = request.query["token"] ?? token(from: request) ?? ""
            lock.lock()
            let ok = tokenValid(tok)
            let lan = settings.box.consoleLan
            lock.unlock()
            if !ok || (!lan && !Self.isLoopback(request.clientIP)) {
                let denied = HTTPResult.text(401, "Sign in with the admin PIN")
                client.sendAll(HTTPServer.encode(denied))
                return
            }
        }
        let headers = [
            "Upgrade": "websocket",
            "Connection": "Upgrade",
            "Sec-WebSocket-Accept": accept,
        ]
        let switching = HTTPResult(status: 101, headers: headers, body: Data())
        client.sendAll(HTTPServer.encode(switching))
        if request.path == "/ws/listen" {
            serveListener(request: request, client: client)
        } else if request.path == "/ws/console" {
            serveConsole(client: client)
        } else if request.path == "/ws/pulpit" {
            servePulpit(client: client)
        }
        _ = headers
    }

    // MARK: authorized routes

    private func authorized(_ request: HTTPRequest) -> HTTPResult {
        let path = request.path
        switch (request.method, path) {
        case ("POST", "/api/auth/logout"):
            tokens.removeAll()
            var result = HTTPResult.json(200, ["ok": true])
            result.headers["Set-Cookie"] = "pbox=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
            return result
        case ("GET", "/api/models"):
            return .json(200, modelsReport())
        case ("GET", "/api/status"):
            return .json(200, statusBody())
        case ("GET", "/api/languages"):
            return .json(200, languagesBody())
        case ("POST", "/api/settings"):
            return settingsPatch(request)
        case ("POST", "/api/session/start"):
            return sessionStart(request)
        case ("POST", "/api/session/stop"):
            engine.stop()
            hubState = "stopped"
            finishSession()
            return .json(200, ["state": "stopped"])
        case ("POST", "/api/session/test"):
            return sessionTest()
        case ("GET", "/api/audio/devices"):
            return .json(200, ["devices": audioDevices(), "current": settings.audio.input])
        case ("GET", "/api/hardware"):
            return .json(200, hardwareBody())
        case ("POST", "/api/notice"):
            return sendNotice(request)
        case ("POST", "/api/notes"):
            let body = jsonBody(request)
            let text = String((body["text"] as? String ?? "").prefix(100_000))
            return .json(200, ["planned_verses": [] as [String], "count": 0, "stored": text.count])
        case ("GET", "/api/bibles"):
            return .json(200, ["bibles": [] as [Any], "chosen": [:] as [String: String]])
        case ("GET", "/api/sessions"):
            var listed = sessions.map { $0.summary }
            if let current = session { listed.append(current.summary) }
            return .json(200, ["sessions": listed])
        case ("GET", "/api/forge/tips"):
            return .json(200, ["tips": [] as [Any], "setup": checklist(), "tools": [] as [Any]])
        case ("POST", "/api/forge/ask"):
            return forgeAsk(request)
        case ("POST", "/api/forge/action"):
            return .error(404, "That helper action is not in the native engine.")
        case ("POST", "/api/library/ask"):
            return .json(200, ["answer": "The theology library is not installed in the native engine.", "quotes": [] as [Any]])
        case ("GET", "/api/library/search"):
            return .json(200, ["quotes": [] as [Any]])
        case ("POST", "/api/conversation/start"):
            return .error(409, "Two-person whisper mode is not in the native engine yet.")
        case ("POST", "/api/conversation/stop"):
            return .json(200, ["state": "stopped"])
        case ("POST", "/api/conversation/mute"):
            return .json(200, ["ok": true])
        case ("GET", "/api/voice-match"):
            return .json(200, ["enabled": false, "has_clip": false, "seconds": 0, "consent": false])
        case ("POST", "/api/voice-match"):
            return .error(400, "Copying the preacher's voice is not in this build. Chatterbox has no native runner for its Python weights.")
        case ("POST", "/api/radio/off"):
            return .json(200, ["done": ["The native app does not turn off the Mac's radios."]])
        case ("POST", "/api/wipe"):
            return wipe(request)
        default:
            break
        }
        if request.method == "POST", path.hasPrefix("/api/languages/") {
            let code = String(path.dropFirst("/api/languages/".count))
            return addLanguage(code)
        }
        if request.method == "DELETE", path.hasPrefix("/api/languages/") {
            let code = String(path.dropFirst("/api/languages/".count))
            return removeLanguage(code)
        }
        if request.method == "GET", path.hasPrefix("/api/glossary/") {
            let lang = String(path.dropFirst("/api/glossary/".count))
            let g = Glossary.load(lang: lang, dataDirectory: dataDirectory, builtinDirectory: builtinGlossary)
            return .json(200, ["lang": lang, "terms": g.terms])
        }
        if request.method == "POST", path.hasPrefix("/api/glossary/") {
            let lang = String(path.dropFirst("/api/glossary/".count))
            let body = jsonBody(request)
            let raw = body["terms"] as? [String: Any] ?? [:]
            var terms: [String: [String]] = [:]
            for (k, v) in raw {
                if let list = v as? [String] { terms[k] = list }
                else if let one = v as? String { terms[k] = [one] }
            }
            try? Glossary.saveChurch(lang: lang, dataDirectory: dataDirectory, terms: terms)
            return .json(200, ["ok": true, "count": terms.count])
        }
        if request.method == "GET", path.hasPrefix("/api/sessions/") {
            let sid = String(path.dropFirst("/api/sessions/".count)).components(separatedBy: "/").first ?? ""
            guard let found = ([session].compactMap { $0 } + sessions).first(where: { $0.id == sid }) else {
                return .error(404, "no such session")
            }
            return .json(200, found.detail)
        }
        if request.method == "DELETE", path.hasPrefix("/api/sessions/") {
            let sid = String(path.dropFirst("/api/sessions/".count))
            sessions.removeAll { $0.id == sid }
            return .json(200, ["deleted": true])
        }
        if request.method == "POST", path.contains("/pack") {
            return sermonPack(request)
        }
        return .error(404, "not found")
    }

    // MARK: pieces

    private func publicInfo() -> [String: Any] {
        let enabled = settings.languages.enabled
        let src = engine.running ? engine.srcLang : (settings.box.sourceLanguage == "auto" ? "" : settings.box.sourceLanguage)
        var codes = enabled
        if !src.isEmpty && !enabled.contains(where: { LanguageCatalog.sameLanguage(src, $0) }) {
            codes.insert(src, at: 0)
        }
        let langs: [[String: Any]] = codes.compactMap { code in
            guard let lang = LanguageCatalog.get(code) else { return nil }
            let same = !src.isEmpty && LanguageCatalog.sameLanguage(src, code)
            return [
                "code": code, "name": lang.name, "native": lang.native, "rtl": lang.rtl,
                "audio": !same && engine.speaker.supports(code), "tier": lang.tier, "original": same,
            ]
        }
        let name = settings.box.mode == "field" ? settings.privacy.neutralSSID : settings.box.name
        return [
            "name": name, "mode": settings.box.mode, "state": hubState, "languages": langs,
            "no_trace": settings.privacy.noTraceListener || settings.box.mode == "field",
            "version": Self.version, "ui_language": settings.box.uiLanguage,
        ]
    }

    private func statusBody() -> [String: Any] {
        let current: String
        if engine.running {
            current = engine.srcLang
        } else if settings.box.sourceLanguage == "auto" {
            current = ""
        } else {
            current = settings.box.sourceLanguage
        }
        var listenerCounts: [String: [String: Int]] = [:]
        for slot in listeners {
            var row = listenerCounts[slot.lang] ?? ["total": 0, "audio": 0]
            row["total", default: 0] += 1
            if slot.audio { row["audio", default: 0] += 1 }
            listenerCounts[slot.lang] = row
        }
        let speechReady = stageReady(.speech)
        let translatorReady = stageReady(.translation)
        return [
            "box": settings.box.name,
            "wizard_done": settings.box.wizardDone,
            "profile": settings.box.profile,
            "rig": settings.box.rig,
            "network_mode": settings.box.networkMode,
            "stages": ["speech": speechReady, "translator": translatorReady, "voice": stageReady(.voice), "assistant": stageReady(.assistant)],
            "models": modelSelection.dictionary,
            "engine_mode": settings.box.engine,
            "source": settings.audio.input,
            "configured_source": settings.audio.input,
            "preacher_language": ["mode": settings.box.sourceLanguage, "current": current],
            "pulpit": ["active": false, "sending": false, "muted": false],
            "https": httpsInfo(),
            "mode": settings.box.mode,
            "live": engine.running,
            "conversation": false,
            "engine": engine.stats(),
            "listeners": listenerCounts,
            "enabled": settings.languages.enabled,
            "servers_ready": speechReady && translatorReady,
            "url": publicURL(),
            "memory_only": settings.privacy.memoryOnly,
            "locked": !pinIsSet,
            "setup": checklist(),
            "agents": [] as [Any],
            "version": Self.version,
        ]
    }

    private func languagesBody() -> [String: Any] {
        var voices: [String: Bool] = [:]
        for lang in LanguageCatalog.all { voices[lang.code] = engine.speaker.supports(lang.code) }
        return [
            "enabled": settings.languages.enabled,
            "source": settings.box.sourceLanguage,
            "source_choices": LanguageCatalog.sourceChoices(),
            "source_now": engine.running ? engine.srcLang : "",
            "max_live": settings.languages.maxLive,
            "all": LanguageCatalog.publicList(),
            "voices": voices,
        ]
    }

    private func settingsPatch(_ request: HTTPRequest) -> HTTPResult {
        let body = jsonBody(request)
        let allowed: [String: Set<String>] = [
            "audio": ["input", "channel", "gain_db", "vad"],
            "privacy": ["memory_only", "keep_days", "no_trace_listener", "record_audio", "neutral_ssid"],
            "box": ["name", "wizard_done", "mode", "ui_language", "console_lan", "public_url", "source_language", "engine"],
            "net": ["ssid", "wifi_password"],
            "languages": ["bibles"],
        ]
        var patch: [String: Any] = [:]
        for (section, keys) in body {
            guard let allow = allowed[section], let dict = keys as? [String: Any] else {
                return .error(400, "cannot change \(section)")
            }
            for (key, value) in dict {
                if !allow.contains(key) { return .error(400, "cannot change \(section).\(key)") }
                var stored = value
                if section == "box" && key == "source_language" {
                    let code = String(describing: value)
                    if code != "auto" {
                        guard let lang = LanguageCatalog.get(code), !lang.asr.isEmpty else {
                            return .error(400, "cannot translate from \(code)")
                        }
                        stored = lang.code
                        settings.box.sourceLanguage = lang.code
                        engine.setSourceMode(lang.code)
                    } else {
                        settings.box.sourceLanguage = "auto"
                        engine.setSourceMode("auto")
                    }
                }
                var sectionPatch = patch[section] as? [String: Any] ?? [:]
                sectionPatch[key] = stored
                patch[section] = sectionPatch
            }
        }
        settings.apply(patch)
        if let boxPatch = patch["box"] as? [String: Any], let mode = boxPatch["engine"] as? String {
            let recommended = ModelCatalog.recommended(memoryBytes: memoryBytes)
            if mode == "apple" {
                modelSelection.useApple()
            } else if mode == "models" {
                modelSelection.speech = recommended.speech
                modelSelection.translation = recommended.translation
                modelSelection.voice = recommended.voice
            }
            try? modelSelection.save(dataDirectory: dataDirectory)
        }
        applyEngineBackends()
        try? settings.save(patch: patch, dataDirectory: dataDirectory)
        engine.enabled = settings.languages.enabled
        return .json(200, ["ok": true, "applied": patch, "note": "Audio changes apply at the next Start."])
    }

    private func addLanguage(_ code: String) -> HTTPResult {
        guard LanguageCatalog.get(code) != nil else { return .error(404, "unsupported language: \(code)") }
        if !settings.languages.enabled.contains(code) {
            settings.languages.enabled.append(code)
            try? settings.save(patch: ["languages": ["enabled": settings.languages.enabled]], dataDirectory: dataDirectory)
        }
        engine.enabled = settings.languages.enabled
        return .json(200, ["enabled": settings.languages.enabled])
    }

    private func removeLanguage(_ code: String) -> HTTPResult {
        settings.languages.enabled.removeAll { $0 == code }
        engine.enabled = settings.languages.enabled
        try? settings.save(patch: ["languages": ["enabled": settings.languages.enabled]], dataDirectory: dataDirectory)
        return .json(200, ["enabled": settings.languages.enabled])
    }

    private func sessionStart(_ request: HTTPRequest) -> HTTPResult {
        if engine.running { return .json(200, ["state": "live"]) }
        let body = jsonBody(request)
        if let source = body["source"] as? String, !source.isEmpty {
            settings.audio.input = source
        }
        engine.enabled = settings.languages.enabled
        engine.start()
        hubState = "live"
        session = SessionRecord(id: "s\(Int(Date().timeIntervalSince1970))", title: "", started: Date().timeIntervalSince1970)
        return .json(200, ["state": "live", "langs": settings.languages.enabled])
    }

    private func sessionTest() -> HTTPResult {
        testDone = true
        audioChecked = true
        if let meter = audioMeter {
            let reading = meter.measure(seconds: 3)
            if let error = reading.error { return .json(200, ["ok": false, "error": error]) }
            return .json(200, [
                "ok": true,
                "avg_db": (reading.averageDB * 10).rounded() / 10,
                "peak_db": (reading.peakDB * 10).rounded() / 10,
                "verdict": AudioLevel.verdict(peakDB: reading.peakDB),
            ])
        }
        return .json(200, ["ok": false, "error": "No microphone meter is connected."])
    }

    private func assistantIsOnDisk() -> Bool {
        guard let model = modelSelection.option(for: .assistant), model.runner == .llamaServer else { return false }
        return ModelStore.status(model, dataDirectory: dataDirectory) == .installed
    }

    private func forgeAsk(_ request: HTTPRequest) -> HTTPResult {
        let q = (jsonBody(request)["q"] as? String) ?? ""
        if assistantIsOnDisk(), let reply = AssistantClient.ask(q) {
            return .json(200, [
                "reply": reply,
                "actions": [] as [Any], "facts": [:] as [String: String], "sources": [] as [String], "used_model": true,
            ])
        }
        return .json(200, [
            "reply": "The Qwen assistant file is not on this Mac yet. Download models from the menu. Question noted: \(q.prefix(180))",
            "actions": [] as [Any], "facts": [:] as [String: String], "sources": [] as [String], "used_model": false,
        ])
    }

    private func sermonPack(_ request: HTTPRequest) -> HTTPResult {
        if assistantIsOnDisk(), let reply = AssistantClient.ask("Write a short sermon pack from the notes the operator saved.") {
            return .json(200, ["ok": true, "pack": reply, "used_model": true])
        }
        return .error(503, "The sermon pack needs the Qwen model. Download models from the menu, then try again.")
    }

    private func sendNotice(_ request: HTTPRequest) -> HTTPResult {
        let text = String(((jsonBody(request)["text"] as? String) ?? "").prefix(500))
        notice = text.isEmpty ? nil : text
        var per: [String: String] = [:]
        let src = engine.running && !engine.srcLang.isEmpty ? engine.srcLang : (settings.box.sourceLanguage == "auto" ? "en" : settings.box.sourceLanguage)
        let sourceTG = LanguageCatalog.get(src)?.tg ?? "en"
        for code in settings.languages.enabled {
            if LanguageCatalog.sameLanguage(src, code) {
                per[code] = text
            } else if let target = LanguageCatalog.get(code) {
                per[code] = text.isEmpty ? "" : engine.translator.translate(text, from: sourceTG, to: target.tg)
            }
        }
        broadcastAll(jsonText(["type": "notice", "text": text]))
        return .json(200, ["ok": true, "per_lang": per])
    }

    private func checklist() -> [[String: Any]] {
        let steps: [(String, String, Bool)] = [
            ("pin", "Set your admin PIN", pinIsSet),
            ("models", "Speech and translation ready on this Mac", stageReady(.speech) && stageReady(.translation)),
            ("audio", "Choose the audio input and check the level", audioChecked),
            ("langs", "Pick listener languages", !settings.languages.enabled.isEmpty),
            ("bibles", "Bibles installed for Scripture cards", false),
            ("wifi", "Wi-Fi ready and QR card printed", qrViewed),
            ("test", "Run a 1-minute test", testDone),
        ]
        return steps.map { ["id": $0.0, "label": $0.1, "done": $0.2] }
    }

    private func hardwareBody() -> [String: Any] {
        let ram = Int(ProcessInfo.processInfo.physicalMemory / (1024 * 1024))
        let arch = Self.machineArch()
        let os = "\(ProcessInfo.processInfo.operatingSystemVersionString)"
        let freeGB = Self.freeDiskGB(dataDirectory)
        return [
            "report": [
                "os": os, "arch": arch, "ram_mb": ram, "gpus": [] as [Any],
                "jetson": "", "disk_free_gb": freeGB, "warnings": [] as [String],
            ],
            "estimate": [
                "languages_low": 2,
                "languages_high": min(8, settings.languages.enabled.count),
                "note": "Native Apple translation on this Mac. Not a measured languages-at-once number.",
            ],
        ]
    }

    private func httpsInfo() -> [String: Any] {
        if !settings.box.https || settings.box.httpsPort == 0 { return ["enabled": false] }
        var info: [String: Any] = ["enabled": true, "port": settings.box.httpsPort, "lan": true]
        if !tls.fingerprint.isEmpty { info["fingerprint"] = tls.fingerprint }
        if tls.pem == nil { info["error"] = "A local certificate was not created. The pulpit phone page needs HTTPS." }
        return info
    }

    private func publicSetup(host headerHost: String) -> [String: Any] {
        var host = headerHost.split(separator: ":").first.map(String.init) ?? "127.0.0.1"
        if host == "localhost" { host = "127.0.0.1" }
        var out: [String: Any] = [
            "https": httpsInfo(),
            "http_url": "http://\(host):\(httpPort == 0 ? settings.box.httpPort : httpPort)/",
            "hostname": settings.box.hostname,
            "network_mode": settings.box.networkMode,
        ]
        if settings.box.https {
            out["https_url"] = "https://\(host):\(settings.box.httpsPort)/"
            out["pulpit_url"] = "https://\(host):\(settings.box.httpsPort)/pulpit"
            out["ca_url"] = "http://\(host):\(httpPort == 0 ? settings.box.httpPort : httpPort)/setup/ca.crt"
        }
        return out
    }

    private func publicURL() -> String {
        if !settings.box.publicURL.isEmpty { return settings.box.publicURL }
        let port = httpPort == 0 ? settings.box.httpPort : httpPort
        return port == 80 ? "http://127.0.0.1/" : "http://127.0.0.1:\(port)/"
    }

    private func wipe(_ request: HTTPRequest) -> HTTPResult {
        let body = jsonBody(request)
        if let limited = rateLimit(request.clientIP) { return limited }
        let pin = String(body["pin"] as? String ?? "")
        if !checkPIN(pin) {
            failures[request.clientIP, default: []].append(Date().timeIntervalSince1970)
            return .error(401, "Wrong PIN")
        }
        if (body["confirm"] as? String) != "WIPE" { return .error(400, "Type WIPE to confirm") }
        engine.stop()
        sessions.removeAll()
        session = nil
        tokens.removeAll()
        let vault = dataDirectory.appendingPathComponent("native-vault.json")
        try? FileManager.default.removeItem(at: vault)
        return .json(200, ["ok": true, "done": ["PIN removed", "saved services removed"]])
    }

    // MARK: auth

    private var pinIsSet: Bool {
        FileManager.default.fileExists(atPath: dataDirectory.appendingPathComponent("native-vault.json").path)
    }

    private func authSetup(_ request: HTTPRequest) -> HTTPResult {
        if pinIsSet { return .error(409, "A PIN is already set") }
        let pin = (jsonBody(request)["pin"] as? String) ?? ""
        if pin.count < 6 || pin.contains(where: { !$0.isNumber }) {
            return .error(400, "Use a PIN of at least 6 digits (8+ in the field)")
        }
        let salt = Digest.randomBytes(16)
        let hash = Digest.pbkdf2SHA256(password: pin, salt: salt, iterations: 20_000)
        let meta: [String: Any] = ["v": 1, "iters": 20000, "salt": salt.base64EncodedString(), "hash": hash.base64EncodedString()]
        if let data = try? JSONSerialization.data(withJSONObject: meta, options: [.prettyPrinted]) {
            try? data.write(to: dataDirectory.appendingPathComponent("native-vault.json"), options: .atomic)
        }
        return issue(token: newToken())
    }

    private func authLogin(_ request: HTTPRequest) -> HTTPResult {
        if let limited = rateLimit(request.clientIP) { return limited }
        let pin = (jsonBody(request)["pin"] as? String) ?? ""
        if !checkPIN(pin) {
            failures[request.clientIP, default: []].append(Date().timeIntervalSince1970)
            return .error(401, "Wrong PIN")
        }
        return issue(token: newToken())
    }

    private func checkPIN(_ pin: String) -> Bool {
        let url = dataDirectory.appendingPathComponent("native-vault.json")
        guard let data = try? Data(contentsOf: url),
              let meta = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let saltB64 = meta["salt"] as? String, let salt = Data(base64Encoded: saltB64),
              let hashB64 = meta["hash"] as? String, let expected = Data(base64Encoded: hashB64),
              let iters = meta["iters"] as? Int else { return false }
        let got = Digest.pbkdf2SHA256(password: pin, salt: salt, iterations: iters)
        if got.count != expected.count { return false }
        var diff: UInt8 = 0
        for i in 0..<got.count { diff |= got[i] ^ expected[i] }
        return diff == 0
    }

    private func newToken() -> String {
        Digest.randomBytes(32).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    private func issue(token: String) -> HTTPResult {
        tokens[token] = Date().timeIntervalSince1970 + 12 * 3600
        var result = HTTPResult.json(200, ["ok": true, "token": token])
        result.headers["Set-Cookie"] = "pbox=\(token); HttpOnly; SameSite=Strict; Path=/; Max-Age=\(12 * 3600)"
        return result
    }

    private func token(from request: HTTPRequest) -> String? {
        if let header = request.headers["authorization"] {
            let value = header.replacingOccurrences(of: "Bearer ", with: "").trimmingCharacters(in: .whitespaces)
            if !value.isEmpty { return value }
        }
        if let cookie = request.headers["cookie"] {
            for part in cookie.split(separator: ";") {
                let bits = part.split(separator: "=", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
                if bits.count == 2 && bits[0] == "pbox" { return bits[1] }
            }
        }
        return nil
    }

    private func tokenValid(_ token: String?) -> Bool {
        guard let token, let exp = tokens[token] else { return false }
        if exp < Date().timeIntervalSince1970 {
            tokens.removeValue(forKey: token)
            return false
        }
        return true
    }

    private func requireAuth(_ request: HTTPRequest) -> HTTPResult? {
        if let denied = localOnly(request) { return denied }
        if !tokenValid(token(from: request)) { return .error(401, "Sign in with the admin PIN") }
        return nil
    }

    private func localOnly(_ request: HTTPRequest) -> HTTPResult? {
        if settings.box.consoleLan { return nil }
        if Self.isLoopback(request.clientIP) { return nil }
        return .error(403, "The console is set to open only on the box's own screen.")
    }

    private func rateLimit(_ ip: String) -> HTTPResult? {
        let now = Date().timeIntervalSince1970
        let recent = (failures[ip] ?? []).filter { now - $0 < 300 }
        failures[ip] = recent
        if recent.count >= 5 { return .error(429, "Too many wrong PINs. Wait 5 minutes.") }
        return nil
    }

    // MARK: websockets

    private func serveListener(request: HTTPRequest, client: ClientSocket) {
        var lang = request.query["lang"] ?? "es"
        var audio = (Int(request.query["audio"] ?? "0") ?? 0) != 0
        let slot = ListenerSlot(lang: lang, audio: audio, client: client)
        lock.lock()
        listeners.append(slot)
        let hello = jsonText([
            "type": "hello", "state": hubState, "notice": notice ?? "",
            "recent": Array(recentCaptions[lang]?.suffix(3) ?? []),
        ])
        lock.unlock()
        client.sendWebSocket(opcode: 1, payload: Data(hello.utf8))
        while let frame = client.readWebSocketFrame() {
            if frame.opcode == 8 { break }
            if frame.opcode == 9 {
                client.sendWebSocket(opcode: 10, payload: frame.payload)
                continue
            }
            guard frame.opcode == 1, let obj = try? JSONSerialization.jsonObject(with: frame.payload) as? [String: Any] else { continue }
            let type = obj["type"] as? String ?? ""
            lock.lock()
            if type == "set" {
                if let next = obj["lang"] as? String { lang = String(next.prefix(16)); slot.lang = lang }
                if let on = obj["audio"] as? Bool { audio = on; slot.audio = on }
            } else if type == "ping" {
                let pong = jsonText(["type": "pong", "t": obj["t"] as Any])
                client.sendWebSocket(opcode: 1, payload: Data(pong.utf8))
            }
            lock.unlock()
        }
        lock.lock()
        listeners.removeAll { $0 === slot }
        lock.unlock()
    }

    private func serveConsole(client: ClientSocket) {
        lock.lock()
        let backlog = engine.events.suffix(50)
        lock.unlock()
        for event in backlog where (event["type"] as? String) != "audio.tts" {
            client.sendWebSocket(opcode: 1, payload: Data(jsonText(event).utf8))
        }
        let slot = ListenerSlot(lang: "*", audio: false, client: client)
        slot.console = true
        lock.lock()
        listeners.append(slot)
        lock.unlock()
        while let frame = client.readWebSocketFrame() {
            if frame.opcode == 8 { break }
            if frame.opcode == 9 { client.sendWebSocket(opcode: 10, payload: frame.payload) }
        }
        lock.lock()
        listeners.removeAll { $0 === slot }
        lock.unlock()
    }

    private func servePulpit(client: ClientSocket) {
        let hello = jsonText(["type": "status", "active": false, "muted": false, "live": engine.running, "level_db": -120.0])
        client.sendWebSocket(opcode: 1, payload: Data(hello.utf8))
        while let frame = client.readWebSocketFrame() {
            if frame.opcode == 8 { break }
            if frame.opcode == 9 { client.sendWebSocket(opcode: 10, payload: frame.payload) }
        }
    }

    private func rememberCaption(lang: String, text: String, sid: Int) {
        lock.lock()
        var list = recentCaptions[lang] ?? []
        list.append(["type": "caption", "lang": lang, "sid": sid, "text": text])
        if list.count > 10 { list.removeFirst(list.count - 10) }
        recentCaptions[lang] = list
        session?.transcript.append(["lang": lang, "text": text, "sid": sid])
        let message = jsonText(["type": "caption", "lang": lang, "sid": sid, "text": text, "flags": [] as [String]])
        let targets = listeners.filter { $0.lang == lang || $0.console }
        lock.unlock()
        let payload = Data(message.utf8)
        for slot in targets {
            slot.client.sendWebSocket(opcode: 1, payload: payload)
        }
    }

    private func forward(_ event: [String: Any]) {
        let type = event["type"] as? String ?? ""
        if type == "audio.tts" || type == "caption" { return }
        if type == "session.state" {
            hubState = event["state"] as? String ?? hubState
        }
        if type == "sentence" {
            session?.transcript.append([
                "text": event["text"] as Any, "lang": event["lang"] as Any,
            ])
        }
        let payload = Data(jsonText(event).utf8)
        lock.lock()
        let consoles = listeners.filter { $0.console }
        let stateTargets = type == "session.state" || type == "notice" ? listeners : []
        lock.unlock()
        for slot in consoles {
            slot.client.sendWebSocket(opcode: 1, payload: payload)
        }
        if type == "session.state" {
            let note = jsonText(["type": "state", "state": hubState])
            for slot in stateTargets where !slot.console {
                slot.client.sendWebSocket(opcode: 1, payload: Data(note.utf8))
            }
        }
    }

    private func broadcastAll(_ text: String) {
        let payload = Data(text.utf8)
        for slot in listeners {
            slot.client.sendWebSocket(opcode: 1, payload: payload)
        }
    }

    private func finishSession() {
        guard var current = session else { return }
        current.langs = Array(Set(current.transcript.compactMap { $0["lang"] as? String }))
        if !settings.privacy.memoryOnly {
            let url = dataDirectory.appendingPathComponent("sessions").appendingPathComponent("\(current.id).json")
            try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            if let data = try? JSONSerialization.data(withJSONObject: current.detail, options: [.prettyPrinted]) {
                try? data.write(to: url)
            }
        }
        sessions.append(current)
        session = nil
    }

    // MARK: files

    private func file(_ url: URL, type: String) -> HTTPResult {
        let root = webRoot.standardizedFileURL.path
        let path = url.standardizedFileURL.path
        if !path.hasPrefix(root) { return .error(404, "not found") }
        guard let data = try? Data(contentsOf: url) else { return .error(404, "not found") }
        return HTTPResult(status: 200, headers: ["Content-Type": type], body: data)
    }

    private func jsonBody(_ request: HTTPRequest) -> [String: Any] {
        (try? JSONSerialization.jsonObject(with: request.body) as? [String: Any]) ?? [:]
    }

    private func jsonText(_ object: [String: Any]) -> String {
        guard let data = try? JSONSerialization.data(withJSONObject: object, options: []) else { return "{}" }
        return String(data: data, encoding: .utf8) ?? "{}"
    }

    private static func mime(_ path: String) -> String {
        if path.hasSuffix(".html") { return "text/html; charset=utf-8" }
        if path.hasSuffix(".css") { return "text/css; charset=utf-8" }
        if path.hasSuffix(".js") { return "text/javascript; charset=utf-8" }
        if path.hasSuffix(".svg") { return "image/svg+xml" }
        if path.hasSuffix(".json") { return "application/json; charset=utf-8" }
        if path.hasSuffix(".woff2") { return "font/woff2" }
        if path.hasSuffix(".woff") { return "font/woff" }
        return "application/octet-stream"
    }

    private static func isLoopback(_ ip: String) -> Bool {
        ip == "127.0.0.1" || ip == "::1" || ip == "0:0:0:0:0:0:0:1"
    }

    private static func freeDiskGB(_ url: URL) -> Int {
        #if canImport(Darwin)
        var stats = statfs()
        if statfs(url.path, &stats) == 0 {
            return Int(UInt64(stats.f_bavail) * UInt64(stats.f_bsize) / (1024 * 1024 * 1024))
        }
        #elseif canImport(Glibc)
        var stats = statvfs()
        if statvfs(url.path, &stats) == 0 {
            return Int(UInt64(stats.f_bavail) * UInt64(stats.f_frsize) / (1024 * 1024 * 1024))
        }
        #endif
        return 0
    }

    private static func machineArch() -> String {
        #if arch(arm64)
        return "arm64"
        #elseif arch(x86_64)
        return "x86_64"
        #else
        return "unknown"
        #endif
    }

    private static let captive: Set<String> = [
        "/generate_204", "/gen_204", "/hotspot-detect.html", "/library/test/success.html",
        "/ncsi.txt", "/connecttest.txt", "/redirect", "/canonical.html", "/success.txt",
    ]
}

private final class ListenerSlot {
    var lang: String
    var audio: Bool
    var console = false
    let client: ClientSocket
    init(lang: String, audio: Bool, client: ClientSocket) {
        self.lang = lang
        self.audio = audio
        self.client = client
    }
}

private struct SessionRecord {
    var id: String
    var title: String
    var started: TimeInterval
    var transcript: [[String: Any]] = []
    var langs: [String] = []

    var summary: [String: Any] {
        [
            "id": id, "title": title, "started": started, "sentences": transcript.count,
            "langs": langs, "locked": false,
        ]
    }

    var detail: [String: Any] {
        [
            "id": id, "title": title, "started": started, "transcript": transcript,
            "langs": langs, "sentences": transcript.count,
        ]
    }
}

/// Local certificate files for the pulpit phone page. Nil pieces mean HTTPS files are not ready.
struct TLSMaterial {
    var pem: Data?
    var der: Data?
    var fingerprint: String

    static let none = TLSMaterial(pem: nil, der: nil, fingerprint: "")

    static func ensure(directory: URL, hostname: String) -> TLSMaterial {
        let pemURL = directory.appendingPathComponent("ca.pem")
        let derURL = directory.appendingPathComponent("ca.crt")
        if let pem = try? Data(contentsOf: pemURL), let der = try? Data(contentsOf: derURL) {
            return TLSMaterial(pem: pem, der: der, fingerprint: fingerprint(ofDER: der))
        }
        guard create(directory: directory, hostname: hostname) else { return .none }
        guard let pem = try? Data(contentsOf: pemURL), let der = try? Data(contentsOf: derURL) else { return .none }
        return TLSMaterial(pem: pem, der: der, fingerprint: fingerprint(ofDER: der))
    }

    private static func create(directory: URL, hostname: String) -> Bool {
        let fm = FileManager.default
        guard (try? fm.createDirectory(at: directory, withIntermediateDirectories: true)) != nil else { return false }
        let conf = directory.appendingPathComponent("san.cnf")
        let config = """
        [req]
        distinguished_name=req_distinguished_name
        x509_extensions=v3_ca
        prompt=no
        [req_distinguished_name]
        CN=Pentecost Box Local CA
        [v3_ca]
        basicConstraints=critical,CA:true
        keyUsage=critical,keyCertSign,cRLSign
        subjectAltName=DNS:\(hostname),DNS:localhost,IP:127.0.0.1
        """
        do {
            try config.write(to: conf, atomically: true, encoding: .utf8)
        } catch { return false }
        let key = directory.appendingPathComponent("ca.key")
        let pem = directory.appendingPathComponent("ca.pem")
        let der = directory.appendingPathComponent("ca.crt")
        guard run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key.path,
                   "-out", pem.path, "-days", "825", "-config", conf.path]) else { return false }
        return run(["openssl", "x509", "-in", pem.path, "-outform", "DER", "-out", der.path])
    }

    private static func run(_ args: [String]) -> Bool {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/openssl")
        if !FileManager.default.isExecutableFile(atPath: process.executableURL!.path) {
            process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
            process.arguments = args
        } else {
            process.arguments = Array(args.dropFirst())
        }
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
            process.waitUntilExit()
            return process.terminationStatus == 0
        } catch {
            return false
        }
    }

    private static func fingerprint(ofDER der: Data) -> String {
        let hex = Digest.hex(Digest.sha256(der)).uppercased()
        return stride(from: 0, to: hex.count, by: 2).map { i in
            let start = hex.index(hex.startIndex, offsetBy: i)
            let end = hex.index(start, offsetBy: 2)
            return String(hex[start..<end])
        }.joined(separator: ":")
    }
}
