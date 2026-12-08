# Church tutorials, recorded with Playwright

These scripts make the videos and screenshots in [docs/tutorials](../../docs/tutorials/README.md).
They drive the **real** Pentecost Box web app in Chrome, like a person would, and record it.

## Run it

```bash
# from the repository root
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]" playwright pillow numpy
python -m playwright install ffmpeg                 # Playwright's own recorder (small download)
# also needed: Google Chrome (or set TUT_CHROME) and ffmpeg + ffprobe on PATH (with libass for captions)

python tutorials/playwright/make_tutorials.py       # records all six tutorials, then builds MP4s + GIF
python tutorials/playwright/make_tutorials.py 03-listener-phone      # or just one
python tutorials/playwright/postprocess.py --no-voice                 # build without narration
python tutorials/playwright/postprocess.py --gif                      # also rebuild the silent README GIF
```

### Narration (voiceover)

The spoken script is `narration.json`: one short line per step (keyed by the step's screenshot name), plus a line for
each title card and the end card. `voiceover.py` turns it into speech with ElevenLabs and saves the clips in
`assets/vo/` (committed, so rebuilding the videos needs no API key and spends nothing). It only makes clips that are
missing or whose words changed:

```bash
ELEVENLABS_API_KEY=... python tutorials/playwright/voiceover.py
```

The voice is an ElevenLabs stock voice ("Bella", premade; not a clone of a real person), model `eleven_multilingual_v2`.
`postprocess.py` places each line 0.35 s after its step begins. If a line is longer than its step, it holds the last
picture of that step until the line ends (so the video gets a little longer), and it moves the captions to match.
The mix is normalized to about -16 LUFS. Keep the narration honest: it describes the steps and never claims live timing.

It takes a few minutes. It starts a throw-away box on `127.0.0.1` (a random free port), records, and stops it. Nothing is installed on your box and no data is kept.

| Setting (environment variable) | Meaning | Default |
|---|---|---|
| `TUT_CHROME` | Path to Chrome | `/usr/bin/google-chrome` |
| `TUT_OUT` | Where raw videos and screenshots go | `tutorials/playwright/output` |
| `TUT_FONTDIR` | Optional folder with the Inter font for the burned-in captions (otherwise a system sans-serif, or an installed Inter, is used) | not set |
| `TUT_BIBLES` | Optional folder of public-domain Bible files to import into the demo box | not set |
| `FFMPEG` | ffmpeg command | `ffmpeg` |

## What it makes

- `docs/tutorials/media/01-...06-*.mp4`: title card, the recording with step captions burned in (white text, bottom of the picture), and an end card
  that credits "Pentecost Box by Cinder and Crown LLC — cinderandcrown.si". 1920x1080, H.264, with a spoken narration track (AAC, loudness-normalized to about -16 LUFS).
- `docs/tutorials/media/listener-flow.gif`: a short preview of the listener flow, used in the main README.
- `docs/tutorials/img/<tutorial>/*.jpg`: one screenshot per step, used in the guides.

## The six tutorials

| id | What it shows | View |
|---|---|---|
| `01-first-time-setup` | PIN, setup guide, languages, microphone, test sound, QR codes | operator, full screen |
| `02-sunday-service` | Sign in, Start, transcript, health lights, message, Stop | operator, full screen |
| `03-listener-phone` | Three phones pick Spanish, Portuguese and Farsi | three 390x844 phones |
| `04-bilingual-service` | English then Spanish from the preacher, two phones | operator + two phones |
| `05-troubleshooting` | No audio, a lost connection, microphone test, delays | operator + one phone |
| `06-print-quick-start` | Print the Quick Start, poster and table tent | operator, full screen |

## How it works, and what is a stand-in

Please be honest about this when you share the videos.

- `server.py` starts the real app (`create_app` and the real `Runtime`). The product code is not changed.
- There is no speech model or translation model in the demo box. `replay.py` supplies **stand-ins**:
  - the "speech recognizer" matches each piece of the practice recording to a short test clip and returns the words
    that the real Whisper model produced for that clip in a recorded run on an RTX 4080;
  - the "translator" looks up the translations that TranslateGemma produced in that same run;
  - the voice is a test tone, and the helper model is a mock.
- The test clips are in `assets/clips` (about 1 MB, a synthetic voice). `assets/recorded-run.json` holds the recorded translations.
  The two practice sermons are built from these clips when you run the scripts (`generated/`, not committed).
- So the **words** are real model output, replayed. The **timing** is not a measurement.
- Phones are shown as 390x844 pages inside one 1920x1080 "stage" page (`stage.py`), so each phone keeps its true size and the video stays sharp.
- The PIN `482913` and the church name "Grace Community Church" are demo values.

## Files

| File | What it does |
|---|---|
| `make_tutorials.py` | The one command |
| `record.py` | Runs the recording scripts |
| `flows.py` | The six tutorials, step by step (edit captions and steps here) |
| `common.py`, `stage.py`, `cursor.js` | Throw-away box, recorder, phone stage, on-screen pointer |
| `server.py`, `replay.py` | The demo server and the stand-ins |
| `postprocess.py` | ffmpeg: captions, title and end cards, narration, MP4s, GIF |
| `narration.json`, `voiceover.py`, `assets/vo/` | The voiceover script, the ElevenLabs step, and the clips |
| `contact_sheet.py` | Makes one picture of a finished video, to check it by eye |

## Add or change a tutorial

1. Add a function in `flows.py` and list it in `FLOWS`. Call `take.step("caption", "shot-name")` at each step.
2. Add its title in `TUTORIALS` in `postprocess.py`.
3. Run `python tutorials/playwright/make_tutorials.py <id>`, then write the guide in `docs/tutorials/`.
4. Check the video with `contact_sheet.py`.
