"""HTTP server: listener page, pastor console, APIs, WebSockets, captive portal.

Everything is served from the box itself. No CDN, no fonts from the internet, no analytics.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from typing import Any, Dict, Optional

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__, languages
from ..audio.capture import list_devices
from ..audio.pulpit import get_feed
from ..config import PKG_DIR, save_overrides
from ..hw import probe
from ..mt.glossary import load_glossary, save_church_terms
from ..net import qr
from ..runtime import Runtime
from ..security import wipe as wipe_mod
from .pocket import PocketManager

log = logging.getLogger(__name__)
WEB = PKG_DIR / "web"
TOKEN_TTL = 12 * 3600
CAPTIVE_PATHS = ["/generate_204", "/gen_204", "/hotspot-detect.html", "/library/test/success.html",
                 "/ncsi.txt", "/connecttest.txt", "/redirect", "/canonical.html", "/success.txt"]


class Auth:
    def __init__(self, rt: Runtime):
        self.rt = rt
        self.tokens: Dict[str, float] = {}
        self.fails: Dict[str, list] = {}

    def check_rate(self, ip: str) -> None:
        now = time.time()
        f = [t for t in self.fails.get(ip, []) if now - t < 300]
        self.fails[ip] = f
        if len(f) >= 5:
            raise HTTPException(429, "Too many wrong PINs. Wait 5 minutes.")

    def issue(self) -> str:
        tok = secrets.token_urlsafe(32)
        self.tokens[tok] = time.time() + TOKEN_TTL
        return tok

    def valid(self, tok: Optional[str]) -> bool:
        if not tok:
            return False
        exp = self.tokens.get(tok)
        if not exp or exp < time.time():
            self.tokens.pop(tok, None)
            return False
        return True

    def revoke_all(self) -> None:
        self.tokens.clear()


def create_app(rt: Runtime) -> FastAPI:
    app = FastAPI(title="Pentecost Box", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    auth = Auth(rt)
    pocket = PocketManager(rt.bus)
    rt.hub.extra_audio = pocket.audio_listeners
    app.state.rt = rt

    @app.on_event("startup")
    async def _startup():
        try:
            from ..tts.voicematch import VoiceMatch
            asyncio.get_running_loop().run_in_executor(None, VoiceMatch(rt.s.data_dir, rt.s.tts.url).sync_on_start)
        except Exception:
            pass
        await rt.start()
        pocket.start()

    @app.on_event("shutdown")
    async def _shutdown():
        await rt.shutdown()

    def local_only(request: Request) -> None:
        if not rt.s.box.console_lan and request.client and request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "The console is set to open only on the box's own screen.")

    def need_auth(request: Request) -> None:
        local_only(request)
        tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.cookies.get("pbox")
        if not auth.valid(tok):
            raise HTTPException(401, "Sign in with the admin PIN")

    # ------------------------------------------------------------------ pages
    @app.get("/", response_class=HTMLResponse)
    async def listener_page():
        return FileResponse(WEB / "listener" / "index.html")

    @app.get("/console", response_class=HTMLResponse)
    async def console_page(request: Request):
        local_only(request)
        return FileResponse(WEB / "console" / "index.html")

    @app.get("/pulpit", response_class=HTMLResponse)
    async def pulpit_page(request: Request):
        local_only(request)
        return FileResponse(WEB / "pulpit" / "index.html")

    @app.get("/setup", response_class=HTMLResponse)
    async def setup_page():
        return FileResponse(WEB / "setup" / "index.html")

    @app.get("/setup/ca.crt")
    async def setup_ca():
        f = await asyncio.to_thread(rt.ensure_tls)
        if not f:
            raise HTTPException(404, "HTTPS is turned off on this box")
        # DER with the CA MIME type: iOS Safari offers to install it as a profile; Android saves it
        return Response(f.ca_der, media_type="application/x-x509-ca-cert",
                        headers={"Content-Disposition": 'attachment; filename="PentecostBox-CA.crt"',
                                 "Cache-Control": "no-store"})

    @app.get("/setup/ca.pem")
    async def setup_ca_pem():
        f = await asyncio.to_thread(rt.ensure_tls)
        if not f:
            raise HTTPException(404, "HTTPS is turned off on this box")
        return Response(f.ca_cert.read_bytes(), media_type="application/x-pem-file",
                        headers={"Content-Disposition": 'attachment; filename="PentecostBox-CA.pem"'})

    @app.get("/api/public/setup")
    async def public_setup(request: Request):
        await asyncio.to_thread(rt.ensure_tls)
        info = rt.https_info()
        host = (request.url.hostname or qr.local_ips()[0])
        if host in ("localhost",):
            host = "127.0.0.1"
        out = {"https": info, "http_url": f"http://{host}:{rt.s.box.http_port}/",
               "hostname": rt.s.box.hostname, "network_mode": rt.s.box.network_mode}
        if info.get("enabled"):
            out["https_url"] = f"https://{host}:{info['port']}/"
            out["pulpit_url"] = f"https://{host}:{info['port']}/pulpit"
            out["ca_url"] = f"http://{host}:{rt.s.box.http_port}/setup/ca.crt"
        return out

    @app.get("/api/qr/text.svg")
    async def qr_text(data: str = Query(..., max_length=300)):
        if not data.startswith(("http://", "https://")):
            raise HTTPException(400, "only http(s) links")
        return Response(qr.svg(data, dark="#0d1320", light="#ffffff"), media_type="image/svg+xml")

    def _print_ctx(request: Request):
        listen = rt.public_url()
        base = listen.rstrip("/")
        mode = rt.s.box.mode
        ssid = rt.s.privacy.neutral_ssid if mode == "field" else rt.s.net.ssid
        name = rt.s.privacy.neutral_ssid if mode == "field" else rt.s.box.name
        return name, listen, base, ssid

    @app.get("/print/{kind}", response_class=HTMLResponse)
    async def print_page(kind: str, request: Request):
        from . import poster as P
        name, listen, base, ssid = _print_ctx(request)
        lq = "/api/qr/listen.svg"
        if kind == "poster":
            return HTMLResponse(P.poster(name, listen, lq, "/api/qr/wifi.svg" if ssid else None, ssid, rt.s.languages.enabled))
        if kind == "tent":
            return HTMLResponse(P.tent(name, listen, lq, rt.s.languages.enabled))
        if kind == "quickstart":
            return HTMLResponse(P.quickstart(name, listen, base + "/console", lq))
        raise HTTPException(404, "unknown page")

    for path in CAPTIVE_PATHS:
        app.add_api_route(path, lambda: RedirectResponse("/", status_code=302), methods=["GET"],
                          include_in_schema=False)

    app.mount("/static", StaticFiles(directory=str(WEB)), name="static")

    # ------------------------------------------------------------------ public API
    @app.get("/api/public/info")
    async def public_info():
        enabled = list(rt.engine.langs) if rt.engine else rt.s.languages.enabled
        src = rt.engine.src_lang if rt.engine and rt.engine.running else (
            rt.s.box.source_language if rt.s.box.source_language != "auto" else "")
        langs = []
        # every enabled language, plus the preacher's own language when it is known and not already listed
        for code in ([src] if src and not any(languages.same_language(src, c) for c in enabled) else []) + list(enabled):
            l = languages.get(code)
            same = bool(src) and languages.same_language(src, code)
            langs.append({"code": code, "name": l.name, "native": l.native, "rtl": l.rtl,
                          "audio": not same and rt.tts.supports(code), "tier": l.tier,
                          "original": same})
        mode = rt.s.box.mode
        return {"name": rt.s.privacy.neutral_ssid if mode == "field" else rt.s.box.name, "mode": mode,
                "state": rt.hub.state, "languages": langs, "no_trace": rt.s.privacy.no_trace_listener or mode == "field",
                "version": __version__, "ui_language": rt.s.box.ui_language or "en"}

    @app.websocket("/ws/listen")
    async def ws_listen(ws: WebSocket, lang: str = Query("es"), audio: int = Query(0)):
        await ws.accept()
        await rt.hub.serve(ws, lang, bool(audio))

    @app.get("/audio/{lang}.mp3")
    async def pocket_audio(lang: str):
        try:
            q = await pocket.attach(lang)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc))

        async def gen():
            try:
                while True:
                    yield await q.get()
            finally:
                await pocket.detach(lang, q)

        return StreamingResponse(gen(), media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/qr/wifi.svg")
    async def qr_wifi():
        rt.qr_viewed = True
        ssid = rt.s.privacy.neutral_ssid if rt.s.box.mode == "field" else rt.s.net.ssid
        return Response(qr.svg(qr.wifi_payload(ssid, rt.s.net.wifi_password)), media_type="image/svg+xml")

    @app.get("/api/qr/listen.svg")
    async def qr_listen():
        rt.qr_viewed = True
        return Response(qr.svg(rt.public_url()), media_type="image/svg+xml")

    # ------------------------------------------------------------------ auth
    @app.get("/api/auth/state")
    async def auth_state(request: Request):
        local_only(request)
        tok = request.cookies.get("pbox") or request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        return {"initialized": rt.vault.initialized, "signed_in": auth.valid(tok)}

    @app.post("/api/auth/setup")
    async def auth_setup(request: Request, body: Dict[str, Any] = Body(...)):
        local_only(request)
        if rt.vault.initialized:
            raise HTTPException(409, "A PIN is already set")
        pin = str(body.get("pin", ""))
        if not pin.isdigit() or len(pin) < 6:
            raise HTTPException(400, "Use a PIN of at least 6 digits (8+ in the field)")
        await asyncio.to_thread(rt.vault.init, pin)
        tok = auth.issue()
        resp = JSONResponse({"ok": True, "token": tok})
        resp.set_cookie("pbox", tok, httponly=True, samesite="strict", max_age=TOKEN_TTL)
        return resp

    @app.post("/api/auth/login")
    async def auth_login(request: Request, body: Dict[str, Any] = Body(...)):
        local_only(request)
        ip = request.client.host if request.client else "?"
        auth.check_rate(ip)
        ok = await asyncio.to_thread(rt.vault.unlock, str(body.get("pin", "")))
        if not ok:
            auth.fails.setdefault(ip, []).append(time.time())
            raise HTTPException(401, "Wrong PIN")
        tok = auth.issue()
        resp = JSONResponse({"ok": True, "token": tok})
        resp.set_cookie("pbox", tok, httponly=True, samesite="strict", max_age=TOKEN_TTL)
        return resp

    @app.post("/api/auth/logout", dependencies=[Depends(need_auth)])
    async def auth_logout():
        auth.revoke_all()
        rt.vault.lock()
        resp = JSONResponse({"ok": True})
        resp.delete_cookie("pbox")
        return resp

    # ------------------------------------------------------------------ console API
    A = [Depends(need_auth)]

    @app.get("/api/status", dependencies=A)
    async def status():
        return {**rt.status_summary(), "agents": [a.status() for a in rt.agents],
                "setup": rt.forge.setup_checklist(), "version": __version__}

    @app.get("/api/hardware", dependencies=A)
    async def hardware():
        rep = await asyncio.to_thread(probe.probe, str(rt.s.data_dir))
        return {"report": rep.to_dict(), "estimate": probe.capacity_estimate(rep)}

    @app.post("/api/session/start", dependencies=A)
    async def session_start(body: Dict[str, Any] = Body(default={})):
        try:
            return await rt.start_session(body.get("source"))
        except RuntimeError as exc:
            raise HTTPException(409, str(exc))

    @app.post("/api/session/stop", dependencies=A)
    async def session_stop():
        return await rt.stop_session()

    @app.post("/api/session/test", dependencies=A)
    async def session_test():
        rt.test_done = True
        return await rt.audio_test(3.0)

    @app.get("/api/languages", dependencies=A)
    async def langs_list():
        return {"enabled": rt.s.languages.enabled, "source": rt.s.box.source_language,
                "source_choices": languages.source_choices(),
                "source_now": (rt.engine.src_lang if rt.engine and rt.engine.running else ""),
                "max_live": rt.s.languages.max_live, "all": languages.public_list(),
                "voices": {c: rt.tts.supports(c) for c in languages.LANGS}}

    @app.post("/api/languages/{code}", dependencies=A)
    async def lang_add(code: str):
        try:
            rt.add_language(code)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        return {"enabled": rt.s.languages.enabled}

    @app.delete("/api/languages/{code}", dependencies=A)
    async def lang_remove(code: str):
        await rt.remove_language(code)
        return {"enabled": rt.s.languages.enabled}

    @app.get("/api/glossary/{lang}", dependencies=A)
    async def glossary_get(lang: str):
        return {"lang": lang, "terms": load_glossary(lang, rt.s.data_dir).terms}

    @app.post("/api/glossary/{lang}", dependencies=A)
    async def glossary_set(lang: str, body: Dict[str, Any] = Body(...)):
        terms = {str(k): ([str(x) for x in v] if isinstance(v, list) else [str(v)])
                 for k, v in (body.get("terms") or {}).items()}
        save_church_terms(lang, rt.s.data_dir, terms)
        if rt.engine and lang in rt.engine.langs:
            rt.engine.langs[lang].glossary.update(terms)
        return {"ok": True, "count": len(terms)}

    @app.get("/api/audio/devices", dependencies=A)
    async def audio_devices():
        return {"devices": await asyncio.to_thread(list_devices), "current": rt.s.audio.input}

    @app.post("/api/settings", dependencies=A)
    async def settings_patch(body: Dict[str, Any] = Body(...)):
        allowed = {"audio": {"input", "channel", "gain_db", "vad"}, "privacy": {"memory_only", "keep_days",
                   "no_trace_listener", "record_audio", "neutral_ssid"}, "box": {"name", "wizard_done", "mode", "ui_language",
                   "console_lan", "public_url", "source_language"}, "net": {"ssid", "wifi_password"}, "languages": {"bibles"}}
        patch: Dict[str, Any] = {}
        for sec, keys in body.items():
            if sec not in allowed or not isinstance(keys, dict):
                raise HTTPException(400, f"cannot change {sec}")
            for k, v in keys.items():
                if k not in allowed[sec]:
                    raise HTTPException(400, f"cannot change {sec}.{k}")
                if (sec, k) == ("box", "source_language"):
                    try:
                        v = rt.set_source_language(str(v))
                    except (KeyError, ValueError) as exc:
                        raise HTTPException(400, str(exc))
                setattr(getattr(rt.s, sec), k, v)
                patch.setdefault(sec, {})[k] = v
        save_overrides(rt.s, patch)
        return {"ok": True, "applied": patch, "note": "Audio changes apply at the next Start."}

    @app.get("/api/voice-match", dependencies=A)
    async def voice_match_status():
        from ..tts.voicematch import VoiceMatch
        return await asyncio.to_thread(VoiceMatch(rt.s.data_dir, rt.s.tts.url).status)

    @app.post("/api/voice-match/clip", dependencies=A)
    async def voice_match_clip(request: Request):
        from ..tts.voicematch import VoiceMatch, VoiceMatchError
        data = await request.body()
        if not data or len(data) > 60_000_000:
            raise HTTPException(400, "no audio, or the file is too large")
        try:
            return await asyncio.to_thread(VoiceMatch(rt.s.data_dir, rt.s.tts.url).save_clip, data)
        except VoiceMatchError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/voice-match", dependencies=A)
    async def voice_match_set(body: Dict[str, Any] = Body(...)):
        from ..tts.voicematch import VoiceMatch, VoiceMatchError
        vm = VoiceMatch(rt.s.data_dir, rt.s.tts.url)
        try:
            if body.get("delete"):
                return await asyncio.to_thread(vm.delete_clip)
            return await asyncio.to_thread(vm.set_enabled, bool(body.get("enabled")), bool(body.get("consent")))
        except VoiceMatchError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/notes", dependencies=A)
    async def notes(body: Dict[str, Any] = Body(...)):
        return rt.set_notes(str(body.get("text", ""))[:100_000])

    @app.post("/api/notice", dependencies=A)
    async def notice(body: Dict[str, Any] = Body(...)):
        text = str(body.get("text", ""))[:500]
        per: Dict[str, str] = {}
        if text:
            for code in (list(rt.engine.langs) if rt.engine else rt.s.languages.enabled):
                try:
                    ui = rt.s.box.ui_language or "en"          # the operator types in the console's language
                    if languages.same_language(ui, code):
                        per[code] = text
                        continue
                    r = await rt.mt.translate(text, languages.get(ui).tg, languages.get(code).tg, None, 200, False)
                    per[code] = r.text
                except Exception:
                    per[code] = text
        rt.bus.publish("notice", text=text, per_lang=per)
        return {"ok": True, "per_lang": per}

    @app.get("/api/bibles", dependencies=A)
    async def bibles():
        return {"bibles": [b.__dict__ for b in rt.store.bibles()] if rt.store else [],
                "chosen": rt.s.languages.bibles}

    @app.get("/api/sessions", dependencies=A)
    async def sessions():
        return {"sessions": rt.sessions.list()}

    @app.get("/api/sessions/{sid}", dependencies=A)
    async def session_get(sid: str):
        try:
            return rt.sessions.load(sid)
        except KeyError:
            raise HTTPException(404, "no such session")

    @app.post("/api/sessions/{sid}/pack", dependencies=A)
    async def session_pack(sid: str):
        scribe = next(a for a in rt.agents if a.name == "scribe")
        pack = await scribe.make_pack(rt.sessions.load(sid))
        if pack is None:
            raise HTTPException(503, "The sermon pack could not be written (is the assistant model loaded?)")
        return pack

    @app.delete("/api/sessions/{sid}", dependencies=A)
    async def session_delete(sid: str):
        return {"deleted": rt.sessions.delete(sid)}

    @app.get("/api/library/search", dependencies=A)
    async def library_search(q: str):
        return {"quotes": [x.__dict__ for x in rt.library.search(q)]}

    @app.post("/api/library/ask", dependencies=A)
    async def library_ask(body: Dict[str, Any] = Body(...)):
        return await rt.library.answer(str(body.get("q", "")), rt.llm)

    # ------------------------------------------------------------------ Forge
    @app.post("/api/forge/ask", dependencies=A)
    async def forge_ask(body: Dict[str, Any] = Body(...)):
        ans = await rt.forge.ask(str(body.get("q", ""))[:2000], body.get("lang") or rt.s.box.ui_language)
        return ans.to_dict()

    @app.post("/api/forge/action", dependencies=A)
    async def forge_action(body: Dict[str, Any] = Body(...)):
        try:
            res = await rt.forge.run_tool(str(body.get("tool")), body.get("args") or {}, confirmed=True)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except Exception as exc:
            raise HTTPException(400, str(exc))
        return {"ok": True, "result": res}

    @app.get("/api/forge/tips", dependencies=A)
    async def forge_tips():
        return {"tips": rt.forge.tips[-20:], "setup": rt.forge.setup_checklist(), "tools": rt.forge.tool_list()}

    # ------------------------------------------------------------------ whisper mode
    @app.post("/api/conversation/start", dependencies=A)
    async def conv_start(body: Dict[str, Any] = Body(...)):
        if not body.get("consent"):
            raise HTTPException(400, "Ask both people before starting, then tick consent.")
        try:
            return await rt.start_conversation(body["a"], body["b"])
        except (RuntimeError, KeyError) as exc:
            raise HTTPException(409, str(exc))

    @app.post("/api/conversation/stop", dependencies=A)
    async def conv_stop():
        if rt.conversation:
            await rt.conversation.stop()
        return {"state": "stopped"}

    @app.post("/api/conversation/mute", dependencies=A)
    async def conv_mute(body: Dict[str, Any] = Body(...)):
        if rt.conversation:
            rt.conversation.mute(body["who"], bool(body.get("on")))
        return {"ok": True}

    # ------------------------------------------------------------------ safety
    @app.post("/api/wipe", dependencies=A)
    async def do_wipe(request: Request, body: Dict[str, Any] = Body(...)):
        ip = request.client.host if request.client else "?"
        auth.check_rate(ip)
        if not await asyncio.to_thread(rt.vault.unlock, str(body.get("pin", ""))):
            auth.fails.setdefault(ip, []).append(time.time())
            raise HTTPException(401, "Wrong PIN")
        if body.get("confirm") != "WIPE":
            raise HTTPException(400, "Type WIPE to confirm")
        await rt.stop_session()
        done = await asyncio.to_thread(wipe_mod.wipe, rt.s, rt.vault, "full" if body.get("full") else "data")
        auth.revoke_all()
        rt.bus.publish("box.wiped", full=bool(body.get("full")))
        return {"ok": True, "done": done}

    @app.post("/api/radio/off", dependencies=A)
    async def radio_off():
        return {"done": await asyncio.to_thread(wipe_mod.radio_off)}

    # ------------------------------------------------------------------ console live feed
    @app.websocket("/ws/console")
    async def ws_console(ws: WebSocket, token: str = Query("")):
        tok = token or ws.cookies.get("pbox")
        if not auth.valid(tok):
            await ws.close(code=4401)
            return
        await ws.accept()
        sub = rt.bus.subscribe(maxsize=500)
        try:
            for ev in rt.bus.recent(limit=50):
                await ws.send_text(json.dumps(ev, default=str))
            while True:
                try:
                    ev = await asyncio.wait_for(sub.get(), timeout=2.0)
                except asyncio.TimeoutError:
                    await ws.send_text(json.dumps({"type": "tick", "status": rt.status_summary()}, default=str))
                    continue
                if ev["type"].startswith("audio.tts"):
                    continue
                await ws.send_text(json.dumps(ev, default=str))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sub.close()

    # ------------------------------------------------------------------ pulpit microphone
    @app.websocket("/ws/pulpit")
    async def ws_pulpit(ws: WebSocket, token: str = Query("")):
        host = ws.client.host if ws.client else ""
        if not rt.s.box.console_lan and host not in ("127.0.0.1", "::1"):
            await ws.close(code=4403)
            return
        tok = token or ws.cookies.get("pbox")
        if not auth.valid(tok):
            await ws.close(code=4401)
            return
        await ws.accept()
        feed = get_feed()
        cid = feed.connect()
        rate = 16000
        rt.bus.publish("pulpit.connect", phones=len(feed.connected))
        last = 0.0
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    feed.push(cid, msg["bytes"], rate)
                elif msg.get("text"):
                    try:
                        data = json.loads(msg["text"])
                    except ValueError:
                        continue
                    kind = data.get("type")
                    if kind == "hello":
                        try:
                            rate = int(data.get("rate", 16000))
                        except (TypeError, ValueError):
                            rate = 16000
                    elif kind == "mute":
                        feed.set_mute(cid, bool(data.get("on")))
                        rt.bus.publish("pulpit.mute", on=feed.muted)
                    elif kind == "ping":
                        last = 0.0
                now = time.monotonic()
                if now - last > 0.5:
                    last = now
                    e = rt.engine
                    live = bool(e and e.running)
                    await ws.send_text(json.dumps({
                        "type": "status", "active": feed.active == cid, "muted": feed.muted,
                        "live": live, "source": e.source_spec if e else rt.s.audio.input,
                        "using_pulpit": live and e.source_spec == "pulpit",
                        "level_db": round(feed.level_db, 1),
                        "listeners": sum(c["total"] for c in rt.hub.counts().values())}))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            feed.disconnect(cid)
            rt.bus.publish("pulpit.disconnect", phones=len(feed.connected))

    @app.get("/healthz")
    async def healthz():
        return PlainTextResponse("ok")

    return app
