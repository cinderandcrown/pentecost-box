"""Saved sessions (transcripts, translations, sermon packs).

Field mode can keep nothing on disk (memory_only): sessions then live in RAM until power-off.
Otherwise each session is one sealed file (see security/vault.py), unreadable without the PIN.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List

from ..security.vault import Vault, VaultError


class SessionStore:
    def __init__(self, folder: Path, vault: Vault, memory_only: bool, encrypt: bool = True):
        self.dir = Path(folder)
        self.vault = vault
        self.memory_only = memory_only
        self.encrypt = encrypt
        self._ram: Dict[str, dict] = {}

    def save(self, session: dict) -> str:
        sid = session["id"]
        if self.memory_only:
            self._ram[sid] = session
            return sid
        self.dir.mkdir(parents=True, exist_ok=True)
        data = json.dumps(session, ensure_ascii=False).encode("utf-8")
        if self.encrypt and self.vault.initialized:
            (self.dir / f"{sid}.pbx").write_bytes(self.vault.seal(data))
        else:
            (self.dir / f"{sid}.json").write_bytes(data)
        return sid

    def load(self, sid: str) -> dict:
        if sid in self._ram:
            return self._ram[sid]
        p = self.dir / f"{sid}.pbx"
        if p.exists():
            return json.loads(self.vault.open(p.read_bytes()))
        p = self.dir / f"{sid}.json"
        if p.exists():
            return json.loads(p.read_text("utf-8"))
        raise KeyError(f"unknown session: {sid}")

    def list(self) -> List[dict]:
        out = []
        for sid, s in self._ram.items():
            out.append(self._meta(s, "memory"))
        if self.dir.exists():
            for p in sorted(self.dir.glob("*.*"), reverse=True):
                if p.suffix not in (".pbx", ".json"):
                    continue
                try:
                    out.append(self._meta(self.load(p.stem), "disk"))
                except (VaultError, ValueError, KeyError):
                    out.append({"id": p.stem, "locked": True, "where": "disk"})
        return out

    @staticmethod
    def _meta(s: dict, where: str) -> dict:
        return {"id": s["id"], "title": s.get("title", ""), "started": s.get("started"), "ended": s.get("ended"),
                "langs": s.get("langs", []), "sentences": len(s.get("transcript", [])),
                "has_pack": bool(s.get("pack")), "where": where}

    def delete(self, sid: str) -> bool:
        self._ram.pop(sid, None)
        hit = False
        for ext in (".pbx", ".json"):
            p = self.dir / f"{sid}{ext}"
            if p.exists():
                p.unlink()
                hit = True
        return hit

    def expire(self, keep_days: int) -> int:
        if keep_days <= 0 or not self.dir.exists():
            return 0
        cutoff = time.time() - keep_days * 86400
        n = 0
        for p in self.dir.glob("*.*"):
            if p.stat().st_mtime < cutoff:
                p.unlink()
                n += 1
        return n
