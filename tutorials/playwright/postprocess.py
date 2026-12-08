"""Turn the raw Playwright recordings into finished tutorial videos.

  python tutorials/playwright/postprocess.py            # all tutorials that have a recording
  python tutorials/playwright/postprocess.py 03-listener-phone

For each tutorial it makes docs/tutorials/media/<id>.mp4 :
  title card  ->  the recording with the step captions burned in  ->  end card (credit line)
plus docs/tutorials/media/listener-flow.gif (the README preview) and copies the step screenshots to
docs/tutorials/img/<id>/.  Needs ffmpeg (with libass) on PATH and the Playwright Chrome from record.py.
"""
import html, json, os, shutil, subprocess, sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import REPO, OUT, RAW, SHOTS, CHROME

MEDIA = REPO / "docs" / "tutorials" / "media"
IMG = REPO / "docs" / "tutorials" / "img"
FONTS = REPO / "pentecost_box" / "web" / "common" / "fonts"
MARK = (REPO / "pentecost_box" / "web" / "common" / "mark.svg").read_text()
CARDS = OUT / "cards"
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FONTDIR = os.environ.get("TUT_FONTDIR", "")   # optional: a folder with the Inter font (captions fall back to a system sans-serif)
CREDIT = "Pentecost Box by Cinder and Crown LLC \u2014 cinderandcrown.si"
DEMO_NOTE = "Demo recording: the real screens, a practice sermon, and words replayed from a recorded test run."

TUTORIALS = {
    "01-first-time-setup": ("Set up Pentecost Box", "For the volunteer who sets up the box the first time"),
    "02-sunday-service": ("Run a Sunday service", "For the pastor or the person at the control screen"),
    "03-listener-phone": ("Listen on your phone", "For everyone in the seats: scan, pick a language, listen"),
    "04-bilingual-service": ("A bilingual service", "The preacher speaks English and Spanish in one sermon"),
    "05-troubleshooting": ("When something goes wrong", "No sound, a phone that cannot connect, and delays"),
    "06-print-quick-start": ("Print the Quick Start, poster and table tent", "Paper for the Sunday volunteers and the seats"),
}

CARD_CSS = f"""
@font-face {{ font-family: Inter; src: url('file://{FONTS}/Inter-var.woff2'); font-weight: 100 900; }}
@font-face {{ font-family: 'Source Serif 4'; src: url('file://{FONTS}/SourceSerif4-var.woff2'); font-weight: 200 900; }}
html,body {{ margin:0; width:1920px; height:1080px; background:#0b1020; color:#f4f1ea; font-family: Inter, sans-serif; }}
.wrap {{ position:relative; width:1920px; height:1080px; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center;
  background: radial-gradient(ellipse at 50% 38%, #18203a 0%, #0b1020 70%); }}
.mark {{ width:120px; height:120px; margin-bottom:34px; }}
.kicker {{ font-size:30px; letter-spacing:.16em; text-transform:uppercase; color:#f2b544; margin-bottom:26px; }}
h1 {{ font-family:'Source Serif 4', serif; font-weight:700; font-size:92px; line-height:1.1; margin:0 160px 28px; }}
.sub {{ font-size:40px; color:#c9ccd8; margin:0 220px; line-height:1.35; }}
.note {{ position:absolute; bottom:58px; left:0; right:0; font-size:26px; color:#8e94aa; }}
.credit {{ font-size:44px; font-weight:600; margin-top:10px; }}
.url {{ font-size:34px; color:#f2b544; margin-top:22px; }}
"""


def card_html(kicker, title, sub, note=""):
    body = f'<div class="mark">{MARK}</div><div class="kicker">{html.escape(kicker)}</div>'
    body += f'<h1>{html.escape(title)}</h1><div class="sub">{html.escape(sub)}</div>'
    if note:
        body += f'<div class="note">{html.escape(note)}</div>'
    return f'<!doctype html><meta charset="utf-8"><style>{CARD_CSS}</style><div class="wrap">{body}</div>'


def render_cards(tids):
    CARDS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=CHROME)
        pg = br.new_page(viewport={"width": 1920, "height": 1080})
        for tid in tids:
            title, sub = TUTORIALS[tid]
            num = tid.split("-")[0]
            pg.set_content(card_html(f"Pentecost Box \u00b7 Tutorial {int(num)}", title, sub, DEMO_NOTE))
            pg.wait_for_timeout(400)
            pg.screenshot(path=str(CARDS / f"{tid}-title.png"))
        pg.set_content(card_html("Made for churches", "Pentecost Box", "Offline sermon translation. Private. Free and open source.",
                                 "github.com/cinderandcrown/pentecost-box \u00b7 Apache-2.0").replace(
            '<div class="sub">', f'<div class="credit">{html.escape(CREDIT)}</div><div class="sub" style="margin-top:26px">', 1))
        pg.wait_for_timeout(400)
        pg.screenshot(path=str(CARDS / "end.png"))
        br.close()


def ts(t):
    t = max(t, 0)
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def make_ass(meta, path, lead=1.0):
    """Burned-in step captions: white on a dark box, bottom band (the recordings keep that band clear)."""
    steps = meta["steps"]; end = meta["duration"]
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
        "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: Step,Inter,46,&H00FFFFFF,&H00FFFFFF,&HD8201810,&HD8201810,0,0,0,0,100,100,0,0,3,14,0,2,120,120,64,1",
        "Style: Tag,Inter,24,&H00C9BFA8,&H00C9BFA8,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,40,40,16,1",
        "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    for i, s in enumerate(steps):
        a = 0.0 if i == 0 else max(steps[i]["t"] - lead, 0)
        b = end if i + 1 == len(steps) else max(steps[i + 1]["t"] - lead, a + 1)
        lines.append(f"Dialogue: 0,{ts(a)},{ts(b)},Step,,0,0,0,,{s['caption']}")
    lines.append(f"Dialogue: 0,{ts(0)},{ts(end)},Tag,,0,0,0,,Demo recording \u00b7 practice sermon \u00b7 Pentecost Box")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, cmd))[:200] + "\n" + r.stderr[-1500:])


ENC = ["-c:v", "libx264", "-preset", "slow", "-crf", "25", "-pix_fmt", "yuv420p", "-r", "15", "-movflags", "+faststart", "-an"]


def card_clip(png, out, seconds):
    run([FFMPEG, "-y", "-loop", "1", "-t", str(seconds), "-i", str(png), "-vf",
         f"fade=t=in:st=0:d=0.5,fade=t=out:st={seconds - 0.5}:d=0.5,format=yuv420p", *ENC, str(out)])


VO = Path(__file__).resolve().parent / "assets" / "vo"
NARRATION = json.loads((Path(__file__).resolve().parent / "narration.json").read_text())
VO_IN, VO_OUT = 0.35, 0.55      # silence before and after each spoken line, in seconds


def dur(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]))


def vo_clip(tid, key):
    p = (VO / "_end" / "end.mp3") if key == "end" else (VO / tid / f"{key}.mp3")
    return p if p.exists() else None


def plan(meta, tid, lead=1.0):
    """Split the recording at the step changes. When a spoken line is longer than its piece of the recording,
    hold the last picture of that piece (a freeze) so the narration fits. Returns pieces with old and new times."""
    steps = meta["steps"]; end = meta["duration"]
    cuts = [0.0] + [max(s["t"] - lead, 0) for s in steps[1:]] + [end]
    pieces, t = [], 0.0
    for i, s in enumerate(steps):
        a, b = cuts[i], max(cuts[i + 1], cuts[i] + 0.5)
        clip = vo_clip(tid, s.get("shot") or "")
        need = (VO_IN + dur(clip) + VO_OUT) if clip else 0
        hold = max(0.0, need - (b - a))
        pieces.append({"a": a, "b": b, "hold": round(hold, 2), "start": t, "clip": clip, "caption": s["caption"]})
        t += (b - a) + hold
    return pieces, t


def make_ass_pieces(pieces, total, path):
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
        "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: Step,Inter,46,&H00FFFFFF,&H00FFFFFF,&HD8201810,&HD8201810,0,0,0,0,100,100,0,0,3,14,0,2,120,120,64,1",
        "Style: Tag,Inter,24,&H00C9BFA8,&H00C9BFA8,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,2,40,40,16,1",
        "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    for i, p in enumerate(pieces):
        e = pieces[i + 1]["start"] if i + 1 < len(pieces) else total
        lines.append(f"Dialogue: 0,{ts(p['start'])},{ts(e)},Step,,0,0,0,,{p['caption']}")
    lines.append(f"Dialogue: 0,{ts(0)},{ts(total)},Tag,,0,0,0,,Demo recording \u00b7 practice sermon \u00b7 Pentecost Box")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build(tid, voice=True):
    meta = json.loads((RAW / f"{tid}.json").read_text())
    work = OUT / "work" / tid
    shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
    voice = voice and (VO / tid).is_dir()
    h = int(meta.get("height", 1080))
    fonts = (f":fontsdir={FONTDIR}" if FONTDIR and Path(FONTDIR).is_dir() else "")
    ass = work / "captions.ass"
    main = work / "main.mp4"
    if voice:
        pieces, main_len = plan(meta, tid)
        make_ass_pieces(pieces, main_len, ass)
        n = len(pieces)
        g = [f"[0:v]fps=15,scale=1920:{h}:flags=lanczos,pad=1920:1080:0:0:color=0x0b1020,split={n}" + "".join(f"[s{i}]" for i in range(n))]
        for i, p in enumerate(pieces):
            hold = f",tpad=stop_mode=clone:stop_duration={p['hold']}" if p["hold"] > 0 else ""
            g.append(f"[s{i}]trim=start={p['a']:.3f}:end={p['b']:.3f},setpts=PTS-STARTPTS{hold}[p{i}]")
        g.append("".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,subtitles={ass.name}{fonts}[v]")
        cmd = [FFMPEG, "-y", "-i", meta["video"], "-filter_complex", ";".join(g), "-map", "[v]", *ENC, str(main)]
    else:
        pieces, main_len = None, meta["duration"]
        make_ass(meta, ass)
        vf = f"fps=15,scale=1920:{h}:flags=lanczos,pad=1920:1080:0:0:color=0x0b1020,subtitles={ass.name}{fonts}"
        cmd = [FFMPEG, "-y", "-i", meta["video"], "-vf", vf, *ENC, str(main)]
    r = subprocess.run(cmd, cwd=str(work), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    t_clip, e_clip = (vo_clip(tid, "title"), vo_clip(tid, "end")) if voice else (None, None)
    t_len = max(4.0, (VO_IN + dur(t_clip) + 0.9) if t_clip else 0)
    e_len = max(5.0, (VO_IN + dur(e_clip) + 1.2) if e_clip else 0)
    title = work / "title.mp4"; end = work / "end.mp4"
    card_clip(CARDS / f"{tid}-title.png", title, round(t_len, 2))
    card_clip(CARDS / "end.png", end, round(e_len, 2))
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{x}'\n" for x in (title, main, end)))
    MEDIA.mkdir(parents=True, exist_ok=True)
    out = MEDIA / f"{tid}.mp4"
    silent = work / "silent.mp4"
    run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart",
         str(silent if voice else out)])
    if voice:
        m_len = dur(main)    # real encoded length, so the voice stays in step with the picture
        cues = [(t_clip, VO_IN)] + [(p["clip"], t_len + p["start"] + VO_IN) for p in pieces if p["clip"]]
        cues.append((e_clip, t_len + m_len + VO_IN))
        cues = [(c, at) for c, at in cues if c]
        total = dur(silent)
        ins, fg = [], []
        for i, (c, at) in enumerate(cues):
            ins += ["-i", str(c)]
            ms = int(at * 1000)
            fg.append(f"[{i + 1}:a]aresample=48000,aformat=channel_layouts=mono,adelay={ms}:all=1[a{i}]")
        fg.append("".join(f"[a{i}]" for i in range(len(cues))) + f"amix=inputs={len(cues)}:normalize=0,"
                  f"highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,apad,atrim=0:{total:.3f}[a]")
        run([FFMPEG, "-y", "-i", str(silent), *ins, "-filter_complex", ";".join(fg), "-map", "0:v", "-map", "[a]",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-ac", "1", "-movflags", "+faststart", str(out)])
    dst = IMG / tid
    shutil.rmtree(dst, ignore_errors=True); dst.mkdir(parents=True)
    from PIL import Image   # smaller files for the repo: 1280 px wide JPEG
    for s in sorted((SHOTS / tid).glob("*.png")):
        im = Image.open(s).convert("RGB")
        im = im.resize((1280, round(im.height * 1280 / im.width)), Image.LANCZOS)
        im.save(dst / (s.stem + ".jpg"), quality=84, optimize=True)
    return out


def make_gif(tid="03-listener-phone", seconds=26, start=None):
    meta = json.loads((RAW / f"{tid}.json").read_text())
    src = MEDIA / f"{tid}.mp4"
    start = 4.0 + (start if start is not None else 3.0)     # skip the 4 s title card of the plain cut
    pal = OUT / "work" / "pal.png"
    flt = "fps=10,scale=960:-1:flags=lanczos"
    run([FFMPEG, "-y", "-ss", str(start), "-t", str(seconds), "-i", str(src), "-vf", flt + ",palettegen=max_colors=128", str(pal)])
    out = MEDIA / "listener-flow.gif"
    run([FFMPEG, "-y", "-ss", str(start), "-t", str(seconds), "-i", str(src), "-i", str(pal), "-lavfi",
         flt + "[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=4", str(out)])
    return out


def main():
    args = sys.argv[1:]
    gif = "--gif" in args          # the README GIF is silent and is rebuilt only when asked
    novoice = "--no-voice" in args
    args = [a for a in args if not a.startswith("--")]
    tids = [t for t in (args or list(TUTORIALS)) if (RAW / f"{t}.json").exists()]
    render_cards(tids)
    if gif and "03-listener-phone" in tids:   # the GIF comes from the plain (no voice, not re-timed) cut
        build("03-listener-phone", voice=False)
        g = make_gif()
        print(f"gif: {g.name} {g.stat().st_size / 1e6:.1f} MB")
    for tid in tids:
        out = build(tid, voice=not novoice)
        print(f"{tid}: {out.name} {out.stat().st_size / 1e6:.1f} MB  {dur(out):.1f} s", flush=True)


if __name__ == "__main__":
    main()
