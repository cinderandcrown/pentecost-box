"""Tutorial server: the real Pentecost Box web app, with replay stand-ins for speech and translation.

This is tutorial scaffolding, not part of the product. The product code is not changed: the server
starts the normal app (pentecost_box.server.app.create_app) with stand-in speech, translation and
voice backends that replay the words and translations of a recorded test run on the RTX 4080 rig.
The screens, buttons and pipeline are the real ones; the models are not running on this computer.

Usage:
  python tutorials/playwright/server.py --data DIR --audio generated/sunday-sermon.wav --langs en,es,pt-BR,fa --port 18600
Listens on 127.0.0.1 only.
"""
import argparse, asyncio, json, os, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO))

import uvicorn
from fastapi import Body

from replay import ReplayLibrary, ReplayAsr, ReplayMt
from pentecost_box.config import load_settings
from pentecost_box.llm.client import MockLlm
from pentecost_box.runtime import Runtime
from pentecost_box.server.app import create_app
from pentecost_box.tts.engines import MockTts
import pentecost_box.security.vault as v

v.SCRYPT_N = 2 ** 12          # fast PIN hashing for a throw-away tutorial box
CLIPS = ["en_0", "en_1", "en_2", "en_3", "es_0", "es_1", "es_2", "es_3"]


STAGE_CSS = """
html,body{margin:0;height:100%;background:#070b14;overflow:hidden;font-family:Inter,'Noto Sans',sans-serif}
iframe{position:absolute;border:0;background:#0b1220;transform-origin:0 0;border-radius:14px;box-shadow:0 0 0 2px #26324a,0 18px 50px rgba(0,0,0,.55)}
.qr{position:absolute;background:#fff;border-radius:18px;padding:22px;text-align:center;color:#0b1220;box-shadow:0 18px 50px rgba(0,0,0,.55)}
.qr img{width:330px;height:330px;display:block}
.qr b{display:block;font-size:26px;margin-top:12px}
.qr span{display:block;font-size:20px;color:#444;margin-top:6px}
"""


def stage_html(layout: str) -> str:
    def frame(fid, src, x, y, w, h, scale):
        return (f'<iframe id="{fid}" src="{src}" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px;'
                f'transform:scale({scale})"></iframe>')
    body = ""
    if layout == "console-phone":            # operator screen + one listener phone
        body += frame("f-console", "/console", 12, 14, 1470, 890, 1)
        body += frame("f-phone", "/", 1498, 14, 390, 844, 1.02)
    elif layout == "console-2phones":        # operator screen + two listener phones
        body += frame("f-console", "/console", 10, 14, 1090, 900, 1)
        body += frame("f-phone1", "/", 1114, 14, 390, 844, 0.97)
        body += frame("f-phone2", "/", 1114 + 390 * 0.97 + 8, 14, 390, 844, 0.97)
    elif layout == "3phones":                 # QR card + Spanish, Portuguese, Farsi phones
        body += ('<div class="qr" style="left:60px;top:190px"><img src="/api/qr/listen.svg" alt="QR code for the listening page">'
                 '<b>Scan with your phone camera</b><span>No app. No account.</span></div>')
        body += frame("f-phone1", "/", 520, 30, 390, 844, 1.04)
        body += frame("f-phone2", "/", 990, 30, 390, 844, 1.04)
        body += frame("f-phone3", "/", 1460, 30, 390, 844, 1.04)
    return f'<!doctype html><meta charset="utf-8"><title>Pentecost Box tutorial stage</title><style>{STAGE_CSS}</style>{body}'


def build(data: str, audio: str, langs: str, install: str, log):
    s = load_settings("cpu-smoke", data)
    s.box.install_dir = install
    s.box.host = "127.0.0.1"
    s.box.console_lan = True
    s.audio.input = "file:" + str(Path(audio).resolve())
    if langs:
        s.languages.enabled = langs.split(",")
    lib = ReplayLibrary(CLIPS)
    rt = Runtime(s, asr=ReplayAsr(lib, log), mt=ReplayMt(lib, log), tts=MockTts(), llm=MockLlm())
    return rt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--audio", default=str(HERE / "generated" / "sunday-sermon.wav"))
    ap.add_argument("--langs", default="en,es,pt-BR,fa")
    ap.add_argument("--install", default="")
    ap.add_argument("--port", type=int, default=18600)
    a = ap.parse_args()
    logf = open(os.environ.get("TUT_LOG", os.devnull), "a")

    def log(*x):
        print(*x, file=logf, flush=True)

    rt = build(a.data, a.audio, a.langs, a.install or a.data, log)
    app = create_app(rt)

    from fastapi.responses import HTMLResponse

    @app.get("/tutorial/stage", response_class=HTMLResponse)
    async def stage(layout: str = "console-phone"):
        """A plain page that shows the real console and the real listener page side by side
        (each in its own frame at its true size), so one 1920x1080 recording can show both."""
        return HTMLResponse(stage_html(layout))

    @app.get("/tutorial/misses")
    async def misses():
        return {"misses": rt.mt.lib.misses}

    async def run():
        srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=a.port, log_level="warning"))
        print("READY", a.port, flush=True)
        await srv.serve()

    asyncio.run(run())


if __name__ == "__main__":
    main()
