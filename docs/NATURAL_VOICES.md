# Natural voices

The box speaks translations with a natural voice server. It is a **separate program** (own Python environment, listens on `127.0.0.1:8885` only). The box talks to it over local HTTP. If it is missing, slow, or fails, the box falls back to Piper (if installed) and then to captions only. Nobody hears silence without the screen saying why.

## Which voice speaks which language (default routing)

| Languages | Voice | Where it runs | Voice licence |
|---|---|---|---|
| English, Spanish, Portuguese, French | Kokoro 82M (en `am_michael`, es `em_alex`, pt `pm_alex`, fr `ff_siwis`) | CPU, about 0.17x real time, no GPU memory | Apache-2.0 (French voice needs the SIWIS CC BY credit) |
| Arabic, Chinese and every other language Chatterbox supports | Chatterbox Multilingual | GPU, about 3.5 GB resident | MIT |
| Persian (fa), Vietnamese (vi) | Piper (only if installed) | CPU, separate program | Voice-specific, see THIRD_PARTY_LICENSES.md |

Change this in `tts-server.json` (`routes`). Putting `"chatterbox"` for every language is the pure-MIT choice but slower (see below).

## Why Kokoro is the default for en/es/pt/fr (honest tradeoff)

Measured 2026-12-07 on the RTX 4080 rig, 158 s English sermon, 52 spoken Spanish sentences, Whisper, translation and voice all sharing the GPU:

| Voice | Caption delay median / p90 / max | **Audio delay** median / p90 / max | Peak VRAM in the run |
|---|---|---|---|
| Piper v4 (in-process, old default) | 0.73 / 1.87 / 2.14 s | 0.80 / 1.91 / 2.85 s | 11,274 MiB |
| Natural (Kokoro es + Chatterbox preloaded) | 0.72 / 1.86 / 2.03 s | 1.30 / 2.20 / 2.70 s | 14,847 MiB (about 3.5 GB is Chatterbox resident; Kokoro adds about 0) |
| Chatterbox forced for Spanish | n/a | 5.53 / 8.51 / 8.76 s | same as above |

Chatterbox is limited by GPU kernel launches, not memory. It runs near real time when idle and slower than real time when the GPU is shared, so it backs up in a live service. The box notices (backlog, timeouts, rolling median) and drops that language to the fallback for 60 s, then tries again.

Piper started as a separate command costs about 0.5 s more per sentence than the old in-process version.

## What is measured, and what is not

WER by Whisper round trip: Kokoro English 1.3 %, Chatterbox English 1.6 %. UTMOS estimates: 3.98 and 3.68. These are only proxies. **Nobody has listened to these voices on the church speaker system yet.** Listen to `ab_es_20s.mp3` (Piper, one second gap, natural) and `sermon_en_natural.mp3` before deciding.

## Licence notes

See THIRD_PARTY_LICENSES.md, section "Flagged for a lawyer". Short version: Chatterbox is MIT; Kokoro's model is Apache-2.0 but its runtime pulls GPL phonemizer and espeak-ng; Piper is GPL and is only ever started as an external command, never imported.

## Start, stop, and check

* Start: `install/windows/start-natural-voice.ps1`
* Check: `curl http://127.0.0.1:8885/health`
* Console: Help → "Speaking voice" shows which engine each language is using right now.
