# Pentecost Box tutorials for churches

Short guides and videos for the people who run Pentecost Box on Sunday, and for the people who listen.
Each guide has numbered steps, plain words and screenshots. Each has a narrated video you can show your team.

| # | Tutorial | For | Video | Length |
|---|---|---|---|---|
| 1 | [Set up Pentecost Box for the first time](01-first-time-setup.md) | The volunteer who sets up the box | [MP4](media/01-first-time-setup.mp4) | 1 min 26 s |
| 2 | [Run a Sunday service](02-sunday-service.md) | The pastor or the operator | [MP4](media/02-sunday-service.mp4) | 1 min 30 s |
| 3 | [Listen on your phone](03-listener-phone.md) | The congregation | [MP4](media/03-listener-phone.mp4) | 1 min 8 s |
| 4 | [A bilingual service (English and Spanish)](04-bilingual-service.md) | Churches with more than one language in a sermon | [MP4](media/04-bilingual-service.mp4) | 1 min 16 s |
| 5 | [When something goes wrong](05-troubleshooting.md) | The operator and helpers | [MP4](media/05-troubleshooting.mp4) | 1 min 19 s |
| 6 | [Print the Quick Start, poster and table tent](06-print-quick-start.md) | The volunteer who gets the room ready | [MP4](media/06-print-quick-start.mp4) | 54 s |

![Three phones listening in Spanish, Portuguese and Farsi](media/listener-flow.gif)

## Where to start

- **Setting up?** Start with tutorial 1, then 2.
- **A listener with a phone?** Tutorial 3 is for you. Ask your church for the QR code.
- **Something broke on Sunday?** Go to tutorial 5.
- A one-page checklist for the volunteer is in [Quick start for a volunteer](../QUICK_START.md).

## How these videos were made

Please read this part. We want to be honest about what you are watching.

- **The screens are real.** A script drives the real Pentecost Box web pages in a browser, with [Playwright](https://playwright.dev). It clicks and types like a person would.
- **The box in the videos is a demo box.** The computer that made the videos has no graphics card and no speech or translation models.
  So the box runs the real server, with **stand-in** parts for listening and translating.
  The stand-in "listener" recognizes a practice recording of a short sermon. The stand-in "translator" looks up translations that the real
  models produced earlier, in a recorded test run on an RTX 4080 (Whisper and TranslateGemma). The translated voices in the demo are test tones, so the videos do not play them.
- **The narrator is a synthetic voice.** Each video has a short spoken guide, made with an ElevenLabs stock text-to-speech
  voice (not a copy of any real person). The script is in [`tutorials/playwright/narration.json`](../../tutorials/playwright/narration.json).
  Where a spoken line is longer than the step, the picture pauses so the narration fits.
- **So the words you see are real model output, replayed.** The timing in the videos is **not** a measurement. For measured numbers, see the
  [README](../../README.md#measured-results).
- **Nothing here is a real church service.** The church name "Grace Community Church" and the address `192.168.1.5` are examples.
  The PIN used in the videos is a throw-away demo PIN.
- **Your box will look the same, but real.** With the models installed, the same screens show a real microphone, real translations and real voices.

## Make the videos yourself

The scripts are in [`tutorials/playwright`](../../tutorials/playwright/README.md). One command records and builds all the videos:

```bash
python tutorials/playwright/make_tutorials.py
```

## Large files

The six videos and the preview GIF together are about 14 MB, so they are stored in the repository. GitHub's limit for one file is 100 MB.
If you add longer or higher-quality videos, put them on a GitHub Release or use Git LFS instead of committing them.

---

Pentecost Box by Cinder and Crown LLC — [cinderandcrown.si](https://cinderandcrown.si). Apache-2.0.
