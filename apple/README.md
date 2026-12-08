# Pentecost Box for Apple Silicon, native

A menu-bar app that does live sermon translation on the Mac. It does not ship Python. Phones still open the same listener page on port 8080.

This was written on a Linux machine. `swift test` for the engine passed there. The app itself has not been compiled. The first compile is the Codemagic job below, on Xcode 26.6. After that, install the disk image on the church Mac. The target machine is an Apple Silicon Mac on **macOS 26 or later**, including an M6 Mac mini. The build does not set a maximum macOS version and does not look at which M-series chip it is.

Read [ARCHITECTURE.md](ARCHITECTURE.md) for the framework choices and [PARITY.md](PARITY.md) for what matches the Python server.

## Decisions the owner must approve

1. **Gemma terms.** TranslateGemma 4B is downloaded on first run. Its license is the Gemma Terms of Use (`https://ai.google.dev/gemma/terms`), and the file in the catalog is a quantization by mradermacher. The catalog marks it `redistribute = terms`. Please accept those terms before a church uses it. The app does not copy the weights into git.
2. **Piper stays out.** The Mac profile's default voice is captions, and that is still the default here. The Piper program and espeak-ng are GPL-3.0-or-later. They are not compiled or linked into this app. Voice files in the catalog have their own licenses (Apache 2.0, CC0, or CC-BY 4.0) but they are useless without that GPL engine. Say if you want a later build to call a `piper` program the church installs itself. That would still not link GPL code into the app.
3. **Chatterbox cannot run natively.** The weights are a Python model (`ResembleAI/chatterbox`, MIT, about 6.5 GB, only on the high-end profile). No Metal or ONNX runner was found that loads those files. The closest option is captions, which is what the Mac profile already does. Apple's system voice is available only after someone turns the fallback on.
4. **The PIN file is new.** `native-vault.json` does not open sessions sealed by the Python app.
5. **Bundle id** `com.cinderandcrown.pentecostbox.native`. Change it in `apple/PentecostBoxNative/project.yml` and `apple/scripts/versions.env` if you want a different one. It is a placeholder, not registered here.

## Licenses

Models are not in the git repo. First run downloads them into `~/Library/Application Support/PentecostBox`, the same folder and the same URLs as the Python Mac profile.

| Piece | License | In the app binary? |
|---|---|---|
| Whisper `ggml-large-v3-turbo-q5_0.bin` (574,041,195 bytes) | MIT (OpenAI Whisper weights) | No. Downloaded. |
| whisper.cpp `whisper-server` tag v1.9.6 | MIT | No. The existing `fetch-runtimes.sh` builds it with Metal on the Mac. It is a separate program. |
| TranslateGemma 4B Q4_K_M (2,489,909,760 bytes) | Gemma Terms of Use; quantized by mradermacher | No. Downloaded. Needs the owner's acceptance. |
| Qwen3 1.7B Q8_0 (1,834,426,016 bytes) | Apache 2.0 | No. Downloaded. Used for Forge and sermon packs when the file is present. |
| llama.cpp `llama-server` release b13046 | MIT | No. Separate program. The download is checked against SHA-256 `ea79f109ac189c22f4da4fdc398875770480bdd53193074aa0b9a82fcf7db076`. |
| Piper engine and espeak-ng | GPL-3.0-or-later | No. Not downloaded and not linked. |
| Piper voice files (not downloaded) | Apache 2.0, CC0, or CC-BY 4.0, depending on the voice | No. |
| Chatterbox multilingual | MIT weights, Python-only | No. Cannot be loaded from Swift. |
| Apple Speech, Translation, and AVSpeech | Apple's frameworks | Only if the menu item "Apple speech fallback" is turned on. It is off by default. |

Nothing in this table that is GPL is linked into the app. `MacModelStack.linkedGPLRuntimes` is empty and a test checks that.

## First Codemagic build

The workflow is `macos-native-notarized-dmg` in the repo's `codemagic.yaml`. It does not start on push. There is no publishing section.

1. Use a personal Codemagic account (the free M2 minutes are not on a Team plan).
2. The environment group `pentecost_signing` must already contain `DEVELOPER_ID_P12`, `DEVELOPER_ID_P12_PASSWORD`, `APPLE_TEAM_ID`, and, unless you skip notarization, `ASC_KEY_P8`, `ASC_KEY_ID`, `ASC_ISSUER_ID`. `APPLE_TEAM_ID` is your 10-character team id. The repo only has the placeholder name `YOUR_TEAM_ID` in comments. Do not commit the real value.
3. Start a build on the `swift-native` branch. Pick **Pentecost Box native macOS (signed, notarized .dmg)**.
4. For the first run, turn **skip_notarize** on. That signs a disk image and does not spend time at Apple. Turn it off when you want a stapled image.
5. Download the `.dmg` from the build artifacts (it may be inside the artifacts zip).

What the job runs: Xcode 26.6 on `mac_mini_m2`, XcodeGen, `xcodebuild` for arm64 with deployment target macOS 26, sign, a self-test that hits `/healthz`, then the disk image.

## On the Mac mini

1. Open the image and drag **Pentecost Box** to Applications. The file on disk is `PentecostBoxNative.app` so it does not replace the Python `PentecostBox.app` if that one is also installed.
2. Open it. Allow the microphone. The menu-bar flame should say Running.
3. Choose **Download Models...** once, while the Mac is online. That fetches Whisper, TranslateGemma, and Qwen (about 4.6 GB) and then builds the Metal helper programs. Then you can turn Wi-Fi off for a service, apart from the church's own access point. Apple's speech and translation stay off unless you turn **Apple speech fallback** on.
4. Open the console from the menu. Set an admin PIN. Leave **Preacher's language** on Auto-detect unless the guess is wrong. English and Brazilian Portuguese are already on, with the other languages.
5. On a phone on the same Wi-Fi, open the address shown in the menu. You should get the listener page.

If Xcode reports a missing or renamed Speech or Translation symbol, the message will name the line in `AppleBackends.swift` or `AppleModelSetup.swift`. Those files run only when the Apple fallback is on. The engine package underneath does not call them. The model download and the helper programs have also not been executed on a Mac yet.

## Layout

| Path | What |
|---|---|
| `Package.swift` | Engine library and tests |
| `Sources/PentecostEngine` | Languages, preacher tracking, HTTP, WebSocket, QR |
| `Tests/PentecostEngineTests` | Linux-runnable tests |
| `WebAssets` | Listener page, console, pulpit, setup wizard |
| `PentecostBoxNative` | XcodeGen app |
| `scripts` | Build, sign, notarize |

```bash
cd apple && swift test
```
