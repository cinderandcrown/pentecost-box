"""Runtime: builds every part of the box from Settings and wires them together.

One Runtime per process. The web server, the CLI and the tests all go through it.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from . import languages
from .agents.conductor import Conductor
from .agents.forge import Forge
from .agents.quality import QualityAgent
from .agents.scribe import Scribe, Steward
from .agents.scripture_agent import ScriptureAgent, asr_hints_from_notes
from .agents.supervisor import Supervisor
from .asr.factory import make_asr
from .audio.capture import AudioSource
from .audio.codec import rms_db
from .config import Settings, check_network_mode, check_voice_local, save_overrides
from .events import EventBus
from .llm.client import make_llm
from .mt.translategemma import make_mt
from .net.qr import listen_url
from .pipeline.conversation import Conversation, Party
from .pipeline.engine import LiveEngine
from .scripture.matcher import ScriptureMatcher
from .scripture.store import BibleStore
from .security.vault import Vault
from .server.hub import ListenerHub
from .storage.sessions import SessionStore
from .theology.library import TheologyLibrary
from .tts.engines import make_tts

log = logging.getLogger(__name__)


class Runtime:
    def __init__(self, s: Settings, asr=None, mt=None, mt_fallback=None, tts=None, llm=None):
        check_network_mode(s)              # hard gate: a field box never starts in connected mode
        check_voice_local(s)               # voices are generated on this box only
        self.s = s
        self.bus = EventBus()
        s.data_dir.mkdir(parents=True, exist_ok=True)
        self.vault = Vault(s.data_dir / "vault.json")
        self.sessions = SessionStore(s.sessions_dir, self.vault, s.privacy.memory_only, s.privacy.encrypt_archives)
        self.store: Optional[BibleStore] = BibleStore(s.bible_db_path)
        self.library = TheologyLibrary(s.install_dir / "library")
        self.asr = asr or make_asr(s)
        self.mt = mt or make_mt(s, "primary")
        self.mt_fallback = mt_fallback if mt_fallback is not None else (
            make_mt(s, "fallback") if (s.mt.fallback_model or s.mt.fallback_url) else None)
        self.tts = tts or make_tts(s)
        if hasattr(self.tts, "bus") and getattr(self.tts, "bus") is None:
            self.tts.bus = self.bus             # tiered voices report Piper fallbacks on the event bus
        self.llm = llm or make_llm(s)
        self.hub = ListenerHub(self.bus)
        self.engine: Optional[LiveEngine] = None
        self.conversation: Optional[Conversation] = None
        self.notes = ""
        self.tls = None                    # net.tls.TlsFiles once HTTPS is set up
        self.audio_checked = False
        self.qr_viewed = False
        self.test_done = False
        self.supervisor = Supervisor(self.bus, s, probes=self._probes())
        self.agents = [self.supervisor, Conductor(self.bus, self), ScriptureAgent(self.bus, self),
                       QualityAgent(self.bus, self), Scribe(self.bus, self), Steward(self.bus, self)]
        self.forge = Forge(self.bus, self)
        self.agents.append(self.forge)

    def _probes(self) -> Dict[str, Any]:
        if self.s.servers.manage:
            return {}
        p: Dict[str, Any] = {"speech": self.asr, "translator": self.mt}
        if self.s.llm.backend not in ("none", "mock", ""):
            p["assistant"] = self.llm
        return p

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self.hub.start()
        for a in self.agents:
            a.start()
        self.bus.publish("box.ready", profile=self.s.box.profile)

    async def shutdown(self) -> None:
        await self.stop_session()
        for a in self.agents:
            await a.stop()
        await self.hub.stop()
        if self.store:                      # release bibles.db (Windows cannot delete an open file)
            self.store.close()
            self.store = None

    def _matcher(self, lang: str = "en") -> Optional[ScriptureMatcher]:
        """A Scripture matcher on the Bible of `lang` (English by default: references are found in English)."""
        if not self.store:
            return None
        main = self.s.languages.bibles.get(lang) or self.s.languages.bibles.get(languages.base(lang))
        if not main:
            b = self.store.bibles(lang) or self.store.bibles(languages.base(lang))
            main = b[0].id if b else ""
        if not main:
            return None
        m = ScriptureMatcher(self.store, main)
        if self.notes:
            m.set_planned_from_text(self.notes)
        return m

    async def start_session(self, source: Optional[str] = None) -> Dict:
        if self.engine and self.engine.running:
            return {"state": "live"}
        if self.conversation and self.conversation.running:
            raise RuntimeError("whisper mode is running; stop it first")
        self.engine = LiveEngine(self.s, self.bus, self.asr, self.mt, self.mt_fallback, self.tts,
                                 self._matcher("en"), source, matcher_factory=self._matcher)
        self.engine.listener_counts = lambda: (self.hub.counts() if self.hub else {})
        if self.notes:
            self.engine.set_asr_prompt(asr_hints_from_notes(self.notes, self._glossary_names()))
        await self.engine.start()
        return {"state": "live", "langs": list(self.engine.langs)}

    def set_source_language(self, code: str) -> str:
        """The preacher's language: "auto" (detect, follow changes) or a language code to lock it."""
        code = (code or "auto").strip()
        if code != "auto":
            if not languages.get(code).asr:
                raise ValueError(f"cannot translate from {code}")
            code = languages.get(code).code
        self.s.box.source_language = code
        if self.engine and self.engine.running:
            self.engine.set_source_mode(code)
        return code

    async def stop_session(self) -> Dict:
        if self.engine and self.engine.running:
            await self.engine.stop()
        if self.conversation and self.conversation.running:
            await self.conversation.stop()
        return {"state": "stopped"}

    def _glossary_names(self) -> List[str]:
        names: List[str] = []
        if self.engine:
            for st in self.engine.langs.values():
                names += st.glossary.asr_hints()
        return names

    # ------------------------------------------------------------------ levers used by UI and Forge
    def add_language(self, code: str) -> None:
        languages.get(code)
        if code not in self.s.languages.enabled:
            self.s.languages.enabled.append(code)
            save_overrides(self.s, {"languages": {"enabled": self.s.languages.enabled}})
        if self.engine:
            self.engine.add_language(code)

    async def remove_language(self, code: str) -> None:
        if code in self.s.languages.enabled:
            self.s.languages.enabled.remove(code)
            save_overrides(self.s, {"languages": {"enabled": self.s.languages.enabled}})
        if self.engine:
            await self.engine.remove_language(code)

    def set_notes(self, notes: str) -> Dict:
        self.notes = notes
        planned: List[str] = []
        if self.engine and self.engine.matcher:
            planned = self.engine.matcher.set_planned_from_text(notes)
            self.engine.set_asr_prompt(asr_hints_from_notes(notes, self._glossary_names()))
        else:
            m = self._matcher()
            planned = m.set_planned_from_text(notes) if m else []
        self.bus.publish("notes.loaded", planned=len(planned))
        return {"planned_verses": planned[:50], "count": len(planned)}

    async def audio_test(self, seconds: float = 3.0) -> Dict:
        src = AudioSource(self.s.audio.input, 16000, self.s.audio.channel, self.s.audio.gain_db)
        peak, levels, t0 = -120.0, [], time.monotonic()
        try:
            async for chunk in src.chunks():
                levels.append(rms_db(chunk))
                if time.monotonic() - t0 >= seconds:
                    break
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            src.stop()
        avg = sum(levels) / len(levels) if levels else -120.0
        peak = max(levels) if levels else -120.0
        self.audio_checked = True
        verdict = "silent" if peak < -60 else "quiet" if peak < -30 else "too loud" if peak > -3 else "good"
        return {"ok": True, "avg_db": round(avg, 1), "peak_db": round(peak, 1), "verdict": verdict}

    async def start_conversation(self, a: Dict, b: Dict) -> Dict:
        if self.engine and self.engine.running:
            raise RuntimeError("live translation is running; stop it first")
        self.conversation = Conversation(self.s, self.bus, self.asr, self.mt, self.tts,
                                         Party("a", a["lang"], a.get("input", "default"), int(a.get("channel", 0)),
                                               a.get("output", "")),
                                         Party("b", b["lang"], b.get("input", "default"), int(b.get("channel", 1)),
                                               b.get("output", "")))
        await self.conversation.start()
        return {"state": "live"}

    def https_info(self) -> Dict[str, Any]:
        """What /setup and the console show about offline HTTPS (no secrets: the CA key stays put)."""
        b = self.s.box
        if not b.https or not b.https_port:
            return {"enabled": False}
        info: Dict[str, Any] = {"enabled": True, "port": b.https_port,
                                "lan": (b.https_host or b.host) not in ("127.0.0.1", "localhost", "::1")}
        if self.tls:
            try:
                info["fingerprint"] = self.tls.fingerprint()
                info.update(self.tls.server_names())
            except Exception as exc:          # unreadable files: report, do not crash status
                info["error"] = str(exc)
        return info

    def ensure_tls(self):
        if self.tls is None and self.s.box.https and self.s.box.https_port:
            from .net import tls
            from .net.qr import local_ips
            self.tls = tls.ensure(self.s.tls_dir, local_ips(), [self.s.box.hostname])
        return self.tls

    def public_url(self) -> str:
        return listen_url(self.s.box.http_port, self.s.box.public_url)

    # ------------------------------------------------------------------ status
    def status_summary(self) -> Dict:
        e = self.engine
        st = e.stats() if e else {"running": False, "langs": {}}
        from .audio.pulpit import get_feed
        sup = self.supervisor
        stages: Dict[str, Any] = {}
        for n, p in sup.procs.items():
            stages[n] = bool(p.healthy)
        for n, ok in sup.health.items():
            stages[n] = bool(ok)
        tts_status = self.tts.status() if hasattr(self.tts, "status") else None
        if tts_status is not None:                    # natural voice server health; Piper keeps speaking if it is down
            stages["voice"] = bool(tts_status["natural_ok"])
        else:
            stages["voice"] = type(self.tts).__name__ not in ("TtsEngine", "NullTts")
        return {"box": self.s.box.name, "wizard_done": bool(self.s.box.wizard_done), "profile": self.s.box.profile, "rig": self.s.box.rig,
                "network_mode": self.s.box.network_mode, "stages": stages,
                "tts": tts_status, "source": (e.source_spec if e else self.s.audio.input), "configured_source": self.s.audio.input,
                "preacher_language": {"mode": self.s.box.source_language,
                                      "current": (e.src_lang if e and e.running else (self.s.box.source_language if self.s.box.source_language != "auto" else ""))},
                "pulpit": get_feed().status(),
                "https": self.https_info(),
                "mode": self.s.box.mode, "live": bool(e and e.running),
                "conversation": bool(self.conversation and self.conversation.running),
                "engine": st, "listeners": self.hub.counts(), "enabled": self.s.languages.enabled,
                "servers_ready": self.supervisor.ready, "url": self.public_url(),
                # the Wi-Fi name the join QR encodes (same rule as /api/qr/wifi.svg)
                "wifi_ssid": self.s.privacy.neutral_ssid if self.s.box.mode == "field" else self.s.net.ssid,
                "memory_only": self.s.privacy.memory_only, "locked": not self.vault.unlocked}
