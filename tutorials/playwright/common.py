"""Shared helpers for the church tutorial recordings (tutorial scaffolding, not part of the product)."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
ASSETS = HERE / "assets"
GEN = HERE / "generated"   # practice recordings built at run time (git-ignored)
OUT = Path(os.environ.get("TUT_OUT", str(HERE / "output")))
RAW = OUT / "raw"
SHOTS = OUT / "shots"
PY = sys.executable
CHROME = os.environ.get("TUT_CHROME", "/usr/bin/google-chrome")
DEMO_PIN = "482913"                       # throw-away PIN for the tutorial box only
EXAMPLE_URL = "http://192.168.1.5:8080/"  # example LAN address shown on the QR card (same example as the tests)
DESKTOP = {"width": 1920, "height": 1080}
PHONE = {"width": 390, "height": 844}

for d in (OUT, RAW, SHOTS):
    d.mkdir(parents=True, exist_ok=True)


def free_port(start=18600):
    p = start
    while True:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p)); return p
            except OSError:
                p += 1


def ensure_audio():
    """Build the two practice 'sermons' from the short test clips in assets/clips (nothing big is committed)."""
    import wave
    import numpy as np
    clips = ASSETS / "clips"
    man = json.loads((clips / "clips.json").read_text())

    def load(k):
        with wave.open(str(clips / (k + ".wav"))) as w:
            return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768

    def build(keys, out, lead=1.0, gap=1.3, tail=2.0):
        if out.exists():
            return
        z = lambda s: np.zeros(int(16000 * s), np.float32)
        parts = [z(lead)]
        for k in keys:
            parts += [load(k), z(gap)]
        x = np.concatenate(parts + [z(tail)])
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())

    en = ["en_0", "en_1", "en_2", "en_3"]
    es = ["es_0", "es_1", "es_2", "es_3"]
    GEN.mkdir(exist_ok=True)
    build(en, GEN / "sunday-sermon.wav")
    build(en + es, GEN / "bilingual-sermon.wav")


class Box:
    """One throw-away Pentecost Box (fresh data folder) running the tutorial server on 127.0.0.1."""

    def __init__(self, audio="sunday-sermon.wav", langs="en,es,pt-BR,fa", fresh=True, name=None):
        ensure_audio()
        self.dir = Path(tempfile.mkdtemp(prefix="tut-box-"))
        self.data = self.dir / "data"; self.data.mkdir()
        self.install = self.dir / "install"; self.install.mkdir()
        ov = {"box": {"public_url": EXAMPLE_URL}}
        if not fresh:
            ov["box"].update({"wizard_done": True, "name": name or "Grace Community Church"})
            ov["audio"] = {"input": "file:" + str((GEN / audio).resolve()), "channel": -1}
        (self.data / "overrides.json").write_text(json.dumps(ov))
        bibles = Path(os.environ["TUT_BIBLES"]) if os.environ.get("TUT_BIBLES") else None
        if bibles and bibles.is_dir():   # public-domain Bible files, if this computer has them (not committed)
            shutil.copytree(bibles, self.install / "bibles", dirs_exist_ok=True)
            subprocess.run([PY, "-c", "import sys; from pathlib import Path; from pentecost_box.bundle import import_bibles; "
                            "import_bibles(Path(sys.argv[1]), Path(sys.argv[1]) / 'bibles.db', log=lambda *a: None)",
                            str(self.install)], cwd=str(REPO), check=False, capture_output=True)
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        env = {**os.environ, "TUT_LOG": str(self.dir / "server.log")}
        self.log = open(self.dir / "server.out", "w")
        self.proc = subprocess.Popen([PY, str(HERE / "server.py"), "--data", str(self.data), "--install", str(self.install),
                                      "--audio", str(GEN / audio), "--langs", langs, "--port", str(self.port)],
                                     stdout=self.log, stderr=subprocess.STDOUT, env=env, cwd=str(REPO))
        for _ in range(120):
            try:
                urllib.request.urlopen(self.base + "/healthz", timeout=1); break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("tutorial server did not start: " + (self.dir / "server.out").read_text()[-800:])
        if not fresh:   # a church that already chose its PIN during first-time setup
            req = urllib.request.Request(self.base + "/api/auth/setup", data=json.dumps({"pin": DEMO_PIN}).encode(),
                                         headers={"content-type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=10).read()

    def misses(self):
        try:
            with urllib.request.urlopen(self.base + "/tutorial/misses", timeout=5) as r:
                return json.loads(r.read())["misses"]
        except Exception:
            return []

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except Exception:
            self.proc.kill()
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)


CURSOR_JS = (HERE / "cursor.js").read_text()


class Take:
    """One recorded browser context with a step log (times are seconds since the recording started)."""

    def __init__(self, browser, name, kind="desktop", locale="en-US", zoom=None, height=None):
        self.name, self.kind = name, kind
        self.height = height or (1080 if kind == "desktop" else 844)
        vp = dict(DESKTOP) if kind == "desktop" else PHONE
        if height:   # leave the bottom of the 1080p picture free for the burned-in captions
            vp["height"] = height
        opts = dict(viewport=vp, record_video_dir=str(RAW / name), record_video_size=vp, locale=locale)
        if kind == "phone":
            opts.update(device_scale_factor=2, is_mobile=True, has_touch=True)
        self.t0 = time.monotonic()
        self.ctx = browser.new_context(**opts)
        self.ctx.add_init_script(CURSOR_JS)
        if zoom:   # bigger screens for viewers: lay the page out narrower and draw it larger (crisp, not blurry)
            self.ctx.add_init_script("const z=()=>{if(document.documentElement)document.documentElement.style.zoom=%s};"
                                     "z();document.addEventListener('readystatechange',z);document.addEventListener('DOMContentLoaded',z);" % zoom)
        self.page = self.ctx.new_page()
        self.steps = []
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("dialog", lambda d: d.accept())

    def now(self):
        return round(time.monotonic() - self.t0, 2)

    def step(self, caption, shot=None, page=None):
        t = self.now()
        self.steps.append({"t": t, "caption": caption, "shot": shot})
        if shot:
            d = SHOTS / self.name.split("__")[0]
            d.mkdir(parents=True, exist_ok=True)
            (page or self.page).screenshot(path=str(d / f"{shot}.png"))
        print(f"  [{self.name} {t:6.1f}s] {caption}", flush=True)

    def shot(self, shot, page=None):
        d = SHOTS / self.name.split("__")[0]
        d.mkdir(parents=True, exist_ok=True)
        (page or self.page).screenshot(path=str(d / f"{shot}.png"))

    def close(self):
        video = self.page.video
        self.ctx.close()
        path = Path(video.path())
        end = self.now()
        meta = {"name": self.name, "kind": self.kind, "height": self.height, "video": str(path), "duration": end, "steps": self.steps,
                "errors": self.errors}
        (RAW / f"{self.name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
        return meta


def smooth_move(page, locator, steps=25):
    box = locator.bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=steps)


def click(page, selector, pause=0.6):
    loc = page.locator(selector).first
    loc.scroll_into_view_if_needed()
    smooth_move(page, loc)
    time.sleep(0.35)
    loc.click()
    time.sleep(pause)


def tap(page, selector, pause=0.6):
    loc = page.locator(selector).first
    loc.scroll_into_view_if_needed()
    loc.tap()
    time.sleep(pause)


def type_text(page, selector, text, delay=110):
    loc = page.locator(selector).first
    smooth_move(page, loc)
    loc.click()
    loc.press_sequentially(text, delay=delay)
