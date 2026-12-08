import XCTest
@testable import PentecostEngine

final class ScriptedSpeech: SpeechRecognizing {
    var lines: [(String, String)]
    var index = 0
    var calls: [String] = []
    var textOnly = false
    private var lastID = Int.min
    private var lastLine: (String, String)?

    init(_ lines: [(String, String)]) { self.lines = lines }

    func transcribe(samples: [Float], whisperLanguage: String, segmentID: Int) -> Recognition {
        calls.append(whisperLanguage)
        let line: (String, String)
        if segmentID == lastID, let lastLine {
            line = lastLine
        } else {
            line = lines[min(index, max(0, lines.count - 1))]
            if index < lines.count { index += 1 }
            lastID = segmentID
            lastLine = line
        }
        let spoken = line.1
        let language = textOnly ? whisperLanguage : (whisperLanguage.isEmpty ? spoken : whisperLanguage)
        return Recognition(text: line.0, language: language, confidence: 0)
    }
}

final class EngineTests: XCTestCase {
    func testWhisperNamesMapWithBrazilFirst() {
        XCTAssertEqual(LanguageCatalog.fromASR("pt"), "pt-BR")
        XCTAssertEqual(LanguageCatalog.fromASR("Portuguese"), "pt-BR")
        XCTAssertEqual(LanguageCatalog.fromASR("es"), "es")
        XCTAssertEqual(LanguageCatalog.fromASR("Persian"), "fa")
        XCTAssertEqual(LanguageCatalog.fromASR("zh"), "zh-Hans")
        XCTAssertEqual(LanguageCatalog.fromASR("ko"), "ko")
        XCTAssertEqual(LanguageCatalog.fromASR("sw"), "sw")
        XCTAssertEqual(LanguageCatalog.fromASR(""), "")
        XCTAssertEqual(LanguageCatalog.fromASR("klingon"), "")
        XCTAssertTrue(LanguageCatalog.sameLanguage("es", "es-ES"))
        XCTAssertFalse(LanguageCatalog.sameLanguage("pt-BR", "es"))
        XCTAssertFalse(LanguageCatalog.sameLanguage("zh-Hans", "zh-Hant"))
    }

    func testMacProfileEnablesEnglishAndBrazilianPortugueseAndTheRest() {
        let settings = BoxSettings()
        XCTAssertEqual(settings.box.sourceLanguage, "auto")
        XCTAssertEqual(settings.box.profile, "mac-native")
        XCTAssertTrue(settings.languages.enabled.contains("en"))
        XCTAssertTrue(settings.languages.enabled.contains("pt-BR"))
        XCTAssertEqual(Set(settings.languages.enabled), Set(LanguageCatalog.listenerCodes))
        XCTAssertGreaterThanOrEqual(settings.languages.maxLive, settings.languages.enabled.count)
    }

    func testTrackerLocksThenNeedsTwoToSwitch() {
        let tracker = SourceTracker(mode: "auto")
        let first = tracker.decide(detectedRaw: "es", text: "Buenos días a todos", audioSeconds: 3, confidence: 0.9)
        XCTAssertTrue(first.switched)
        XCTAssertEqual(tracker.current, "es")
        let stray = tracker.decide(detectedRaw: "en", text: "Amen", audioSeconds: 1, confidence: 0.9)
        XCTAssertTrue(stray.retry)
        XCTAssertFalse(stray.switched)
        XCTAssertEqual(tracker.current, "es")
        XCTAssertFalse(tracker.decide(detectedRaw: "es", text: "Dios les bendiga", audioSeconds: 2, confidence: 0.9).switched)
        XCTAssertEqual(tracker.candidate, "")
        XCTAssertTrue(tracker.decide(detectedRaw: "en", text: "Good morning church", audioSeconds: 2, confidence: 0.9).retry)
        let done = tracker.decide(detectedRaw: "en", text: "Today we turn to Acts chapter two", audioSeconds: 2.5, confidence: 0.9)
        XCTAssertTrue(done.switched)
        XCTAssertEqual(done.previous, "es")
        XCTAssertEqual(tracker.current, "en")
    }

    func testLongPhraseSwitchesAndManualLockDoesNot() {
        let tracker = SourceTracker(mode: "auto")
        tracker.setMode("auto")
        _ = tracker.decide(detectedRaw: "pt", text: "Bom dia igreja hoje", audioSeconds: 3, confidence: 0.9)
        // Force the locked language the way the Python test does.
        let forced = SourceTracker(mode: "auto")
        forced.setMode("pt-BR")
        forced.setMode("auto")
        // The Python test sets current directly. Reproduce that by locking then clearing the mode.
        let open = SourceTracker(mode: "pt-BR")
        open.setMode("auto")
        // setMode("auto") keeps current. Seed it.
        let seeded = SourceTracker(mode: "auto")
        _ = seeded.decide(detectedRaw: "pt", text: "Bom dia a todos hoje", audioSeconds: 3, confidence: 0.9)
        XCTAssertEqual(seeded.current, "pt-BR")
        let korean = "오늘 우리는 사도행전 이장을 함께 읽겠습니다 하나님은 여러분을 사랑하십니다"
        let decision = seeded.decide(detectedRaw: "ko", text: korean, audioSeconds: 5.2, confidence: 0.9)
        XCTAssertTrue(decision.switched)
        XCTAssertEqual(seeded.current, "ko")
        let manual = SourceTracker(mode: "fa")
        let stay = manual.decide(detectedRaw: "en", text: "Hello everyone this is a long English sentence here", audioSeconds: 6, confidence: 0.9)
        XCTAssertFalse(stay.switched)
        XCTAssertEqual(manual.current, "fa")
    }

    func testSentencesSplitForEachScript() {
        let cases: [(String, String, Int)] = [
            ("zh-Hans", "各位弟兄姊妹早安。今天我们要一起读使徒行传。愿神祝福你们！", 3),
            ("ja", "皆さんおはようございます。今日は使徒行伝を読みます。", 2),
            ("fa", "سلام بر همه شما. آیا خدا شما را دوست دارد؟ بله او دوست دارد.", 3),
            ("ar", "السلام عليكم جميعا. هل الله يحبكم؟ نعم هو يحبكم.", 3),
            ("hi", "सभी को नमस्कार। आज हम प्रेरितों के काम खोलेंगे। परमेश्वर आप से प्रेम करता है।", 3),
            ("ko", "여러분 안녕하세요. 오늘은 사도행전을 읽겠습니다. 하나님은 여러분을 사랑하십니다.", 3),
            ("pt-BR", "Bom dia, igreja. Hoje abrimos a Palavra. Deus ama vocês.", 3),
        ]
        for (lang, text, n) in cases {
            var out: [String] = []
            let assembler = SentenceAssembler(lang: lang, minWords: 2) { out.append($0.text) }
            assembler.feed(text, confidence: 0.9)
            assembler.flush()
            let joined = out.joined().replacingOccurrences(of: " ", with: "")
            let original = text.replacingOccurrences(of: " ", with: "")
            XCTAssertEqual(out.count, n, lang)
            XCTAssertEqual(joined, original, lang)
        }
    }

    func testLongUnpunctuatedSpeechIsCut() {
        let samples = [
            ("th", "วันนี้เรามาอ่านพระคำของพระเจ้าด้วยกันพระองค์ทรงรักเราทุกคนและทรงอภัยบาปของเราทั้งหมดเพื่อให้เรามีชีวิตนิรันดร์ในพระองค์"),
            ("zh-Hans", String(repeating: "今天我们一起读神的话语神爱我们每一个人并且赦免我们所有的罪使我们在他里面得着永远的生命愿他的平安常与你们同在直到永远", count: 2)),
        ]
        for (lang, text) in samples {
            var out: [String] = []
            let assembler = SentenceAssembler(lang: lang) { out.append($0.text) }
            assembler.feed(text, confidence: 0.9)
            XCTAssertFalse(out.isEmpty, lang)
            assembler.flush()
            XCTAssertEqual(out.joined(), text, lang)
        }
    }

    func testSpanishPreacherReachesEnglishAndPortuguese() {
        let engine = make([
            ("Buenos días, iglesia. Hoy abrimos la Palabra.", "es"),
            ("Dios no se ha olvidado de ustedes.", "es"),
        ], enabled: ["en", "es", "pt-BR"])
        play(engine, count: 2)
        XCTAssertEqual(engine.srcLang, "es")
        XCTAssertTrue(engine.events.contains { ($0["type"] as? String) == "source.lang" && ($0["lang"] as? String) == "es" })
        XCTAssertEqual(captions(engine, "es").joined(separator: " "),
                       "Buenos días, iglesia. Hoy abrimos la Palabra. Dios no se ha olvidado de ustedes.")
        XCTAssertTrue(captions(engine, "en").allSatisfy { $0.hasPrefix("[en]") })
        XCTAssertGreaterThanOrEqual(captions(engine, "en").count, 2)
        XCTAssertTrue(captions(engine, "pt-BR").allSatisfy { $0.hasPrefix("[pt-BR]") })
    }

    func testSwitchMidstream() {
        let engine = make([
            ("Good morning church, welcome to the service today.", "en"),
            ("We are so glad that you are here with us.", "en"),
            ("Ahora el hermano invitado va a compartir la Palabra.", "es"),
            ("Dios les bendiga a todos ustedes hoy.", "es"),
            ("Obrigado irmãos, agora vamos orar juntos.", "pt"),
            ("Que Deus abençoe cada um de vocês.", "pt"),
        ], enabled: ["en", "es", "pt-BR"])
        play(engine, count: 6)
        var langs = engine.events.compactMap { event -> String? in
            (event["type"] as? String) == "source.lang" ? event["lang"] as? String : nil
        }
        langs = langs.enumerated().compactMap { index, lang in
            index == 0 || lang != langs[index - 1] ? lang : nil
        }
        XCTAssertEqual(langs, ["en", "es", "pt-BR"])
        XCTAssertEqual(engine.switches, 2)
        let sentences = engine.events.compactMap { event -> String? in
            (event["type"] as? String) == "sentence" ? event["lang"] as? String : nil
        }
        XCTAssertEqual(sentences, ["en", "en", "es", "es", "pt-BR", "pt-BR"])
        let es = captions(engine, "es").joined(separator: " | ")
        let pt = captions(engine, "pt-BR").joined(separator: " | ")
        XCTAssertTrue(es.contains("Dios les bendiga a todos ustedes hoy."))
        XCTAssertTrue(pt.contains("[pt-BR] Good morning church, welcome to the service today."))
        XCTAssertTrue(es.contains("[es-MX] Good morning church"))
    }

    func testStrayWordDoesNotFlip() {
        let speech = ScriptedSpeech([
            ("Dios es bueno con nosotros cada día de la semana.", "es"),
            ("Amen.", "en"),
            ("Y su misericordia permanece para siempre sobre su pueblo.", "es"),
        ])
        let engine = LiveEngine(mode: "auto", enabled: ["en"], speech: speech)
        engine.start()
        for _ in 0..<3 { engine.ingestScripted(audioSeconds: 3) }
        XCTAssertEqual(engine.srcLang, "es")
        XCTAssertEqual(engine.switches, 0)
        XCTAssertEqual(engine.retries, 1)
    }

    func testManualLockSendsWhisperCode() {
        let speech = ScriptedSpeech([("Hello", "en")])
        let engine = LiveEngine(mode: "sw", enabled: ["en"], speech: speech)
        engine.start()
        engine.ingestScripted(audioSeconds: 3)
        XCTAssertEqual(engine.srcLang, "sw")
        XCTAssertEqual(speech.calls, ["sw"])
        engine.setSourceMode("auto")
        XCTAssertTrue(engine.tracker.isAuto)
    }

    func testTextLanguageIDAndEngineNamesPortuguese() {
        let id = HeuristicLanguageID()
        XCTAssertEqual(id.identify("Dios no se ha olvidado de ustedes hoy").code, "es")
        XCTAssertEqual(id.identify("Deus não se esqueceu de vocês hoje").code, "pt")
        XCTAssertEqual(id.identify("God has not forgotten you today").code, "en")
        XCTAssertEqual(id.identify("خدا شما را فراموش نکرده است").code, "fa")
        XCTAssertEqual(id.identify("하나님은 오늘 여러분을 잊지 않으셨습니다").code, "ko")
        XCTAssertEqual(id.identify("Mungu hajakusahau leo ninyi nyote").code, "sw")
        XCTAssertEqual(id.identify("الله لم ينسكم اليوم").code, "ar")
        XCTAssertEqual(id.identify("神今天没有忘记你们").code, "zh")
        XCTAssertEqual(id.identify("Dieu ne vous a pas oublié aujourd'hui").code, "fr")
        XCTAssertEqual(id.identify("Amen.").code, "")

        let speech = ScriptedSpeech([("Bom dia, igreja. Hoje abrimos a Palavra de Deus.", "pt")])
        speech.textOnly = true
        let engine = LiveEngine(mode: "auto", enabled: ["en"], speech: speech, languageID: id)
        engine.start()
        engine.ingestScripted(audioSeconds: 3)
        XCTAssertEqual(engine.srcLang, "pt-BR")
        XCTAssertEqual(speech.calls.first, "")
    }

    func testEnergyVadEmitsAPhraseAfterSilence() {
        var finals = 0
        let segmenter = Segmenter { if $0.isFinal { finals += 1 } }
        let rate = AudioMath.sampleRate
        segmenter.feed([Float](repeating: 0, count: rate / 2))
        var tone = [Float]()
        for i in 0..<(rate / 2) {
            tone.append(sin(Float(i) * 0.3) * 0.6)
        }
        segmenter.feed(tone)
        segmenter.feed([Float](repeating: 0, count: rate))
        XCTAssertEqual(finals, 1)
    }

    func testSha256AndWebSocketAccept() {
        XCTAssertEqual(Digest.hex(Digest.sha256(Data("abc".utf8))),
                       "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        // Public WebSocket example from RFC 6455, not a credential.
        let key = "dGhlIHNhbXBsZSBub25jZQ==" // gitleaks:allow
        let magic = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        let accept = Data(Digest.sha1(Data((key + magic).utf8))).base64EncodedString()
        XCTAssertEqual(accept, "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
    }

    func testQRCodeEncodesALink() throws {
        let svg = QRCode.svg("http://127.0.0.1:8080/")
        try svg.write(to: URL(fileURLWithPath: "/tmp/pbox-qr.svg"), atomically: true, encoding: .utf8)
        XCTAssertTrue(svg.hasPrefix("<svg"))
        XCTAssertEqual(QRCode.wifiPayload(ssid: "PentecostBox", password: "secret"), "WIFI:T:WPA;S:PentecostBox;P:secret;;")
    }

    func testDefaultEngineIsTheLocalModels() {
        XCTAssertEqual(BoxSettings().box.engine, "models")
        XCTAssertTrue(MacModelStack.linkedGPLRuntimes.isEmpty)
        XCTAssertEqual(MacModelStack.requiredModels.map(\.id), [
            "whisper-large-v3-turbo-q5", "translategemma-4b-q4km", "qwen3-1.7b-q8",
        ])
        XCTAssertEqual(MacModelStack.requiredBytes, 574_041_195 + 2_489_909_760 + 1_834_426_016)
        XCTAssertEqual(MacModelStack.llamaRuntimeSHA256.count, 64)
        XCTAssertFalse(MacModelStack.runtimes.contains { $0.id == "piper" && $0.linkedIntoApp })
    }

    func testModelPathsStayInsideTheDataFolder() throws {
        let root = URL(fileURLWithPath: "/tmp/pbox-models-test")
        let whisper = try XCTUnwrap(MacModelStack.fileURL(dataDirectory: root, relativePath: MacModelStack.requiredModels[0].relativePath))
        XCTAssertTrue(whisper.path.hasPrefix(root.path))
        XCTAssertNil(MacModelStack.fileURL(dataDirectory: root, relativePath: "../outside.bin"))
        XCTAssertEqual(MacModelStack.missingModels(dataDirectory: root).count, 3)
    }

    func testHelperProgramsListenOnLoopbackOnly() {
        let launches = MacModelStack.launches(dataDirectory: URL(fileURLWithPath: "/tmp/pbox-data"))
        XCTAssertEqual(launches.map(\.name), ["speech", "translator", "assistant"])
        for launch in launches {
            XCTAssertTrue(launch.arguments.contains("127.0.0.1"))
            XCTAssertFalse(launch.arguments.contains("0.0.0.0"))
            XCTAssertTrue(launch.healthURL.hasPrefix("http://127.0.0.1:"))
        }
        XCTAssertTrue(launches[0].arguments.contains("/tmp/pbox-data/models/whisper/ggml-large-v3-turbo-q5_0.bin"))
        XCTAssertTrue(launches[1].arguments.contains("/tmp/pbox-data/models/mt/translategemma-4b-it.Q4_K_M.gguf"))
    }

    func testTranslateGemmaPromptMatchesTheServer() {
        let prompt = TranslateGemmaPrompt.render(text: "Amen.", source: "en", target: "pt-BR")
        XCTAssertTrue(prompt.hasPrefix("<start_of_turn>user\nYou are a professional English (en) to Portuguese (pt-BR) translator."))
        XCTAssertTrue(prompt.contains("Produce only the Portuguese translation"))
        XCTAssertTrue(prompt.hasSuffix("<end_of_turn>\n<start_of_turn>model\n"))
        XCTAssertEqual(TranslateGemmaPrompt.clean("Graças \"<end_of_turn>"), "Graças")
        let body = TranslateGemmaPrompt.completionBody(prompt: prompt, maxTokens: 32)
        XCTAssertEqual(body["temperature"] as? Double, 0.0)
        XCTAssertEqual(body["n_predict"] as? Int, 32)
        XCTAssertEqual(body["cache_prompt"] as? Bool, true)
    }

    func testWhisperFieldsAndWavHeader() {
        let fields = WhisperRequest.fields(language: "", prompt: "")
        XCTAssertEqual(fields["language"], "auto")
        XCTAssertEqual(fields["response_format"], "verbose_json")
        XCTAssertEqual(fields["temperature"], "0.0")
        let parsed = WhisperRequest.text(fromJSON: ["text": " Amen ", "language": "en"])
        XCTAssertEqual(parsed.text, "Amen")
        XCTAssertEqual(parsed.language, "en")
        let wav = AudioWAV.pcm16Mono(samples: [0, 1, -1], sampleRate: 16_000)
        XCTAssertEqual(wav.prefix(4), Data("RIFF".utf8))
        XCTAssertEqual(wav.count, 44 + 6)
    }

    func testAssistantRequestTurnsOffQwenThinking() {
        let body = AssistantRequest.body(question: "What is Acts 2?")
        let messages = body["messages"] as? [[String: String]]
        XCTAssertEqual(messages?.first?["content"], "Answer briefly for a church operator. /no_think")
        XCTAssertEqual(AssistantRequest.path, "/v1/chat/completions")
        XCTAssertEqual(AssistantRequest.stripThink("Hello <think>secret</think> church"), "Hello  church")
    }

    func testKokoroVoiceDoesNotKeepEspeak() throws {
        XCTAssertFalse(KokoroVoice.runtime.gpl)
        XCTAssertFalse(KokoroVoice.runtime.linkedIntoApp)
        XCTAssertTrue(MacModelStack.linkedGPLRuntimes.isEmpty)
        XCTAssertEqual(KokoroVoice.discardedArchiveEntries, ["espeak-ng-data"])
        XCTAssertFalse(KokoroVoice.keptModelFiles.contains("espeak-ng-data"))
        XCTAssertEqual(
            KokoroVoice.sha256Hex(Data("abc".utf8)),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        )
        let root = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("pbox-kokoro-\(UUID().uuidString)")
        let extracted = root.appendingPathComponent("extracted")
        try FileManager.default.createDirectory(at: extracted.appendingPathComponent("espeak-ng-data"), withIntermediateDirectories: true)
        for name in KokoroVoice.keptModelFiles {
            try Data("x".utf8).write(to: extracted.appendingPathComponent(name))
        }
        try Data("no".utf8).write(to: extracted.appendingPathComponent("espeak-ng-data/phontab"))
        let kept = root.appendingPathComponent("kept")
        try KokoroVoice.copyKeptFiles(from: extracted, to: kept)
        XCTAssertFalse(FileManager.default.fileExists(atPath: kept.appendingPathComponent("espeak-ng-data").path))
        XCTAssertTrue(FileManager.default.fileExists(atPath: kept.appendingPathComponent("voices.bin").path))
        let package = root.appendingPathComponent("package/pkg")
        try FileManager.default.createDirectory(at: package.appendingPathComponent("bin"), withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: package.appendingPathComponent("lib"), withIntermediateDirectories: true)
        try Data("bin".utf8).write(to: package.appendingPathComponent("bin/sherpa-onnx-offline-tts"))
        try Data("lib".utf8).write(to: package.appendingPathComponent("lib/libsherpa.so"))
        let installed = root.appendingPathComponent("installed")
        try KokoroVoice.installRuntime(from: root.appendingPathComponent("package"), to: installed)
        XCTAssertTrue(FileManager.default.isExecutableFile(atPath: installed.appendingPathComponent("sherpa-onnx-offline-tts").path))
        let command = try XCTUnwrap(KokoroVoice.command(
            dataDirectory: root,
            lexicon: root.appendingPathComponent("lex.txt"),
            wav: root.appendingPathComponent("out.wav"),
            text: "hola iglesia",
            language: "es"
        ))
        let joined = command.arguments.joined(separator: " ")
        XCTAssertFalse(joined.lowercased().contains("espeak"))
        XCTAssertTrue(joined.contains("--sid=28"))
        XCTAssertNil(KokoroVoice.command(dataDirectory: root, lexicon: root, wav: root, text: "x", language: "fa"))
        XCTAssertEqual(KokoroG2P.phonemes(word: "hola", language: "es"), "ˈola")
        XCTAssertEqual(KokoroG2P.phonemes(word: "cielo", language: "es"), "siˈelo")
        XCTAssertEqual(KokoroG2P.phonemes(word: "cielo", language: "es-ES"), "θiˈelo")
        XCTAssertEqual(KokoroG2P.phonemes(word: "iglesia", language: "es"), "iɡlesˈia")
        XCTAssertEqual(KokoroG2P.phonemes(word: "amen", language: "en", english: ["amen": "əmˈɛn"]), "əmˈɛn")
        XCTAssertFalse(KokoroG2P.phonemes(word: "god", language: "en").contains("g"))
        XCTAssertTrue(KokoroG2P.phonemes(word: "god", language: "en").contains("ɡ"))
        XCTAssertEqual(KokoroG2P.phonemes(word: "igreja", language: "pt-BR"), "iɡɾˈeʒa")
        XCTAssertEqual(KokoroG2P.phonemes(word: "não", language: "pt-BR"), "nˈɐ̃w")
        XCTAssertTrue(KokoroG2P.lexicon(text: "2 cielos", language: "es").contains("dos"))
        let wav = AudioWAV.pcm16Mono(samples: [0, 0.5, -0.5], sampleRate: 24_000)
        let decoded = try XCTUnwrap(AudioMath.pcm16(fromWAV: wav))
        XCTAssertEqual(decoded.rate, 24_000)
        XCTAssertEqual(decoded.samples.count, 3)
        XCTAssertEqual(AudioMath.resampleLinear(decoded.samples, from: 24_000, to: 16_000).count, 2)
        try FileManager.default.removeItem(at: root)
    }

    func testFrameHeaderMatchesTheListenerPage() {
        let header = AudioMath.frameHeader(sequence: 1, rate: 16000, language: "pt-BR")
        XCTAssertEqual(header.count, 16)
        XCTAssertEqual(header[0], 80)
        XCTAssertEqual(header[1], 66)
        XCTAssertEqual(header[6], UInt8(16000 & 0xFF))
        XCTAssertEqual(header[7], UInt8((16000 >> 8) & 0xFF))
    }

    private func make(_ lines: [(String, String)], enabled: [String]) -> LiveEngine {
        LiveEngine(mode: "auto", enabled: enabled, speech: ScriptedSpeech(lines), translator: TagTranslator())
    }

    private func play(_ engine: LiveEngine, count: Int) {
        engine.start()
        for _ in 0..<count { engine.ingestScripted(audioSeconds: 3) }
    }

    private func captions(_ engine: LiveEngine, _ lang: String) -> [String] {
        engine.events.compactMap { event in
            guard (event["type"] as? String) == "caption", (event["lang"] as? String) == lang else { return nil }
            return event["text"] as? String
        }
    }
}
