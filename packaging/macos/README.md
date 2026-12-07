# macOS app (placeholder)

**In progress: SwiftUI MenuBarExtra wrapper launching a bundled Python runtime; models in Application Support.**

Owner: Fire Fox (another agent). Nothing is built in this repository yet, and nothing here has been tested on a Mac.
Do not build the app from this folder until Fire Fox's work is merged.

## What the wrapper can rely on (checked 2026-12-07 on a Linux build of this snapshot)

| Need | How it works today |
|---|---|
| Data folder | `pbox --data-dir DIR serve` (the option goes before the subcommand) or the `PBOX_DATA_DIR` environment variable. Planned location: `~/Library/Application Support/PentecostBox`. |
| Port | `pbox serve --port N`; `--https-port 0` turns HTTPS off. |
| Health check | `GET /healthz` returns 200 and `ok`, no sign-in. (Not `/health`: that is 404.) |
| Clean stop | `SIGTERM` stopped the server in about a second, with a normal exit. |
| Profile | proposed [`mac-apple-silicon`](proposed-profile/mac-apple-silicon.toml); not yet in the app's profile list. |

## Not yet in the app (needs the code owner)

1. A `darwin` case in the hardware probe (`pentecost_box/hw/probe.py`), and the profile above added to `pentecost_box/profiles/` with its manifest entries.
2. A progress callback for downloads, so the wrapper can show a progress bar.
3. An optional `/healthz` alias named `/health`, if the wrapper prefers it.

## Plan (owned by Fire Fox)

- Menu-bar app (SwiftUI `MenuBarExtra`) that starts and stops the bundled Python server, shows status, opens the console, and offers "Start when I sign in" (a launchd login item).
- Models are downloaded on first run into Application Support and checked with SHA-256.
- A drag-to-Applications `.dmg`, signed with a **Developer ID Application** certificate and notarized with `notarytool` using an App Store Connect API key.
  The certificate is **not created yet**. Nicholas must create it as Account Holder. Keys live only as GitHub Actions secrets.
- The macOS build job goes into [.github/workflows-disabled/release.yml](../../.github/workflows-disabled/release.yml), added by Fire Fox, and stays disabled until Nicholas approves.

## The macOS firewall question, in plain words

The first time the app starts, macOS may ask: *"Do you want the application Pentecost Box to accept incoming network connections?"*
Click **Allow**. It lets the phones on your Wi-Fi reach the box. It does not open the box to the internet.

## Licensing of the Mac runtimes (checked 2026-12-07)

whisper.cpp, llama.cpp and Ollama: MIT. faster-whisper and mlx-whisper: MIT. py2app: MIT or PSF. Briefcase: BSD-3-Clause.
python-build-standalone: build scripts MPL-2.0 (CPython itself is under the PSF license). Piper on PyPI 1.3+ is GPL-3.0-or-later, see [../../docs/INSTALLER_PLAN.md](../../docs/INSTALLER_PLAN.md).
