# Hardware

> A full rig guide is being written by another worker. This page is the short summary and will be replaced or extended by it.

**Measured so far:** only the RTX 4080 16 GB Windows PC (caption delay median about 0.7 s, Spanish, synthetic 158 s test sermon).
Everything else is an **estimate** until `pbox bench sermon.wav` is run on that unit. **Mac numbers: untested.**

| Tier | Profile | Hardware | Languages at once | Status |
|---|---|---|---|---|
| Field | `field-jetson-orin-nano` | Jetson Orin Nano Super 8 GB, 4B translator | 1-2 (estimate) | not measured |
| Value | `value-rtx5060ti-16gb` | PC with RTX 5060 Ti 16 GB, 12B translator | 3-6 (estimate) | not measured; llama.cpp with CUDA 13.5 untested on a real 5060 Ti |
| High | `high-gx10-128gb` | ASUS GX10 / DGX Spark 128 GB, 27B translator | 10+ (estimate) | not measured |
| Developer | `dev-rtx4080-windows` | PC with RTX 4080 16 GB | 3 measured | measured, see README |
| Mac | `mac-apple-silicon` | Mac mini or other Apple Silicon Mac, 16 GB or more recommended | unknown | **untested**; whisper.cpp + llama.cpp with Metal, captions only by default; see [packaging/macos](../packaging/macos/README.md) |
| Test | `cpu-smoke` | any computer | none (stand-ins) | testing only |

## Also needed

1. **Audio in:** a line from the soundboard (USB audio interface), an HDMI capture, a USB mic, or a phone as the pulpit mic.
2. **Wi-Fi for the phones:** a small travel router with no internet connection. One access point per roughly 30-40 phones is a rule of thumb from [FIELD_SETUP.md](FIELD_SETUP.md), not a test result.
3. **Disk:** about 30 GB free for models.
4. **Power:** a UPS or battery bank if the power is unreliable.

## Mac notes (untested)

Apple Silicon has one pool of memory shared by the CPU and GPU, so memory size is the main limit. The profile uses whisper.cpp (MIT) with Metal for speech and llama.cpp (MIT) with Metal for translation. Voices are off by default (captions only), because Piper is GPL-licensed from version 1.3, see [PIPER_LICENSING.md](PIPER_LICENSING.md).
Chatterbox on the Mac GPU (MPS) is **not verified** and is off. No speed or language-count claim is made.
