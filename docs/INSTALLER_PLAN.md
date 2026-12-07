# Installer plan

Goal: a church volunteer downloads one file, double-clicks it, and ends with a working box. **Status: scaffolding and plan only.**
No installer has been built against the final app code, because the app is still changing. Nothing here has been signed.

## Principles

1. **One install path per OS**, wrapping what already works (`install/` scripts and `pbox bundle`), so there is one thing to maintain.
2. **Offline first.** If the install drive (offline bundle) is present, use it. Otherwise download once, verify, then never need the internet again.
3. **Verify everything.** Every model and Bible download is checked with SHA-256 before use. Today the manifest records sizes and the bundle builder writes SHA-256 values into `bundle.lock.json` at build time (trust on first download). **TODO:** pin SHA-256 values in the manifest so a bad download is caught against a fixed value.
4. **No telemetry.** The installer sends nothing except the downloads the user starts.
5. **Safe defaults.** The web port opens only on the Private network profile and the local subnet. Model servers stay on 127.0.0.1.

## Targets

| Target | Artifact | Scaffolding | Owner | Notes |
|---|---|---|---|---|
| Windows 10/11 x64, NVIDIA RTX | `PentecostBoxSetup.exe` (Inno Setup) | [packaging/windows](../packaging/windows) | this repo | embedded Python 3.12, offline wheels, first-run downloader, shortcuts, auto-start option |
| macOS, Apple Silicon | `PentecostBox.dmg` with a SwiftUI menu-bar app | [packaging/macos](../packaging/macos) | macOS maintainers | written, not built or tested on a Mac; signed and notarized when approved |
| Linux field box (Jetson, mini PC, GX10) | one-line installer, then a flashable image | [packaging/field](../packaging/field) | this repo | systemd unit, existing `install/install.sh` |

## First-run downloader (all platforms)

1. Pick the profile from the hardware probe (`pbox doctor`).
2. Run the existing bundle flow: `pbox bundle build` (downloads the artifacts for the profile), `pbox bundle verify` (SHA-256 and size), `pbox bundle install` (copies models, imports Bibles).
3. Show progress ("Downloading speech model 2 of 9, 41%"). Allow resume, since the files are large.
4. On any checksum failure, delete that file and retry once, then stop with a plain message.
5. Run `pbox selftest`, then open the console.

**Gaps to close before release (need the app code owner):** a progress callback and resumable downloads (the code prints to the console today), pinned checksums in the manifest, an "open console" command for shortcuts, and macOS in the hardware probe and profile list.

## The server as a child process (for wrappers such as the Mac app)

Checked on this snapshot (CPU-smoke profile, Linux, 2026-12-07):

1. **Data folder:** `--data-dir DIR` (before the subcommand) or the `PBOX_DATA_DIR` environment variable.
2. **Port:** `pbox serve --port N`; `--https-port 0` turns HTTPS off.
3. **Health:** `GET /healthz` returns HTTP 200 and the text `ok` with no sign-in. (There is no `/health`; it returns 404.)
4. **Clean stop:** `SIGTERM` ended the server in about a second (graceful uvicorn shutdown, then the runtime shuts down).
5. Bind address comes from the profile or `site.toml` (`box.host`); there is no `--host` flag.

## Licensing watch-list for what gets bundled

- **Piper (`piper-tts`).** PyPI versions 1.3.0 and later (the maintained `piper1-gpl` project) are **GPL-3.0-or-later**. Version 1.2.0 (the older rhasspy project, now archived) was MIT. `pyproject.toml` says `piper-tts>=1.2`, which resolves to the GPL release (1.9.0 is installed on the dev rig). Bundling a GPL wheel in an installer is redistribution of GPL code.
  **Decision needed before any installer ships:** (a) pin `piper-tts==1.2.0` if it works for us, (b) run Piper as a separate program and comply with the GPL for that part, or (c) use another permissive voice engine. Ask a lawyer.
- **Gemma terms** must be shipped with TranslateGemma files and Google's prohibited-use policy applied.
- **Python:** the embedded Windows Python is PSF-licensed; python-build-standalone is CPython with build scripts under MPL-2.0. Ship their license texts.
- **Mac speech and translation runtimes** (checked 2026-12-07): whisper.cpp, llama.cpp and Ollama are MIT; faster-whisper and mlx-whisper are MIT. Chatterbox is MIT, but running it on the Mac GPU (MPS) is **not verified**.
- **Fonts:** Inter and Source Serif 4 (OFL) are already in the repo with license texts.
- **Credit-line licenses:** CC-BY / CC-BY-SA voices and Bibles need their credit lines in the installer's About page.

## Code signing

| Platform | What is needed | Cost |
|---|---|---|
| Windows | **SignPath Foundation** free open-source code signing (chosen by Nicholas, 2026-12-07). Microsoft Store MSIX later (see below). | Free. Until signed, SmartScreen warns on first run, and new signed files can warn until they build reputation. |
| macOS | **Developer ID Application** certificate, then notarization with `notarytool` using an App Store Connect (ASC) API key | The project has an Apple Developer account, so no added fee is planned. **The certificate is not created yet; the Account Holder must create it.** |

Signing secrets (certificate, password, ASC API key) live **only** as GitHub Actions secrets. They are never committed.
Signing or publishing anything needs maintainer approval.

### Later phase: Microsoft Store (MSIX), planned after SignPath

Nicholas chose **SignPath Foundation (free) for Windows signing now**, and the **Microsoft Store later**. The Store route is a later phase, not part of the first release.

- **What it gives:** if the app is published as an **MSIX** package through the Microsoft Store, Microsoft re-signs it after certification. No code-signing certificate is needed, and users who install from the Store see **no SmartScreen warning**. Developer registration is free for both individual and company accounts (since 2026, via https://storedeveloper.microsoft.com).
- **Limits:** it only covers installs **from the Store**. A copy downloaded from GitHub or carried on a USB stick is not Store-signed. Offline field boxes that never reach the Store still depend on SignPath-signed installers. The Store also reviews each submission, and the app must pass certification.
- **Work needed:** package the Windows app as MSIX (the current draft installer is Inno Setup, an EXE), create a free Company developer account for Cinder and Crown LLC, and prepare the Store listing. Needs maintainer approval before any submission.
- Sources: [Code signing options for Windows app developers](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options), [Publish to Microsoft Store as a company, free registration](https://blogs.windows.com/windowsdeveloper/2026/05/07/publish-to-microsoft-store-as-a-company-now-with-free-registration-and-faster-onboarding/).

## Release workflow

[`.github/workflows-disabled/release.yml`](../.github/workflows-disabled/release.yml) is a **disabled draft** that builds the Windows installer. The macOS build job lives next to it in [macos-build.yml](../.github/workflows-disabled/macos-build.yml) (hard-disabled with a manual trigger and 'if: false').
To enable it, a maintainer approves, then move it to `.github/workflows/`. It creates only a **draft** release.
