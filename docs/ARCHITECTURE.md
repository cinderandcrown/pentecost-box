# Architecture

The full design is in [BUILD_PLAN.md](BUILD_PLAN.md). This is the short version.

```mermaid
flowchart TB
    subgraph Box["One computer (the box)"]
      IN[Audio in] --> VAD[VAD + segmenter]
      VAD --> ASR[ASR: Whisper]
      ASR --> SA[Sentence assembler]
      SA --> SM[Scripture matcher]
      SA --> W[Per-language workers]
      W --> MT[TranslateGemma + glossary check]
      MT --> TTS[TTS: Piper / Chatterbox]
      SM --> BUS((Event bus))
      MT --> BUS
      TTS --> BUS
      BUS --> HUB[Listener hub: WebSocket + MP3 pocket stream]
      BUS --> CON[Console feed]
      BUS --> AG[Agents + Scribe]
    end
    HUB -->|box's own Wi-Fi| PH[Listener phones]
    CON --> OP[Operator]
```

## Rules that shape the code

1. **One process** (`pbox serve`) runs the engine, web server and agents on asyncio.
2. **Model servers are separate local processes** on `127.0.0.1` (llama.cpp, whisper.cpp). Only the web port listens on the network.
3. **Each language has its own queue.** A slow language never stalls the others; a lagging worker merges waiting sentences.
4. **Scripture is looked up, not generated.** When a whole sentence is a quoted verse, its machine translation is hidden and the verse card replaces it.
5. **Real-time control is deterministic code.** LLMs are used only where language judgment is needed.
6. **Field mode never connects out**, checked at startup.

## Folders

| Folder | What |
|---|---|
| `pentecost_box/audio` | capture, VAD, segmenter, codec, pulpit phone input |
| `pentecost_box/asr` | speech-to-text backends |
| `pentecost_box/mt` | TranslateGemma prompt, glossary |
| `pentecost_box/tts` | Piper and natural-voice engines |
| `pentecost_box/scripture` | books, number parser, reference parser, importers, store, quote matcher |
| `pentecost_box/agents` | Supervisor, Conductor, Scripture, Quality, Scribe, Forge, Bench |
| `pentecost_box/server`, `web` | FastAPI app and the plain HTML/CSS/JS pages (no build step) |
| `pentecost_box/profiles` | one TOML per hardware profile |
| `pentecost_box/security`, `net` | vault, wipe, certificate authority, QR, hotspot |
| `install`, `packaging` | installers and installer scaffolding |
