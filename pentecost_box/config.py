"""Settings for the box.

Load order (later wins):
  1. built-in defaults (the dataclasses below)
  2. the rig profile   (pentecost_box/profiles/<profile>.toml)
  3. the site file     (<data_dir>/site.toml, written by the installer and the console)
  4. environment       (PBOX_PROFILE, PBOX_DATA_DIR, PBOX_PORT)

Python 3.10 has no tomllib, so we fall back to the tomli package there.
"""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import platform
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

if sys.version_info >= (3, 11):
    import tomllib as _toml
else:  # pragma: no cover - exercised on Jetson (py3.10)
    import tomli as _toml

log = logging.getLogger(__name__)

PKG_DIR = Path(__file__).resolve().parent
PROFILES_DIR = PKG_DIR / "profiles"


def default_data_dir() -> Path:
    env = os.environ.get("PBOX_DATA_DIR")
    if env:
        return Path(env)
    if platform.system() == "Windows":
        base = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
        return Path(base) / "PentecostBox"
    if os.geteuid() == 0 if hasattr(os, "geteuid") else False:
        return Path("/var/lib/pentecost-box")
    return Path.home() / ".local" / "share" / "pentecost-box"


@dataclass
class BoxCfg:
    name: str = "Pentecost Box"
    wizard_done: bool = False         # the first-run setup guide has been finished or skipped
    profile: str = "cpu-smoke"
    rig: str = "generic"              # field | value | high | dev | generic
    mode: str = "church"              # church | field
    data_dir: str = ""
    install_dir: str = ""             # where bin/ and models/ live; defaults to data_dir
    host: str = "0.0.0.0"
    http_port: int = 8080
    source_language: str = "auto"    # the preacher's language: "auto" (detect it, even mid-service) or a language code
    public_url: str = ""              # override what the QR code points to
    console_lan: bool = True          # False: the console opens only on the box's own screen
    ui_language: str = "en"           # console language (Forge answers in it)
    # Network mode. "field" (default): never online. No outbound connections, no telemetry, no
    # updates. "connected": opt-in for open countries (remote listeners through an outbound-only
    # relay, optional updates). Connected is refused on field profiles; see check_network_mode().
    network_mode: str = "field"
    relay_url: str = ""               # connected mode only; not used by this version (design only)
    # Offline HTTPS so a phone can use its microphone (Pulpit page). The local CA and server
    # certificate are made on first run under tls_dir (default <install_dir>/tls), never in the repo.
    https: bool = True
    https_port: int = 8443
    https_host: str = ""              # "" = same as host; "127.0.0.1" keeps HTTPS off the LAN
    hostname: str = "pentecost.box"   # extra name in the certificate (point it at the box in the router's DNS)
    tls_dir: str = ""


@dataclass
class PrivacyCfg:
    memory_only: bool = False         # never write transcripts/recordings to disk
    keep_days: int = 30               # auto-delete saved sessions after N days (0 = never)
    no_trace_listener: bool = False   # listener page stores nothing on phones
    encrypt_archives: bool = True
    record_audio: bool = False
    neutral_ssid: str = "Guest-Network"


@dataclass
class AudioCfg:
    input: str = "default"            # device name/index, or "file:/path.wav", or "silence"
    sample_rate: int = 16000
    channel: int = -1                 # -1 mixes all channels (HDMI capture is stereo)
    vad: str = "energy"               # silero | energy
    vad_threshold: float = 0.5
    min_silence_ms: int = 450
    min_speech_ms: int = 250
    max_segment_s: float = 7.0
    partial_interval_s: float = 1.0
    gain_db: float = 0.0


@dataclass
class AsrCfg:
    backend: str = "mock"             # whispercpp | faster_whisper | openai_compat | mock
    url: str = "http://127.0.0.1:8178"
    model: str = "large-v3-turbo"
    model_path: str = ""
    device: str = "cuda"
    compute_type: str = "float16"
    beam_size: int = 1
    language: str = ""               # developer override: force Whisper to one language (empty = follow box.source_language)
    switch_confirm: int = 2           # auto-detect: another language must be heard this many phrases in a row before the box switches
    switch_strong_s: float = 4.0      # ...or once in one long, clear phrase (seconds of speech)
    timeout_s: float = 10.0
    partials: bool = True


@dataclass
class MtCfg:
    backend: str = "mock"             # llamacpp | ollama | mock
    url: str = "http://127.0.0.1:8180"
    model: str = "translategemma-12b-it"
    fallback_model: str = ""          # smaller model the Conductor may switch to
    fallback_url: str = ""
    context_sentences: int = 2
    max_tokens: int = 256
    temperature: float = 0.0
    timeout_s: float = 15.0
    glossary_retry: bool = True
    warm_up: bool = True              # load the translator before the first sentence (a cold 12B model costs ~7 s once)
    # Load the fallback model next to the main one at Start. Off: the Conductor never switches to it mid-service,
    # because loading a second model while the first is busy stalls every language for several seconds.
    preload_fallback: bool = False
    # The Conductor may load the small model next to the main one only when the GPU has this much memory free
    # (the small model's size plus a safety margin). If free memory cannot be read, it never loads a second model.
    fallback_vram_mb: int = 3600
    fallback_headroom_mb: int = 2500
    defer_unlistened_s: float = 0.25   # a language with no listeners waits this long before asking for the translator


@dataclass
class TtsCfg:
    backend: str = "none"             # natural | piper | none | mock   ("chatterbox" = natural)
    voices_dir: str = ""
    device: str = "cuda"
    sample_rate: int = 16000          # rate sent to phones
    voices: Dict[str, str] = field(default_factory=dict)   # lang -> Piper voice file stem (the fallback voices)
    piper_bin: str = ""               # the Piper program (a separate download); "" = look in <install_dir>/bin, then PATH
    piper_in_process: bool = False    # developer switch: import the piper-tts Python package (GPL-3.0) instead of running the program
    url: str = "http://127.0.0.1:8885"  # local natural-voice server; must be a loopback address
    timeout_s: float = 8.0            # one natural sentence slower than this goes to Piper
    slow_s: float = 6.0               # Chatterbox/Kokoro taking longer than this per 5 s of speech (median): Piper for a while
    voice_match: bool = False         # copy the preacher's own voice (Chatterbox zero-shot, from a 10-30 s reference clip). Off by default.
    voice_match_consent: bool = False # the operator confirmed the preacher agreed to have their voice copied
    engine: str = ""                  # "", "chatterbox" or "kokoro": which natural voice (empty = the server's per-language choice)
    chunk_units: float = 0            # 0 = speak each sentence whole (natural prosody); >0 = pieces of about this many words
    cooldown_s: float = 60.0          # how long a slow or failing language stays on Piper before a retry
    max_backlog: int = 2              # natural sentences allowed in flight; more go straight to Piper
    min_free_vram_mb: int = 4500      # free GPU memory needed to use natural voices at start (0 = do not check)


@dataclass
class LlmCfg:
    backend: str = "mock"             # llamacpp | ollama | mock | none
    url: str = "http://127.0.0.1:8182"
    model: str = "qwen3-8b"
    max_tokens: int = 1024
    timeout_s: float = 120.0


@dataclass
class LanguagesCfg:
    enabled: List[str] = field(default_factory=lambda: ["es"])
    max_live: int = 3                 # Conductor's ceiling for this rig
    bibles: Dict[str, str] = field(default_factory=dict)  # lang -> bible id


@dataclass
class LatencyCfg:
    target_s: float = 3.0             # caption delay budget (Pentecost Bench bar)
    hard_s: float = 5.0               # beyond this the Conductor degrades service
    window: int = 20                  # sentences in the rolling measurement


@dataclass
class ServerProc:
    name: str = ""
    cmd: List[str] = field(default_factory=list)
    health_url: str = ""
    cwd: str = ""
    env: Dict[str, str] = field(default_factory=dict)
    startup_timeout_s: float = 180.0
    required: bool = True
    gpu_mb: int = 0                    # rough VRAM budget, for the capacity estimate


@dataclass
class ServersCfg:
    manage: bool = False              # Supervisor starts/restarts the model servers
    process: List[ServerProc] = field(default_factory=list)


@dataclass
class NetCfg:
    ssid: str = "PentecostBox"
    wifi_password: str = ""
    hotspot: str = "external"         # external (separate AP) | nmcli | windows | none
    captive_portal: bool = True


@dataclass
class HardwareCfg:
    jetson_power_mode: str = ""       # e.g. "MAXN_SUPER"; applied only with --apply-power
    gpu_mem_reserve_mb: int = 1024


@dataclass
class Settings:
    box: BoxCfg = field(default_factory=BoxCfg)
    privacy: PrivacyCfg = field(default_factory=PrivacyCfg)
    audio: AudioCfg = field(default_factory=AudioCfg)
    asr: AsrCfg = field(default_factory=AsrCfg)
    mt: MtCfg = field(default_factory=MtCfg)
    tts: TtsCfg = field(default_factory=TtsCfg)
    llm: LlmCfg = field(default_factory=LlmCfg)
    languages: LanguagesCfg = field(default_factory=LanguagesCfg)
    latency: LatencyCfg = field(default_factory=LatencyCfg)
    servers: ServersCfg = field(default_factory=ServersCfg)
    net: NetCfg = field(default_factory=NetCfg)
    hardware: HardwareCfg = field(default_factory=HardwareCfg)

    # ---- paths -------------------------------------------------------------
    @property
    def data_dir(self) -> Path:
        return Path(self.box.data_dir) if self.box.data_dir else default_data_dir()

    @property
    def install_dir(self) -> Path:
        return Path(self.box.install_dir) if self.box.install_dir else self.data_dir

    @property
    def tls_dir(self) -> Path:
        return Path(self.box.tls_dir) if self.box.tls_dir else self.install_dir / "tls"

    @property
    def models_dir(self) -> Path:
        return self.install_dir / "models"

    @property
    def bin_dir(self) -> Path:
        return self.install_dir / "bin"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "pentecost.db"

    @property
    def bible_db_path(self) -> Path:
        return self.install_dir / "bibles.db"

    @property
    def sessions_dir(self) -> Path:
        return self.data_dir / "sessions"

    @property
    def site_file(self) -> Path:
        return self.data_dir / "site.toml"

    @property
    def overrides_file(self) -> Path:
        return self.data_dir / "overrides.json"

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


# ---------------------------------------------------------------------------
def _merge(dst: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def _build(cls, data: Dict[str, Any], path: str = ""):
    kwargs = {}
    fields = {f.name: f for f in dataclasses.fields(cls)}
    for key, val in data.items():
        if key not in fields:
            log.warning("config: unknown key %s%s ignored", path, key)
            continue
        sub = _SECTIONS.get((cls, key))
        if sub is not None and isinstance(val, dict):
            kwargs[key] = _build(sub, val, path + key + ".")
        elif cls is ServersCfg and key == "process":
            kwargs[key] = [_build(ServerProc, p, path + "process.") for p in val]
        else:
            kwargs[key] = val
    return cls(**kwargs)


_SECTIONS = {(Settings, f.name): f.default_factory for f in dataclasses.fields(Settings)}  # type: ignore[misc]


def load_toml(path: Path) -> Dict[str, Any]:
    with open(path, "rb") as fh:
        return _toml.load(fh)


def profile_path(name: str) -> Path:
    p = PROFILES_DIR / f"{name}.toml"
    if not p.exists():
        raise FileNotFoundError(f"unknown profile '{name}'. Choose one of: {', '.join(list_profiles())}")
    return p


def list_profiles() -> List[str]:
    return sorted(p.stem for p in PROFILES_DIR.glob("*.toml"))


def load_settings(profile: Optional[str] = None, data_dir: Optional[str] = None,
                  extra: Optional[Dict[str, Any]] = None) -> Settings:
    merged: Dict[str, Any] = {}
    # data dir first, because the site file lives there and may name the profile
    ddir = Path(data_dir) if data_dir else default_data_dir()
    site: Dict[str, Any] = {}
    site_file = ddir / "site.toml"
    if site_file.exists():
        site = load_toml(site_file)
    prof = profile or os.environ.get("PBOX_PROFILE") or site.get("box", {}).get("profile") or "cpu-smoke"
    _merge(merged, load_toml(profile_path(prof)))
    _merge(merged, site)
    ov = ddir / "overrides.json"
    if ov.exists():
        try:
            _merge(merged, json.loads(ov.read_text("utf-8")))
        except ValueError:
            log.error("overrides.json is not valid JSON; ignoring it")
    if extra:
        _merge(merged, extra)
    merged.setdefault("box", {})
    merged["box"]["profile"] = prof
    merged["box"]["data_dir"] = str(ddir)
    if os.environ.get("PBOX_PORT"):
        merged["box"]["http_port"] = int(os.environ["PBOX_PORT"])
    settings = _build(Settings, merged)
    _expand_placeholders(settings)
    check_network_mode(settings)
    check_voice_local(settings)
    return settings


NETWORK_MODES = ("field", "connected")


class NetworkModeError(ValueError):
    """Raised at startup when the configured network mode is not allowed."""


def is_field_profile(s: "Settings") -> bool:
    return s.box.mode == "field" or s.box.rig == "field" or s.box.profile.startswith("field-")


def check_network_mode(s: "Settings") -> None:
    """Hard gate, run every time settings load (so at every startup). Field profiles stay offline."""
    m = s.box.network_mode
    if m not in NETWORK_MODES:
        raise NetworkModeError(f"network_mode must be one of {', '.join(NETWORK_MODES)} (got {m!r})")
    if m == "connected" and is_field_profile(s):
        raise NetworkModeError("Connected mode cannot be enabled on a field profile. Field boxes never go "
                               "online; use a church profile in an open country.")
    if m == "field" and s.box.relay_url:
        raise NetworkModeError("relay_url is set but network_mode is field. Field mode makes no outbound "
                               "connections; remove relay_url or (outside field profiles) choose connected.")


def _is_loopback_url(url: str) -> bool:
    from urllib.parse import urlparse
    h = (urlparse(url).hostname or "").lower()
    return h in ("127.0.0.1", "::1", "localhost")


def check_voice_local(s: "Settings") -> None:
    """No online voices: the natural-voice server must run on this machine (loopback). Applies in every mode."""
    if s.tts.backend in ("natural", "chatterbox") and not _is_loopback_url(s.tts.url):
        raise NetworkModeError(f"tts.url must be a loopback address (127.0.0.1); got {s.tts.url!r}. "
                               "Voices are generated on this box, never by an online service.")


def _expand_placeholders(s: Settings) -> None:
    """Profiles reference {models}, {bin}, {data} so one file works on any install path."""
    subs = {"models": str(s.models_dir), "bin": str(s.bin_dir), "data": str(s.data_dir),
            "exe": ".exe" if platform.system() == "Windows" else ""}

    def fmt(x: str) -> str:
        try:
            return x.format(**subs)
        except (KeyError, IndexError, ValueError):
            return x

    for proc in s.servers.process:
        proc.cmd = [fmt(c) for c in proc.cmd]
        proc.cwd = fmt(proc.cwd)
    s.asr.model_path = fmt(s.asr.model_path)
    s.tts.voices_dir = fmt(s.tts.voices_dir) if s.tts.voices_dir else str(s.models_dir / "piper")


def save_overrides(s: Settings, patch: Dict[str, Any]) -> None:
    """Console changes are stored as a small JSON patch, never by rewriting the profile."""
    s.data_dir.mkdir(parents=True, exist_ok=True)
    cur: Dict[str, Any] = {}
    if s.overrides_file.exists():
        try:
            cur = json.loads(s.overrides_file.read_text("utf-8"))
        except ValueError:
            cur = {}
    _merge(cur, patch)
    tmp = s.overrides_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=2), "utf-8")
    os.replace(tmp, s.overrides_file)
