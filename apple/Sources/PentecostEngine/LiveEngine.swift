import Foundation

/// Live path from a finished phrase to captions in every listener language.
///
/// Speech, translation and voices are supplied from outside, so this class runs in tests
/// with stand-ins and on a Mac with Apple's frameworks.
public final class LiveEngine {
    public let tracker: SourceTracker
    public private(set) var srcLang: String
    public private(set) var switches = 0
    public private(set) var retries = 0
    public private(set) var running = false
    public var enabled: [String]
    public var events: [[String: Any]] = []
    public var speech: SpeechRecognizing
    public var translator: Translating
    public var languageID: LanguageIdentifying
    public var speaker: Speaking
    public var onEvent: ([String: Any]) -> Void = { _ in }
    public var glossaries: [String: Glossary] = [:]
    public var levelDB: Double = -120
    public private(set) var startedAt: TimeInterval = 0
    public var segmenter: Segmenter!
    private var assembler: SentenceAssembler!
    private var nextSegmentID = 1
    public var onCaption: (String, String, Int) -> Void

    public init(mode: String = "auto",
                enabled: [String],
                speech: SpeechRecognizing = EmptySpeech(),
                translator: Translating = TagTranslator(),
                languageID: LanguageIdentifying = HeuristicLanguageID(),
                speaker: Speaking = SilentSpeaker(),
                onCaption: @escaping (String, String, Int) -> Void = { _, _, _ in }) {
        self.tracker = SourceTracker(mode: mode)
        self.srcLang = tracker.current
        self.enabled = enabled
        self.speech = speech
        self.translator = translator
        self.languageID = languageID
        self.speaker = speaker
        self.onCaption = onCaption
        self.assembler = SentenceAssembler(lang: "en") { _ in }
        self.segmenter = Segmenter { _ in }
        let spoken = srcLang.isEmpty ? "en" : srcLang
        self.assembler = SentenceAssembler(lang: spoken) { [unowned self] sentence in
            self.onSentence(sentence)
        }
        self.segmenter = Segmenter { [unowned self] segment in
            self.onAudioSegment(segment)
        }
    }

    public func start() {
        running = true
        startedAt = Date().timeIntervalSince1970
        publish(["type": "session.state", "state": "live"])
    }

    public func stop() {
        guard running else { return }
        running = false
        segmenter.flush()
        publish(["type": "session.state", "state": "stopped"])
    }

    public func setSourceMode(_ mode: String) {
        let previous = srcLang
        tracker.setMode(mode)
        if mode != "auto" {
            lock(mode, from: previous, auto: false)
        } else {
            publish(["type": "source.lang", "lang": srcLang, "auto": true, "switched": false, "previous": ""])
        }
    }

    /// Microphone audio at 16 kHz. Phrases are cut here, then recognized.
    public func appendAudio(_ samples: [Float]) {
        levelDB = AudioMath.rmsDB(samples)
        segmenter.feed(samples)
    }

    /// One scripted phrase. Tests use this instead of a microphone.
    public func ingestScripted(samples: [Float] = [], audioSeconds: Double) {
        let id = nextSegmentID
        nextSegmentID += 1
        handle(samples: samples, segmentID: id, audioSeconds: audioSeconds)
    }

    public func stats() -> [String: Any] {
        var langs: [String: Any] = [:]
        for code in enabled {
            langs[code] = [
                "p50": 0.0, "p95": 0.0, "fallback": false, "tts": speaker.supports(code),
                "paused": false, "glossary_misses": 0,
            ]
        }
        let uptime = running ? Date().timeIntervalSince1970 - startedAt : 0
        return ["running": running, "langs": langs, "uptime_s": uptime]
    }

    private func onAudioSegment(_ segment: SpeechSegment) {
        if !segment.isFinal {
            publish(["type": "asr.partial", "text": "", "seg": segment.id])
            return
        }
        let seconds = max(0.05, segment.endSeconds - segment.startSeconds)
        handle(samples: segment.samples, segmentID: segment.id, audioSeconds: seconds)
    }

    private func handle(samples: [Float], segmentID: Int, audioSeconds: Double) {
        let asked = tracker.isAuto ? "" : LanguageCatalog.whisperCode(tracker.current)
        let first = speech.transcribe(samples: samples, whisperLanguage: asked, segmentID: segmentID)
        let confidence = first.confidence > 0 ? first.confidence : AudioLevel.heuristicConfidence(first.text, audioSeconds: audioSeconds)
        if !tracker.isAuto {
            publishPhrase(first.text, lang: tracker.current, confidence: confidence)
            return
        }
        var heard = first.language
        if heard.isEmpty && !first.text.isEmpty {
            heard = languageID.identify(first.text, minProbability: 0.55).code
        }
        let decision = tracker.decide(detectedRaw: heard, text: first.text, audioSeconds: audioSeconds, confidence: confidence)
        if decision.retry && !srcLang.isEmpty {
            retries += 1
            let again = speech.transcribe(samples: samples, whisperLanguage: LanguageCatalog.whisperCode(srcLang), segmentID: segmentID)
            let text = again.text.isEmpty ? first.text : again.text
            publishPhrase(text, lang: srcLang, confidence: confidence)
            return
        }
        if decision.switched {
            if !decision.previous.isEmpty && srcLang == decision.lang {
                switches += 1
                publish([
                    "type": "source.lang", "lang": decision.lang, "auto": true,
                    "switched": true, "previous": decision.previous,
                ])
            } else {
                lock(decision.lang, from: decision.previous, auto: true)
            }
        }
        if decision.lang.isEmpty || first.text.isEmpty { return }
        if decision.lang != assembler.lang {
            lock(decision.lang, from: "", auto: true)
        }
        publishPhrase(first.text, lang: decision.lang, confidence: confidence)
    }

    private func publishPhrase(_ text: String, lang: String, confidence: Double) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty || lang.isEmpty { return }
        if lang != assembler.lang {
            lock(lang, from: srcLang == lang ? "" : srcLang, auto: true)
        }
        assembler.feed(trimmed, confidence: confidence)
        // A phrase ended because the preacher paused, so the buffer is a finished sentence.
        assembler.flush()
    }

    private func lock(_ lang: String, from switchedFrom: String, auto: Bool) {
        if lang == srcLang && auto { return }
        assembler.flush()
        srcLang = lang
        assembler = SentenceAssembler(lang: lang) { [unowned self] sentence in
            self.onSentence(sentence)
        }
        if !switchedFrom.isEmpty { switches += 1 }
        publish([
            "type": "source.lang", "lang": lang, "auto": auto,
            "switched": !switchedFrom.isEmpty, "previous": switchedFrom,
        ])
    }

    private func onSentence(_ sentence: SpokenSentence) {
        var flags: [String] = []
        if sentence.confidence < 0.5 { flags.append("unsure-hearing") }
        publish([
            "type": "sentence", "sid": sentence.id, "text": sentence.text,
            "lang": sentence.lang, "conf": sentence.confidence, "flags": flags,
        ])
        emitCaption(lang: sentence.lang, sid: sentence.id, text: sentence.text, flags: flags)
        guard let source = LanguageCatalog.get(sentence.lang) else { return }
        for code in enabled {
            if LanguageCatalog.sameLanguage(sentence.lang, code) {
                if code != sentence.lang {
                    emitCaption(lang: code, sid: sentence.id, text: sentence.text, flags: flags)
                }
                continue
            }
            guard let target = LanguageCatalog.get(code) else { continue }
            let translated = translator.translate(sentence.text, from: source.tg, to: target.tg)
            emitCaption(lang: code, sid: sentence.id, text: translated, flags: flags)
            if speaker.supports(code) {
                let pcm = speaker.synthesize(translated, language: code)
                if !pcm.isEmpty {
                    let payload = AudioMath.frameHeader(sequence: UInt32(sentence.id), rate: 16000, language: code)
                        + AudioMath.mulawEncode(pcm)
                    publish(["type": "audio.tts", "lang": code, "bytes": payload.base64EncodedString()])
                }
            }
        }
    }

    private func emitCaption(lang: String, sid: Int, text: String, flags: [String]) {
        publish(["type": "caption", "lang": lang, "sid": sid, "text": text, "flags": flags])
        onCaption(lang, text, sid)
    }

    private func publish(_ event: [String: Any]) {
        events.append(event)
        onEvent(event)
    }
}
