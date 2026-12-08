# Parity with the Python server

Checked against the server on `origin/main` (the preacher-language work) and against the menu-bar app on `macos-app`. The native app does not change `pentecost_box/`.

Status key: **done** means the behavior is implemented and covered by `swift test` on Linux, or it is the same web asset the phones already use. **partial** means the API or the screen exists, but a piece is missing or only runs on a Mac and has not been executed. **missing** means it is not in the native app.

| Area | Status | Notes |
|---|---|---|
| Menu-bar app, flame icon, brand colors | partial | Reuses `BrandColors`, `NetworkInfo`, `AppPaths`, and the asset catalog from `packaging/macos`. The SwiftUI shell is new and has not been opened on a Mac. |
| No bundled Python | done | The native target does not look up or launch Python. |
| Microphone capture at 16 kHz | partial | `AVAudioEngine` tap and a linear resample are written. Not run on a Mac. |
| Energy VAD and phrase cutting | done | Ported and tested. Silero ONNX is not used. |
| Speech to text | partial | `SpeechTranscriber` is wired for macOS 26. Tests use a scripted recognizer. Quality versus Whisper is unknown until a Mac hears a sermon. |
| Preacher language defaults to auto | done | `BoxSettings` starts at `auto`. Tested. |
| Auto-detect with hysteresis | done | First phrase locks; one stray word does not switch; a long phrase or a second phrase does. Tested, including Spanish to English to Brazilian Portuguese. |
| Manual preacher language | done | Console posts `box.source_language`. `/api/languages` returns `source`, `source_choices`, and `source_now`. |
| `/api/status` reports `preacher_language` | done | `mode` and `current`. Tested over HTTP. |
| English and Brazilian Portuguese enabled, plus the rest of the language table | done | `mac-native` enables every code in the server's table. `pt` from a recognizer becomes `pt-BR`. |
| Translation | partial | Tests use a stand-in that tags the line with the target code, which is how the server's mock translator behaves. On a Mac, `TranslationSession` is called. Pairs Apple has not installed return the original words. Not every server language is guaranteed to exist in Apple's on-device set. |
| Glossary files | partial | Starter JSON is bundled and the console can read and save church terms. The native translator does not retry a model to force those terms. |
| Text to speech and live mu-law audio | partial | Header layout matches the listener page (`PB`, sequence, 16 kHz, language) and is tested. `AVSpeechSynthesizer` is written and untested. System voices, not Piper or Chatterbox. |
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
| Sessions list, open, delete | partial | JSON files, not sealed vault files. Sermon pack returns 503 (no assistant model). |
| Scripture cards and Bibles | missing | `/api/bibles` is an empty list. Quoted verses are not looked up. |
| Notices | partial | Broadcasts the text. Translation uses whatever translator is installed. |
| Forge, sermon helper, theology library | partial | The routes answer so the console does not crash. They do not run the Qwen assistant. |
| Two-person whisper mode | missing | `/api/conversation/start` returns 409. |
| Voice match (copy the preacher's voice) | missing | The route explains that it is not in this build. |
| QR codes for the link and the Wi-Fi card | done | Byte-mode QR, error correction M. A sample listener URL was decoded by zbar on the Linux machine that wrote this. |
| Captive-portal redirects | done | The same paths redirect to `/`. |
| Local CA files for the setup page | partial | `openssl` writes `ca.pem` and `ca.crt` when it is installed. `/setup/ca.crt` serves them. |
| HTTPS listener on 8443 | missing | The setup JSON advertises 8443, but nothing accepts TLS there yet. Pulpit-from-a-phone needs this. |
| Model download | partial | The menu asks macOS to install SpeechAnalyzer assets and opens a window that calls `prepareTranslation()`. It does not download whisper.cpp or llama.cpp. Those are the Python app's models. |
| Field mode stays offline | partial | Default `network_mode` is `field`. The app does not open an outbound relay. Apple's own first-time model download needs the network once, which the operator starts from the menu. After that, a service does not contact a translation API. |
| Hotspot, wipe radios, hardware probe for Jetson | missing | Not meaningful on a Mac mini. Wipe deletes the native PIN and saved JSON services. It does not turn off Wi-Fi. |
| Agents (Conductor, Scribe, Quality, Supervisor model processes) | missing | No child model servers. Latency numbers in `/api/status` are placeholders. |
| Codemagic workflow | done | `macos-native-notarized-dmg` in `codemagic.yaml`. Manual only, no publishing section, group `pentecost_signing`, `mac_mini_m2`, Xcode 26.6, `skip_notarize`. Never run. |

## Tests that passed on Linux

`swift test` in `apple/` (Swift 6.4.3, Ubuntu 24.04, x86_64). The suite covers language codes, the preacher-language tracker, sentence splitting, the scripted live path (including a mid-sermon language change), energy VAD, SHA-256, the WebSocket accept value, the audio frame header, and the HTTP API (`/healthz`, PIN, `/api/status` preacher language, enabling `pt-BR`, the listener page).

## Not tested at all

Anything that needs a Mac: XcodeGen, `xcodebuild`, the menu bar, the microphone prompt, SpeechTranscriber, Translation, AVSpeech, Local Network permission, signing, notarization, the disk image, and a phone on Wi-Fi. The first Codemagic build is that test. The intended machine after that is an M6 Mac mini on macOS 26 or later.
