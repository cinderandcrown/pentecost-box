# Contributing to Pentecost Box

Thank you. This project exists to spread the Gospel of Jesus Christ to all the nations ([MISSION.md](MISSION.md)). Careful, honest work helps churches and missionaries who trust it.

Please read the [Code of Conduct](CODE_OF_CONDUCT.md) first.

## Ways to help

1. **Field reports** (what worked and did not at a real service). Use the "Field report" issue. Do not include identifying details about people or places that could be unsafe.
2. **Native-speaker review** of translations and glossaries.
3. **Add a language** ([docs/ADD_A_LANGUAGE.md](docs/ADD_A_LANGUAGE.md)) or **a Bible** ([docs/ADD_A_BIBLE.md](docs/ADD_A_BIBLE.md)).
4. Code, tests, documentation, accessibility and UI.

## Set up

```bash
git clone https://github.com/cinderandcrown/pentecost-box.git && cd pentecost-box
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
pbox selftest
```

## Keep the tests green

`pytest` and `pbox selftest` must pass before you open a pull request. CI runs both on Ubuntu and Windows with the CPU-smoke profile (no model downloads). Add a test for every fix or feature.
Use Python 3.10 features only (the Jetson runs JetPack 6 with Python 3.10: no `tomllib`, `TaskGroup` or `asyncio.timeout`).

## Sign off your commits (DCO, recommended)

Add a sign-off line to each commit with `git commit -s`. It says you have the right to submit the work under Apache-2.0
([Developer Certificate of Origin](https://developercertificate.org/)).

## Rules for this project

1. **Never online.** Model servers listen only on `127.0.0.1`. Only the web port listens on the network. Field mode makes no outbound connections and sends no telemetry. Do not add analytics, crash reporters or update checks to Field mode.
2. **Scripture comes only from licensed or public-domain Bible files**, looked up by verse id. Never let a model write or rephrase a verse.
3. **Nothing stored on listeners' phones** (no cookies, no local storage on the listener page).
4. **No secrets or personal data** in commits, tests or issues: no PINs, keys, certificates, Bible files, model weights, rig paths with names, or home IP addresses.
5. **Do not change the TranslateGemma chat template.** It is rendered exactly and sent raw.
6. **Licenses.** New code is Apache-2.0. Do not add AGPL code. Check the license of every new dependency, model and voice; GPL dependencies need a discussion first (see the Piper note in [docs/INSTALLER_PLAN.md](docs/INSTALLER_PLAN.md)).
7. **Do not use the "Pentecost Box" name or flame logo for a fork** ([TRADEMARKS.md](TRADEMARKS.md)).

## Banned models

These have non-commercial or unclear licenses and must **not** be added, bundled or recommended:

- Translation and speech: **NLLB-200**, **SeamlessStreaming**, **Aya Expanse**, **Hibiki-Zero**.
- Voices: **XTTS-v2**, **MMS-TTS**, **OmniVoice**, and the Piper voices **en_US ryan**, **ko_KR kss** and **hi_IN pratham**. (The manifest also leaves out zh_CN huayan, ru_RU irina, ar_JO kareem, sw_CD lanfrica and en_US lessac because their dataset licenses are non-commercial or unknown.)

A model can be added only if its license allows commercial use and redistribution, and you cite the license page and date in the pull request.

## Pull requests

1. Open an issue first for anything large.
2. Keep a pull request to one change. Describe what you tested and on what hardware. Do not claim speed or accuracy numbers you did not measure.
3. Update the docs and [LANGUAGES.md](docs/LANGUAGES.md) or [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) if you add a language, voice or model.
4. A maintainer reviews every pull request. By contributing you agree your work is licensed under Apache-2.0.

## Security

Do not report vulnerabilities in public issues. See [SECURITY.md](SECURITY.md).
