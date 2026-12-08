# Native Pentecost Box architecture

This is the Apple Silicon app. It does the live sermon job in Swift, in one process. It does not bundle or launch Python.

The minimum system is **macOS 26**. There is no maximum. The binary is generic **arm64**, so it is the build an M6 Mac mini should run. Codemagic's free plan builds it on an M2 machine (`mac_mini_m2`). That is only the builder. The app does not check the chip generation and does not set `LSMaximumSystemVersion`.

## What runs where

```mermaid
flowchart TB
  subgraph Mac["Pentecost Box.app on the Mac"]
    MIC[Microphone AVAudioEngine] --> SEG[Energy VAD and segmenter]
    SEG --> STT[SpeechTranscriber]
    STT --> LID[NLLanguageRecognizer]
    LID --> TRK[Source tracker]
    TRK --> MT[Translation framework]
    MT --> TTS[AVSpeechSynthesizer]
    MT --> HUB[Listener hub]
    TTS --> HUB
    HUB --> HTTP[HTTP and WebSocket on port 8080]
  end
  HTTP --> PHONES[Listener phones on the church Wi-Fi]
  HTTP --> CONSOLE[Operator console in a browser]
```

The engine package (`apple/`, Swift package `PentecostEngine`) holds the rules: languages, preacher-language tracking, sentence splitting, the HTTP API, and the web socket fan-out. Those parts build and test on Linux.

The app target (`apple/PentecostBoxNative`) is the menu-bar shell. It links the engine and fills in Apple's frameworks. Those files are compiled only by Xcode.

## Why these frameworks

| Job | Choice | Why |
|---|---|---|
| Speech to text | `SpeechTranscriber` + `SpeechAnalyzer` (Speech framework, macOS 26) | On-device model Apple ships for long-form audio. No Whisper weights in the app. [SpeechAnalyzer](https://developer.apple.com/documentation/speech/speechanalyzer), [SpeechTranscriber](https://developer.apple.com/documentation/speech/speechtranscriber) |
| Language of the preacher | `NLLanguageRecognizer`, then the same hysteresis rules as the server | `SpeechTranscriber` is started with one locale. It does not return a language tag the way Whisper does. The server already has a path for "the speech server returned words only": name the language from the text. [NLLanguageRecognizer](https://developer.apple.com/documentation/naturallanguage/nllanguagerecognizer) |
| Translation | `TranslationSession` created with `init(installedSource:target:)` | On-device. Documented for use outside SwiftUI when the languages are already installed. [TranslationSession](https://developer.apple.com/documentation/translation/translationsession/init(installedsource:target:)) |
| Asking to download translation languages | SwiftUI `.translationTask` and `prepareTranslation()` | A session created with `installedSource` cannot prompt for downloads. The download prompt is the SwiftUI task. [prepareTranslation()](https://developer.apple.com/documentation/translation/translationsession/preparetranslation()) |
| Voices | `AVSpeechSynthesizer` | System voices already on the Mac. No Piper (GPL) and no Chatterbox weights. |
| Language list and "auto" | The engine, not a model | Same codes as the server, including Brazilian Portuguese for Whisper-style `pt`. |
| Web and phones | The existing HTML/JS, served by a small HTTP/WebSocket server in the engine | Phones keep using `http://<mac>:8080/` and `/ws/listen`. |

Apple's documentation says translation stays on device. Apple may collect the app's bundle id and the language pair for metrics. The sermon text is not part of that, according to the TranslationSession overview. The owner should still accept that before a church depends on it. See "Decisions the owner must approve" in `apple/README.md`.

Speech model files are downloaded by `AssetInventory.assetInstallationRequest(supporting:)` and `downloadAndInstall()`. That is the documented install path, not a copy of Whisper.

## Preacher language

The default is `auto`.

`SourceTracker` is a direct port of the server's rules:

- the first clear phrase locks the language
- one short odd phrase does not switch it
- a second phrase, or one long clear phrase, does switch it
- a manual choice in the console locks the language and nothing is detected

`/api/status` includes `preacher_language` with `mode` (`auto` or a language code) and `current` (what is locked right now). The console and the setup guide already have the "Preacher's language" selector. They post `box.source_language` to `/api/settings`.

The Mac profile in this app (`mac-native`) enables every language the server lists, which includes English and Brazilian Portuguese. `max_live` is the length of that list. That is not a measured "how many at once" number. Apple's translation models, not a single GPU, are the limit, and it has not been timed on a Mac.

## What the first real Mac build still has to prove

These calls match Apple's published samples and were not compiled on the Linux machine that wrote them:

- `SpeechTranscriber(locale:preset:)` with preset `.transcription`
- `SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith:)`
- `AnalyzerInputConverter.convert(_:at:)`
- `AssetInventory.assetInstallationRequest(supporting:)`
- `TranslationSession(installedSource:target:)` and `session.translate`
- `NLLanguageRecognizer`
- `AVAudioEngine` input tap and `AVSpeechSynthesizer.write`

If a symbol's shape differs in the Xcode 26.6 SDK, the fix belongs in `apple/PentecostBoxNative/Sources/AppleBackends.swift` and `AppleModelSetup.swift`. The engine tests do not need those frameworks.

## HTTPS for the pulpit phone

The listener page is plain HTTP, same as before. The pulpit page wants HTTPS so a phone will allow the microphone. The engine can write a local CA with `openssl` when that tool is on the Mac, and it serves `/setup/ca.crt`. A TLS listener on port 8443 is not bound yet. Treat pulpit-by-phone as incomplete until that listener exists. See `apple/PARITY.md`.

## Web assets

`apple/WebAssets` is a copy of `pentecost_box/web` from `origin/main` (recorded in `apple/WebAssets/VENDORED.txt`). The native server maps it the same way the Python server does: `/` is the listener page, `/console` is the operator page, `/static/...` is the shared CSS, JavaScript, and translations. The Python tree was not modified.

## Data on disk

`~/Library/Application Support/PentecostBox` is the same folder the Python menu-bar app uses (`AppPaths` from `packaging/macos`). The native PIN file is `native-vault.json`. It is not the Python vault and cannot unlock Python-sealed session files. Saved services are JSON. Field mode can still refuse to write them (`memory_only`).
