# Parity with the Python server

Checked against the server on `origin/main` (the preacher-language work) and against the menu-bar app on `macos-app`. The native app does not change `pentecost_box/`.

Status key: **done** means the behavior is implemented and covered by `swift test` on Linux, or it is the same web asset the phones already use. **partial** means the API or the screen exists, but a piece is missing or only runs on a Mac and has not been executed. **missing** means it is not in the native app.

| Area | Status | Notes |
|---|---|---|
| Menu-bar app, flame icon, brand colors | partial | Reuses `BrandColors`, `NetworkInfo`, `AppPaths`, and the asset catalog from `packaging/macos`. The SwiftUI shell is new and has not been opened on a Mac. |
| No bundled Python | done | The native target does not look up or launch Python. |
| Microphone capture at 16 kHz | partial | `AVAudioEngine` tap and a linear resample are written. Not run on a Mac. |
| Energy VAD and phrase cutting | done | Ported and tested. Silero ONNX is not used. |
| Speech to text | partial | Default path sends 16 kHz WAV to local `whisper-server` with the same fields the Python client uses (`verbose_json`, temperature 0, language `auto`). The request builder is tested. The server has not been started on a Mac. Apple's `SpeechTranscriber` remains, and it runs only when the fallback setting is on. |
| Preacher language defaults to auto | done | `BoxSettings` starts at `auto`. Tested. |
| Auto-detect with hysteresis | done | First phrase locks; one stray word does not switch; a long phrase or a second phrase does. Tested, including Spanish to English to Brazilian Portuguese. |
| Manual preacher language | done | Console posts `box.source_language`. `/api/languages` returns `source`, `source_choices`, and `source_now`. |
| `/api/status` reports `preacher_language` | done | `mode` and `current`. Tested over HTTP. |
| English and Brazilian Portuguese enabled, plus the rest of the language table | done | `mac-native` enables every code in the server's table. `pt` from a recognizer becomes `pt-BR`. |
| Translation | partial | Default path posts TranslateGemma's prompt to local `llama-server` `/completion` (temperature 0, the same stop tokens). The prompt text is tested against the server's wording. The model has not been run here. Until the file is downloaded, a line is passed through unchanged. The owner accepted the Gemma terms (https://ai.google.dev/gemma/terms) on Dec 7, 2026. The download screen shows that link. Apple's `TranslationSession` runs only when the fallback setting is on. |
| Glossary files | partial | Starter JSON is bundled and the console can read and save church terms. The native translator does not retry a model to force those terms. |
| Text to speech and live mu-law audio | partial | Header layout matches the listener page and is tested. English, Spanish (Latin American and Spain), and Brazilian Portuguese are spoken with Kokoro when the files are downloaded. Captions still go out for every language, including ones with no voice. Piper is GPL and is not linked. On a Linux machine, sherpa-onnx 2.0.3 produced non-silent 24 kHz audio for an English line and a Spanish line with no espeak data, faster than real time on CPU. The Mac build of that program has not been started. `AVSpeechSynthesizer` runs only when the Apple fallback is on. |
| Pocket MP3 (`/audio/<lang>.mp3`) | missing | Returns 503. Locked-screen listening in the listener page needs this. Live "Listen" over the WebSocket does not. |
| Listener page, console, pulpit page, setup wizard | done | Vendored web from the current server. Same URLs. |
| `/healthz` | done | Plain `ok`. Tested. |
| `/api/public/info` | done | Languages, RTL, original-language flag, field-mode name. Tested. |
| WebSocket `/ws/listen` | partial | Hello, captions, language change, and ping are implemented. Not covered by an automated socket test. |
| WebSocket `/ws/console` | partial | Auth, recent events, live captions. Untested against a browser. |
| WebSocket `/ws/pulpit` | partial | Accepts the socket and answers with a status frame. It does not yet mix the phone's PCM into the recognizer. |
| Admin PIN | partial | 6 digits, rate limit, bearer token and `pbox` cookie. Tested through HTTP. The file is not the Python X25519 vault, so it does not unlock old sealed sessions. |
| Languages add and remove | done | Same routes. Saved in `overrides.json`. |
| Settings patch, including preacher language and wizard | done | Same allowed keys as the current server, including `wizard_done` and `source_language`. |
| Audio device list and level test | partial | A default device is returned on Linux. On a Mac, `AVAudioEngine` measures a few seconds. Untested on hardware. |
| Sessions list, open, delete | partial | JSON files, not sealed vault files. Sermon pack calls Qwen when that file is on disk. Until then it returns 503. |
| Scripture cards and Bibles | missing | `/api/bibles` is an empty list. Quoted verses are not looked up. |
| Notices | partial | Broadcasts the text. Translation uses whatever translator is installed. |
| Forge, sermon helper, theology library | partial | Forge asks Qwen through llama-server `/v1/chat/completions` once the model file is present, with `/no_think` on the system line. The request shape is tested. The model has not been run. The theology library is still a stub. |
| Two-person whisper mode | missing | `/api/conversation/start` returns 409. |
| Voice match (copy the preacher's voice) | missing | The route explains that it is not in this build. |
| QR codes for the link and the Wi-Fi card | done | Byte-mode QR, error correction M. A sample listener URL was decoded by zbar on the Linux machine that wrote this. |
| Captive-portal redirects | done | The same paths redirect to `/`. |
| Local CA files for the setup page | partial | `openssl` writes `ca.pem` and `ca.crt` when it is installed. `/setup/ca.crt` serves them. |
| HTTPS listener on 8443 | missing | The setup JSON advertises 8443, but nothing accepts TLS there yet. Pulpit-from-a-phone needs this. |
| Model download | partial | The Models window picks, downloads (with progress), SHA-256 checks, and deletes models per stage, into the app's sandbox container. The helper programs ship inside the app. Paths that escape the folder are rejected in a test. The download itself has not been run on a Mac yet. Apple's language download is a menu item that appears when an Apple option is picked. |
| Field mode stays offline | partial | Default `network_mode` is `field`. The app does not open an outbound relay. The first model download needs the network once, from the menu. After that, speech and translation stay on 127.0.0.1. |
| Hotspot, wipe radios, hardware probe for Jetson | missing | Not meaningful on a Mac mini. Wipe deletes the native PIN and saved JSON services. It does not turn off Wi-Fi. |
| Agents (Conductor, Scribe, Quality, Supervisor model processes) | partial | The app can start `whisper-server` and two `llama-server` processes on loopback when the files exist. Conductor, Scribe, and Quality are not separate agents. Latency numbers in `/api/status` are placeholders. The processes have not been launched. |
| Codemagic workflow | done | `macos-native-notarized-dmg` in `codemagic.yaml`. Manual only, no publishing section, group `pentecost_signing`, `mac_mini_m2`, Xcode 26.6, `skip_notarize`. Never run. |

## Tests that passed on Linux

`swift test` in `apple/` (Swift 6.4.3, Ubuntu 24.04, x86_64). The suite covers language codes, the preacher-language tracker, sentence splitting, the scripted live path (including a mid-sermon language change), energy VAD, SHA-256, the WebSocket accept value, the audio frame header, the HTTP API (`/healthz`, PIN, `/api/status` preacher language, enabling `pt-BR`, the listener page), the model catalog and licenses, the TranslateGemma prompt, the Whisper request fields, the loopback launch lines, the Qwen `/no_think` request, and the Kokoro voice (no GPL link, espeak data is not kept, Spanish and Portuguese pronunciation, the 24 kHz WAV reader).

## Not tested at all

Anything that needs a Mac: XcodeGen, `xcodebuild`, the menu bar, the microphone prompt, downloading the ggml and GGUF files, building whisper.cpp, starting llama-server, Metal inference, the Apple fallback frameworks, Local Network permission, signing, notarization, the disk image, and a phone on Wi-Fi. The first Codemagic build compiles the app. Hearing a sermon through Whisper still has to be checked on the church Mac. The intended machine is an M6 Mac mini on macOS 26 or later.
