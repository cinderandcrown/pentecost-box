"""Pentecost Box easy setup: the part of the one-command installer that is the same on every computer.

It is started by install.sh (Mac, Linux) or install.ps1 (Windows) after they made a private Python environment.
You can also run it again at any time; it only does what is still missing (it is safe to repeat).

  python install/easy/setup_box.py                 # check the computer, show the plan, ask, then set up and start
  python install/easy/setup_box.py --dry-run       # only check the computer and show the plan; change nothing
  python install/easy/setup_box.py --yes           # do not ask questions (use the defaults)

What it does, in order:
  1. checks this computer: system, memory, free disk, NVIDIA graphics card (and its memory) or Apple Silicon
  2. picks models that fit (see TIERS below) and shows the plan
  3. installs the speech-recognition package into the private Python environment (no admin rights)
  4. downloads the speech model and the Piper voices, with progress, and checks every file's SHA-256
  5. makes sure Ollama is installed and running, and downloads the translation model with it (Ollama checks its files)
  6. writes the settings (data/site.toml), a start script and a desktop shortcut
  7. starts Pentecost Box on port 8090 and opens the control screen

Nothing here turns off security software, opens firewall ports, or needs your password. Everything is installed
for your user only. (Windows and the Mac may ask once to let Python accept network connections: that is for the phones.)
"""
from __future__ import annotations

import argparse, hashlib, json, os, platform, shutil, socket, subprocess, sys, tarfile, time, urllib.request, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
LOCK = json.loads((HERE / "models.lock.json").read_text("utf-8"))
WINDOWS, MAC, LINUX = sys.platform == "win32", sys.platform == "darwin", sys.platform.startswith("linux")
OLLAMA_URL = os.environ.get("PBOX_OLLAMA_URL", "http://127.0.0.1:11434")   # Docker: http://ollama:11434
GEMMA_4B = "hf.co/mradermacher/translategemma-4b-it-GGUF:Q4_K_M"
GEMMA_12B = "hf.co/mradermacher/translategemma-12b-it-GGUF:Q4_K_M"
DEFAULT_LANGS = "en,es,pt-BR,fa,ar"
VOICE_FOR = {"es": "es_MX-claude-high", "es-ES": "es_ES-davefx-medium", "pt-BR": "pt_BR-faber-medium",
             "fr": "fr_FR-siwis-medium", "fa": "fa_IR-amir-medium", "vi": "vi_VN-vais1000-medium"}

# Sizes are what each tier downloads. "Languages at once" are starting points, not measurements
# (only the RTX 4080 has been measured; see README "Measured results").
TIERS = {
    "nvidia-16gb": dict(label="NVIDIA graphics card with 16 GB or more", whisper="large-v3-turbo", device="cuda",
                        compute="float16", mt=GEMMA_12B, mt_fallback=GEMMA_4B, llm="qwen3:4b", max_live=6, gb=16),
    "nvidia-8gb": dict(label="NVIDIA graphics card with 8 to 15 GB", whisper="large-v3-turbo", device="cuda",
                       compute="float16", mt=GEMMA_4B, mt_fallback="", llm="qwen3:1.7b", max_live=3, gb=7),
    "nvidia-small": dict(label="NVIDIA graphics card with less than 8 GB", whisper="small", device="cuda",
                         compute="float16", mt=GEMMA_4B, mt_fallback="", llm="qwen3:1.7b", max_live=2, gb=6),
    "apple-24gb": dict(label="Apple Silicon Mac with 24 GB memory or more", whisper="small", device="cpu",
                       compute="int8", mt=GEMMA_12B, mt_fallback=GEMMA_4B, llm="qwen3:1.7b", max_live=2, gb=13),
    "apple": dict(label="Apple Silicon Mac", whisper="small", device="cpu", compute="int8", mt=GEMMA_4B,
                  mt_fallback="", llm="qwen3:1.7b", max_live=2, gb=6),
    "cpu": dict(label="No supported graphics card (computer processor only; slow, good for trying it out)",
                whisper="small", device="cpu", compute="int8", mt=GEMMA_4B, mt_fallback="", llm="qwen3:1.7b",
                max_live=1, gb=6),
    "test": dict(label="Test install (tiny speech model, stand-in translator, no Ollama)", whisper="tiny",
                 device="cpu", compute="int8", mt="", mt_fallback="", llm="", max_live=2, gb=1),
}


# ------------------------------------------------------------------------------------------- output helpers
def say(t):  print(f"\n\033[1;33m==>\033[0m {t}", flush=True)
def ok(t):   print(f"    \033[1;32mok\033[0m {t}", flush=True)
def note(t): print(f"    {t}", flush=True)
def stop(t):
    print(f"\n\033[1;31mSTOPPED:\033[0m {t}", file=sys.stderr, flush=True)
    sys.exit(1)


def ask(question, args, default=True):
    if args.yes:
        return default
    if not sys.stdin or not sys.stdin.isatty():
        return default
    try:
        a = input(f"    {question} [{'Y/n' if default else 'y/N'}] ").strip().lower()
    except EOFError:                       # no keyboard attached (a script, a remote session): use the default
        print()
        return default
    return default if not a else a.startswith("y")


# ------------------------------------------------------------------------------------------- 1. this computer
def run_out(cmd, timeout=15):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def memory_gb():
    try:
        if LINUX:
            for line in open("/proc/meminfo"):
                if line.startswith("MemTotal"):
                    return int(line.split()[1]) / 2**20
        if MAC:
            return int(run_out(["sysctl", "-n", "hw.memsize"]) or 0) / 2**30
        if WINDOWS:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                            ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            m = MS(); m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.total / 2**30
    except Exception:
        pass
    return 0.0


def nvidia_gpu():
    out = run_out(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]) if shutil.which("nvidia-smi") else ""
    if not out:
        return None
    name, _, mem = out.splitlines()[0].rpartition(",")
    try:
        return {"name": name.strip(), "vram_gb": int(mem.strip()) / 1024}
    except ValueError:
        return {"name": out.splitlines()[0], "vram_gb": 0}


def check_computer(args, home):
    say("Checking this computer")
    arch = platform.machine().lower()
    info = {"os": platform.system(), "arch": arch, "ram_gb": memory_gb(), "gpu": None, "apple": False}
    if MAC and arch in ("arm64", "aarch64"):
        info["apple"] = True
    elif not MAC:
        info["gpu"] = nvidia_gpu()
    probe = home
    while not probe.exists() and probe.parent != probe:   # a dry run creates nothing, so measure the nearest folder
        probe = probe.parent
    info["free_gb"] = shutil.disk_usage(probe).free / 2**30
    ok(f"{info['os']} {arch}, {info['ram_gb']:.0f} GB memory, {info['free_gb']:.0f} GB free disk")
    if info["gpu"]:
        ok(f"graphics card: {info['gpu']['name']} ({info['gpu']['vram_gb']:.0f} GB)")
    elif info["apple"]:
        ok("Apple Silicon (Ollama uses its graphics)")
    else:
        note("no NVIDIA graphics card found. It still works, but slowly. See docs/START_HERE.md for what to buy.")
    if args.test:
        tier = "test"
    elif args.tier in (None, "auto") and os.environ.get("PBOX_TIER") and os.environ["PBOX_TIER"] != "auto":
        tier = os.environ["PBOX_TIER"]
    elif args.tier:
        tier = args.tier
    elif info["gpu"]:
        v = info["gpu"]["vram_gb"]
        tier = "nvidia-16gb" if v >= 15 else "nvidia-8gb" if v >= 7.5 else "nvidia-small"
    elif info["apple"]:
        tier = "apple-24gb" if info["ram_gb"] >= 23 else "apple"
    else:
        tier = "cpu"
    if info["ram_gb"] and info["ram_gb"] < 7.5 and tier != "test":
        note(f"warning: {info['ram_gb']:.0f} GB memory is low. 16 GB or more is recommended.")
    return info, tier


# ------------------------------------------------------------------------------------------- 2. the plan
def make_plan(args, tier):
    t = dict(TIERS[tier])
    if args.whisper:
        t["whisper"] = args.whisper
    langs = [x.strip() for x in args.langs.split(",") if x.strip()]
    voices = [] if args.no_voices else sorted({VOICE_FOR[l] for l in langs if l in VOICE_FOR})
    if tier == "test" and not args.no_voices:
        voices = voices[:1]
    return {"tier": tier, **t, "langs": langs, "voices": voices}


def port_in_use(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def check_port(home, port):
    """Pentecost Box from an earlier run of this installer may already be on the port (fine: it is reused).
    Anything else on the port means the new box would never start, while the installer would still say it is ready."""
    if not port_in_use(port):
        return
    try:
        ours = json.loads((home / "install.json").read_text("utf-8")).get("port") == port
    except Exception:
        ours = False
    if not ours:
        stop(f"Port {port} is already in use by another program (maybe another Pentecost Box). "
             f"Close it, or run the installer again with another port, for example:  --port {port + 1}")


def show_plan(p, info, home, port):
    say("The plan")
    w = LOCK["whisper"][p["whisper"]]
    wgb = sum(f["size"] for f in w["files"]) / 1e9
    vgb = sum(f["size"] for v in p["voices"] for f in LOCK["voices"][v]["files"]) / 1e9
    note(f"This computer:  {p['label']}")
    note(f"Folder:         {home}")
    note(f"Speech:         Whisper {p['whisper']} on the {'graphics card' if p['device'] == 'cuda' else 'processor'} ({wgb:.1f} GB)")
    if p["mt"]:
        note(f"Translation:    TranslateGemma {'12B' if '12b' in p['mt'] else '4B'} in Ollama"
             + (" (+ 4B as the fast fallback)" if p["mt_fallback"] else ""))
        note(f"Helper (Forge): {p['llm']} in Ollama")
    else:
        note("Translation:    stand-in (test install: it does not translate)")
    note(f"Voices:         Piper, {len(p['voices'])} voice(s) ({vgb:.1f} GB)" if p["voices"] else "Voices:         none (captions only)")
    note(f"Languages:      {', '.join(p['langs'])} (change them later in the control screen); about {p['max_live']} at once (estimate)")
    note(f"Download:       about {p['gb']} GB in total. The first time only; after that it works with no internet.")
    note(f"Starts on:      port {port} (phones open http://<this computer's address>:{port}/)")
    if info.get("free_gb", 99) < p["gb"] + 5:
        stop(f"Not enough free disk: {info['free_gb']:.0f} GB free, about {p['gb'] + 5} GB needed.")


# ------------------------------------------------------------------------------------------- 3. packages
def pip_install(pkgs, label):
    say(f"Installing {label}")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", *pkgs])
    if r.returncode:
        stop(f"Could not install {label}. Check the internet connection and run the installer again.")
    ok(label)


def ensure_packages(p):
    have = subprocess.run([sys.executable, "-c", "import faster_whisper"], capture_output=True).returncode == 0
    pkgs = [] if have else ["faster-whisper>=1.1"]
    if p["device"] == "cuda" and not MAC:
        have_cuda = subprocess.run([sys.executable, "-c", "import nvidia.cublas, nvidia.cudnn"], capture_output=True).returncode == 0
        if not have_cuda:
            pkgs += ["nvidia-cublas-cu12", "nvidia-cudnn-cu12>=9,<10"]
    if pkgs:
        pip_install(pkgs, "the speech-recognition package" + (" and its NVIDIA libraries (about 1 GB)" if len(pkgs) > 1 else ""))
    else:
        ok("speech-recognition package already installed")
    if LINUX and subprocess.run([sys.executable, "-c", "import sounddevice"], capture_output=True).returncode:
        note("Microphone support needs the PortAudio library. Install it with:  sudo apt install libportaudio2")
        note("(Until then you can use a phone as the microphone, or practice with a recording.)")


# ------------------------------------------------------------------------------------------- 4. downloads
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(4 << 20), b""):
            h.update(b)
    return h.hexdigest()


def fetch(f, dest: Path):
    """Download one file with progress and resume, then check its SHA-256. Skips a file that is already good."""
    stamp = dest.with_name(dest.name + ".sha256")
    if dest.exists() and dest.stat().st_size == f["size"] and stamp.exists() and stamp.read_text().strip() == f["sha256"]:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in range(4):
        have = part.stat().st_size if part.exists() else 0
        if have > f["size"]:
            part.unlink(); have = 0
        req = urllib.request.Request(f["url"], headers={"User-Agent": "pentecost-box-installer",
                                                         **({"Range": f"bytes={have}-"} if have else {})})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                if have and r.status != 206:
                    have = 0
                with open(part, "ab" if have else "wb") as out:
                    done, last = have, 0.0
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        out.write(b); done += len(b)
                        if time.time() - last > 0.5 or done == f["size"]:
                            last = time.time()
                            pct = 100 * done / f["size"] if f["size"] else 100
                            print(f"\r    {dest.name[:38]:38s} {done / 1e6:8.1f} / {f['size'] / 1e6:.1f} MB  {pct:5.1f}%",
                                  end="", flush=True)
            print()
            break
        except Exception as e:
            print(f"\n    connection problem ({e}); trying again in 5 seconds", flush=True)
            time.sleep(5)
    else:
        stop(f"Could not download {f['url']}. Check the internet connection and run the installer again.")
    got = sha256(part)
    if got != f["sha256"] or part.stat().st_size != f["size"]:
        part.unlink()
        stop(f"{dest.name} failed its checksum (the download was damaged). Run the installer again.")
    os.replace(part, dest)
    stamp.write_text(f["sha256"])
    return True


def download_models(p, home):
    say("Downloading the speech model and voices (checked with SHA-256)")
    models = home / "models"
    wdir = models / "whisper" / f"faster-whisper-{p['whisper']}"
    n = sum(fetch(f, wdir / f["name"]) for f in LOCK["whisper"][p["whisper"]]["files"])
    ok(f"Whisper {p['whisper']}" + ("" if n else " (already here)"))
    for v in p["voices"]:
        n = sum(fetch(f, models / "piper" / f["name"]) for f in LOCK["voices"][v]["files"])
        ok(f"voice {v}" + ("" if n else " (already here)"))
    if p["voices"]:
        install_piper(home)
    return wdir


def piper_platform():
    a = platform.machine().lower()
    if WINDOWS:
        return "windows-x86_64"
    if MAC:
        return "macos-arm64" if a in ("arm64", "aarch64") else "macos-x86_64"
    return "linux-aarch64" if a in ("arm64", "aarch64") else "linux-x86_64"


def install_piper(home):
    """Piper (MIT, rhasspy/piper 2023.11.14-2) runs as its own program; it is never imported into the box."""
    plat = piper_platform()
    f = LOCK["piper"].get(plat)
    exe = home / "bin" / "piper" / ("piper.exe" if WINDOWS else "piper")
    if not f:
        note(f"no Piper program for {plat}; voices are off (captions still work)"); return
    arc = home / "downloads" / Path(f["url"]).name
    fresh = fetch(f, arc)
    if fresh or not exe.exists():
        (home / "bin").mkdir(parents=True, exist_ok=True)
        if arc.suffix == ".zip":
            with zipfile.ZipFile(arc) as z:
                z.extractall(home / "bin")
        else:
            with tarfile.open(arc) as t:
                t.extractall(home / "bin", filter="data") if hasattr(tarfile, "data_filter") else t.extractall(home / "bin")
        if not WINDOWS and exe.exists():
            exe.chmod(0o755)
    ok("Piper voice program" + ("" if fresh else " (already here)"))


# ------------------------------------------------------------------------------------------- 5. Ollama
def ollama_up():
    try:
        urllib.request.urlopen(OLLAMA_URL + "/api/version", timeout=3).read()
        return True
    except Exception:
        return False


def ollama_bin(home=None):
    found = shutil.which("ollama")
    if found:
        return found
    if home and (Path(home) / "ollama" / "bin" / "ollama").exists():     # our own per-user copy (Linux)
        return str(Path(home) / "ollama" / "bin" / "ollama")
    for c in ([Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"] if WINDOWS else
              [Path("/usr/local/bin/ollama"), Path("/Applications/Ollama.app/Contents/Resources/ollama")]):
        if c.exists():
            return str(c)
    return None


def pull_over_api(models):
    """Docker: Ollama runs in its own container, so download the models through its HTTP API (it checks the files)."""
    for _ in range(60):
        if ollama_up():
            break
        time.sleep(2)
    else:
        stop(f"Ollama is not answering at {OLLAMA_URL}. Is the ollama container running?")
    have = json.loads(urllib.request.urlopen(OLLAMA_URL + "/api/tags", timeout=10).read()).get("models", [])
    names = {m["name"].lower() for m in have}
    for m in models:
        if not m or m.lower() in names or (m.lower() + ":latest") in names:
            ok(f"{m.split('/')[-1]} (already here)"); continue
        note(f"downloading {m.split('/')[-1]} in Ollama")
        req = urllib.request.Request(OLLAMA_URL + "/api/pull", data=json.dumps({"model": m}).encode(),
                                     headers={"content-type": "application/json"}, method="POST")
        last = ""
        with urllib.request.urlopen(req, timeout=None) as r:
            for line in r:
                ev = json.loads(line or b"{}")
                if ev.get("error"):
                    stop(f"Ollama could not download {m}: {ev['error']}")
                st = ev.get("status", "")
                if ev.get("total"):
                    print(f"\r    {st[:30]:30s} {ev.get('completed', 0) / 1e9:6.2f} / {ev['total'] / 1e9:.2f} GB", end="", flush=True)
                elif st != last:
                    print(f"\n    {st}", end="", flush=True)
                last = st
        print()
        ok(m.split("/")[-1])


def install_ollama_user(home):
    a = "linux-aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "linux-x86_64"
    f = LOCK["ollama"][a]
    arc = home / "downloads" / Path(f["url"]).name
    fetch(f, arc)
    dest = home / "ollama"
    if (dest / "bin" / "ollama").exists():
        return
    note("unpacking Ollama")
    if subprocess.run([sys.executable, "-c", "import zstandard"], capture_output=True).returncode:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "zstandard"], check=True)
    import zstandard
    tmp = home / "ollama.new"
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    with open(arc, "rb") as fh, zstandard.ZstdDecompressor().stream_reader(fh) as zr, tarfile.open(fileobj=zr, mode="r|") as t:
        t.extractall(tmp, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(tmp)
    shutil.rmtree(dest, ignore_errors=True)
    os.replace(tmp, dest)
    arc.unlink()          # keep the disk tidy; the unpacked program stays
    ok(f"Ollama {LOCK['ollama']['version']} in {dest}")


def ensure_ollama(p, args, home):
    say("Translation engine (Ollama)")
    if args.docker:
        pull_over_api([p["mt"], p["mt_fallback"], p["llm"]])
        return
    exe = ollama_bin(home)
    if not exe:
        note("Ollama runs the translation model on this computer. It is free (MIT license) and listens only on 127.0.0.1.")
        if LINUX:
            note("It is installed for your user only, in this folder (no password needed): the official release, checked")
            note("with SHA-256 (about 1.7 GB, it includes the NVIDIA libraries).")
            install_ollama_user(home)
        elif WINDOWS:
            if shutil.which("winget") and ask("Install Ollama now with winget (for your user, no administrator rights)?", args):
                subprocess.run(["winget", "install", "-e", "--id", "Ollama.Ollama", "--silent",
                                "--accept-package-agreements", "--accept-source-agreements"])
            else:
                stop("Please install Ollama from https://ollama.com/download/windows , then run this again.")
        elif MAC:
            if shutil.which("brew") and ask("Install Ollama now with Homebrew (no password needed)?", args):
                subprocess.run(["brew", "install", "ollama"])
            else:
                stop("Please install Ollama from https://ollama.com/download/mac (drag it to Applications, open it once), "
                     "then run this again.")
        exe = ollama_bin(home)
        if not exe:
            stop("Ollama was not found after installing. Open a new terminal window and run the installer again.")
    ok(f"Ollama found ({exe})")
    if not ollama_up():
        note("starting Ollama")
        flags = {"creationflags": 0x08000000} if WINDOWS else {"start_new_session": True}
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**os.environ, "OLLAMA_HOST": "127.0.0.1:11434"}, **flags)
        for _ in range(60):
            if ollama_up():
                break
            time.sleep(1)
        else:
            stop("Ollama did not start. Restart the computer and run the installer again.")
    ok("Ollama is running on 127.0.0.1:11434")
    have = run_out([exe, "list"], timeout=30)
    for m in [p["mt"], p["mt_fallback"], p["llm"]]:
        if not m:
            continue
        short = m.split("/")[-1]
        if m.lower() in have.lower() or short.lower() in have.lower():
            ok(f"{short} (already here)"); continue
        note(f"downloading {short} (Ollama shows progress and checks every file)")
        if subprocess.run([exe, "pull", m]).returncode:
            stop(f"Ollama could not download {m}. Check the internet connection and run this again.")
        ok(short)


# ------------------------------------------------------------------------------------------- 6. settings, launcher
def toml_str(s):
    return json.dumps(str(s))


def write_settings(p, home, data, port, bind, wdir, https=True):
    say("Writing the settings")
    data.mkdir(parents=True, exist_ok=True)
    site = data / "site.toml"
    lines = ["# Written by install/easy/setup_box.py. Run the installer again to rewrite it.",
             "# Your own choices from the control screen are kept separately (overrides.json).",
             "[box]", 'profile = "easy"', f"install_dir = {toml_str(home.as_posix())}", f"http_port = {port}",
             f"host = {toml_str(bind)}"] + ([] if https else ["https = false"]) + ["", "[asr]",
             f"model = {toml_str(p['whisper'])}", f"model_path = {toml_str(wdir.as_posix())}",
             f"device = {toml_str(p['device'])}", f"compute_type = {toml_str(p['compute'])}", "", "[mt]"]
    if p["mt"]:
        lines += ['backend = "ollama"', f"url = {toml_str(OLLAMA_URL)}", f"model = {toml_str(p['mt'])}"]
        if p["mt_fallback"]:
            lines += [f"fallback_model = {toml_str(p['mt_fallback'])}", f"fallback_url = {toml_str(OLLAMA_URL)}"]
        lines += ["", "[llm]", 'backend = "ollama"', f"url = {toml_str(OLLAMA_URL)}", f"model = {toml_str(p['llm'])}"]
    else:
        lines += ['backend = "mock"', "", "[llm]", 'backend = "mock"']
    lines += ["", "[tts]", f"backend = {toml_str('piper' if p['voices'] else 'none')}", "",
              "[languages]", "enabled = [" + ", ".join(toml_str(l) for l in p["langs"]) + "]", f"max_live = {p['max_live']}", ""]
    if site.exists() and site.read_text("utf-8") != "\n".join(lines):
        shutil.copy(site, site.with_suffix(".toml.bak"))
        note("the old settings were saved as site.toml.bak")
    site.write_text("\n".join(lines), "utf-8")
    ok(f"settings in {site}")


def write_launchers(home, data, port, args):
    say("Start script and shortcut")
    venv_py = Path(sys.executable)
    url = f"http://127.0.0.1:{port}/console"
    ollama = ollama_bin(home) or "ollama"
    if WINDOWS:
        start = home / "Start Pentecost Box.ps1"
        start.write_text(f"""# Starts Pentecost Box (made by the installer; safe to run again).
$ErrorActionPreference = "Continue"
$env:PBOX_DATA_DIR = "{data}"
try {{ Invoke-RestMethod {OLLAMA_URL}/api/version -TimeoutSec 2 | Out-Null }} catch {{
  if (Test-Path "{ollama}") {{ Start-Process -WindowStyle Hidden -FilePath "{ollama}" -ArgumentList "serve" }} }}
$up = $false
try {{ Invoke-WebRequest http://127.0.0.1:{port}/healthz -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true }} catch {{}}
if (-not $up) {{
  Start-Process -WindowStyle Minimized -FilePath "{venv_py}" -ArgumentList "-m","pentecost_box","serve","--port","{port}" -WorkingDirectory "{data}"
  for ($i = 0; $i -lt 90; $i++) {{ Start-Sleep 1; try {{ Invoke-WebRequest http://127.0.0.1:{port}/healthz -UseBasicParsing -TimeoutSec 2 | Out-Null; break }} catch {{}} }}
}}
Start-Process "{url}"
""", "utf-8")
        stop_ps = home / "Stop Pentecost Box.ps1"
        stop_ps.write_text(f"""# Stops Pentecost Box on port {port} (made by the installer). Ollama and everything else keeps running.
$conn = Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $conn) {{ Write-Host "Pentecost Box was not running."; exit 0 }}
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($conn.OwningProcess)"
if ($proc.CommandLine -notmatch "pentecost_box") {{ Write-Host "Port {port} is used by another program, so nothing was stopped."; exit 1 }}
Stop-Process -Id $conn.OwningProcess -Force
Write-Host "Pentecost Box stopped."
""", "utf-8")
        if not args.no_shortcut:
            # the Desktop is often moved into OneDrive, so ask Windows where it is (it is not always C:\\Users\\<name>\\Desktop)
            where = run_out(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"])
            desktop = Path(where) if where else Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
            made = []
            for name, script in (("Pentecost Box", start), ("Stop Pentecost Box", stop_ps)):
                lnk = desktop / f"{name}.lnk"
                ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{str(lnk).replace(chr(39), chr(39) * 2)}');"
                      f"$s.TargetPath='powershell.exe';$s.Arguments='-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{script}\"';"
                      f"$s.WorkingDirectory='{str(home).replace(chr(39), chr(39) * 2)}';$s.Save()")
                subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)
                if lnk.exists():
                    made.append(name)
            if made:
                ok(f"desktop shortcuts: {', '.join(made)} (in {desktop})")
            else:
                note(f"could not make a desktop shortcut in {desktop}. Open the {home} folder and use "
                     f"'Start Pentecost Box.ps1' (right-click, Run with PowerShell) instead.")
        return start
    start = home / "start.sh"
    cuda_libs = ('for d in "$VENV"/lib/python3*/site-packages/nvidia/*/lib; do [ -d "$d" ] && LD="$d:$LD"; done\n'
                 'export LD_LIBRARY_PATH="$LD${LD_LIBRARY_PATH:-}"\n') if LINUX else ""
    opener = "open" if MAC else "xdg-open"
    start.write_text(f"""#!/usr/bin/env bash
# Starts Pentecost Box (made by the installer; safe to run again). Logs: {home}/logs/server.log
VENV="{venv_py.parent.parent}"
export PBOX_DATA_DIR="{data}"
LD=""
{cuda_libs}mkdir -p "{home}/logs"
curl -fs {OLLAMA_URL}/api/version >/dev/null 2>&1 || {{ command -v "{ollama}" >/dev/null 2>&1 && OLLAMA_HOST=127.0.0.1:11434 nohup "{ollama}" serve >"{home}/logs/ollama.log" 2>&1 & }}
if ! curl -fs http://127.0.0.1:{port}/healthz >/dev/null 2>&1; then
  cd "{data}" && nohup "$VENV/bin/python" -m pentecost_box serve --port {port} >>"{home}/logs/server.log" 2>&1 &
  for i in $(seq 1 90); do sleep 1; curl -fs http://127.0.0.1:{port}/healthz >/dev/null 2>&1 && break; done
fi
if curl -fs http://127.0.0.1:{port}/healthz >/dev/null 2>&1; then
  echo "Pentecost Box is running. Control screen: {url}"
  [ "${{1:-}}" = "--no-browser" ] || {opener} "{url}" >/dev/null 2>&1 || true
else
  echo "Pentecost Box did not start. See {home}/logs/server.log"; exit 1
fi
""", "utf-8")
    start.chmod(0o755)
    stop_sh = home / "stop.sh"
    stop_sh.write_text(f"#!/usr/bin/env bash\n# Stops Pentecost Box (Ollama keeps running).\n"
                       f"pkill -f 'pentecost_box serve --port {port}' && echo stopped || echo 'was not running'\n", "utf-8")
    stop_sh.chmod(0o755)
    if not args.no_shortcut:
        if MAC:
            cmd = Path.home() / "Desktop" / "Pentecost Box.command"
            if cmd.parent.is_dir():
                cmd.write_text(f'#!/bin/bash\n"{start}"\n', "utf-8"); cmd.chmod(0o755)
                ok("\"Pentecost Box\" on the desktop (double-click it)")
        else:
            entry = ("[Desktop Entry]\nType=Application\nName=Pentecost Box\nComment=Live sermon translation\n"
                     f"Exec=\"{start}\"\nIcon={REPO / 'pentecost_box' / 'web' / 'common' / 'mark.svg'}\nTerminal=false\nCategories=AudioVideo;\n")
            apps = Path.home() / ".local" / "share" / "applications"
            apps.mkdir(parents=True, exist_ok=True)
            (apps / "pentecost-box.desktop").write_text(entry, "utf-8")
            desk = Path.home() / "Desktop"
            if desk.is_dir():
                d = desk / "pentecost-box.desktop"; d.write_text(entry, "utf-8"); d.chmod(0o755)
            ok("\"Pentecost Box\" in your applications menu" + (" and on the desktop" if desk.is_dir() else ""))
    ok(f"start script: {start}")
    return start


def lan_address():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))     # no packet is sent; this only asks which network card is used
            return s.getsockname()[0]
    except Exception:
        return ""


def start_box(start, port, args):
    say("Starting Pentecost Box")
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(start)] if WINDOWS else [str(start)]
    if args.no_browser and not WINDOWS:
        cmd.append("--no-browser")
    subprocess.run(cmd)
    for _ in range(30):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2).read()
            break
        except Exception:
            time.sleep(1)
    else:
        stop("Pentecost Box did not answer. See the logs folder, or docs/START_HERE.md (If something goes wrong).")
    ip = lan_address()
    say("Pentecost Box is ready")
    note(f"Control screen (this computer): http://127.0.0.1:{port}/console")
    if ip and args.bind == "0.0.0.0":
        note(f"Phones on the same Wi-Fi:        http://{ip}:{port}/")
    if WINDOWS:
        note("If Windows asks \"Allow access?\" for Python, tick Private networks and press Allow. That lets phones")
        note("on your church Wi-Fi reach the box. Do not tick Public networks.")
    if MAC:
        note("If the Mac asks to accept incoming network connections for Python, press Allow (for the phones).")
    note("Next: follow docs/START_HERE.md, \"Your first Sunday\".")


# ------------------------------------------------------------------------------------------- main
def default_home():
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PentecostBox"
    return Path.home() / "PentecostBox"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pentecost Box easy setup")
    ap.add_argument("--home", type=Path, default=Path(os.environ.get("PBOX_HOME") or default_home()))
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--bind", default="0.0.0.0", help="0.0.0.0 lets phones reach the box; 127.0.0.1 = this computer only")
    ap.add_argument("--langs", default=DEFAULT_LANGS, help=f"listener languages (default {DEFAULT_LANGS})")
    ap.add_argument("--tier", choices=[t for t in TIERS if t != "test"], help="override the automatic choice")
    ap.add_argument("--whisper", choices=list(LOCK["whisper"]), help="override the speech model size")
    ap.add_argument("--no-voices", action="store_true", help="captions only, no Piper voices")
    ap.add_argument("--no-https", action="store_true", help="do not open the second (HTTPS, port 8443) address that lets a phone be the pulpit microphone")
    ap.add_argument("--dry-run", action="store_true", help="check the computer and show the plan; change nothing")
    ap.add_argument("--test", action="store_true", help="small test install: tiny model, stand-in translator, no Ollama")
    ap.add_argument("--yes", "-y", action="store_true", help="do not ask; accept the defaults")
    ap.add_argument("--no-start", action="store_true", help="set up but do not start")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    ap.add_argument("--no-shortcut", action="store_true", help="do not make a desktop shortcut")
    ap.add_argument("--docker", action="store_true", help=argparse.SUPPRESS)   # used by install/docker (no launcher, Ollama over HTTP)
    args = ap.parse_args(argv)
    home = args.home.expanduser().resolve()
    data = home / "data"
    info, tier = check_computer(args, home)
    plan = make_plan(args, tier)
    show_plan(plan, info, home, args.port)
    check_port(home, args.port)
    if args.dry_run:
        say("Dry run: nothing was changed.")
        return 0
    if not ask("Go ahead?", args):
        stop("You chose not to continue. Nothing more was changed.")
    home.mkdir(parents=True, exist_ok=True)
    ensure_packages(plan)
    wdir = download_models(plan, home)
    if plan["mt"]:
        ensure_ollama(plan, args, home)
    write_settings(plan, home, data, args.port, args.bind, wdir, https=not args.no_https)
    if args.docker:      # the container's command starts the server next (see install/docker/compose.yaml)
        say("Set up. Starting Pentecost Box.")
        return 0
    start = write_launchers(home, data, args.port, args)
    (home / "install.json").write_text(json.dumps({"tier": tier, "plan": plan, "port": args.port, "when": time.strftime("%Y-%m-%d %H:%M")}, indent=1))
    if args.no_start:
        say(f"Set up. Start it any time with: {start}")
        return 0
    start_box(start, args.port, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
