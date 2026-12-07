"""The vault: encryption for everything the box keeps, unlocked only by the admin PIN.

Writing never needs the PIN: sessions are sealed to the box's public key (X25519 + HKDF-SHA256 +
AES-256-GCM), so the box can save a transcript at 2 a.m. after a reboot.
Reading needs the private key, which is stored encrypted under a key derived from the PIN (scrypt).
Wiping the vault file destroys the private key, so every saved session becomes unreadable at once
("crypto-shredding"). That is the real protection; file deletion alone is not.
Honest limit: a weak PIN can be guessed by someone who copies the disk. Use 8+ digits in the field.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"PBX1"
SCRYPT_N = 2 ** 15


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _unb64(s: str) -> bytes:
    return base64.b64decode(s)


def _kek(pin: str, salt: bytes, n: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=8, p=1).derive(pin.encode("utf-8"))


def _raw_pub(k: X25519PublicKey) -> bytes:
    return k.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


class VaultError(Exception):
    pass


class Vault:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._priv: Optional[X25519PrivateKey] = None
        self._meta: Optional[dict] = None
        if self.path.exists():
            self._meta = json.loads(self.path.read_text("utf-8"))

    @property
    def initialized(self) -> bool:
        return self._meta is not None

    @property
    def unlocked(self) -> bool:
        return self._priv is not None

    def init(self, pin: str, n: int = SCRYPT_N) -> None:
        if len(pin) < 4:
            raise VaultError("PIN must be at least 4 digits")
        priv = X25519PrivateKey.generate()
        self._write(priv, pin, n)
        self._priv = priv

    def _write(self, priv: X25519PrivateKey, pin: str, n: int) -> None:
        salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
        raw = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
        ct = AESGCM(_kek(pin, salt, n)).encrypt(nonce, raw, b"pbox-vault")
        meta = {"v": 1, "n": n, "salt": _b64(salt), "nonce": _b64(nonce), "sk": _b64(ct),
                "pk": _b64(_raw_pub(priv.public_key()))}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta), "utf-8")
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        self._meta = meta

    def unlock(self, pin: str) -> bool:
        if not self._meta:
            raise VaultError("vault not set up")
        m = self._meta
        try:
            raw = AESGCM(_kek(pin, _unb64(m["salt"]), m["n"])).decrypt(_unb64(m["nonce"]), _unb64(m["sk"]), b"pbox-vault")
        except Exception:
            return False
        self._priv = X25519PrivateKey.from_private_bytes(raw)
        return True

    def lock(self) -> None:
        self._priv = None

    def change_pin(self, old: str, new: str) -> None:
        if not self.unlock(old):
            raise VaultError("wrong PIN")
        self._write(self._priv, new, self._meta["n"])  # type: ignore[arg-type]

    def seal(self, data: bytes) -> bytes:
        if not self._meta:
            raise VaultError("vault not set up")
        pk = X25519PublicKey.from_public_bytes(_unb64(self._meta["pk"]))
        eph = X25519PrivateKey.generate()
        shared = eph.exchange(pk)
        epub = _raw_pub(eph.public_key())
        key = HKDF(hashes.SHA256(), 32, salt=epub, info=b"pbox-seal").derive(shared)
        nonce = secrets.token_bytes(12)
        return MAGIC + epub + nonce + AESGCM(key).encrypt(nonce, data, MAGIC)

    def open(self, blob: bytes) -> bytes:
        if not self._priv:
            raise VaultError("locked: sign in with the admin PIN")
        if blob[:4] != MAGIC:
            raise VaultError("not a sealed file")
        epub, nonce, ct = blob[4:36], blob[36:48], blob[48:]
        shared = self._priv.exchange(X25519PublicKey.from_public_bytes(epub))
        key = HKDF(hashes.SHA256(), 32, salt=epub, info=b"pbox-seal").derive(shared)
        return AESGCM(key).decrypt(nonce, ct, MAGIC)

    def shred(self) -> None:
        """Overwrite and delete the key file. All sealed data becomes unreadable."""
        if self.path.exists():
            size = self.path.stat().st_size
            with open(self.path, "r+b") as fh:
                for _ in range(2):
                    fh.seek(0)
                    fh.write(secrets.token_bytes(max(size, 256)))
                    fh.flush()
                    os.fsync(fh.fileno())
            self.path.unlink()
        self._priv = None
        self._meta = None
