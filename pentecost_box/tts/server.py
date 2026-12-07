"""Local natural-voice server (Chatterbox Multilingual + Kokoro). Loopback only, no internet.

Run it in its own Python environment (it needs PyTorch and the voice packages, which the box's
main environment does not carry):

    python -m pentecost_box.tts.server --port 8885 --models-dir <dir> [--config tts-server.json]

Safety rules, enforced here:
  * binds 127.0.0.1 / ::1 only; any other --host is refused;
  * HF_HUB_OFFLINE=1 and TRANSFORMERS_OFFLINE=1 are set before any model library loads, so nothing
    can be downloaded at run time (weights must already be on disk);
  * standard library HTTP only; the voice libraries are imported lazily.

API (all on 127.0.0.1):
  GET  /health  -> {"ok", "langs": [...], "engines": {...}, "routes": {lang: engine}, "vram_mb": n}
  POST /synth   {"text", "lang", "engine"?}  -> raw int16 mono PCM, headers X-Rate, X-Engine, X-Synth-Ms
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

log = logging.getLogger("pbox.tts.server")
LOOPBACK = ("127.0.0.1", "::1", "localhost")

CHATTERBOX_LANGS = ["ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja", "ko", "ms",
                    "nl", "no", "pl", "pt", "ru", "sv", "sw", "tr", "zh"]
KOKORO_LANGS = {"en": "en-us", "es": "es", "fr": "fr-fr", "it": "it", "pt": "pt-br", "hi": "hi", "ja": "ja", "zh": "cmn"}

DEFAULTS: Dict[str, Any] = {
    "models_dir": "",
    "chatterbox": {"dir": "chatterbox", "t3": "v3", "s3gen": "s3gen_v3.pt", "exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.8,
                   "flow_steps": 0, "refs": {}},      # refs: lang -> reference wav (a consented or synthetic voice)
    "kokoro": {"model": "kokoro/kokoro-v1.0.onnx", "voices": "kokoro/voices-v1.0.bin", "speed": 1.0,
               "voice": {"en": "am_michael", "es": "em_alex", "pt": "pm_alex", "fr": "ff_siwis", "zh": "zm_yunxi"}},
    "routes": {},                                   # lang -> "chatterbox" | "kokoro"; default chatterbox
    "preload": ["chatterbox"],
}


def base_lang(code: str) -> str:
    return (code or "").split("-")[0].lower()


class Engine:
    name = ""
    langs: List[str] = []

    def synth(self, text: str, lang: str) -> Tuple[Any, int]:      # (float32 numpy mono, rate)
        raise NotImplementedError

    def info(self) -> Dict[str, Any]:
        return {"langs": self.langs}


class ChatterboxBackend(Engine):  # pragma: no cover - needs GPU and weights
    name = "chatterbox"
    langs = CHATTERBOX_LANGS

    def __init__(self, models_dir: Path, cfg: Dict[str, Any], device: str):
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        self.torch = torch
        self.cfg = cfg
        ckpt = Path(models_dir) / cfg["dir"]
        from chatterbox.models.tokenizers import tokenizer as _tk
        _hub = _tk.hf_hub_download          # the Chinese tokenizer asks the Hub for its table; use the copy next to the weights
        _tk.hf_hub_download = lambda *a, **k: str(ckpt / k["filename"]) if (ckpt / k.get("filename", "?")).exists() else _hub(*a, **k)
        self.model = ChatterboxMultilingualTTS.from_local(ckpt, device, t3_model=cfg.get("t3") or None)
        self.rate = int(self.model.sr)
        s3 = cfg.get("s3gen")          # V3 ships its own speech decoder (s3gen_v3.pt); the loader's default is the V2 one
        if s3:
            miss = self.model.s3gen.load_state_dict(torch.load(ckpt / s3, map_location="cpu", weights_only=True), strict=False)
            if set(miss.unexpected_keys) or any(not k.startswith("tokenizer.") for k in miss.missing_keys):
                raise RuntimeError(f"unexpected S3Gen v3 weights: {miss}")   # only the tokenizer's constant tables may be absent
            self.model.s3gen.to(device).eval()
        self.refs = {k: str(Path(models_dir) / v) for k, v in (cfg.get("refs") or {}).items() if (Path(models_dir) / v).exists()}
        self._conds: Dict[str, Any] = {}
        self._default = self.model.conds        # the built-in voice, for languages without a reference clip
        steps = int(cfg.get("flow_steps") or 0)
        if steps:                                   # fewer flow-matching steps: faster decoder, slightly rougher audio
            orig = self.model.s3gen.inference
            self.model.s3gen.inference = lambda *a, **k: orig(*a, **{**k, "n_cfm_timesteps": steps})
        if cfg.get("t3_dtype") == "float16":
            self.model.t3.to(torch.float16)

    def synth(self, text: str, lang: str):
        kw = {"language_id": base_lang(lang), "exaggeration": float(self.cfg["exaggeration"]),
              "cfg_weight": float(self.cfg["cfg_weight"]), "temperature": float(self.cfg["temperature"])}
        b = base_lang(lang)
        with self.torch.inference_mode():
            if self.refs:
                if b in self.refs and b not in self._conds:        # voice prepared once per language, then reused
                    self.model.prepare_conditionals(self.refs[b], exaggeration=float(self.cfg["exaggeration"]))
                    self._conds[b] = self.model.conds
                self.model.conds = self._conds.get(b, self._default)
            wav = self.model.generate(text, **kw)
        return wav.squeeze().detach().cpu().numpy().astype("float32"), self.rate


class KokoroBackend(Engine):  # pragma: no cover - needs the ONNX files
    name = "kokoro"

    def __init__(self, models_dir: Path, cfg: Dict[str, Any]):
        from kokoro_onnx import Kokoro
        self.cfg = cfg
        self.k = Kokoro(str(Path(models_dir) / cfg["model"]), str(Path(models_dir) / cfg["voices"]))
        self.langs = [l for l in KOKORO_LANGS if l in cfg["voice"]]

    def synth(self, text: str, lang: str):
        b = base_lang(lang)
        samples, sr = self.k.create(text, voice=self.cfg["voice"][b], speed=float(self.cfg.get("speed", 1.0)),
                                    lang=KOKORO_LANGS[b])
        return samples.astype("float32"), int(sr)


class MockBackend(Engine):
    """Tone per word; used by the tests so the HTTP path can be checked without a GPU."""
    name = "mock"
    langs = ["en", "es", "pt", "fr", "zh", "ar"]

    def __init__(self, delay: float = 0.0):
        self.delay = delay

    def synth(self, text: str, lang: str):
        import numpy as np
        if self.delay:
            time.sleep(self.delay)
        rate = 24000
        n = max(1, len(text.split()))
        t = np.arange(int(rate * 0.1)) / rate
        return np.tile((0.2 * np.sin(2 * np.pi * 330 * t)).astype("float32"), n), rate


class TtsService:
    def __init__(self, engines: Dict[str, Engine], routes: Optional[Dict[str, str]] = None):
        self.engines = engines
        self.routes = routes or {}
        self.lock = threading.Lock()          # one synthesis at a time: the GPU is shared with translation
        self.count = 0
        self.last_ms = 0.0

    def langs(self) -> List[str]:
        out = set()
        for e in self.engines.values():
            out.update(e.langs)
        return sorted(out)

    def pick(self, lang: str, engine: Optional[str] = None) -> Optional[Engine]:
        b = base_lang(lang)
        name = engine or self.routes.get(b) or ("chatterbox" if "chatterbox" in self.engines else next(iter(self.engines), ""))
        e = self.engines.get(name)
        if e and b in e.langs:
            return e
        for e in self.engines.values():            # route target cannot do this language: any engine that can
            if b in e.langs:
                return e
        return None

    def synth(self, text: str, lang: str, engine: Optional[str] = None) -> Tuple[bytes, int, str, float]:
        import numpy as np
        e = self.pick(lang, engine)
        if e is None:
            raise LookupError(f"no natural voice for language {lang!r}")
        t0 = time.perf_counter()
        with self.lock:
            audio, rate = e.synth(text, lang)
        ms = (time.perf_counter() - t0) * 1000
        self.count += 1
        self.last_ms = ms
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        return pcm, int(rate), e.name, ms

    def health(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"ok": True, "langs": self.langs(), "engines": {n: e.info() for n, e in self.engines.items()},
                               "routes": self.routes, "synths": self.count}
        try:
            import torch
            if torch.cuda.is_available():
                out["vram_mb"] = int(torch.cuda.memory_reserved() / 2**20)
        except Exception:
            pass
        return out


def make_handler(svc: TtsService, max_chars: int = 1200):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *a):          # quiet; text is never logged
            return

        def _json(self, code: int, obj: Any):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.split("?")[0] == "/health":
                return self._json(200, svc.health())
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path.split("?")[0] != "/synth":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if n <= 0 or n > 20000:
                    return self._json(400, {"error": "bad body size"})
                req = json.loads(self.rfile.read(n))
                text = str(req.get("text", "")).strip()
                if not text or len(text) > max_chars:
                    return self._json(400, {"error": "text empty or too long"})
                pcm, rate, name, ms = svc.synth(text, str(req.get("lang", "en")), req.get("engine"))
            except LookupError as exc:
                return self._json(422, {"error": str(exc)})
            except Exception as exc:               # never crash the server on one bad sentence
                log.exception("synth failed")
                return self._json(500, {"error": type(exc).__name__ + ": " + str(exc)[:200]})
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(pcm)))
            self.send_header("X-Rate", str(rate))
            self.send_header("X-Engine", name)
            self.send_header("X-Synth-Ms", f"{ms:.0f}")
            self.end_headers()
            self.wfile.write(pcm)
    return H


def load_config(path: Optional[str]) -> Dict[str, Any]:
    import copy
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        user = json.loads(Path(path).read_text("utf-8"))
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def build_service(cfg: Dict[str, Any], device: str = "cuda") -> TtsService:  # pragma: no cover - needs weights
    md = Path(cfg["models_dir"])
    engines: Dict[str, Engine] = {}
    want = set(cfg.get("preload") or [])
    routed = set(cfg.get("routes", {}).values())
    for name in ("chatterbox", "kokoro"):
        if name in want or name in routed:
            try:
                engines[name] = ChatterboxBackend(md, cfg["chatterbox"], device) if name == "chatterbox" \
                    else KokoroBackend(md, cfg["kokoro"])
                log.info("loaded %s", name)
            except Exception as exc:
                log.error("could not load %s: %s", name, exc)
    return TtsService(engines, cfg.get("routes"))


def serve(svc: TtsService, host: str, port: int) -> ThreadingHTTPServer:
    if host not in LOOPBACK:
        raise SystemExit(f"refusing to bind {host!r}: the voice server is loopback-only")
    srv = ThreadingHTTPServer((host, port), make_handler(svc))
    srv.daemon_threads = True
    return srv


def main(argv: Optional[List[str]] = None) -> int:  # pragma: no cover
    ap = argparse.ArgumentParser(prog="pbox-tts-server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8885)
    ap.add_argument("--models-dir", default="")
    ap.add_argument("--config", default="")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--mock", action="store_true", help="tone voice, for tests")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if a.host not in LOOPBACK:
        raise SystemExit(f"refusing to bind {a.host!r}: the voice server is loopback-only")
    cfg = load_config(a.config or None)
    if a.models_dir:
        cfg["models_dir"] = a.models_dir
    svc = TtsService({"mock": MockBackend()}) if a.mock else build_service(cfg, a.device)
    if not svc.engines:
        log.error("no voice engine loaded")
        return 2
    # warm up so the first sentence of a service is not slow
    for name, e in svc.engines.items():
        try:
            e.synth("Good morning." if "en" in e.langs else "Hola.", "en" if "en" in e.langs else e.langs[0])
        except Exception as exc:
            log.warning("warm-up for %s failed: %s", name, exc)
    srv = serve(svc, a.host, a.port)
    log.info("natural voice server on http://%s:%d (langs: %s)", a.host, a.port, ",".join(svc.langs()))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
