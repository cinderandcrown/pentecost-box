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
  POST /synth   {"text", "lang", "engine"?, "voice"?, "speed"?, "exaggeration"?, "cfg_weight"?, "voice_match"?}
                -> raw int16 mono PCM, headers X-Rate, X-Engine, X-Synth-Ms, X-Voice-Match
  GET  /voices  -> Kokoro voice names and the voice used per language
  GET  /voice-match -> {"enabled", "ref", "seconds"}
  POST /voice-match {"enabled": bool, "ref"?: path inside models/voice_match, "consent": bool}
  POST /voice-match/ref?name=preacher.wav  body = WAV (10-30 s)  -> stores the reference clip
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
    # exaggeration 0.5 = natural expression; cfg_weight 0.4 = a slightly slower, more deliberate pace than 0.5
    # (Resemble's guidance: lower cfg_weight slows the delivery). Measured on the rig, 0.4 made the four demo
    # sentences about 8% longer than 0.5 with no extra synthesis time.
    "chatterbox": {"dir": "chatterbox", "t3": "v3", "s3gen": "s3gen_v3.pt", "exaggeration": 0.5, "cfg_weight": 0.4, "temperature": 0.8,
                   "flow_steps": 0,
                   # refs: lang -> reference clip, made by tts/make_refs.py from the Kokoro voices (synthetic; never a real person)
                   # English is deliberately absent: refs/en.wav is Kokoro am_michael, and cloning it made Chatterbox
                   # English sound like Kokoro (speaker similarity 0.95). Chatterbox's own built-in speaker has about
                   # twice the pitch movement (16 vs 8.6 semitones p10-p90), so English uses the built-in voice.
                   "refs": {l: f"refs/{l}.wav" for l in ("es", "pt", "fr", "zh")}},
    # speed 0.95: slightly slower than natural, easier to follow on a phone in a loud room
    "kokoro": {"model": "kokoro/kokoro-v1.0.onnx", "voices": "kokoro/voices-v1.0.bin", "speed": 0.95,
               "voice": {"en": "am_michael", "es": "em_alex", "pt": "pm_alex", "fr": "ff_siwis", "zh": "zm_yunxi"}},
    # lang -> "chatterbox" | "kokoro" | "auto". "auto" = Chatterbox when this server runs on a GPU, else Kokoro.
    # English: Chatterbox (MIT) is the default listener voice on GPU rigs because it sounds markedly less robotic;
    # Kokoro (CPU, ~0.2x real time) is the fast fallback when Chatterbox is busy, slow or fails.
    # Other Kokoro languages keep Kokoro for now (Spanish/Portuguese Chatterbox pacing not re-measured).
    "routes": {"en": "auto", "es": "kokoro", "pt": "kokoro", "fr": "kokoro"},
    "fallback": {"chatterbox": "kokoro"},
    "voice_match_dir": "voice_match",
    "preload": ["kokoro", "chatterbox"],
}


def base_lang(code: str) -> str:
    return (code or "").split("-")[0].lower()


class Engine:
    name = ""
    langs: List[str] = []

    def synth(self, text: str, lang: str, opts: Optional[Dict[str, Any]] = None) -> Tuple[Any, int]:
        raise NotImplementedError                                 # (float32 numpy mono, rate)

    def info(self) -> Dict[str, Any]:
        return {"langs": self.langs}

    match_ref: str = ""
    match_on: bool = False

    def set_match(self, ref: str, on: bool) -> None:
        self.match_ref = ref or ""
        self.match_on = bool(on and ref)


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

    # ---- voice matching (optional preacher reference clip) ----
    match_ref: str = ""
    match_on: bool = False

    def set_match(self, ref: str, on: bool) -> None:
        if ref and ref in self._conds:
            del self._conds[ref]                  # the clip may have been replaced: prepare it again
        self.match_ref = ref or ""
        self.match_on = bool(on and ref)

    def _conds_for(self, path: str):
        if path not in self._conds:
            self.model.prepare_conditionals(path, exaggeration=float(self.cfg["exaggeration"]))
            self._conds[path] = self.model.conds
        return self._conds[path]

    def synth(self, text: str, lang: str, opts: Optional[Dict[str, Any]] = None):
        opts = opts or {}
        ex = float(opts.get("exaggeration", self.cfg["exaggeration"]))
        kw = {"language_id": base_lang(lang), "exaggeration": ex,
              "cfg_weight": float(opts.get("cfg_weight", self.cfg["cfg_weight"])),
              "temperature": float(self.cfg["temperature"])}
        b = base_lang(lang)
        ref = opts.get("ref")                                   # explicit reference clip (tests / comparison clips)
        if ref is None and self.match_on and opts.get("voice_match", True):
            ref = self.match_ref
        if ref is None:
            ref = self.refs.get(b, "")
        with self.torch.inference_mode():
            self.model.conds = self._conds_for(ref) if ref else self._default
            wav = self.model.generate(text, **kw)
        return wav.squeeze().detach().cpu().numpy().astype("float32"), self.rate


class KokoroBackend(Engine):  # pragma: no cover - needs the ONNX files
    name = "kokoro"

    def __init__(self, models_dir: Path, cfg: Dict[str, Any]):
        from kokoro_onnx import Kokoro
        self.cfg = cfg
        self.k = Kokoro(str(Path(models_dir) / cfg["model"]), str(Path(models_dir) / cfg["voices"]))
        self.langs = [l for l in KOKORO_LANGS if l in cfg["voice"]]

    def synth(self, text: str, lang: str, opts: Optional[Dict[str, Any]] = None):
        opts = opts or {}
        b = base_lang(lang)
        voice = opts.get("voice") or self.cfg["voice"][b]
        samples, sr = self.k.create(text, voice=voice, speed=float(opts.get("speed", self.cfg.get("speed", 1.0))),
                                    lang=KOKORO_LANGS[b])
        return samples.astype("float32"), int(sr)


class MockBackend(Engine):
    """Tone per word; used by the tests so the HTTP path can be checked without a GPU."""
    name = "mock"
    langs = ["en", "es", "pt", "fr", "zh", "ar"]

    def __init__(self, delay: float = 0.0):
        self.delay = delay

    def synth(self, text: str, lang: str, opts: Optional[Dict[str, Any]] = None):
        import numpy as np
        if self.delay:
            time.sleep(self.delay)
        rate = 24000
        n = max(1, len(text.split()))
        t = np.arange(int(rate * 0.1)) / rate
        return np.tile((0.2 * np.sin(2 * np.pi * 330 * t)).astype("float32"), n), rate


def finish_sentence(text: str) -> str:
    """Whole sentences only: tidy spacing and make sure the sentence ends with closing punctuation, so the voice
    finishes with a natural falling tone instead of sounding cut off."""
    t = " ".join((text or "").split())
    if t and t[-1] not in ".!?。！？؟…":
        t += "."
    return t


class TtsService:
    def __init__(self, engines: Dict[str, Engine], routes: Optional[Dict[str, str]] = None,
                 fallback: Optional[Dict[str, str]] = None, gpu: Optional[bool] = None,
                 match_dir: Optional[Path] = None):
        self.engines = engines
        self.routes = dict(routes or {})
        self.fallback = dict(fallback or {})
        self.gpu = gpu
        self.match_dir = match_dir
        self.locks: Dict[str, threading.Lock] = {}   # one synthesis at a time per engine
        self.count = 0
        self.last_ms = 0.0
        self.busy_engine = ""

    def langs(self) -> List[str]:
        out = set()
        for e in self.engines.values():
            out.update(e.langs)
        return sorted(out)

    def resolved_routes(self) -> Dict[str, str]:
        out = {}
        for lang, name in self.routes.items():
            if name == "auto":
                name = "chatterbox" if (self.gpu and "chatterbox" in self.engines) else "kokoro"
            out[lang] = name
        return out

    def pick(self, lang: str, engine: Optional[str] = None) -> Optional[Engine]:
        b = base_lang(lang)
        name = engine or self.resolved_routes().get(b) or ("chatterbox" if "chatterbox" in self.engines else next(iter(self.engines), ""))
        e = self.engines.get(name)
        if e and b in e.langs:
            return e
        for e in self.engines.values():            # route target cannot do this language: any engine that can
            if b in e.langs:
                return e
        return None

    def synth(self, text: str, lang: str, engine: Optional[str] = None,
              opts: Optional[Dict[str, Any]] = None) -> Tuple[bytes, int, str, float]:
        import numpy as np
        opts = dict(opts or {})
        e = self.pick(lang, engine)
        if e is None:
            raise LookupError(f"no natural voice for language {lang!r}")
        text = finish_sentence(text)
        t0 = time.perf_counter()
        # Fast fallback: if the chosen GPU voice (Chatterbox) is busy with another sentence and Kokoro (CPU) can
        # say this language, Kokoro speaks this sentence now instead of queueing behind the GPU voice.
        fb_name = self.fallback.get(e.name, "")
        fb = self.engines.get(fb_name) if fb_name and not engine else None
        # prefer_fast (listener backlog): speak with the fast voice even if the GPU voice is free
        if opts.pop("prefer_fast", False) and fb is not None and base_lang(lang) in fb.langs:
            e, fb = fb, None
        if fb is not None and base_lang(lang) not in fb.langs:
            fb = None
        lk = self.locks.setdefault(e.name, threading.Lock())
        if not lk.acquire(blocking=False):
            if fb is not None and self.locks.setdefault(fb.name, threading.Lock()).acquire(blocking=False):
                e = fb
                lk = self.locks[fb.name]
            else:
                lk.acquire()
        try:
            try:
                audio, rate = e.synth(text, lang, opts)
            except Exception:
                if fb is None or e is fb:
                    raise
                log.exception("%s failed; using %s for this sentence", e.name, fb.name)
                e = fb
                with self.locks.setdefault(fb.name, threading.Lock()):
                    audio, rate = e.synth(text, lang, opts)
        finally:
            lk.release()
        ms = (time.perf_counter() - t0) * 1000
        self.count += 1
        self.last_ms = ms
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        return pcm, int(rate), e.name, ms

    # ---- voice matching ----
    def match_state(self) -> Dict[str, Any]:
        cb = self.engines.get("chatterbox")
        ref = getattr(cb, "match_ref", "") if cb else ""
        secs = 0.0
        if ref and Path(ref).exists():
            try:
                import wave
                with wave.open(ref) as w:
                    secs = round(w.getnframes() / float(w.getframerate()), 1)
            except Exception:
                secs = 0.0
        return {"available": cb is not None, "enabled": bool(cb and getattr(cb, "match_on", False)),
                "ref": Path(ref).name if ref else "", "seconds": secs}

    def set_match(self, enabled: bool, ref_name: str = "") -> Dict[str, Any]:
        cb = self.engines.get("chatterbox")
        if cb is None:
            raise LookupError("voice matching needs the Chatterbox voice, which is not loaded")
        ref = getattr(cb, "match_ref", "")
        if ref_name:
            ref = str(self._match_path(ref_name))
        if enabled and not (ref and Path(ref).exists()):
            raise ValueError("no reference clip saved yet")
        cb.set_match(ref, enabled)
        return self.match_state()

    def _match_path(self, name: str) -> Path:
        name = Path(name).name
        if not name.lower().endswith(".wav") or not self.match_dir:
            raise ValueError("reference must be a .wav file")
        return self.match_dir / name

    def save_match_ref(self, name: str, data: bytes) -> Dict[str, Any]:
        import io
        import wave
        path = self._match_path(name)
        try:
            with wave.open(io.BytesIO(data)) as w:
                secs = w.getnframes() / float(w.getframerate())
        except Exception:
            raise ValueError("that file is not a WAV recording")
        if secs < 10 or secs > 30:
            raise ValueError(f"the reference clip should be 10 to 30 seconds long (this one is {secs:.1f} s)")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        cb = self.engines.get("chatterbox")
        if cb is not None and str(path) in getattr(cb, "_conds", {}):
            del cb._conds[str(path)]
        return {"ok": True, "ref": path.name, "seconds": round(secs, 1)}

    def health(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"ok": True, "langs": self.langs(), "engines": {n: e.info() for n, e in self.engines.items()},
                               "routes": self.resolved_routes(), "gpu": self.gpu, "synths": self.count,
                               "voice_match": self.match_state()}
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
            path = self.path.split("?")[0]
            if path == "/health":
                return self._json(200, svc.health())
            if path == "/voice-match":
                return self._json(200, svc.match_state())
            if path == "/voices":
                kk = svc.engines.get("kokoro")
                names = []
                try:
                    names = sorted(kk.k.get_voices()) if kk else []
                except Exception:
                    pass
                return self._json(200, {"kokoro": names, "kokoro_default": (kk.cfg.get("voice") if kk else {})})
            self._json(404, {"error": "not found"})

        def do_POST(self):
            from urllib.parse import parse_qs, urlparse
            u = urlparse(self.path)
            if u.path == "/voice-match/ref":
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    if n <= 0 or n > 20_000_000:
                        return self._json(400, {"error": "bad body size"})
                    name = (parse_qs(u.query).get("name") or ["preacher.wav"])[0]
                    return self._json(200, svc.save_match_ref(name, self.rfile.read(n)))
                except ValueError as exc:
                    return self._json(400, {"error": str(exc)})
            if u.path == "/voice-match":
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    req = json.loads(self.rfile.read(n) or b"{}")
                    if req.get("enabled") and not req.get("consent"):
                        return self._json(400, {"error": "consent is required: confirm the preacher agreed to have their voice copied"})
                    return self._json(200, svc.set_match(bool(req.get("enabled")), str(req.get("ref") or "")))
                except (LookupError, ValueError) as exc:
                    return self._json(400, {"error": str(exc)})
            if u.path != "/synth":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if n <= 0 or n > 20000:
                    return self._json(400, {"error": "bad body size"})
                req = json.loads(self.rfile.read(n))
                text = str(req.get("text", "")).strip()
                if not text or len(text) > max_chars:
                    return self._json(400, {"error": "text empty or too long"})
                opts = {k: req[k] for k in ("voice", "speed", "exaggeration", "cfg_weight", "voice_match", "prefer_fast") if k in req}
                if req.get("ref"):
                    # only reference clips stored in the voice-match folder or the built-in refs folder
                    rp = svc._match_path(str(req["ref"]))
                    if not rp.exists() and svc.match_dir is not None:
                        alt = svc.match_dir.parent / "refs" / rp.name
                        rp = alt if alt.exists() else rp
                    opts["ref"] = str(rp)
                pcm, rate, name, ms = svc.synth(text, str(req.get("lang", "en")), req.get("engine"), opts)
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
    if "auto" in routed:
        routed |= {"chatterbox", "kokoro"}
    for name in ("chatterbox", "kokoro"):
        if name in want or name in routed:
            try:
                engines[name] = ChatterboxBackend(md, cfg["chatterbox"], device) if name == "chatterbox" \
                    else KokoroBackend(md, cfg["kokoro"])
                log.info("loaded %s", name)
            except Exception as exc:
                log.error("could not load %s: %s", name, exc)
    gpu = False
    try:
        import torch
        gpu = bool(torch.cuda.is_available()) and device != "cpu"
    except Exception:
        gpu = False
    md_match = md / str(cfg.get("voice_match_dir") or "voice_match")
    return TtsService(engines, cfg.get("routes"), cfg.get("fallback"), gpu, md_match)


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
