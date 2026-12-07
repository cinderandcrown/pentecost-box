"""Make the short reference clips that give the natural voice a native accent in each language.

Chatterbox copies the speaker of a few seconds of audio. With its built-in (English) speaker, Spanish or French sounds
foreign, so for each language we render ~10 s with that language's Kokoro voice (Apache-2.0, offline) and let Chatterbox
copy that. No real person's voice is ever used.   python -m pentecost_box.tts.make_refs --models-dir <dir>
"""
from __future__ import annotations

import argparse
import wave
from pathlib import Path

import numpy as np

TEXT = {
    "en": "Friends, I want you to hear this tonight. God has not forgotten you, and he is closer than you think.",
    "es": "Amigos, quiero que escuchen esto esta noche. Dios no se ha olvidado de ustedes, y está más cerca de lo que piensan.",
    "pt": "Amigos, quero que ouçam isto esta noite. Deus não se esqueceu de vocês, e está mais perto do que imaginam.",
    "fr": "Mes amis, je veux que vous entendiez ceci ce soir. Dieu ne vous a pas oubliés, et il est plus proche que vous ne le pensez.",
    "zh": "朋友们，今晚我想让你们听到这句话：神没有忘记你们，他比你们想象的更近。",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models-dir", required=True)
    a = ap.parse_args()
    from .server import DEFAULTS, KokoroBackend
    md = Path(a.models_dir)
    kk = KokoroBackend(md, DEFAULTS["kokoro"])
    out = md / "refs"
    out.mkdir(exist_ok=True)
    for lang, text in TEXT.items():
        if lang not in kk.langs:
            continue
        audio, sr = kk.synth(text, lang)
        with wave.open(str(out / f"{lang}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        print(lang, round(len(audio) / sr, 1), "s")


if __name__ == "__main__":
    main()
