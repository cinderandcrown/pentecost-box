# Native Pentecost Box architecture

This is the Apple Silicon app. It does the live sermon job in Swift, in one process. It does not bundle or launch Python.

The minimum system is **macOS 26**. There is no maximum. The binary is generic **arm64**, so it is the build an M6 Mac mini should run. Codemagic's free plan builds it on an M2 machine (`mac_mini_m2`). That is only the builder. The app does not check the chip generation and does not set `LSMaximumSystemVersion`.

## What runs where

```mermaid
flowchart TB
  subgraph Mac["Pentecost Box.app on the Mac"]
    MIC[Microphone AVAudioEngine] --> SEG[Energy VAD and segmenter]
    SEG --> STT[whisper-server on 127.0.0.1:8178]
    STT --> TRK[Source tracker]
    TRK --> MT[llama-server TranslateGemma on 127.0.0.1:8180]
    MT --> HUB[Listener hub]
    HUB --> HTTP[HTTP and WebSocket on port 8080]
    QWEN[llama-server Qwen on 127.0.0.1:8182] --> HUB
  end
  HTTP --> PHONES[Listener phones on the church Wi-Fi]
  HTTP --> CONSOLE[Operator console in a browser]
```

The engine package (`apple/`, Swift package `PentecostEngine`) holds the rules: languages, preacher-language tracking, sentence splitting, the HTTP API, the web socket fan-out, the model catalog, and the request text sent to the helper programs. Those parts build and test on Linux. The helper programs themselves are not started by the tests.

The app target (`apple/PentecostBoxNative`) is the menu-bar shell. It downloads the model files, starts the helper programs, and captures the microphone. Apple's speech and translation frameworks are compiled in, and they run only when `box.engine` is `apple`. The default is `models`.

## Why these runtimes

The Mac profile in the Python app already names the files and the programs: Whisper large-v3-turbo as a ggml file, TranslateGemma 4B and Qwen3 1.7B as GGUF files, `whisper-server`, and `llama-server`, all on 127.0.0.1. This app uses that same stack so the weights do not change.

| Job | Choice | Why |
|---|---|---|
| Speech to text | whisper.cpp `whisper-server`, Metal, tag v1.9.6 | Loads `ggml-large-v3-turbo-q5_0.bin`, the file the Mac profile downloads. WhisperKit was not chosen because it wants Core ML weights, not this ggml file. GitHub's v1.9.6 release has no macOS binary, so the existing `fetch-runtimes.sh` builds it. The Swift package is not linked; this Linux machine cannot prove a Metal build. |
| Translation | llama.cpp `llama-server`, Metal, release b13046 | Loads `translategemma-4b-it.Q4_K_M.gguf`. The prompt text matches `render_prompt` in the Python translator. The macOS arm64 archive is pinned by SHA-256. |
| Assistant, scripture-side Forge, sermon packs | A second `llama-server` on port 8182 | Loads `Qwen3-1.7B-Q8_0.gguf` and speaks the same `/v1/chat/completions` shape, including `/no_think`. It answers only after that file is on disk. Bible verse lookup is still not implemented. |
| Voices | Kokoro-82M through sherpa-onnx 2.0.3 | Apache-2.0 weights and an Apache-2.0 program. espeak-ng was removed from sherpa-onnx in 2.0.0, and the installer deletes the `espeak-ng-data` folder that still sits in the model archive. English uses the Misaki US gold list (Apache-2.0). Spanish and Brazilian Portuguese use rules in `KokoroG2P.swift`. Captions still go out for every language. Piper stays out because it is GPL. |
| Optional fallback | Speech framework, Translation framework, `AVSpeechSynthesizer` | Off unless the menu turns `box.engine` to `apple`. |
| Web and phones | The existing HTML/JS | Phones keep using `http://<mac>:8080/` and `/ws/listen`. |

The helper programs listen on 127.0.0.1 only. A test checks the command lines. They are separate processes so GPL code is not linked, and so `swift test` on Linux does not need Metal. An in-process Swift binding for whisper.cpp or llama.cpp can replace the processes later, after a Mac build proves it. That change is not in this tree.

## Preacher language

The default is `auto`.

`SourceTracker` is a direct port of the server's rules:

- the first clear phrase locks the language
- one short odd phrase does not switch it
- a second phrase, or one long clear phrase, does switch it
- a manual choice in the console locks the language and nothing is detected

`/api/status` includes `preacher_language` with `mode` (`auto` or a language code) and `current` (what is locked right now). The console and the setup guide already have the "Preacher's language" selector. They post `box.source_language` to `/api/settings`.

The Mac profile in this app (`mac-native`) enables every language the server lists, which includes English and Brazilian Portuguese. `max_live` is the length of that list. That is not a measured "how many at once" number. One TranslateGemma process serves the languages, and it has not been timed on a Mac.

## What the first real Mac build still has to prove

The catalog, the prompt, the WAV header, and the loopback command lines are tested on Linux. These are not:

- Downloading the three model files and rejecting a file whose size does not match
- `fetch-runtimes.sh` building whisper.cpp with Metal and checking the llama.cpp archive
- `whisper-server` and `llama-server` actually starting under a signed app and answering `/inference` and `/completion`
- Microphone audio reaching Whisper and a phone hearing the captions

The Apple fallback calls match Apple's published samples and were not compiled on the Linux machine that wrote them. They run only when the fallback is on:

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

`~/Library/Application Support/PentecostBox` is the same folder the Python menu-bar app uses (`AppPaths` from `packaging/macos`). Model files go in `models/` under that folder. `whisper-server` and `llama-server` go in `bin/`. None of those files are committed. The native PIN file is `native-vault.json`. It is not the Python vault and cannot unlock Python-sealed session files. Saved services are JSON. Field mode can still refuse to write them (`memory_only`).
