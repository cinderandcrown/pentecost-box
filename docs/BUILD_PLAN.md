# Pentecost Box: Build Plan (software edition, v0.1)

Written 2026-12-02. The code in this folder implements this plan. Numbers marked "estimate" are not
measured; the Pentecost Bench measures them on each rig.

## 1. Goal
One install turns a computer into an offline translation box. The pastor speaks through the soundboard
(analog, HDMI or USB); phones on the box's Wi-Fi get captions, exact Scripture and spoken audio in their
language within about 3 seconds. Forge, the built-in helper, gets a pastor or missionary from "plugged in"
to "live" without a technician. Everything, models included, installs from one USB drive with no internet.

## 2. Architecture
    audio in ─▶ VAD + segmenter ─▶ ASR (Whisper) ─▶ sentence assembler ─┬─▶ Scripture matcher ─▶ exact verse cards
     (soundboard, HDMI capture,                                          │
      USB camera, file)                                                  └─▶ per-language workers: TranslateGemma
                                                                              + glossary check/retry ─▶ captions
                                                                              └─▶ TTS (Piper/Chatterbox) ─▶ audio
    event bus ─▶ listener hub (WebSocket per phone) · pocket MP3 streams · console feed · agents · Scribe
- One process (`pbox serve`) runs the engine, the web server and the agents on asyncio.
- Model runtimes are separate local processes (llama-server, whisper-server) on 127.0.0.1, started and
  restarted by the Supervisor. Nothing listens on the network except the web port.
- Each listener language has its own queue and worker, so a slow language never stalls the others; a
  worker that falls behind merges waiting sentences into one request to catch up.
- Scripture text is only ever looked up from Bible files by verse id. When a whole sentence is a quoted
  verse, its machine translation is hidden and the card replaces it.

## 3. Languages and why
| Part | Language | Why |
|---|---|---|
| Engine, agents, Forge, API | Python 3.10+ (asyncio, FastAPI) | the speech/ML ecosystem lives here; Jetson's JetPack ships 3.10, so no 3.11-only features |
| Model runtimes | C++ (llama.cpp, whisper.cpp) with CUDA | fastest portable CUDA inference on x86 and arm64 (Jetson, GB10) from one codebase |
| Listener page, console | plain HTML/CSS/JavaScript, no build step | loads instantly on cheap phones, nothing to compile or fetch at install, works offline |
| Installers | Bash (Linux rigs), PowerShell + .cmd (Windows) | native on each OS, no extra runtime needed to start |
| Config | TOML profiles + JSON overrides | readable, diffable, one file per rig |
| Storage | SQLite (Bibles, full-text search) + sealed files | built into Python, zero admin |

## 4. Component map (pentecost_box/)
audio/ (capture, VAD, segmenter, codec, capture-device catalog) · asr/ · mt/ (TranslateGemma prompt, glossary)
· tts/ · llm/ · scripture/ (books, spoken-number parser, reference parser, importers, store, quote matcher)
· theology/ · pipeline/ (engine, sentences, whisper mode) · agents/ · server/ (app, hub, pocket audio)
· security/ (vault, wipe) · storage/ · net/ (QR, hotspot) · hw/ (probe, telemetry) · bundle.py · cli.py · web/

## 5. The agentic layer
Rule: real-time control is deterministic code with hysteresis; language models are used only where
language judgment is needed. Every agent action is published with a plain-language reason.
| Agent | Watches | Does |
|---|---|---|
| Supervisor | model server processes, health URLs | starts, health-checks, restarts with backoff, gives up loudly after 6 crashes in 10 min |
| Conductor | delay per language, queues, listeners, GPU temp | ladder: stop partials → faster model for the slow language → pause the language with fewest listeners; recovers after 60 calm seconds; audio only where someone listens; watchdogs for no audio, silence, clipping, heat |
| Scripture | detected references and quotes | builds exact verse cards per listener Bible with copyright line; uses sermon notes for planned verses and spelling hints |
| Quality | every caption | flags unsure hearing, empty/untranslated/loop/length, glossary misses; back-translates a sample when there is headroom; collects listener "seemed wrong" taps |
| Scribe | the session | keeps the transcript; after Stop writes the sermon pack (summary, points, verses from cards, questions, prayer) and translates the summary |
| Steward | storage | deletes old sessions, watches disk |
| Forge | everything above + the manual | the helper (section 6) |
| Bench | a recorded sermon | adds languages until the worst-5% delay passes 3 s; records power and heat |

## 6. Forge, the in-app helper
- Reads live status first, then answers. Playbooks for the common problems (no sound, HDMI/camera,
  falling behind, joining, wipe, adding a language) work with no model, so the 8 GB Jetson gets full help.
- Searches the box's own manual (data/manual) and, when the rig has a local model, writes the answer in
  the console's language. It proposes actions from a fixed tool list; read-only checks run at once, anything
  that changes the box is a button the person presses. Forge cannot wipe, change the PIN or send anything off
  the box. Proactive tips appear when an agent warns.
- Name note: Nicholas already has an agent named Forge (custom firmware on the AIPI Lite). Keeping the
  same name here is his call.

## 7. Per-rig tuning
| | Field: Jetson Orin Nano Super | Value: RTX 5060 Ti 16 GB | High: ASUS GX10 128 GB |
|---|---|---|---|
| Speech | whisper.cpp large-v3-turbo q5 (0.6 GB) | faster-whisper large-v3-turbo fp16 | whisper.cpp large-v3 fp16, beam 3 |
| Translator | TranslateGemma 4B Q4_K_M, 2 slots | 12B Q4_K_M, 6 slots + 4B fallback | 27B Q8_0, 14 slots + 12B Q8 fallback |
| Voices | Piper (CPU) | Piper (Chatterbox if ≤3 languages) | Chatterbox (falls back to Piper) |
| Assistant | Qwen3 1.7B (GPU) | Qwen3 4B on CPU (keeps GPU for live) | Qwen3 8B Q8 (GPU) |
| Memory plan | ~6.5 of 8 GB shared (estimate) | ~15 of 16 GB VRAM (estimate) | ~75 of 128 GB (estimate) |
| Defaults | field mode, memory-only, no-trace, partials off, hotspot | church mode, external AP | church mode, external AP, 6 languages |
| Power | MAXN_SUPER with --apply-power | n/a | n/a |
Ports: speech 8178, translator 8180, fallback 8181, assistant 8182 (all 127.0.0.1); web 80.

## 8. Install flow
1. Make the drive once per rig type on a reference unit with internet: fetch OS packages and build or fetch
   the CUDA binaries, `pbox bundle build` (downloads every model, voice, Bible and wheel and records SHA-256s),
   `make-usb.sh --seal [--discreet]`.
2. On the target: double-click the installer. It detects the rig, unseals (passphrase), verifies every file,
   installs OS packages from the drive, Python packages from the drive, the program, models and Bibles, writes
   the site settings, sets up the service (systemd, or a Windows logon task + firewall rule for the web port),
   adds a desktop icon, runs the self test, and opens the console.
3. First run in the console: set the PIN → Forge's checklist (models ready, audio input + level, languages,
   Bibles, Wi-Fi + QR card, 1-minute test).
A signed single .exe (Inno Setup script included) needs a code-signing certificate, which is a purchase.

## 9. Screens
Listener page (phone): language grid (native names, phone's language first) → captions (large, dark by
default, adjustable size, high-contrast, right-to-left for Farsi/Arabic/Hebrew/Urdu) · Scripture cards with
translation name and copyright · pastor notices in the listener's language · Listen button (low-delay audio)
· "screen off (pocket)" mode · long-press a line to flag it · no-trace mode stores nothing.
Pastor console: Live (Start/Stop, input meter, one card per language with delay bar, listeners, model, audio;
transcript; Scripture shown; agent activity; message to all) · Setup (checklist, computer + estimate, audio
input with HDMI/Elgato/camera detection, Wi-Fi) · Prepare (sermon notes, church glossary) · Languages · Share
(two QR codes, printable card) · Sessions (transcripts, sermon packs) · Whisper mode · Library · Privacy
(memory-only, no-trace, retention, field mode, radio off, quick wipe) · System (agents, servers, version)
· Forge panel always on the side.

## 10. Audio input
Soundboard line out through a USB audio interface is best. HDMI needs a USB HDMI capture device (computers
have no HDMI input). Elgato's Windows driver page lists Cam Link 4K, Cam Link, HD60 X, HD60 S+, 4K X, 4K S and
Neo as plug-and-play UVC devices; HD60 S, HD60, 4K60 S+ and the internal Pro cards need Elgato's driver.
No public Elgato capture SDK was found, and none is needed for the UVC models. Cameras that stream over
USB-C/Thunderbolt in webcam mode appear as a normal input; whether audio travels over USB depends on the
model. An ffmpeg input (dshow/alsa) is the fallback for devices PortAudio cannot see.

## 11. Security (field and persecuted settings)
Never online; no accounts; nothing on phones; memory-only mode; everything kept is sealed to the box's key
(X25519 + AES-256-GCM), readable only with the PIN; quick wipe destroys the key first; radio-off; neutral
names and no branding in field mode; sealed, plainly named install drive. PIN attempts are rate-limited; the
console can be limited to the box's own screen. Honest limits: radio can be detected, phones remember
networks, SSD wipes are best-effort, a short PIN can be guessed from a copied disk. Sending equipment into
sanctioned countries can break US sanctions and export rules (OFAC/EAR), even for ministry: get legal advice.

## 12. Test plan
Automated, done here (2026-12-02): 52 unit/API tests and the end-to-end self test pass on Python 3.13 with
stand-in models (reference parsing incl. spoken numbers, false-positive guards, USFM/VPL/tab importers, quote
matching, TranslateGemma prompt, glossary retry, VAD/segmenter, mu-law, vault, memory-only, wipe, sealed bundle
round trip + tamper check, Conductor ladder, Forge confirmation rules, PIN rate limit, WebSockets, captive
portal, Farsi/Arabic RTL). A static check found no Python 3.11+ features (Jetson's 3.10 is fine). The server
was started and its pages and APIs answered.
On each rig (Nicholas, when the hardware arrives):
1. Install from a sealed drive with the network unplugged. Pass: self test passes.
2. `pbox bench sermon.wav` (30-minute clean sermon). Pass: the reported languages-at-once count; record power.
3. Accuracy: 3 native-speaker believers score 3 sermons per language; 95% "meaning correct", zero glossary
   errors before a language is called supported (else "beta").
4. Scripture: quote 10 verses (by reference and unannounced); all 10 cards exact.
5. Phones: iPhone and Android, screen on and locked (pocket mode), 3 then 30 phones on one access point.
6. Inputs: soundboard via USB interface, Elgato capture, USB-C camera.
7. Field: Jetson on battery for a 2-hour meeting, memory-only, wipe and radio-off drills.
Not tested here: any real model, GPU, audio hardware, phone browser, Windows/Jetson/GX10 installers,
bundle downloads (Hugging Face and the Bible sites were not reachable from the build machine).

## 13. Open items and risks
- Bible download URLs are unverified (marked in manifest.toml); confirm each before the first bundle.
- faster-whisper on the RTX 50-series (Blackwell) depends on CTranslate2's CUDA build; if it fails, switch the
  value profile's speech to whisper.cpp.
- Chatterbox on the GX10 needs NVIDIA's arm64 PyTorch; without it the box uses Piper voices.
- llama.cpp/whisper.cpp versions float until the first Bench passes; then pin them.
- Windows' built-in hotspot is not relied on; use an access point.
- Unknowns from Nicholas: what the "Pebble 60sa" is, and the exact camera model.
- NLT/NKJV/ESV, C.S. Lewis and Willard need licenses before they can ship.
