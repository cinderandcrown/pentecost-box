"""The church tutorials, one function per tutorial. Each drives the real Pentecost Box screens in Chrome
through Playwright and records video plus step screenshots.

Tutorial scaffolding only: the box runs with replay stand-ins (see server.py), so the captions shown are
the words and translations from a recorded test run on the RTX 4080 rig, replayed in real time.
"""
import time

from playwright.sync_api import sync_playwright

from common import Box, Take, DESKTOP, PHONE, DEMO_PIN, click, tap, type_text, smooth_move
from stage import Stage, frame_click, frame_type

LAUNCH_ARGS = ["--autoplay-policy=no-user-gesture-required"]


def launch(p):
    return p.chromium.launch(executable_path=__import__("common").CHROME, args=LAUNCH_ARGS)


def open_console_signed_in(take, base):
    pg = take.page
    pg.goto(base + "/console")
    pg.wait_for_selector("#gate:not(.hidden)", timeout=20000)
    time.sleep(1.0)
    type_text(pg, "#pin", DEMO_PIN)
    click(pg, "#gate-go")
    pg.wait_for_selector("#gate", state="hidden", timeout=15000)
    time.sleep(0.8)
    if pg.locator("#wizard:not(.hidden)").count():
        click(pg, "#wz-skip")
        pg.wait_for_selector("#wizard.hidden", state="attached")


# ----------------------------------------------------------------------------------------------
def t01_setup():
    """First-time setup for the AV / tech volunteer."""
    tid = "01-first-time-setup"
    box = Box(audio="sunday-sermon.wav", fresh=True)
    metas = []
    try:
        with sync_playwright() as p:
            br = launch(p)
            d = Take(br, tid, "desktop", zoom=1.15, height=930)
            pg = d.page
            pg.goto(box.base + "/console")
            pg.wait_for_selector("#gate:not(.hidden)", timeout=20000)
            time.sleep(1.5)
            d.step("1. Open the Pentecost Box control screen in your web browser.", "01-welcome")
            time.sleep(2.0)
            d.step("2. Pick the language for this screen. English is fine for most volunteers.", "02-screen-language")
            time.sleep(2.5)
            d.step("3. Choose a PIN with 6 or more digits. Type it twice.", "03-pin")
            type_text(pg, "#pin", DEMO_PIN)
            type_text(pg, "#pin2", DEMO_PIN)
            time.sleep(1.0)
            click(pg, "#gate-go")
            pg.wait_for_selector("#wizard:not(.hidden)", timeout=15000)
            time.sleep(1.5)
            d.step("4. The setup guide opens. Press Next to keep English for the screens.", "04-guide-language")
            time.sleep(2.5)
            click(pg, "#wz-next")
            pg.wait_for_selector("#wz-name", timeout=10000)
            time.sleep(1.0)
            d.step("5. Type your church name. Listeners see it at the top of their page.", "05-church-name")
            type_text(pg, "#wz-name", "Grace Community Church", delay=80)
            time.sleep(1.5)
            d.step("6. Leave the preacher's language on Auto-detect.", "06-preacher-language")
            time.sleep(2.5)
            for code in ["es", "pt-BR", "fa"]:
                b = pg.locator(f'#wz-langs button[data-code="{code}"]')
                if "on" not in (b.get_attribute("class") or ""):
                    click(pg, f'#wz-langs button[data-code="{code}"]', pause=0.8)
            d.step("7. Tap each language your listeners need: Spanish, Portuguese, Farsi.", "07-listener-languages")
            time.sleep(3.0)
            click(pg, "#wz-next")
            pg.wait_for_selector('input[name="wzmode"]', timeout=10000)
            time.sleep(1.2)
            d.step("8. Choose where the sound comes from: this computer, or a phone at the front.", "08-microphone")
            time.sleep(3.0)
            if pg.locator('input[name="wzmode"][value="sample"]').count():
                pg.check('input[name="wzmode"][value="sample"]')
                time.sleep(0.8)
                d.step("   Here we practise with a recording of a short sermon.", "09-practice-recording")
                time.sleep(2.5)
            click(pg, "#wz-next")
            pg.wait_for_selector("#wz-test", timeout=10000)
            time.sleep(1.0)
            d.step("9. Press Test the sound. The box listens for 3 seconds.", "10-test-sound")
            click(pg, "#wz-test")
            pg.wait_for_function("!document.getElementById('wz-test-res').textContent.includes('Listening')", timeout=15000)
            time.sleep(1.5)
            d.step("10. Read the result in plain words. Green means the sound is good.", "11-test-result")
            time.sleep(3.0)
            click(pg, "#wz-next")
            pg.wait_for_selector(".wz-qrs img", timeout=10000)
            pg.wait_for_function("[...document.querySelectorAll('.wz-qrs img')].every(i=>i.complete&&i.naturalWidth>0)")
            time.sleep(1.5)
            d.step("11. Two QR codes: the first joins the Wi-Fi, the second opens the listening page.", "12-qr-codes")
            time.sleep(4.0)
            click(pg, "#wz-next")
            pg.wait_for_selector("#wizard.hidden", state="attached", timeout=10000)
            time.sleep(2.0)
            d.step("12. Done. The home screen tells you the next step.", "13-home-ready")
            time.sleep(3.0)
            click(pg, '.nav button[data-view="share"]')
            time.sleep(1.5)
            d.step("13. Invite listeners shows the QR codes. Print this card, a poster or a table tent.", "14-invite-listeners")
            time.sleep(4.0)
            metas.append(d.close())
            br.close()
    finally:
        box.close()
    return {"id": tid, "takes": metas}


# ----------------------------------------------------------------------------------------------
def t02_sunday():
    """Sunday service for the pastor / operator."""
    tid = "02-sunday-service"
    box = Box(audio="sunday-sermon.wav", fresh=False)
    metas = []
    try:
        with sync_playwright() as p:
            br = launch(p)
            d = Take(br, tid, "desktop", zoom=1.25, height=930)
            pg = d.page
            pg.goto(box.base + "/console")
            pg.wait_for_selector("#gate:not(.hidden)", timeout=20000)
            time.sleep(1.2)
            d.step("1. Open the control screen and type your PIN.", "01-pin")
            type_text(pg, "#pin", DEMO_PIN)
            click(pg, "#gate-go")
            pg.wait_for_selector("#gate", state="hidden", timeout=15000)
            time.sleep(1.0)
            if pg.locator("#wizard:not(.hidden)").count():
                click(pg, "#wz-skip")
            time.sleep(1.5)
            d.step("2. The Live screen. The big Start button begins the service.", "02-live-screen")
            time.sleep(3.0)
            click(pg, '.nav button[data-view="languages"]')
            time.sleep(1.2)
            d.step("3. Languages: the preacher's language stays on Auto-detect.", "03-preacher-language")
            time.sleep(3.5)
            d.step("4. Below it, the languages your listeners can choose.", "04-listener-languages")
            time.sleep(3.0)
            click(pg, '.nav button[data-view="live"]')
            time.sleep(1.0)
            # a listener joins on a phone (a hidden page, not recorded)
            lctx = br.new_context(viewport=PHONE, is_mobile=True, has_touch=True, locale="es-MX")
            lp = lctx.new_page()
            lp.goto(box.base + "/")
            lp.wait_for_selector(".lang", timeout=15000)
            lp.click('.lang[lang="es"]')
            lp.wait_for_selector("#live:not(.hidden)")
            lp.click("#listen")
            time.sleep(1.0)
            d.step("5. When the pastor begins, press Start.", "05-before-start")
            time.sleep(1.5)
            click(pg, "#btn-start")
            pg.wait_for_function("document.getElementById('live-state').textContent.includes('Live')", timeout=30000)
            time.sleep(2.0)
            d.step("6. The screen says Live now and shows how many people are listening.", "06-live-now")
            pg.wait_for_selector("#transcript >> text=hope", timeout=40000)
            time.sleep(1.0)
            d.step("7. Watch 'What the speaker said' to check the box hears the pastor.", "07-transcript")
            time.sleep(3.5)
            d.step("8. 'What each language is showing' shows each listener language.", "08-language-cards")
            time.sleep(3.0)
            d.step("9. Green lights under 'Is everything working?' mean all is well.", "09-health")
            time.sleep(3.0)
            click(pg, '.nav button[data-view="languages"]')
            time.sleep(1.0)
            d.step("10. Mid-service: check the preacher's language here if something looks wrong.", "10-mid-service-languages")
            smooth_move(pg, pg.locator("#src-lang"))
            time.sleep(2.5)
            d.step("11. Leave it on Auto-detect unless the box keeps guessing wrong.", "11-preacher-language")
            time.sleep(3.0)
            click(pg, '.nav button[data-view="live"]')
            time.sleep(1.0)
            pg.fill("#notice-text", "Communion follows. Please stay seated.")
            time.sleep(0.8)
            d.step("12. Send a short message to everyone listening.", "12-notice")
            click(pg, "#notice-send")
            time.sleep(3.0)
            pg.locator("#btn-stop").wait_for(state="visible")
            d.step("13. At the end, press Stop and confirm.", "13-stop")
            click(pg, "#btn-stop")
            pg.wait_for_function("document.getElementById('live-state').textContent.includes('Not started')", timeout=30000)
            time.sleep(2.0)
            click(pg, '.nav button[data-view="sessions"]')
            time.sleep(2.0)
            d.step("14. The service is saved under Past services.", "14-past-services")
            time.sleep(3.5)
            metas.append(d.close())
            lctx.close()
            br.close()
    finally:
        box.close()
    return {"id": tid, "takes": metas}


# ----------------------------------------------------------------------------------------------
def stage_signin(page, fr):
    fr.wait_for_selector("#gate:not(.hidden)", timeout=20000)
    time.sleep(1.0)
    frame_type(page, fr, "#pin", DEMO_PIN)
    frame_click(page, fr, "#gate-go")
    fr.wait_for_selector("#gate", state="hidden", timeout=15000)
    time.sleep(0.8)
    if fr.locator("#wizard:not(.hidden)").count():
        frame_click(page, fr, "#wz-skip")
        fr.wait_for_selector("#wizard.hidden", state="attached")


def api_start(base):
    """The operator presses Start (used off-screen when the console is not in the picture)."""
    import json, urllib.request
    req = urllib.request.Request(base + "/api/auth/login", data=json.dumps({"pin": DEMO_PIN}).encode(),
                                 headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        tok = json.loads(r.read())["token"]
    req = urllib.request.Request(base + "/api/session/start", data=b"{}",
                                 headers={"content-type": "application/json", "authorization": "Bearer " + tok}, method="POST")
    urllib.request.urlopen(req, timeout=30).read()


# ----------------------------------------------------------------------------------------------
def t03_listener():
    """Congregation listener on a phone: Spanish, Portuguese, Farsi."""
    tid = "03-listener-phone"
    box = Box(audio="sunday-sermon.wav", fresh=False)
    metas = []
    try:
        with sync_playwright() as p:
            br = launch(p)
            d = Take(br, tid, "desktop")
            st = Stage(d, box.base, "3phones")
            pg = d.page
            es, pt, fa = st.frame("f-phone1"), st.frame("f-phone2"), st.frame("f-phone3")
            for f in (es, pt, fa):
                f.wait_for_selector(".lang", timeout=15000)
            time.sleep(1.5)
            d.step("1. Scan the QR code on the card or poster with your phone camera.", "01-scan-qr")
            time.sleep(3.5)
            d.step("2. The listening page opens. Tap your language.", "02-pick-language")
            time.sleep(2.5)
            frame_click(pg, es, '.lang[lang="es"]')
            es.wait_for_selector("#live:not(.hidden)")
            frame_click(pg, pt, '.lang[lang="pt-BR"]')
            pt.wait_for_selector("#live:not(.hidden)")
            frame_click(pg, fa, '.lang[lang="fa"]')
            fa.wait_for_selector("#live:not(.hidden)")
            time.sleep(1.5)
            d.step("3. Here three people chose Espa\u00f1ol, Portugu\u00eas and \u0641\u0627\u0631\u0633\u06cc (Farsi).", "03-three-languages")
            time.sleep(3.0)
            d.step("4. Tap Listen to hear the translation. Captions show with or without sound.", "04-listen")
            for f in (es, pt, fa):
                frame_click(pg, f, "#listen", pause=0.5)
            api_start(box.base)
            es.wait_for_selector(".cap", timeout=40000)
            time.sleep(4.0)
            d.step("5. Captions appear in each language as the pastor speaks.", "05-captions")
            time.sleep(6.0)
            d.step("6. Farsi reads right to left. The page turns around by itself.", "06-farsi-rtl")
            time.sleep(5.0)
            frame_click(pg, es, "#bigger")
            d.step("7. Use A+ and A- to make the words bigger or smaller.", "07-text-size")
            time.sleep(3.5)
            d.step("8. No app, no account. Nothing is saved on the phone.", "08-done")
            time.sleep(3.0)
            metas.append(d.close())
            br.close()
    finally:
        box.close()
    return {"id": tid, "takes": metas, "misses": box.misses()}


# ----------------------------------------------------------------------------------------------
def t04_bilingual():
    """Bilingual service: the preacher switches between English and Spanish."""
    tid = "04-bilingual-service"
    box = Box(audio="bilingual-sermon.wav", fresh=False)
    metas = []
    try:
        with sync_playwright() as p:
            br = launch(p)
            d = Take(br, tid, "desktop")
            st = Stage(d, box.base, "console-2phones")
            pg = d.page
            con, en, es = st.frame("f-console"), st.frame("f-phone1"), st.frame("f-phone2")
            stage_signin(pg, con)
            d.step("1. A bilingual church: the preacher speaks English and Spanish.", "01-console")
            time.sleep(3.0)
            for f, code in ((en, "en"), (es, "es")):
                f.wait_for_selector(".lang", timeout=15000)
                frame_click(pg, f, f'.lang[lang="{code}"]')
                f.wait_for_selector("#live:not(.hidden)")
            d.step("2. English speakers pick English. Spanish speakers pick Espa\u00f1ol.", "02-phones-picked")
            time.sleep(3.0)
            d.step("3. Press Start. Leave the preacher's language on Auto-detect.", "03-start")
            frame_click(pg, con, "#btn-start")
            con.wait_for_function("document.getElementById('live-state').textContent.includes('Live')", timeout=30000)
            con.wait_for_function("document.getElementById('live-sub').textContent.includes('English')", timeout=40000)
            time.sleep(3.0)
            d.step("4. The preacher speaks English. The console says 'Hearing English'.", "04-hearing-english")
            time.sleep(4.0)
            con.wait_for_function("document.getElementById('live-sub').textContent.includes('Spanish')", timeout=60000)
            time.sleep(2.5)
            d.step("5. The preacher switches to Spanish. The box notices: 'Hearing Spanish'.", "05-hearing-spanish")
            time.sleep(6.0)
            d.step("6. Each phone keeps showing its own language. Nobody pressed anything.", "06-end")
            time.sleep(5.0)
            metas.append(d.close())
            br.close()
    finally:
        box.close()
    return {"id": tid, "takes": metas}


# ----------------------------------------------------------------------------------------------
def t05_troubleshooting():
    """Troubleshooting: no audio, phone cannot connect, Wi-Fi tips, latency."""
    tid = "05-troubleshooting"
    box = Box(audio="sunday-sermon.wav", fresh=False)
    metas = []
    try:
        with sync_playwright() as p:
            br = launch(p)
            d = Take(br, tid, "desktop")
            st = Stage(d, box.base, "console-phone")
            pg = d.page
            con, ph = st.frame("f-console"), st.frame("f-phone")
            stage_signin(pg, con)
            ph.wait_for_selector(".lang", timeout=15000)
            frame_click(pg, ph, '.lang[lang="es"]')
            ph.wait_for_selector("#live:not(.hidden)")
            frame_click(pg, con, "#btn-start")
            con.wait_for_function("document.getElementById('live-state').textContent.includes('Live')", timeout=30000)
            time.sleep(1.5)
            d.step("Problem 1: no audio on a phone. Look at the Listen button on the phone.", "01-no-audio")
            time.sleep(3.5)
            frame_click(pg, ph, "#listen")
            time.sleep(1.5)
            d.step("Tap Listen. Sound starts only after a tap. Also turn up the phone volume.", "02-listen-on")
            time.sleep(4.0)
            frame_click(pg, con, '.nav button[data-view="setup"]')
            time.sleep(1.2)
            d.step("No captions at all? In Get ready, press Test the microphone.", "03-get-ready")
            frame_click(pg, con, "#audio-test")
            time.sleep(4.0)
            d.step("The result says if the sound is good, quiet or silent.", "04-mic-test-result")
            time.sleep(3.0)
            d.step("Problem 2: a phone cannot connect. Watch the status at the top of the phone.", "05-connected")
            time.sleep(2.0)
            ph.evaluate("window.__ws && window.__ws.forEach(w => { try { w.close() } catch (e) {} })")
            pg.context.set_offline(True)
            time.sleep(4.0)
            d.step("It says it cannot reach the box. Check the phone is on the box's Wi-Fi.", "06-disconnected")
            pg.context.set_offline(False)
            time.sleep(6.0)
            d.step("When the Wi-Fi is back, the phone reconnects by itself.", "07-reconnected")
            time.sleep(2.5)
            d.step("Wi-Fi tip: phones may say 'no internet'. That is normal. Choose 'stay connected'.", "08-wifi-tip")
            time.sleep(4.0)
            frame_click(pg, con, '.nav button[data-view="live"]')
            time.sleep(1.5)
            d.step("Latency: 'Usual wait for words' shows how far behind the captions are.", "09-latency")
            time.sleep(4.0)
            d.step("If it stays slow, use fewer languages at once and close other programs.", "10-latency-tip")
            time.sleep(4.0)
            metas.append(d.close())
            br.close()
    finally:
        box.close()
    return {"id": tid, "takes": metas}


# ----------------------------------------------------------------------------------------------
def t06_print():
    """Printing the Quick Start, poster and table tent."""
    tid = "06-print-quick-start"
    box = Box(audio="sunday-sermon.wav", fresh=False)
    metas = []
    try:
        with sync_playwright() as p:
            br = launch(p)
            d = Take(br, tid, "desktop", height=930)
            pg = d.page
            open_console_signed_in(d, box.base)
            click(pg, '.nav button[data-view="share"]')
            time.sleep(1.5)
            d.step("1. Open Invite listeners in the control screen.", "01-invite")
            time.sleep(3.0)
            d.step("2. At the bottom: Print this card, Poster, Table tent, Quick Start page.", "02-print-buttons")
            time.sleep(3.0)
            for kind, cap, shot, hold in [
                ("quickstart", "3. Quick Start page: six steps for the Sunday volunteer.", "03-quickstart", 4.5),
                ("poster", "4. The poster goes on a wall or door, so people can scan as they come in.", "05-poster", 4.5),
                ("tent", "5. The table tent sits on seats or tables. Fold it and stand it up.", "06-tent", 4.5),
            ]:
                pg.goto(box.base + "/print/" + kind)
                time.sleep(2.0)
                d.step(cap, shot)
                time.sleep(hold)
            d.step("6. Press 'Print or save as PDF' to print it or keep a PDF copy.", "07-print-button")
            time.sleep(3.0)
            metas.append(d.close())
            br.close()
    finally:
        box.close()
    return {"id": tid, "takes": metas}


FLOWS = {
    "01-first-time-setup": t01_setup,
    "02-sunday-service": t02_sunday,
    "03-listener-phone": t03_listener,
    "04-bilingual-service": t04_bilingual,
    "05-troubleshooting": t05_troubleshooting,
    "06-print-quick-start": t06_print,
}
