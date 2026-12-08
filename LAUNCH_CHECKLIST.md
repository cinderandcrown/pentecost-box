# Launch checklist

The repository went public on 2026-12-07. This list tracks what is still open for a full v1.0 launch.

## Still open

- [ ] **Final app code merge.** This repo is a snapshot of the app taken on 2026-12-07 (base commit
      plus the sync-v2..v6b overlays). App code is still changing (natural voices, setup wizard).
      Rebase onto the final code, then re-run pytest, `pbox selftest` and the gitleaks scan.
- [ ] **Repo-level cleanup of app files** (partly done in the pre-release scrub):
  - [x] Web footers now say "Cinder and Crown LLC"; personal names, a home LAN IP and a private model name were removed from tests, comments and profiles.
  - [ ] Add SPDX headers (`# SPDX-License-Identifier: Apache-2.0`) to Python files (a later pass).
  - [ ] Fix the 23 unused imports and 2 unused variables ruff reports (CI currently checks only real errors).
  - [ ] `install/windows/install.ps1` opens its firewall rule on `-Profile Any`; change it to `Private` and `LocalSubnet`, as docs/FIELD_SETUP.md says.
- [x] **Church tutorials and a demo GIF** (six Playwright-recorded videos in `docs/tutorials/`, made on stand-in models with replayed words from a recorded rig run; labelled as a demo recording).
- [ ] **Live demo video** of a real translated sermon on the rig (nothing fake is committed; the tutorials above say they are demo recordings).
- [ ] **Native-speaker review** of each language, starting with Spanish, Portuguese (pt-BR), Persian, Arabic and Chinese.
      Target: 95% of meaning correct and zero glossary errors.
- [ ] **Real-hardware measurements** for the 5060 Ti, Jetson Orin Nano and GX10 profiles. Only the RTX 4080 has numbers today.
- [ ] **Installers** (scaffolding and plans only so far; see `packaging/` and docs/INSTALLER_PLAN.md). Not built against final code on purpose.
  - [ ] Windows: build the Inno Setup installer against the final code and test on a clean Windows 11 PC (embedded Python 3.12, offline wheels, first-run downloader, shortcuts, auto-start choice).
  - [ ] Linux field box: test the one-line installer on a real Jetson and a mini PC; decide whether a flashable image is allowed (NVIDIA terms).
  - [ ] **macOS:** SwiftUI menu-bar app with a bundled Python runtime, models in Application Support, drag-to-Applications dmg. Test on a real Apple Silicon Mac; the `mac-apple-silicon` profile is a proposal and **untested**. Needs app work by the code owner: a darwin hardware probe, the profile plus manifest entries, and a download progress callback.
  - [ ] The macOS build job is drafted and hard-disabled (.github/workflows-disabled/macos-build.yml). Enabling it costs paid macOS minutes on a private repo, so it needs maintainer approval.
  - [ ] Mac first run: have the app call packaging/macos/scripts/first-run-models.sh; confirm the pinned llama.cpp and whisper.cpp helper programs run on Apple Silicon.
  - [ ] Show a progress UI, make downloads resumable, and pin SHA-256 values in the manifest (today they are recorded at bundle-build time).
  - [ ] Enable the release workflow (`.github/workflows-disabled/release.yml`) only after a maintainer approves. It only creates a draft release.
- [ ] **Piper license decision (blocks any installer).** See docs/PIPER_LICENSING.md. The `piper-tts>=1.2` dependency resolves to 1.3 and later, which is **GPL-3.0-or-later** (1.2.0 was MIT). Pin 1.2.0, isolate Piper as a separate program, or switch engines. Ask a lawyer.
- [ ] **Code signing.**
  - [ ] **Windows certificate: a purchase, needs maintainer approval.** Until the installer is signed, SmartScreen warns on first run.
  - [ ] **macOS: Apple Developer account exists (confirmed by the maintainers), so no added fee is planned.** The **Developer ID Application certificate is not created yet; the Account Holder must create it.** Notarization uses `notarytool` with an App Store Connect (ASC) API key. Store the certificate and key only as GitHub Actions secrets. Never commit them. Nothing is signed or published without maintainer approval.
- [ ] **Name and trademark.** Decide whether to file for "Pentecost Box" and the flame logo (none filed). Check the name is clear first.
- [x] **License sign-off.** Apache-2.0 with the NOTICE file crediting Nicholas Will and Cinder and Crown LLC (approved 2026-12-07).
- [ ] **Paid Bible licenses** (NLT, NKJV, ESV) are not included and need publisher agreements.
- [ ] **Lawyer review** before any deployment in a sanctioned or closed country, and for export rules.
- [ ] **Security policy contact** confirmed (info@cinderandcrown.com) and GitHub private vulnerability reporting turned on at publish time.
- [ ] **Fill in FUNDING.yml** only if the maintainers set up accounts (no accounts exist today).
- [ ] **Announcement plan** (below).

## Announcement plan (draft)

1. Day -7: a few trusted pastors and missionaries test a private release and send field reports.
2. Day 0: make the repo public, publish the signed installer as a release, post the demo video.
3. Day 0: a short post from the Cinder and Crown accounts and a note to mission organizations the maintainers choose.
4. Day +7: review issues, publish a first "add my language" call.

## Done in this prep pass

- [x] Apache-2.0 LICENSE, NOTICE, TRADEMARKS.md, MISSION.md
- [x] README, docs, community files, issue and PR templates
- [x] CI (pytest + selftest on Ubuntu and Windows), CodeQL, Dependabot, release workflow draft (disabled)
- [x] Secret scan of the full history and the working tree (no findings)
