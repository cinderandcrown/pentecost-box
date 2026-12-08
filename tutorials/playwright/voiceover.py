"""Make the voiceover clips for the tutorial videos with ElevenLabs (text to speech).

  ELEVENLABS_API_KEY=... python tutorials/playwright/voiceover.py        # makes only missing or changed clips

The script is narration.json. Clips go to assets/vo/<tutorial>/<step>.mp3 with a small index (vo.json) that
records the text of each clip, so a clip is made again only when its words change. The clips are committed,
so rebuilding the videos (postprocess.py) needs no API key and spends no credits.
Voice: an ElevenLabs stock ("premade") voice, not a clone of a real person. Change VOICE_ID to use another.
"""
import json, os, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
VO = HERE / "assets" / "vo"
SCRIPT = json.loads((HERE / "narration.json").read_text())
VOICE_ID = os.environ.get("TUT_VOICE_ID", "hpp4J3VqNfWAUOO0d1Us")   # "Bella" (premade: professional, bright, warm)
MODEL = os.environ.get("TUT_VOICE_MODEL", "eleven_multilingual_v2")
SETTINGS = {"stability": 0.55, "similarity_boost": 0.75, "style": 0.15, "use_speaker_boost": True}


def lines():
    yield "_end", "end", SCRIPT["end"]
    for tid, d in SCRIPT.items():
        if isinstance(d, dict):
            for key, text in d.items():
                yield tid, key, text


def speak(text, out):
    body = json.dumps({"text": text, "model_id": MODEL, "voice_settings": SETTINGS}).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}?output_format=mp3_44100_128", data=body, method="POST",
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "content-type": "application/json", "accept": "audio/mpeg"})
    with urllib.request.urlopen(req, timeout=120) as r:
        out.write_bytes(r.read())


def main():
    only = set(sys.argv[1:])
    idx_path = VO / "vo.json"
    idx = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    made = chars = 0
    for tid, key, text in lines():
        if only and tid not in only:
            continue
        out = VO / tid / f"{key}.mp3"
        ident = f"{tid}/{key}"
        want = {"text": text, "voice": VOICE_ID, "model": MODEL}
        if out.exists() and idx.get(ident) == want:
            continue
        if not os.environ.get("ELEVENLABS_API_KEY"):
            sys.exit("ELEVENLABS_API_KEY is not set, and some clips are missing or changed.")
        out.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(3):
            try:
                speak(text, out); break
            except Exception as e:      # network hiccup: wait and try again (a failed call is not charged)
                if attempt == 2:
                    raise
                print("  retry:", e); time.sleep(5)
        idx[ident] = want
        idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=1))
        made += 1; chars += len(text)
        print(f"  {ident}  ({len(text)} chars)", flush=True)
    print(f"made {made} clips, {chars} characters")


if __name__ == "__main__":
    main()
