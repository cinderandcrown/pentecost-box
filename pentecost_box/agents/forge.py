"""Forge: the Pentecost Box's own expert, inside the app.

Forge helps the pastor or missionary run the box: it walks them through setup, explains what the
other agents just did and why, diagnoses problems ("nobody can hear", "it's falling behind"),
and offers fixes as buttons.

How it decides:
  1. Live facts first. Forge reads the real status (servers, audio level, delays, listeners) before
     it answers, so it never guesses about the box.
  2. Playbooks. Common problems have hand-written, tested answers that work with no language model,
     so the 8 GB field rig gets full help too.
  3. The manual. The box's own manual (data/manual) is searched and the best sections are given to
     the model, so answers are grounded in how this software actually works.
  4. The local model (when the rig has one) writes the reply in the user's language and may propose
     actions from a fixed list. Read-only tools run at once; anything that changes the box comes
     back as a button the person must press. Forge cannot wipe the box, change the PIN or send
     anything off the box; those are not in its tool list.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

from .. import languages
from ..config import PKG_DIR
from ..events import EventBus
from ..search import Bm25, Doc, split_markdown
from .base import Agent

MANUAL_DIR = PKG_DIR / "data" / "manual"


@dataclass
class Tool:
    name: str
    description: str
    safe: bool                     # read-only: Forge may run it without asking
    fn: Callable[..., Awaitable[Any]]
    args: Dict[str, str] = field(default_factory=dict)


@dataclass
class Answer:
    reply: str
    actions: List[Dict[str, Any]] = field(default_factory=list)   # buttons: {tool, args, label}
    facts: Dict[str, Any] = field(default_factory=dict)
    sources: List[str] = field(default_factory=list)
    used_model: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"reply": self.reply, "actions": self.actions, "facts": self.facts, "sources": self.sources,
                "used_model": self.used_model}


SYSTEM = """You are Forge, the built-in expert for the Pentecost Box, an offline live sermon translation system.
You help pastors and missionaries run it. Speak plainly and briefly, like a calm technician beside them.
Rules:
- Use only the LIVE STATUS and MANUAL given below. If they do not answer it, say you are not sure and suggest the closest check.
- Never claim you already did something. To change the box, propose an action from TOOLS; the person presses a button to run it.
- Never suggest sending anything online. The box works offline by design.
- Scripture text always comes from the installed Bibles, never from you. Do not quote verses yourself.
- For safety questions in persecuted settings, be honest about limits: the box reduces traces but cannot guarantee anyone's safety.
- Reply in {lang_name}.
Return JSON only: {{"reply": "...", "actions": [{{"tool": "<name>", "args": {{}}, "label": "<button text>"}}]}}"""


class Forge(Agent):
    name = "forge"
    title = "Forge (helper)"
    interval_s = 0.0

    def __init__(self, bus: EventBus, rt):
        super().__init__(bus)
        self.rt = rt
        self.sub = bus.subscribe("agent.action", "error", "server.health", "session.state", maxsize=300)
        self.tools: Dict[str, Tool] = {}
        self.history: List[Dict[str, str]] = []
        self.tips: List[Dict[str, Any]] = []
        self._register_tools()
        self.manual = self._load_manual()

    # ------------------------------------------------------------------ knowledge
    def _load_manual(self) -> Bm25:
        docs: List[Doc] = []
        if MANUAL_DIR.exists():
            for p in sorted(MANUAL_DIR.glob("*.md")):
                docs.extend(split_markdown(p.stem, p.read_text("utf-8")))
        return Bm25(docs)

    def _register_tools(self) -> None:
        rt = self.rt

        async def get_status():
            return rt.status_summary()

        async def check_audio():
            e = rt.engine
            lvl = e.level_db if (e and e.running) else None
            return {"live": bool(e and e.running), "level_db": lvl, "input": rt.s.audio.input,
                    "verdict": ("no session running" if lvl is None else
                                "silent" if lvl < -60 else "too loud" if lvl > -3 else "good")}

        async def check_servers():
            return rt.supervisor.status() if rt.supervisor else {}

        async def list_languages():
            return {"enabled": list(rt.engine.langs) if rt.engine else rt.s.languages.enabled,
                    "listeners": rt.hub.counts() if rt.hub else {}}

        async def show_qr():
            return {"join_url": rt.public_url(), "qr_page": "/console#share"}

        async def start_session():
            await rt.start_session()
            return {"ok": True}

        async def stop_session():
            await rt.stop_session()
            return {"ok": True}

        async def add_language(code: str):
            rt.add_language(code)
            return {"ok": True, "lang": code}

        async def remove_language(code: str):
            await rt.remove_language(code)
            return {"ok": True, "lang": code}

        async def restart_server(name: str):
            if rt.supervisor:
                await rt.supervisor.restart(name)
            return {"ok": True}

        async def run_audio_test():
            return await rt.audio_test()

        for t in [
            Tool("get_status", "Read the box's live status", True, get_status),
            Tool("check_audio", "Check whether sound is reaching the box and how loud it is", True, check_audio),
            Tool("check_servers", "Check the local model servers", True, check_servers),
            Tool("list_languages", "List languages and listener counts", True, list_languages),
            Tool("show_qr", "Show the join QR code", True, show_qr),
            Tool("run_audio_test", "Listen to the input for 3 seconds and report the level", True, run_audio_test),
            Tool("start_session", "Start live translation", False, start_session),
            Tool("stop_session", "Stop live translation", False, stop_session),
            Tool("add_language", "Add a listener language", False, add_language, {"code": "language code, e.g. es"}),
            Tool("remove_language", "Remove a listener language", False, remove_language, {"code": "language code"}),
            Tool("restart_server", "Restart one model server", False, restart_server, {"name": "server name"}),
        ]:
            self.tools[t.name] = t

    def tool_list(self) -> List[Dict[str, Any]]:
        return [{"name": t.name, "description": t.description, "needs_confirmation": not t.safe, "args": t.args}
                for t in self.tools.values()]

    async def run_tool(self, name: str, args: Optional[Dict[str, Any]] = None, confirmed: bool = False) -> Any:
        t = self.tools.get(name)
        if not t:
            raise KeyError(f"Forge has no tool named {name}")
        if not t.safe and not confirmed:
            raise PermissionError("this action needs the person to press the button")
        res = await t.fn(**(args or {}))
        self.act(f"ran {name}", "pressed by the user" if not t.safe else "read-only check", tool=name)
        return res

    # ------------------------------------------------------------------ playbooks (no model needed)
    def _playbooks(self, q: str, facts: Dict[str, Any]) -> Optional[Answer]:
        ql = q.lower()
        live = facts.get("live")
        st = facts.get("status", {})

        def has(*words):
            return any(re.search(r"\b" + w, ql) for w in words)

        if has("can't hear", "cant hear", "no sound", "silent", "nothing", "no audio", "not hearing", "audio"):
            a = facts.get("audio", {})
            if not live:
                return Answer("Translation isn't running yet. Press Start, then speak into the microphone and "
                              "watch the input meter move.", [self._btn("start_session", "Start translation")], facts)
            v = a.get("verdict")
            if v == "silent":
                return Answer("The box is running but hears silence. Check the cable from the soundboard's aux or "
                              "record output, make sure that send is turned up, and that Setup has the right input "
                              "selected.", [self._btn("run_audio_test", "Test the input again")], facts)
            if v == "too loud":
                return Answer("The input is too loud and will distort words. Turn the soundboard send down until "
                              "the meter sits in the green while the pastor speaks.", [], facts)
            return Answer("Sound is reaching the box at a good level. If listeners hear nothing, ask them to tap "
                          "Listen on their phone (phones need a tap before they can play audio) and check their "
                          "volume and earbuds.", [], facts)
        if has("hdmi", "camera", "capture"):
            return Answer("Computers have no HDMI input, so HDMI audio comes in through a USB HDMI capture device. "
                          "Plug the HDMI from the soundboard or camera into it and the USB end into the box. In Setup, "
                          "pick the input marked HDMI, set channel to -1 to mix both sides, and press Test input. "
                          "Make sure the soundboard or camera is actually sending audio on its HDMI output; many "
                          "cameras send only their own mic unless set to pass the line input.",
                          [self._btn("run_audio_test", "Test the input")], facts)
        if has("behind", "delay", "slow", "lag", "late"):
            worst = max((v.get("p95", 0) for v in st.get("langs", {}).values()), default=0)
            return Answer(f"The slowest language is about {worst:.1f} seconds behind (the target is "
                          f"{self.rt.s.latency.target_s:.0f}). The Conductor is already easing the load when it can. "
                          "If it stays slow, remove a language or move to a bigger rig.",
                          [self._btn("list_languages", "Show languages")], facts)
        if has("qr", "wifi", "wi-fi", "connect", "join", "scan", "phone"):
            return Answer(f"Listeners scan the QR code to join the box's Wi-Fi, then the second code (or the address "
                          f"{self.rt.public_url()}) opens the listening page. No app is needed and no internet is used.",
                          [self._btn("show_qr", "Show QR codes")], facts)
        if has("wipe", "erase", "police", "raid", "danger", "delete everything"):
            return Answer("Open Privacy and press Quick wipe, then enter your PIN. It destroys the key that unlocks "
                          "saved sessions, so they become unreadable at once, then deletes them. Forge cannot run "
                          "the wipe for you; it must be your own deliberate action. Honest limit: no wipe can "
                          "guarantee anyone's safety.", [], facts)
        m = re.search(r"\b(add|turn on|enable)\b.*?\b([a-z]+)\b(?: language)?", ql)
        if m and has("add", "turn on", "enable") and has("language", *[l.name.lower() for l in languages.LANGS.values()]):
            for code, l in languages.LANGS.items():
                if l.name.lower().split(" ")[0] in ql or code == ql.strip():
                    return Answer(f"I can add {l.name}. The box will start translating into it right away.",
                                  [self._btn("add_language", f"Add {l.name}", code=code)], facts)
        if has("start", "begin", "go live"):
            return Answer("Ready when you are. Starting translation listens to the input and sends captions to "
                          "every connected phone.", [self._btn("start_session", "Start translation")], facts)
        return None

    @staticmethod
    def _btn(tool: str, label: str, **args) -> Dict[str, Any]:
        return {"tool": tool, "label": label, "args": args}

    # ------------------------------------------------------------------ main entry
    async def ask(self, question: str, ui_lang: str = "en") -> Answer:
        facts = {"status": self.rt.status_summary(), "live": bool(self.rt.engine and self.rt.engine.running)}
        try:
            facts["audio"] = await self.tools["check_audio"].fn()
        except Exception:
            pass
        hits = self.manual.search(question, k=3)
        manual = "\n\n".join(f"[{d.meta.get('page')} / {d.meta.get('title')}]\n{d.text[:1200]}" for _, d in hits)
        sources = [f"{d.meta.get('page')}: {d.meta.get('title')}" for _, d in hits]
        play = self._playbooks(question, facts)

        llm = self.rt.llm
        model_ok = self.rt.s.llm.backend not in ("none", "") and await _safe_health(llm)
        if model_ok:
            try:
                lang_name = languages.get(ui_lang).name if ui_lang in languages.LANGS else "English"
                tools = "\n".join(f"- {t['name']}{' (needs button)' if t['needs_confirmation'] else ''}: "
                                  f"{t['description']} {json.dumps(t['args']) if t['args'] else ''}"
                                  for t in self.tool_list())
                ctx = (f"LIVE STATUS:\n{json.dumps(facts, default=str)[:3000]}\n\nTOOLS:\n{tools}\n\nMANUAL:\n{manual}"
                       + (f"\n\nTESTED PLAYBOOK ANSWER (prefer it if it fits):\n{play.reply}" if play else ""))
                msgs = [{"role": "system", "content": SYSTEM.format(lang_name=lang_name)},
                        {"role": "system", "content": ctx}] + self.history[-6:] + [{"role": "user", "content": question}]
                data = await llm.chat_json(msgs, max_tokens=600)
                reply = str(data.get("reply", "")).strip()
                acts = [a for a in data.get("actions", []) if isinstance(a, dict) and a.get("tool") in self.tools]
                for a in acts:
                    a.setdefault("args", {})
                    a.setdefault("label", a["tool"].replace("_", " ").capitalize())
                if play:
                    known = {a["tool"] for a in acts}
                    acts += [a for a in play.actions if a["tool"] not in known]
                if reply:
                    self._remember(question, reply)
                    return Answer(reply, acts, facts, sources, True)
            except Exception as exc:
                self.last_error = f"model answer failed: {exc}"
        if play:
            play.sources = sources
            self._remember(question, play.reply)
            return play
        if hits:
            d = hits[0][1]
            return Answer(f"From the manual ({d.meta.get('title')}):\n{d.text[:900]}", [], facts, sources)
        return Answer("I'm not sure about that one. Try asking about audio, Wi-Fi and QR codes, languages, "
                      "delays, Scripture, sermon packs or field safety.", [], facts, [])

    def _remember(self, q: str, a: str) -> None:
        self.history += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        self.history = self.history[-12:]

    # ------------------------------------------------------------------ proactive tips
    async def step(self) -> None:
        ev = await self.sub.get()
        tip = None
        if ev["type"] == "agent.action" and ev.get("level") in ("warn", "error") and ev.get("agent") != "forge":
            tip = {"text": f"{ev['what'].capitalize()}: {ev['why']}", "level": ev["level"], "from": ev["agent"]}
            if ev.get("alert") == "no-audio" or ev.get("alert") == "silence":
                tip["actions"] = [self._btn("run_audio_test", "Test the input")]
            if ev.get("server"):
                tip["actions"] = [self._btn("restart_server", f"Restart {ev['server']}", name=ev["server"])]
        elif ev["type"] == "server.health" and not ev["healthy"]:
            tip = {"text": f"One part of the box ({ev['server']}) stopped answering. The box is restarting it by itself. If captions do not return in a minute, press Stop, then Start.",
                   "level": "warn", "from": "supervisor"}
        if tip:
            tip["ts"] = time.time()
            self.tips.append(tip)
            del self.tips[:-50]
            self.bus.publish("forge.tip", **tip)

    # ------------------------------------------------------------------ setup guide
    def setup_checklist(self) -> List[Dict[str, Any]]:
        rt = self.rt
        bibles = rt.store.bibles() if rt.store else []
        sup = rt.supervisor.status() if rt.supervisor else {"ready": True}
        steps = [
            ("pin", "Set your admin PIN", rt.vault.initialized),
            ("models", "Models loaded and answering", bool(sup.get("ready"))),
            ("audio", "Choose the audio input and check the level", bool(rt.s.audio.input and rt.audio_checked)),
            ("langs", "Pick listener languages", bool(rt.s.languages.enabled)),
            ("bibles", "Bibles installed for Scripture cards", bool(bibles)),
            ("wifi", "Wi-Fi ready and QR card printed", bool(rt.qr_viewed)),
            ("test", "Run a 1-minute test", bool(rt.test_done)),
        ]
        return [{"id": i, "label": l, "done": d} for i, l, d in steps]


async def _safe_health(llm) -> bool:
    try:
        return bool(await llm.health())
    except Exception:
        return False
