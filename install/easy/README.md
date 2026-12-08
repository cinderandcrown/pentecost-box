# Easy install (one command, any computer)

For volunteers, start with [docs/START_HERE.md](../../docs/START_HERE.md). This page is for the technical helper.

| File | What it is |
|---|---|
| `install.sh` | Mac and Linux. Finds Python 3.10+, makes a private environment in `~/PentecostBox/venv`, installs the program, runs `setup_box.py` |
| `install.ps1` | Windows 10/11. The same, in `%LOCALAPPDATA%\PentecostBox`. `Install Pentecost Box (Windows).cmd` starts it by double-click |
| `setup_box.py` | The shared part: hardware check, model choice, downloads with SHA-256 checks, Ollama, settings, launcher, start |
| `models.lock.json` | Every file it downloads, with its size and SHA-256 (pinned 2026-12-07). Ollama models are checked by Ollama |

## What it changes

Everything is in one folder for the current user (`PBOX_HOME` overrides it):

```
PentecostBox/
  venv/        private Python environment (nothing goes into the system Python)
  app/         the program, only when installed with the curl / irm one-liner
  models/      whisper/faster-whisper-<size>/, piper/<voice>.onnx
  bin/piper/   the Piper voice program (MIT, rhasspy/piper 2023.11.14-2)
  ollama/      Linux only: Ollama for this user (pinned release, checked); Mac and Windows use the normal Ollama app
  data/        site.toml (written by the installer), your settings, PIN, saved services (encrypted)
  logs/        server.log
  start.sh / stop.sh  or  "Start Pentecost Box.ps1" / "Stop Pentecost Box.ps1" (Windows)
```

Plus a desktop shortcut (Windows `.lnk`, Mac `.command`, Linux `.desktop` in the menu and on the desktop).

It does **not**: use sudo or ask for an administrator password, change the firewall, turn off antivirus or SmartScreen,
install a system service, or store any secret. Windows and macOS may ask once whether Python may accept network
connections: that is so phones can reach the box (choose Private networks on Windows).
If a system library is missing (Linux PortAudio for microphones), it prints the command for you to run yourself.

## Hardware tiers (chosen automatically)

| Tier | Detected when | Speech | Translation (Ollama) | Helper | Languages at once (estimate) | Download |
|---|---|---|---|---|---|---|
| `nvidia-16gb` | NVIDIA card with 15 GB+ | Whisper large-v3-turbo, GPU fp16 | TranslateGemma 12B Q4 + 4B fallback | qwen3:4b | 6 | about 16 GB |
| `nvidia-8gb` | NVIDIA card with 7.5-15 GB | Whisper large-v3-turbo, GPU fp16 | TranslateGemma 4B Q4 | qwen3:1.7b | 3 | about 7 GB |
| `nvidia-small` | smaller NVIDIA card | Whisper small, GPU | TranslateGemma 4B Q4 | qwen3:1.7b | 2 | about 6 GB |
| `apple-24gb` | Apple Silicon, 24 GB+ | Whisper small, CPU int8 | TranslateGemma 12B (+4B) | qwen3:1.7b | 2 | about 13 GB |
| `apple` | Apple Silicon | Whisper small, CPU int8 | TranslateGemma 4B | qwen3:1.7b | 2 | about 6 GB |
| `cpu` | no supported GPU | Whisper small, CPU int8 | TranslateGemma 4B | qwen3:1.7b | 1 | about 6 GB |

Only the RTX 4080 has measured numbers (see the main README). The rest are starting points. Mac and CPU tiers
were not tested on real churches. Voices are Piper for Spanish, Portuguese, French, Persian and Vietnamese;
other languages are captions only on this path. Natural voices (Chatterbox/Kokoro) need the separate voice server,
see [docs/NATURAL_VOICES.md](../../docs/NATURAL_VOICES.md).

## Options

```
--dry-run        check the computer and show the plan; change nothing
--yes            accept the defaults, ask nothing
--tier NAME      override the automatic tier
--whisper SIZE   large-v3-turbo | small | tiny
--langs LIST     listener languages, default en,es,pt-BR,fa,ar
--no-voices      captions only
--no-https       do not open the second address (HTTPS, port 8443) that lets a phone be the pulpit microphone
--port 8090      web port (phones open http://<address>:8090/)
--bind 0.0.0.0   127.0.0.1 = only this computer can open it
--no-start --no-browser --no-shortcut
--test           small test install: Whisper tiny, stand-in translator, no Ollama (for checking the installer)
```

Windows: `install.ps1 --dry-run` (from the one-liner: `& ([scriptblock]::Create((irm <install.ps1 URL>))) --dry-run`). Mac/Linux: `bash install/easy/install.sh --dry-run`.

## Tested

On a Linux x86_64 computer with no GPU (2026-12-07):

- `--test`: the whole path (venv, packages, Whisper tiny and one Piper voice downloaded and checksum-checked,
  settings, start script, server up). A recorded sermon was transcribed by the real Whisper model and the service was saved.
  A second run skipped every download.
- `--tier cpu --whisper tiny`: Ollama installed for the user (no sudo), TranslateGemma 4B and qwen3:1.7b pulled,
  and real translations came back through the box.
- Windows `install.ps1`: parsed and linted with PowerShell 7 and PSScriptAnalyzer only. **Not yet run on a Windows PC.**
- Mac: not yet run on a Mac.
