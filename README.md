<p align="center">
  <img src="pentecost_box/web/common/mark.svg" alt="Pentecost Box flame mark" width="72">
</p>

<h1 align="center">Pentecost Box</h1>

<p align="center"><strong>Live sermon translation that works with no internet.</strong><br>
The pastor speaks. Every phone in the room shows captions, exact Scripture and spoken audio in its own language.</p>

<p align="center"><strong>New here? <a href="docs/START_HERE.md">Start here</a></strong>: what to buy, one command to install, and your first Sunday.</p>

> **Mission.** This device is specifically to spread the Gospel of Jesus Christ to all the nations.
>
> *"Therefore go and make disciples of all nations, baptizing them in the name of the Father and of the Son and of the Holy Spirit, and teaching them to obey all that I have commanded you. And surely I am with you always, even to the end of the age."*
> Matthew 28:19-20, Berean Standard Bible (public domain)
>
> Read more in [MISSION.md](MISSION.md).

[![CI](https://github.com/cinderandcrown/pentecost-box/actions/workflows/ci.yml/badge.svg)](https://github.com/cinderandcrown/pentecost-box/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

> **Status: pre-release (v0.1.0).** The code is open (Apache-2.0). The signed one-file installers are not released yet; see [LAUNCH_CHECKLIST.md](LAUNCH_CHECKLIST.md).
> Only the RTX 4080 setup has been measured on real hardware. Other rigs are estimates.

## Why churches use it

- **It works with no internet.** The box makes its own Wi-Fi network. Nothing about your service goes online.
- **It is private.** No accounts, no cloud, no telemetry in Field mode. Nothing is stored on listeners' phones.
- **Many languages at once.** One sermon, `42` listener languages in the table, each phone in its own language, with captions and spoken audio.
- **Easy on Sunday.** Listeners scan a QR code and tap Listen. There is no app to install. A volunteer presses Start.
- **Free and open.** Apache-2.0.

## Demo

<p align="center">
  <img src="docs/tutorials/media/listener-flow.gif" alt="Three phones listening to one sermon in Spanish, Portuguese and Farsi" width="720">
</p>

Three phones, three languages, one sermon: each person scans the QR code, picks a language and taps Listen.

**This is a demo recording, not a live service.** The screens are the real Pentecost Box pages, driven by [Playwright](tutorials/playwright/README.md).
The demo box has no models, so a stand-in replays words and translations that the real models (Whisper and TranslateGemma) produced in a recorded
test run on an RTX 4080. The timing is not a measurement. The GIF is silent; the [tutorial videos](docs/tutorials/README.md) have a spoken guide.

## Tutorials for churches

Step-by-step guides with screenshots and a video for each. Written for volunteers, not engineers.

1. [Set up Pentecost Box for the first time](docs/tutorials/01-first-time-setup.md)
2. [Run a Sunday service](docs/tutorials/02-sunday-service.md)
3. [Listen on your phone](docs/tutorials/03-listener-phone.md) (for the congregation)
4. [A bilingual service (English and Spanish)](docs/tutorials/04-bilingual-service.md)
5. [When something goes wrong](docs/tutorials/05-troubleshooting.md)
6. [Print the Quick Start, poster and table tent](docs/tutorials/06-print-quick-start.md)

All of them, with the videos: [docs/tutorials](docs/tutorials/README.md).

## What it does

1. **Listens** to the pastor through the soundboard, an HDMI capture, a USB mic, or a *pulpit phone* (a phone used as the microphone).
2. **Writes captions** in each listener's language, usually within about a second (see [Measured results](#measured-results)).
3. **Shows exact Scripture.** When the pastor quotes a verse, the phone shows the verse from a licensed Bible file in that language, never a machine rewrite.
4. **Speaks** the translation with a local voice, and keeps playing in a pocket if the listener wants.
5. **Runs offline.** The box makes its own Wi-Fi network. Listeners scan a QR code, pick a language and tap Listen. No app, no account, nothing stored on the phone.

## Features

- Speech recognition: Whisper large-v3-turbo (MIT).
- Translation: TranslateGemma 4B / 12B / 27B (Gemma Terms of Use) through llama.cpp or Ollama.
- Voices: Piper (CPU) and Chatterbox Multilingual (GPU, MIT).
- `42` listener languages in the table, in three quality tiers (launch, beta, captions only). See [docs/LANGUAGES.md](docs/LANGUAGES.md).
- Scripture lookup by verse id from licensed or public-domain Bibles.
- Console for the operator (PIN protected), listener page, pulpit phone page, and a phone setup page with QR codes.
- Helpers (agents): Supervisor, Conductor, Scripture, Quality, Scribe, Steward, Forge and Bench.
- Field mode (default): no outbound connections and no telemetry. Hard-checked at startup.
- Saved sessions are encrypted on the box. A quick wipe removes sessions and the key.

## How it works

```mermaid
flowchart LR
    A[Soundboard / HDMI / USB mic / pulpit phone] --> B[Voice detection + sentence splitter]
    B --> C[Whisper speech to text]
    C --> D{Is the sentence a quoted verse?}
    D -- yes --> E[Scripture card from the licensed Bible file]
    D -- no --> F[TranslateGemma translation + glossary check]
    F --> G[Piper or Chatterbox voice]
    E --> H[Listener hub]
    F --> H
    G --> H
    H --> I[Phones on the box's Wi-Fi: captions, verse cards, audio]
    H --> J[Operator console]
```

Model servers listen only on `127.0.0.1`. Only the web port listens on the network. More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Screenshots

Captured on the test profile with stand-in text (the models were not running), to show the layout.

| Listener, waiting | Listener, live | Operator console |
|---|---|---|
| <img src="docs/images/listener-idle-390x844.png" width="220"> | <img src="docs/images/listener-live-390x844.png" width="220"> | <img src="docs/images/console-live-1280x800.png" width="420"> |

| Console sign-in | Pulpit phone | Phone setup |
|---|---|---|
| <img src="docs/images/console-pin-390x844.png" width="220"> | <img src="docs/images/pulpit-ready-390x844.png" width="220"> | <img src="docs/images/setup-390x844.png" width="220"> |

## Measured results

Only measured numbers are listed. Everything else is marked as an estimate.

| What | Result | Hardware and test |
|---|---|---|
| Caption delay, median | **about 0.7 s** (0.68 s) | RTX 4080 16 GB, Windows 11, Spanish, a 158 s English test sermon (synthetic voice), 51 captions |
| Caption delay, 90th percentile | 1.79 s | same test |
| Three languages at once (Spanish, Persian, Arabic) | no errors; 95th percentile delay at most 2.03 s | RTX 4080 16 GB, 2-minute clip, bench run 2026-12-06 |
| Test suite | 201 tests pass; `pbox selftest` passes | this snapshot, CPU-smoke profile |

The test sermon was a synthetic recording, not a real service. Real-room audio, other languages and other
hardware are not yet measured. Translation accuracy has not yet been reviewed by native speakers.

## Hardware profiles

| Profile | Hardware | Translator | Speech | Voices | Languages at once |
|---|---|---|---|---|---|
| `field-jetson-orin-nano` | Jetson Orin Nano Super 8 GB | TranslateGemma 4B Q4 | Whisper large-v3-turbo q5 | Piper | 1-2 (estimate) |
| `value-rtx5060ti-16gb` | PC + RTX 5060 Ti 16 GB | TranslateGemma 12B Q4 (+4B fallback) | Whisper large-v3-turbo fp16 | Piper | 3-6 (estimate) |
| `high-gx10-128gb` | ASUS GX10 / DGX Spark 128 GB | TranslateGemma 27B Q8 (+12B fallback) | Whisper large-v3 | Chatterbox | 10+ (estimate) |
| `dev-rtx4080-windows` | PC + RTX 4080 16 GB (developer rig) | Ollama | Whisper server on :8881 | Piper / Chatterbox | 3 measured, 4-8 estimate |
| `mac-apple-silicon` | Mac mini or other Apple Silicon Mac | TranslateGemma 4B Q4 via llama.cpp (Metal) | whisper.cpp (Metal) | none by default (captions only) | **untested**, no numbers claimed |
| `cpu-smoke` | any computer | stand-ins | stand-ins | tones | testing only, does not translate |

Details in [docs/HARDWARE.md](docs/HARDWARE.md). A full rig guide is being written.

## Quick start

### One command (Windows, Mac, Linux)

The easy install checks your hardware, downloads the right models (with checksums), and starts the box on port 8090.
No administrator password. Guide for volunteers: [docs/START_HERE.md](docs/START_HERE.md). Details: [install/easy](install/easy/README.md).

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/cinderandcrown/pentecost-box/main/install/easy/install.ps1 | iex
```

```bash
# Mac or Linux (Terminal)
curl -fsSL https://raw.githubusercontent.com/cinderandcrown/pentecost-box/main/install/easy/install.sh | bash
```

Docker Compose on a Linux server: [install/docker](install/docker/README.md).

### Try it on any computer (about 2 minutes, no models, no GPU)

```bash
git clone https://github.com/cinderandcrown/pentecost-box.git && cd pentecost-box
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pbox --profile cpu-smoke serve --port 8080         # console: /console   listener: /
```

The test profile uses stand-ins, so it shows the pages and flow but does not translate.

### Windows (church PC with an NVIDIA RTX card)

Goal: **download, double-click, done.** See [docs/INSTALL.md](docs/INSTALL.md). The signed one-file installer is planned
and **not released yet** (scaffolding is in [packaging/windows](packaging/windows)). Until then, use the offline install
drive path described in INSTALL.md.

### Mac (Apple Silicon, for example a Mac mini)

**macOS app: see [packaging/macos/README.md](packaging/macos/README.md).** It is written but **not built or tested on a Mac yet**. The Mac section of [docs/INSTALL.md](docs/INSTALL.md) has the planned steps.

### Field box (Jetson or mini PC, no internet)

```bash
sudo bash install/install.sh        # from the install drive; picks the profile and starts the service
```

See [docs/FIELD_SETUP.md](docs/FIELD_SETUP.md) and the field image plan in [packaging/field](packaging/field).

### For a non-technical volunteer

[docs/QUICK_START.md](docs/QUICK_START.md) is written for someone who has never run a server.

## Languages and Bibles

The full table of `42` languages, with voice and quality tier, is in [docs/LANGUAGES.md](docs/LANGUAGES.md).
Scripture text is never stored in this repository. Each Bible is imported from its publisher.

| Bible | Language | License |
|---|---|---|
| Berean Standard Bible (BSB) | English | Public domain (dedicated 2023-04-30) |
| World English Bible (WEB) | English | Public domain |
| Reina-Valera 1909 (RV1909) | Spanish | Public domain |
| Smith & Van Dyck (SVD) | Arabic | Public domain |
| Old Persian Version (OPV) | Persian | Public domain |
| Louis Segond 1910 (LSG) | French | Public domain |
| Chinese Union Version, Simplified (CUVS) | Chinese | Public domain |
| Bíblia Portuguesa Mundial (BPM) | Portuguese (Brazil) | Public domain |

Bíblia Livre Para Todos (CC BY-SA 4.0) is listed in the manifest but is **not shipped**, because the file holds only the New Testament.
NLT, NKJV and ESV need publisher licenses and are not included. To add a Bible, see [docs/ADD_A_BIBLE.md](docs/ADD_A_BIBLE.md).
To add a language, see [docs/ADD_A_LANGUAGE.md](docs/ADD_A_LANGUAGE.md).

## Field mode and Connected mode

| | Field mode (default) | Connected mode |
|---|---|---|
| Internet | never used | opt-in, for open countries only |
| Outbound connections | none, no telemetry, no update checks | only what the operator turns on |
| Allowed on field profiles | always | refused at startup |
| Status | built and enforced | **design only, not built** |

See [docs/CONNECTED_MODE.md](docs/CONNECTED_MODE.md).

## FAQ

**Does it need the internet?** No. Install once (or from an install drive), then it runs with no internet at all.

**Do listeners need an app?** No. They scan a QR code and use their phone's browser.

**Is anything stored on listeners' phones?** No. The listener page uses no cookies or local storage.

**Is the translation perfect?** No. It is machine translation, and Scripture comes from Bible files, not from the machine.
Native-speaker review is part of our launch plan. Please send a field report if you find a mistake.

**Can the phone be the microphone?** Yes, with a one-time certificate step so the browser allows the mic. On iPhone the pulpit page must stay on screen.

**Is it safe for closed countries?** It is designed to leave no trace online, but no software is risk-free. Read [SECURITY.md](SECURITY.md) and get local advice first.

**Can I use it commercially or fork it?** The code is Apache-2.0, so yes. The name and logo are not licensed for forks, see [TRADEMARKS.md](TRADEMARKS.md).

**What may I not put on it?** The models listed in [CONTRIBUTING.md](CONTRIBUTING.md#banned-models) (non-commercial licenses) are not allowed.

## Develop and test

```bash
pip install -e ".[dev]"
pytest                    # unit and API tests, no models needed
pbox selftest             # end-to-end with stand-in models
```

The church tutorials (videos and screenshots) are made by [tutorials/playwright](tutorials/playwright/README.md).

## Contributing

We welcome code, documentation, translations review and field reports. Start with [CONTRIBUTING.md](CONTRIBUTING.md).
Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). For help, see [SUPPORT.md](SUPPORT.md). For security, see [SECURITY.md](SECURITY.md).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Third-party parts keep their own licenses, listed in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). The "Pentecost Box" name and flame logo are reserved: [TRADEMARKS.md](TRADEMARKS.md).

## Code signing policy

Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).

**Team roles**

| Role | Who |
|---|---|
| Committers and reviewers | The repository owner, [@cinderandcrown](https://github.com/cinderandcrown) (Cinder and Crown LLC). Every change from someone who is not a committer is reviewed before it is merged. |
| Approvers | The repository owner, [@cinderandcrown](https://github.com/cinderandcrown) (Cinder and Crown LLC). Each signing request is approved by hand before a release is signed. |

See [.github/CODEOWNERS](.github/CODEOWNERS) for the ownership of the files in this repository.

**Privacy policy**

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

Pentecost Box is built to work offline (Field mode). On first run, or when a volunteer chooses to, it can download speech, translation and voice model files from their publishers. Those downloads are started by the person installing or operating the box.

## Credit

Pentecost Box is created by **Nicholas Will** and **Cinder and Crown LLC** ([cinderandcrown.si](https://cinderandcrown.si)).
Copyright 2026 Cinder and Crown LLC. If you build on it, the Apache-2.0 license asks you to keep the NOTICE file.
