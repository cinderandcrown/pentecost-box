"""Quick wipe and radio silence.

wipe(level="data")    destroys the vault key (instant, makes all saved sessions unreadable),
                      then deletes sessions, logs, notes, church glossaries and site settings.
wipe(level="full")    also deletes models, Bibles and the program's data folder, leaving a
                      computer with no trace of what it was used for (the OS may keep its own
                      logs, swap and Wi-Fi history; see the field-safety manual page).
radio_off()           turns off Wi-Fi and Bluetooth (Linux: nmcli/rfkill), for wired-only use.
Honest limit: SSDs remap blocks, so overwriting is best-effort. Encryption from day one is what
actually protects people; wiping is the second line.
"""
from __future__ import annotations

import os
import platform
import secrets
import shutil
import subprocess
from pathlib import Path
from typing import List


def _shred_file(p: Path) -> None:
    try:
        size = p.stat().st_size
        if size and size < 64 * 2**20:
            with open(p, "r+b") as fh:
                fh.write(secrets.token_bytes(size))
                fh.flush()
                os.fsync(fh.fileno())
        p.unlink()
    except OSError:
        try:
            p.unlink()
        except OSError:
            pass


def _shred_tree(d: Path) -> int:
    n = 0
    if not d.exists():
        return 0
    for p in sorted(d.rglob("*"), reverse=True):
        if p.is_file() or p.is_symlink():
            _shred_file(p)
            n += 1
        elif p.is_dir():
            try:
                p.rmdir()
            except OSError:
                pass
    shutil.rmtree(d, ignore_errors=True)
    return n


def wipe(settings, vault, level: str = "data") -> List[str]:
    done = []
    vault.shred()
    done.append("vault key destroyed")
    dd = settings.data_dir
    for sub in ("sessions", "logs", "notes", "glossary", "library-private", "voices-consented"):
        n = _shred_tree(dd / sub)
        done.append(f"{sub}: {n} files")
    for f in ("site.toml", "overrides.json", "pentecost.db"):
        p = dd / f
        if p.exists():
            _shred_file(p)
            done.append(f"{f} removed")
    if level == "full":
        for d in {settings.install_dir / "models", settings.install_dir / "bin", dd}:
            _shred_tree(d)
        bdb = settings.bible_db_path
        if bdb.exists():
            _shred_file(bdb)
        done.append("models, programs and Bibles removed")
    return done


def radio_off() -> List[str]:
    out = []
    if platform.system() == "Linux":
        for cmd in (["nmcli", "radio", "all", "off"], ["rfkill", "block", "all"]):
            if shutil.which(cmd[0]):
                r = subprocess.run(cmd, capture_output=True, text=True)
                out.append(f"{' '.join(cmd)}: {'ok' if r.returncode == 0 else r.stderr.strip()}")
    elif platform.system() == "Windows":
        out.append("Windows: turn on Airplane mode from the taskbar (needs the person at the screen).")
    return out or ["no radio control available on this system"]
