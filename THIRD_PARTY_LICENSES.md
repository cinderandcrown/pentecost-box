# What ships inside a Pentecost Box bundle, and under which terms

Read on each model's Hugging Face page on 2026-12-02 unless marked otherwise. Have a lawyer confirm
before the first sale. `pbox licenses --profile <rig>` prints the list for one rig.

| Part | Used for | License | Redistribution |
|---|---|---|---|
| Whisper large-v3 / large-v3-turbo (whisper.cpp GGML, CTranslate2 conversions) | speech to text | MIT | yes |
| TranslateGemma 4B / 12B / 27B (GGUF by mradermacher) | translation | Gemma Terms of Use | yes, with the Gemma terms and notice passed on, and Google's prohibited-use policy applied |
| Qwen3 1.7B / 4B / 8B (GGUF by Qwen) | sermon packs, Forge | Apache 2.0 | yes |
| BGE-M3 (GGUF) | theology library search | MIT | yes |
| Chatterbox Multilingual V3 (Resemble AI): `t3_mtl23ls_v3.safetensors`, `s3gen_v3.pt`, `ve.pt`, `conds.pt`, tokenizer files; code from github.com/resemble-ai/chatterbox (commit ab55923c27) | natural voices, 23 languages (runs as its own loopback-only server) | MIT | yes. Output carries Resemble's inaudible Perth watermark (resemble-perth, MIT) |
| Kokoro-82M ONNX (`kokoro-v1.0.onnx`, `voices-v1.0.bin`, from thewh1teagle/kokoro-onnx; model by hexgrad) and `kokoro-onnx` | fast natural voices (CPU) and the reference clips that give Chatterbox a native accent | Apache-2.0 | yes. The French voice `ff_siwis` was trained on the SIWIS dataset (CC BY 4.0): credit "SIWIS French Speech Synthesis Database, Univ. of Edinburgh / Idiap" |
| Natural-voice Python packages (`requirements/natural-voice.txt`): PyTorch 2.6 (BSD-3), torchaudio (BSD-2), transformers, diffusers, safetensors, onnxruntime (Apache-2.0 / MIT), librosa (ISC), s3tokenizer (Apache-2.0), conformer (MIT), pykakasi (GPL-3.0, see below), spacy-pkuseg (MIT), omegaconf (BSD-3), resemble-perth (MIT) | runs the voices | see each wheel | yes, except the items flagged below |
| py3langid 0.4 (names the spoken language from the speech server's words) | auto-detect | BSD-3-Clause (a small model file ships in the wheel; trained on public text corpora) | yes |
| Silero VAD (ONNX, from the silero-vad PyPI wheel) | speech detection | MIT | yes |
| Piper voices: es_MX claude, es_ES davefx, pt_BR faber, fr_FR siwis, fa_IR amir, vi_VN vais1000 | voices | per each voice's dataset: Apache 2.0, CC0, CC-BY 4.0 | yes; CC-BY voices need a credit line |
| Piper program (separate download, run as its own process; never imported by the box) | fallback and CPU/Jetson voices | rhasspy/piper binaries: MIT; the newer `piper-tts` package (OHF-Voice/piper1-gpl): GPL-3.0-or-later | yes as a separate program; do not link it into the box (see `requirements/piper-optional.txt`) |
| llama.cpp, whisper.cpp | model runtimes | MIT | yes |
| FastAPI, Uvicorn, httpx, NumPy, segno, cryptography, ONNX Runtime, sounddevice, faster-whisper | program | MIT / BSD / Apache 2.0 (check each wheel's metadata at bundle time) | yes |
| Berean Standard Bible | Scripture | public domain (2023-04-30) | yes |
| World English Bible, Reina-Valera 1909, Smith & Van Dyck, Old Persian Version, Louis Segond 1910, Chinese Union Version, Bíblia Portuguesa Mundial (draft, under review) | Scripture | public domain (per eBible.org, US) | yes |
| Bíblia Livre (Almeida-based, pt-BR default; © 2018 Diego Santos, Mario Sérgio, Marco Teles) | Scripture | CC BY 3.0 BR (attribution is printed on every Scripture card; checked on ebible.org 2026-12-07) | yes |
| Bíblia Livre Para Todos | Scripture | CC BY-SA 4.0 | not shipped: the eBible file holds only the New Testament |

Flagged for a lawyer before the first sale (2026-12-07):
- **Kokoro is not permissive end to end (checked 2026-12-07 from the installed packages).** The model and voices are Apache-2.0 and `kokoro-onnx` is MIT, but it needs `phonemizer` (GPL-3.0-or-later) and `espeakng-loader` (bundles espeak-ng, GPL-3.0). So Kokoro is NOT a verified permissive voice. It runs only inside the separate natural-voice server program (its own Python environment, talking to the box over local HTTP), never in the box's process. If counsel decides that is not enough, set every language to Chatterbox in `tts-server.json` (`"routes": {"en":"chatterbox","es":"chatterbox","pt":"chatterbox","fr":"chatterbox"}`); the cost is speed (see docs/NATURAL_VOICES.md).
- **Piper** is GPL-3.0 as `piper-tts` 1.3+ (OHF-Voice/piper1-gpl, 1.9.0 tested), and even 1.2 pulls espeak-ng through piper-phonemize. The box never imports it: Piper is an optional separate download that the box starts as an external `piper` command when it is present. Without it, there is no spoken fallback (captions and the natural voices still work).
- **pykakasi** (GPL-3.0) is pulled in by Chatterbox's Japanese tokenizer. We do not enable Japanese; it can be removed from the natural-voice environment (or Japanese blocked) if counsel prefers.
- Chatterbox weights are MIT, but Resemble's released training data is not described in the model card. Nothing here clones a real person: the reference clips are made by Kokoro voices (`tts/make_refs.py`).
- UTMOS (a quality score used only on the build rig to compare voices, never shipped) is not part of any bundle.

Left out on purpose (non-commercial or unknown): NLLB-200, SeamlessStreaming, Hibiki-Zero, OmniVoice,
XTTS-v2, MMS-TTS, and Piper voices whose dataset license is non-commercial or unknown (for example
en_US ryan, ko_KR kss, hi_IN pratham, zh_CN huayan, ru_RU irina, ar_JO kareem, sw_CD lanfrica,
en_US lessac). NLT, NKJV and ESV need publisher licenses before they can be added.

## Fonts and icons (web interface)

| Part | Used for | License | Redistribution |
|---|---|---|---|
| Inter (variable, by Rasmus Andersson), subset to Latin, Latin Extended and Vietnamese; served as `web/common/fonts/Inter-var.woff2` | interface text | SIL Open Font License 1.1 (`web/common/fonts/Inter-OFL.txt`) | yes; no Reserved Font Name is declared, so the subset may keep its name; the license file ships beside it |
| Source Serif 4 (variable, by Adobe / Frank Grießhammer), same subset; `web/common/fonts/SourceSerif4-var.woff2` | Scripture cards, headings | SIL Open Font License 1.1 (`web/common/fonts/SourceSerif4-OFL.txt`) | yes; no Reserved Font Name declared; the license file ships beside it |
| Flame mark and interface icons | logo, buttons | original inline SVG, part of Pentecost Box | n/a |

Arabic, Persian and Chinese text uses the phone's own system fonts (no font is downloaded).
