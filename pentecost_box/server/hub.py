"""Fan-out to phones. One WebSocket per listener; each gets only its own language.

Text frames are JSON (captions, Scripture cards, notices). Binary frames are audio:
  8-byte header from codec.frame_header + mu-law 16 kHz mono.
A slow phone never slows the others: each connection has its own bounded queue, and old audio is
dropped first when a phone falls behind (it would be stale anyway).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Set

from ..audio.codec import frame_header
from ..events import EventBus

log = logging.getLogger(__name__)


@dataclass(eq=False)
class Listener:
    ws: Any
    lang: str
    audio: bool = False
    joined: float = field(default_factory=time.time)
    queue: "asyncio.Queue" = field(default_factory=lambda: asyncio.Queue(maxsize=64))
    dropped: int = 0
    seq: int = 0

    def offer(self, item) -> None:
        if self.queue.full():
            # drop the oldest audio frame first, else the oldest item
            items = []
            while not self.queue.empty():
                items.append(self.queue.get_nowait())
            idx = next((i for i, x in enumerate(items) if isinstance(x, (bytes, bytearray))), 0)
            items.pop(idx)
            self.dropped += 1
            for x in items:
                self.queue.put_nowait(x)
        self.queue.put_nowait(item)


class ListenerHub:
    def __init__(self, bus: EventBus):
        self.bus = bus
        self.listeners: Set[Listener] = set()
        self.last_captions: Dict[str, list] = {}     # lang -> last few captions for late joiners
        self.notice: Optional[str] = None
        self.state = "idle"
        self.extra_audio = None          # callable -> {lang: n} (pocket-mode listeners)
        self._task: Optional[asyncio.Task] = None
        self._sub = bus.subscribe("caption", "scripture.card", "audio.tts", "asr.partial",
                                  "session.state", "notice", maxsize=2000)

    def start(self) -> None:
        if not self._task:
            self._task = asyncio.create_task(self._pump(), name="hub")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    def counts(self) -> Dict[str, Dict[str, int]]:
        out: Dict[str, Dict[str, int]] = {}
        for l in self.listeners:
            c = out.setdefault(l.lang, {"total": 0, "audio": 0})
            c["total"] += 1
            c["audio"] += int(l.audio)
        if self.extra_audio:
            for lang, n in self.extra_audio().items():
                c = out.setdefault(lang, {"total": 0, "audio": 0})
                c["total"] += n
                c["audio"] += n
        return out

    async def serve(self, ws, lang: str, audio: bool) -> None:
        l = Listener(ws, lang, audio)
        self.listeners.add(l)
        self.bus.publish("listener.join", lang=lang, audio=audio, total=len(self.listeners))
        sender = asyncio.create_task(self._sender(l))
        try:
            await ws.send_text(json.dumps({"type": "hello", "state": self.state, "notice": self.notice,
                                           "recent": self.last_captions.get(lang, [])[-3:]}))
            while True:
                msg = await ws.receive_text()
                try:
                    data = json.loads(msg)
                except ValueError:
                    continue
                if data.get("type") == "set":
                    if "lang" in data:
                        l.lang = str(data["lang"])[:16]
                    if "audio" in data:
                        l.audio = bool(data["audio"])
                    self.bus.publish("listener.change", lang=l.lang, audio=l.audio)
                elif data.get("type") == "flag":
                    # a listener tapped "this line seemed wrong": feeds the glossary review
                    self.bus.publish("listener.flag", lang=l.lang, sid=data.get("sid"),
                                     note=str(data.get("note", ""))[:200])
                elif data.get("type") == "ping":
                    l.offer(json.dumps({"type": "pong", "t": data.get("t")}))
        except Exception:
            pass
        finally:
            sender.cancel()
            self.listeners.discard(l)
            self.bus.publish("listener.leave", lang=l.lang, total=len(self.listeners))

    async def _sender(self, l: Listener) -> None:
        try:
            while True:
                item = await l.queue.get()
                if isinstance(item, (bytes, bytearray)):
                    await l.ws.send_bytes(bytes(item))
                else:
                    await l.ws.send_text(item)
        except Exception:
            pass

    async def _pump(self) -> None:
        while True:
            ev = await self._sub.get()
            t = ev["type"]
            if t == "caption":
                msg = {"type": "caption", "sid": ev["sid"], "text": ev["text"], "flags": ev.get("flags", []),
                       "scripture": ev.get("scripture"), "lang": ev["lang"]}
                rec = self.last_captions.setdefault(ev["lang"], [])
                rec.append(msg)
                del rec[:-10]
                self._send(ev["lang"], json.dumps(msg, ensure_ascii=False))
            elif t == "scripture.card":
                for lang, card in ev["per_lang"].items():
                    self._send(lang, json.dumps({"type": "scripture", "label": ev["label"], "vids": ev["vids"],
                                                 **card}, ensure_ascii=False))
            elif t == "audio.tts":
                for l in list(self.listeners):
                    if l.lang == ev["lang"] and l.audio:
                        l.seq += 1
                        l.offer(frame_header(l.seq, ev["rate"], ev["lang"]) + ev["mulaw"])
            elif t == "asr.partial":
                self._send_all(json.dumps({"type": "speaking"}))
            elif t == "session.state":
                self.state = ev["state"]
                self._send_all(json.dumps({"type": "state", "state": ev["state"]}))
            elif t == "notice":
                per = ev.get("per_lang") or {}
                self.notice = ev.get("text") or None
                for l in list(self.listeners):
                    txt = per.get(l.lang, self.notice)
                    l.offer(json.dumps({"type": "notice", "text": txt}, ensure_ascii=False))

    def _send(self, lang: str, text: str) -> None:
        for l in list(self.listeners):
            if l.lang == lang:
                l.offer(text)

    def _send_all(self, text: str) -> None:
        for l in list(self.listeners):
            l.offer(text)
