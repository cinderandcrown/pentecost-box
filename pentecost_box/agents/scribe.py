"""Scribe: keeps the transcript of each session and writes the sermon pack afterwards.

During the service it only records (cheap). After Stop, when the GPU is free, it uses the local
language model to write: a summary, key points, the Scripture that was read (from the exact
cards, not from the model), small-group questions and prayer points; then translates the summary
into every listener language with the translation model.
Long sermons are summarized in parts first (map), then combined (reduce), to fit small models.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import re
import secrets
import time
from typing import Optional

from .. import languages
from ..events import EventBus
from .base import Agent

PACK_SYSTEM = ("You help a church write a short sermon pack from a transcript. Write plainly and warmly. "
               "Never invent Bible verses or quotes: the verse list is supplied separately. "
               "Return JSON with keys: title (string), summary (3-5 sentences), key_points (list of 3-6 strings), "
               "questions (list of 4-6 small-group discussion questions), prayer (list of 2-4 prayer points).")
CHUNK_WORDS = 1800


_ORDINAL = re.compile(r"^(first|second|third|fourth|fifth|finally|notice|remember|so let me|let me leave)\b", re.I)


def plain_pack(sess: dict, text: str) -> dict:
    """No-model sermon pack: the opening sentences as the summary, and the sentences that start with
    an ordinal or "notice/remember" as key points. Nothing is invented; every line is the speaker's own."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    summary = " ".join(sents[1:5] if len(sents) > 5 else sents[:4])
    points = [s for s in sents if _ORDINAL.match(s)][:6]
    return {"title": sents[0][:80] if sents else "", "summary": summary, "key_points": points,
            "questions": [], "prayer": [], "plain_text": True}


class Scribe(Agent):
    name = "scribe"
    title = "Transcripts & sermon packs"
    interval_s = 0.0

    def __init__(self, bus: EventBus, rt):
        super().__init__(bus)
        self.rt = rt
        self.sub = bus.subscribe("session.state", "sentence", "caption", "scripture.card", maxsize=5000)
        self.cur: Optional[dict] = None
        self.packing = False

    def _new(self) -> dict:
        return {"id": dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3),
                "title": "", "started": time.time(), "ended": None,
                "source_lang": self.rt.s.box.source_language, "source_langs": [], "langs": [], "transcript": [],
                "captions": {}, "scripture": [], "pack": None}

    async def step(self) -> None:
        ev = await self.sub.get()
        t = ev["type"]
        if t == "session.state" and ev["state"] == "live":
            self.cur = self._new()
            self.cur["langs"] = ev.get("langs", [])
        elif self.cur is None:
            return
        elif t == "sentence":
            lang = ev.get("lang") or ""
            if lang and lang not in self.cur["source_langs"]:
                self.cur["source_langs"].append(lang)
            self.cur["source_lang"] = lang or self.cur["source_lang"]       # the last language heard; the list has them all
            self.cur["transcript"].append({"sid": ev["sid"], "t": ev["ts"], "text": ev["text"], "conf": ev.get("conf"), "lang": lang})
        elif t == "caption" and ev["lang"] not in self.cur["source_langs"] and ev["lang"] != self.cur["source_lang"]:
            self.cur["captions"].setdefault(ev["lang"], []).append({"sid": ev["sid"], "text": ev["text"],
                                                                    "flags": ev.get("flags", [])})
        elif t == "scripture.card":
            if ev["label"] not in [x["label"] for x in self.cur["scripture"]]:
                self.cur["scripture"].append({"label": ev["label"], "vids": ev["vids"], "t": ev["ts"]})
        elif t == "session.state" and ev["state"] == "stopped":
            sess, self.cur = self.cur, None
            sess["ended"] = time.time()
            if sess["transcript"]:
                sid = self.rt.sessions.save(sess)
                self.act("saved the session", "transcript kept " + ("in memory only" if self.rt.s.privacy.memory_only
                                                                     else "encrypted on this computer"), session=sid)
                if self.rt.s.llm.backend not in ("none", ""):
                    asyncio.create_task(self.make_pack(sess))

    async def make_pack(self, sess: dict) -> Optional[dict]:
        if self.packing:
            return None
        self.packing = True
        try:
            text = " ".join(x["text"] for x in sess["transcript"])
            words = text.split()
            llm = await self.rt.llm.usable()
            if llm is None:                       # no assistant model on the box: plain-text pack, no 404
                return await self._finish_pack(sess, plain_pack(sess, text), "plain-text summary (no assistant model was available)")
            if len(words) > CHUNK_WORDS:
                parts = []
                for i in range(0, len(words), CHUNK_WORDS):
                    chunk = " ".join(words[i:i + CHUNK_WORDS])
                    parts.append(await llm.chat([
                        {"role": "system", "content": "Summarize this part of a sermon in 5 plain sentences. No invented quotes."},
                        {"role": "user", "content": chunk}], max_tokens=300))
                body = "Summaries of the sermon's parts, in order:\n" + "\n".join(parts)
            else:
                body = "Transcript:\n" + text
            verses = ", ".join(x["label"] for x in sess["scripture"]) or "none detected"
            pack = await llm.chat_json([{"role": "system", "content": PACK_SYSTEM},
                                        {"role": "user", "content": f"Scripture read: {verses}\n\n{body}"}],
                                       max_tokens=1600)
            pack["generated_by"] = getattr(llm, "model", "") or llm.name
            return await self._finish_pack(sess, pack, "")
        except Exception as exc:
            # the model failed mid-way: still give the pastor a plain-text pack
            self.act("assistant model failed; wrote a plain-text summary", str(exc), "warn")
            try:
                return await self._finish_pack(sess, plain_pack(sess, " ".join(x["text"] for x in sess["transcript"])),
                                               "plain-text summary (the assistant model failed)")
            except Exception as exc2:
                self.act("could not write the sermon pack", str(exc2), "warn")
                return None
        finally:
            self.packing = False

    async def _finish_pack(self, sess: dict, pack: dict, note: str) -> dict:
        pack["verses"] = [x["label"] for x in sess["scripture"]]
        if note:
            pack["generated_by"] = note
        pack["translations"] = {}
        for lang in sess.get("langs", []):
            try:
                r = await self.rt.mt.translate(pack.get("summary", ""), languages.get(sess["source_lang"]).tg,
                                               languages.get(lang).tg, None, 512, False)
                pack["translations"][lang] = {"summary": r.text}
            except Exception as exc:
                pack["translations"][lang] = {"error": str(exc)}
        sess["pack"] = pack
        sess["title"] = pack.get("title", "")
        self.rt.sessions.save(sess)
        self.bus.publish("pack.ready", session=sess["id"], title=sess["title"])
        self.act("sermon pack ready", f"{len(pack.get('key_points', []))} key points, "
                 f"{len(pack.get('questions', []))} questions" + (f" ({note})" if note else ""), session=sess["id"])
        return pack


class Steward(Agent):
    """Housekeeping and privacy: deletes old sessions, watches disk space, enforces memory-only."""
    name = "steward"
    title = "Privacy & housekeeping"
    interval_s = 600.0

    def __init__(self, bus: EventBus, rt):
        super().__init__(bus)
        self.rt = rt

    async def step(self) -> None:
        import shutil
        s = self.rt.s
        n = self.rt.sessions.expire(s.privacy.keep_days)
        if n:
            self.act(f"deleted {n} old session(s)", f"older than {s.privacy.keep_days} days, as set in Privacy")
        try:
            free = shutil.disk_usage(str(s.data_dir if s.data_dir.exists() else ".")).free / 2**30
            if free < 5:
                self.act("disk almost full", f"{free:.1f} GB free; delete old sessions or models", "warn")
        except OSError:
            pass
