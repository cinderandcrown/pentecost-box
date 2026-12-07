"""Printable pages: the listener poster, a folding table tent and the one-page Quick Start.

Plain HTML that prints cleanly on US Letter (Ctrl+P, 'Save as PDF'). No scripts are needed to read them,
no network is used, and fonts come from the box itself. Brand: night navy, ember and gold, the flame mark.
"""
from __future__ import annotations

from html import escape
from typing import List, Optional

from .. import i18n

# "Scan to hear in your language" in the languages the box can speak. (code, dir, text)
SCAN = [
    ("en", "ltr", "Scan to hear in your language"),
    ("es", "ltr", "Escanee para escuchar en su idioma"),
    ("pt", "ltr", "Escaneie para ouvir no seu idioma"),
    ("fr", "ltr", "Scannez pour écouter dans votre langue"),
    ("ar", "rtl", "امسح الرمز للاستماع بلغتك"),
    ("fa", "rtl", "برای شنیدن به زبان خودتان اسکن کنید"),
    ("zh", "ltr", "扫码，用您的语言收听"),
    ("vi", "ltr", "Quét mã để nghe bằng ngôn ngữ của bạn"),
    ("de", "ltr", "Scannen und in Ihrer Sprache hören"),
    ("it", "ltr", "Scansiona per ascoltare nella tua lingua"),
    ("ru", "ltr", "Сканируйте, чтобы слушать на своём языке"),
    ("ko", "ltr", "스캔하여 내 언어로 들으세요"),
]
NO_APP = {"en": "No app. No internet. Free.", "es": "Sin app. Sin internet. Gratis.", "pt": "Sem app. Sem internet. Grátis.",
          "fr": "Sans appli. Sans internet. Gratuit.", "ar": "بلا تطبيق. بلا إنترنت. مجاني.", "fa": "بدون برنامه. بدون اینترنت. رایگان.",
          "zh": "无需应用，无需上网，免费。", "vi": "Không cần ứng dụng. Không cần internet. Miễn phí."}

FLAME = ('<svg class="flame" viewBox="0 0 64 64" aria-hidden="true"><path fill="#e4572e" d="M32 4c6 10 20 18 20 36 0 12-9 20-20 20S12 52 '
         '12 40c0-9 5-15 10-21 1 7 4 11 8 12-2-9-1-18 2-27z"/><path fill="#f2b544" d="M32 27c5 7 10 11 10 19 0 6-4.5 10-10 10s-10-4-10-10c0-6 '
         '6-10 10-19z"/></svg>')

CSS = """
@font-face{font-family:Inter;src:url(/static/common/fonts/Inter-var.woff2) format("woff2");font-weight:100 900}
@font-face{font-family:"Source Serif 4";src:url(/static/common/fonts/SourceSerif4-var.woff2) format("woff2");font-weight:200 900}
@page{size:letter;margin:0}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{font-family:Inter,"Noto Sans","Noto Sans Arabic","Noto Sans CJK SC","Noto Sans CJK KR","Noto Serif CJK SC",system-ui,sans-serif;color:#0d1320;
  -webkit-print-color-adjust:exact;print-color-adjust:exact;background:#e9ecf2}
.sheet{width:8.5in;height:11in;margin:0 auto;background:#fff;position:relative;overflow:hidden;page-break-after:always}
.sheet:last-child{page-break-after:auto}
.band{background:#0b1220;color:#f6f1e4;display:flex;align-items:center;gap:.16in;padding:.28in .5in;border-bottom:.07in solid #e4572e}
.band .flame{width:.62in;height:.62in}.band b{font-family:"Source Serif 4",Georgia,serif;font-size:24pt;letter-spacing:.2px}
.band small{margin-inline-start:auto;font-size:10.5pt;color:#f2b544;font-weight:700;letter-spacing:.08em;text-transform:uppercase}
.foot{position:absolute;left:0;right:0;bottom:.22in;text-align:center;font-size:8.5pt;color:#5b6577}
.noprint{position:fixed;top:10px;right:10px;z-index:9;display:flex;gap:8px}
.noprint button,.noprint a{font:600 14px Inter,system-ui,sans-serif;padding:10px 16px;border-radius:10px;border:0;background:#f2b544;color:#1b1405;cursor:pointer;text-decoration:none}
@media print{.noprint{display:none}body{background:#fff}.sheet{margin:0}}
@media screen{.sheet{margin:16px auto;box-shadow:0 2px 20px rgba(0,0,0,.25)}}
/* poster */
.poster .body{padding:.2in .55in 0;text-align:center}
.poster h1{font-family:"Source Serif 4",Georgia,serif;font-size:34pt;line-height:1.05;margin:0;color:#0b1220}
.poster .church{font-size:15pt;color:#5b6577;margin:0 0 .1in}
.poster .qr{width:3.45in;height:3.45in;margin:.1in auto 0;border:.05in solid #0b1220;border-radius:.2in;padding:.14in;background:#fff}
.poster .qr img{width:100%;height:100%;display:block}
.poster .url{font:700 16pt Inter,system-ui,sans-serif;margin:.1in 0 0;color:#0b1220;word-break:break-all}
.poster .langs{display:grid;grid-template-columns:1fr 1fr;gap:.04in .3in;margin:.1in .1in 0;text-align:start}
.poster .langs p{margin:0;font-size:11.5pt;padding:.03in 0;border-bottom:1px solid #d7dbe4;font-weight:600}
.poster .wifi{display:flex;align-items:center;gap:.18in;justify-content:center;margin:.1in auto 0;padding:.06in .2in;border:2px solid #f2b544;border-radius:.16in;width:max-content;max-width:100%}
.poster .wifi img{width:.85in;height:.85in}.poster .wifi div{text-align:start;font-size:12pt;line-height:1.3}.poster .wifi b{font-size:13pt}
.noapp{font-size:12.5pt;font-weight:700;color:#b9421f;margin:.1in 0 0}
/* table tent */
.tent .half{height:5.5in;position:relative;padding:.22in .45in;text-align:center;border-bottom:1.5px dashed #9aa3b5}
.tent .half.flip{transform:rotate(180deg)}
.tent .half:last-child{border-bottom:0}
.tent .top{display:flex;align-items:center;justify-content:center;gap:.1in}.tent .top .flame{width:.4in;height:.4in}.tent .top b{font-family:"Source Serif 4",Georgia,serif;font-size:14pt}
.tent h2{font-family:"Source Serif 4",Georgia,serif;font-size:25pt;line-height:1.1;margin:.07in 0 .02in}
.tent .row{display:flex;align-items:center;justify-content:center;gap:.3in;margin-top:.07in}
.tent .qr{width:2.75in;height:2.75in;border:.04in solid #0b1220;border-radius:.14in;padding:.09in}.tent .qr img{width:100%;height:100%;display:block}
.tent .ls{text-align:start;font-size:11pt;line-height:1.5;font-weight:600;max-width:3.2in}
.tent .ls p{margin:0;padding:.015in 0;border-bottom:1px solid #e0e3ea}
.tent .u{font:700 13pt Inter,system-ui,sans-serif;margin-top:.08in}
.fold{position:absolute;left:.1in;top:5.5in;text-align:left;font-size:8pt;color:#8a93a6;transform:translateY(-50%);pointer-events:none}
.fold span{background:#fff;padding:0 .1in}
/* quick start */
.qs .body{padding:.26in .5in 0}
.qs h1{font-family:"Source Serif 4",Georgia,serif;font-size:25pt;margin:.02in 0 .02in}
.qs .lead{color:#44506a;font-size:11.5pt;margin:0 0 .12in}
.qs ol{list-style:none;margin:0;padding:0;display:grid;gap:.085in}
.qs li{display:grid;grid-template-columns:.46in 1fr;gap:.14in;align-items:start;padding:.09in .14in;border:1.5px solid #d7dbe4;border-radius:.13in}
.qs .n{width:.42in;height:.42in;border-radius:50%;background:#e4572e;color:#fff;font-weight:800;font-size:15pt;display:grid;place-items:center}
.qs li b{display:block;font-size:12.5pt;margin-bottom:1px}.qs li span{font-size:10.5pt;color:#334058;line-height:1.35;display:block}
.qs .go{background:#fff6dd;border-color:#f2b544}
.qs h3{font-size:12pt;margin:.14in 0 .05in;color:#0b1220;font-family:"Source Serif 4",Georgia,serif}
.qs table{width:100%;border-collapse:collapse;font-size:10.2pt}.qs td{padding:.045in .08in;border-bottom:1px solid #e0e3ea;vertical-align:top}.qs td:first-child{font-weight:700;width:2.1in}
.qs .addr{display:flex;gap:.2in;align-items:center;margin-top:.1in;padding:.09in .14in;background:#0b1220;color:#f6f1e4;border-radius:.13in}
.qs .addr img{width:.95in;height:.95in;background:#fff;border-radius:.08in;padding:.05in}.qs .addr b{color:#f2b544;font-size:13pt;word-break:break-all}.qs .addr small{display:block;font-size:9.5pt;color:#c9cfdd;margin-top:2px}
"""


def _page(title: str, body: str, auto_print: bool = False, lang: str = "en") -> str:
    return (f'<!doctype html><html lang="{escape(lang)}" dir="{i18n.direction(lang)}"><head><meta charset="utf-8"><title>{escape(title)}</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body>'
            f'<div class="noprint"><button onclick="window.print()">Print or save as PDF</button></div>{body}</body></html>')


def _pick(enabled: Optional[List[str]], n: int) -> List[tuple]:
    """Enabled languages first (so the sign matches who is listening), then the usual ones, English always first."""
    en = [c.split("-")[0] for c in (enabled or [])]
    order = ["en"] + [c for c in en if c != "en"] + [c for c, _, _ in SCAN]
    seen, out = set(), []
    table = {c: (c, d, t) for c, d, t in SCAN}
    for c in order:
        if c in table and c not in seen:
            seen.add(c); out.append(table[c])
    return out[:n]


def poster(church: str, url: str, listen_qr: str, wifi_qr: Optional[str] = None, ssid: str = "",
           enabled: Optional[List[str]] = None, credit: str = "Cinder and Crown LLC") -> str:
    ls = "".join(f'<p lang="{c}" dir="{d}">{escape(t)}</p>' for c, d, t in _pick(enabled, 10))
    wifi = (f'<div class="wifi"><img src="{escape(wifi_qr)}" alt=""><div><b>First, join this Wi-Fi</b><br>{escape(ssid) if ssid else "&nbsp;"}</div></div>' if wifi_qr else "")
    body = f'''<section class="sheet poster"><div class="band">{FLAME}<b>{escape(church)}</b><small>Live translation</small></div>
<div class="body"><h1>Scan to hear<br>in your language</h1>
<div class="qr"><img src="{escape(listen_qr)}" alt="Code that opens the listening page"></div>
<p class="url">{escape(url)}</p>
<p class="noapp">{" · ".join(escape(NO_APP[c]) for c in ("en", "es"))}</p>
<div class="langs">{ls}</div>{wifi}</div>
<div class="foot">Pentecost Box · by {escape(credit)}</div></section>'''
    return _page("Listener poster", body)


def tent(church: str, url: str, listen_qr: str, enabled: Optional[List[str]] = None, credit: str = "Cinder and Crown LLC") -> str:
    ls = "".join(f'<p lang="{c}" dir="{d}">{escape(t)}</p>' for c, d, t in _pick(enabled, 6))

    def half(cls: str) -> str:
        return (f'<div class="half {cls}"><div class="top">{FLAME}<b>{escape(church)}</b></div><h2>Scan to hear<br>in your language</h2>'
                f'<div class="row"><div class="qr"><img src="{escape(listen_qr)}" alt="Code that opens the listening page"></div><div class="ls">{ls}</div></div>'
                f'<div class="u">{escape(url)}</div></div>')
    body = (f'<section class="sheet tent">{half("flip")}{half("")}<div class="fold"><span>Fold here · stand it on the table like a tent</span></div></section>')
    return _page("Table tent", body)


def quickstart(church: str, url: str, console_url: str, listen_qr: str, credit: str = "Cinder and Crown LLC") -> str:
    steps = [
        ("Turn it on", "Plug in the box and wait about 2 minutes. Use the computer or tablet that is joined to the box's Wi-Fi."),
        ("Open the control page", "Type the address at the bottom of this page into a web browser. The first time, choose a PIN of 6 or more numbers and write it down."),
        ("Follow the 4 short steps", "Name your church, tick the languages your listeners speak, choose the microphone, press &ldquo;Test the sound&rdquo;, then show the QR codes. The preacher can speak any language: leave &ldquo;Auto-detect&rdquo; on."),
        ("Invite listeners", "Print the poster (Invite listeners → Print the poster) and put the table tents where people sit. They scan, tap their language, then tap Listen. Headphones are welcome."),
        ("When the service begins: press Start", "Press the big gold <b style=\"display:inline\">Start</b> button. The screen says <b style=\"display:inline\">Live now</b>. Bible verses appear for listeners by themselves."),
        ("When it ends: press Stop", "The service is saved under <b style=\"display:inline\">Past services</b>. Nothing leaves the box."),
    ]
    li = "".join(f'<li class="{"go" if i == 4 else ""}"><div class="n">{i + 1}</div><div><b>{t}</b><span>{d}</span></div></li>' for i, (t, d) in enumerate(steps))
    help_rows = [("No sound / the test says &ldquo;quiet&rdquo;", "Get ready → pick another microphone → Test again. Check the cable and the mixer volume."),
                 ("A phone can't open the page", "Check it is on the box's Wi-Fi, then scan the poster code again. Turn off &ldquo;mobile data&rdquo; for a moment."),
                 ("Captions stopped", "Press Stop, wait 5 seconds, press Start. The service so far is kept."),
                 ("Anything else", "Tap <b style=\"display:inline\">Help</b> at the bottom of the control page and type what you see.")]
    hr = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in help_rows)
    body = f'''<section class="sheet qs"><div class="band">{FLAME}<b>Pentecost Box</b><small>Quick Start</small></div>
<div class="body"><h1>Ready for Sunday in 6 steps</h1><p class="lead">Live translation for {escape(church)}. Everything stays on this box and works without internet.</p>
<ol>{li}</ol><h3>If something is not right</h3><table>{hr}</table>
<div class="addr"><img src="{escape(listen_qr)}" alt=""><div><b>{escape(console_url)}</b><small>Control page (for the operator). The code is what listeners scan.</small></div></div></div>
<div class="foot">Pentecost Box · by {escape(credit)}</div></section>'''
    return _page("Quick Start", body)
