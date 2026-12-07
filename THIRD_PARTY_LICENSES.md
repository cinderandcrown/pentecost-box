# What ships inside a Pentecost Box bundle, and under which terms

Read on each model's Hugging Face page on 2026-12-02 unless marked otherwise. Have a lawyer confirm
before the first sale. `pbox licenses --profile <rig>` prints the list for one rig.

| Part | Used for | License | Redistribution |
|---|---|---|---|
| Whisper large-v3 / large-v3-turbo (whisper.cpp GGML, CTranslate2 conversions) | speech to text | MIT | yes |
| TranslateGemma 4B / 12B / 27B (GGUF by mradermacher) | translation | Gemma Terms of Use | yes, with the Gemma terms and notice passed on, and Google's prohibited-use policy applied |
| Qwen3 1.7B / 4B / 8B (GGUF by Qwen) | sermon packs, Forge | Apache 2.0 | yes |
| BGE-M3 (GGUF) | theology library search | MIT | yes |
| Chatterbox Multilingual (Resemble AI) | voices, 23 languages | MIT | yes |
| Silero VAD (ONNX, from the silero-vad PyPI wheel) | speech detection | MIT | yes |
| Piper voices: es_MX claude, es_ES davefx, pt_BR faber, fr_FR siwis, fa_IR amir, vi_VN vais1000 | voices | per each voice's dataset: Apache 2.0, CC0, CC-BY 4.0 | yes; CC-BY voices need a credit line |
| llama.cpp, whisper.cpp | model runtimes | MIT | yes |
| FastAPI, Uvicorn, httpx, NumPy, segno, cryptography, ONNX Runtime, sounddevice, piper-tts, faster-whisper | program | MIT / BSD / Apache 2.0 (check each wheel's metadata at bundle time) | yes |
| Berean Standard Bible | Scripture | public domain (2023-04-30) | yes |
| World English Bible, Reina-Valera 1909, Smith & Van Dyck, Old Persian Version, Louis Segond 1910, Chinese Union Version, Bíblia Portuguesa Mundial (draft, under review) | Scripture | public domain (per eBible.org, US) | yes |
| Bíblia Livre Para Todos | Scripture | CC BY-SA 4.0 | not shipped: the eBible file holds only the New Testament |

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
