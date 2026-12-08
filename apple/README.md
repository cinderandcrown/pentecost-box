# Pentecost Box for Apple Silicon, native

A menu-bar app that does live sermon translation on the Mac. It does not ship Python. Phones still open the same listener page on port 8080.

The app compiles on GitHub's macOS 26 runners (Xcode 26.6), and CI also builds an archive with the App Sandbox on and runs a self-test inside it. It has not yet run on a real Mac with a microphone. That first run is the Mac mini test on Dec 25, 2026: [MAC_MINI_TEST.md](MAC_MINI_TEST.md). The target machine is an Apple Silicon Mac on **macOS 26 or later**, including an M6 Mac mini. The build does not set a maximum macOS version and does not look at which M-series chip it is.

- **Models window** (menu bar flame > Choose Models...): pick a model for speech recognition, translation, the helper assistant, and the spoken voice. Each row shows its download size, license, and status, with Download, Check (SHA-256), and Delete. Picks are saved in `models.json`. Defaults depend on the Mac's memory. The catalog is `Sources/PentecostEngine/ModelCatalog.swift`.
- **Mac App Store / TestFlight**: sandboxed, privacy manifest, archive and export scripts, and a TestFlight workflow that waits for signing secrets. Steps for the day the account moves: [TESTFLIGHT_CHECKLIST.md](TESTFLIGHT_CHECKLIST.md).

Read [ARCHITECTURE.md](ARCHITECTURE.md) for the framework choices and [PARITY.md](PARITY.md) for what matches the Python server.

## Decisions

1. **Gemma terms: accepted.** On Dec 7, 2026 the owner accepted the Gemma Terms of Use (`https://ai.google.dev/gemma/terms`) for TranslateGemma 4B. The first-run download says so and shows that link. The file in the catalog is a quantization by mradermacher (`redistribute = terms`). The weights are not in git.
2. **Spoken voice is Kokoro, not Piper.** Kokoro-82M (Apache-2.0) is spoken by sherpa-onnx 2.0.3 (Apache-2.0). That release removed espeak-ng. The app does not link it. English uses Misaki's US gold word list (Apache-2.0). Spanish and Brazilian Portuguese use pronunciation rules in this repo, not espeak. The Kokoro download archive also contains an `espeak-ng-data` folder. The installer deletes it and never points the program at it.
3. **Piper is not the default.** Piper and espeak-ng are GPL-3.0-or-later. Running an unmodified Piper program beside the app would be a separate download, not a link, and would still need a lawyer to call it "mere aggregation." Nothing else failed, so Piper is not the voice. An operator can still install Piper later. This build does not download it.
4. **Chatterbox still has no native runner.** The weights are a Python model (`ResembleAI/chatterbox`, MIT, about 6.5 GB, high-end profile only). Apple's system voice stays off unless the fallback is turned on. Captions always play.
5. **The PIN file is new.** `native-vault.json` does not open sessions sealed by the Python app.
6. **Bundle id** `com.cinderandcrown.pentecostbox.native`. Change it in `apple/PentecostBoxNative/project.yml` and `apple/scripts/versions.env` if you want a different one. It is a placeholder, not registered here.

## Licenses

Models are not in the git repo or the app. The Models window downloads them into the app's sandbox container (`~/Library/Containers/com.cinderandcrown.pentecostbox.native/Data/Library/Application Support/PentecostBox`). Every file is checked against the size and SHA-256 in `ModelCatalog.swift`. The three helper programs below ship inside the app in `Contents/Helpers` as separate programs; nothing executable is downloaded at runtime. Every model in the catalog allows commercial use, and a test checks that.

| Piece | License | In the app binary? |
|---|---|---|
| Whisper base, small, medium, large-v3, large-v3-turbo (ggml, 82 MB to 1.1 GB) | MIT (OpenAI Whisper weights) | No. Downloaded when picked. Default `ggml-large-v3-turbo-q5_0.bin` (574,041,195 bytes). |
| whisper.cpp `whisper-server` tag v1.9.6 | MIT | Shipped as a separate program in `Contents/Helpers`, built by `scripts/build-helpers.sh` (static, Metal). Not linked. |
| TranslateGemma 4B Q4_K_M (2,489,909,760 bytes), 4B Q8_0, 12B Q4_K_M | Gemma Terms of Use (commercial use allowed); quantized by mradermacher. Accepted by the owner on Dec 7, 2026. | No. Downloaded when picked. The Models window links to https://ai.google.dev/gemma/terms. |
| Qwen3 0.6B Q8_0, 1.7B Q8_0 (1,834,426,016 bytes), 4B Q4_K_M | Apache 2.0 | No. Downloaded when picked. Used for Forge and sermon packs. "No helper" turns it off. |
| llama.cpp `llama-server` tag b13046 | MIT | Shipped as a separate program in `Contents/Helpers`, built from the pinned tag (static, Metal). Not linked. |
| Kokoro-82M archive (349,886,476 bytes, SHA-256 `60703707bc05ccd48d60e1eb723f38b07d6e474795a0b6a588d7220400e0f7a4`) | Apache-2.0 weights. Kept files: `model.onnx` 325,560,556 bytes, `voices.bin` 28,200,960 bytes, `tokens.txt` 687 bytes. | No. Downloaded. The `espeak-ng-data` directory inside the archive is deleted. |
| Misaki US gold word list (3,000,469 bytes, SHA-256 `dc414872a49a28ae6c141463d502fd945f3b2fde040484fdc47d00cc4612686f`) | Apache-2.0 | No. Downloaded. English pronunciations only. |
| sherpa-onnx 2.0.3 macOS arm64 (21,914,267 bytes, SHA-256 `14afb4ed15dc4f376c69be5a795039824e47f5ffcfc2488556f796ecaf420d07`) and its `libonnxruntime.dylib` | Apache-2.0 (sherpa-onnx), MIT (ONNX Runtime). espeak-ng was removed in 2.0.0. | `sherpa-onnx-offline-tts` shipped as a separate program in `Contents/Helpers`, its library in `Contents/Frameworks`. The app does not link them. |
| Piper engine and espeak-ng | GPL-3.0-or-later | No. Not downloaded and not linked. Not the voice. A side-by-side Piper program would need a lawyer before anyone calls it mere aggregation. |
| Piper voice files (not downloaded) | Apache 2.0, CC0, or CC-BY 4.0, depending on the voice | No. |
| Chatterbox multilingual | MIT weights, Python-only | No. Cannot be loaded from Swift. |
| Apple Speech, Translation, and AVSpeech | Apple's frameworks | Used only for a stage where the Models window has the Apple option picked. Not the default. |

Nothing in this table that is GPL is linked into the app. `MacModelStack.linkedGPLRuntimes` is empty and a test checks that.

## Builds

| What | How | Needs Apple account |
|---|---|---|
| Compile check and engine tests | GitHub workflow "Native macOS compile check", job `compile`, on every push to `swift-native` | No |
| Sandboxed app for the Mac mini | Same workflow, job `archive`: `scripts/build-helpers.sh`, `scripts/archive-appstore.sh unsigned`, `scripts/check-app.sh`, self-test. Artifact `PentecostBoxNative-unsigned-N` | No |
| Mac App Store .pkg and TestFlight upload | GitHub workflow "Native Mac app to TestFlight" (`scripts/testflight-ci.sh`). See [TESTFLIGHT_CHECKLIST.md](TESTFLIGHT_CHECKLIST.md) | Yes |
| Developer ID disk image | Codemagic workflow `macos-native-notarized-dmg` (`scripts/build-all.sh`), environment group `pentecost_signing` | Yes (Developer ID certificate) |

## On the Mac mini

Follow [MAC_MINI_TEST.md](MAC_MINI_TEST.md).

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
