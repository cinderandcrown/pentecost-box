# Pentecost Box for Apple Silicon, native

A menu-bar app that does live sermon translation on the Mac. It does not ship Python. Phones still open the same listener page on port 8080.

This was written on a Linux machine. `swift test` for the engine passed there. The app itself has not been compiled. The first compile is the Codemagic job below, on Xcode 26.6. After that, install the disk image on the church Mac. The target machine is an Apple Silicon Mac on **macOS 26 or later**, including an M6 Mac mini. The build does not set a maximum macOS version and does not look at which M-series chip it is.

Read [ARCHITECTURE.md](ARCHITECTURE.md) for the framework choices and [PARITY.md](PARITY.md) for what matches the Python server.

## Decisions the owner must approve

1. **Apple on-device speech and translation, instead of Whisper and TranslateGemma.** No model weights are bundled. macOS downloads speech and translation languages the first time someone asks. Apple's Translation documentation says the text stays on device, and that Apple may record the app id and the language pair for metrics, not the sermon. Confirm that is acceptable for a church.
2. **System voices (`AVSpeechSynthesizer`), not Piper and not Chatterbox.** Piper 1.3+ is GPL. Chatterbox is not in this app. Some languages will be captions only until macOS has a voice for them.
3. **No assistant model** (the Python app's Qwen). Sermon packs and the Forge chat are stubs.
4. **The PIN file is new.** `native-vault.json` does not open sessions sealed by the Python app.
5. **Bundle id** `com.cinderandcrown.pentecostbox.native`. Change it in `apple/PentecostBoxNative/project.yml` and `apple/scripts/versions.env` if you want a different one. It is a placeholder, not registered here.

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
3. Choose **Download Speech & Translation...** once, while the Mac is online. Approve the system prompts. Then you can turn Wi-Fi off for a service, apart from the church's own access point.
4. Open the console from the menu. Set an admin PIN. Leave **Preacher's language** on Auto-detect unless the guess is wrong. English and Brazilian Portuguese are already on, with the other languages.
5. On a phone on the same Wi-Fi, open the address shown in the menu. You should get the listener page.

If Xcode reports a missing or renamed Speech or Translation symbol, the message will name the line in `AppleBackends.swift` or `AppleModelSetup.swift`. Those are the only files that call the macOS 26 APIs. The engine package underneath does not.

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
