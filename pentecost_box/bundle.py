"""Offline bundles: everything a rig needs, on one USB drive, installable with no internet.

  pbox bundle build   (on a freshly installed reference rig WITH internet)
      downloads every model, voice, Bible and Python wheel for one profile, adds the program and
      the prebuilt llama.cpp / whisper.cpp binaries, and writes bundle.lock.json with a SHA-256
      for every file.
  pbox bundle seal    packs the bundle into one encrypted file (passphrase -> scrypt -> AES-256-GCM,
                      64 MB chunks) with a plain name, for carrying through places where a drive
                      may be looked at. Without the passphrase it is unreadable noise.
  pbox bundle unseal  the reverse, streaming straight to the target disk.
  pbox bundle verify  re-checks every SHA-256 (the installer runs this before installing).

Build each bundle on a reference rig of the same model and OS image as the target (same JetPack
or DGX OS release, or Windows 11 x64), so the binaries and wheels match.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import secrets
import shutil
import struct
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path
from typing import BinaryIO, Callable, Dict, Iterable, List, Optional

from .config import PKG_DIR, load_toml

CHUNK = 64 * 2**20
SEAL_MAGIC = b"PBXV1\0"


def manifest() -> Dict:
    return load_toml(PKG_DIR / "manifest.toml")


def artifacts_for(profile: str) -> List[Dict]:
    return [a for a in manifest().get("artifact", []) if "*" in a["profiles"] or profile in a["profiles"]]


def bibles_for(profile: str, langs: Iterable[str]) -> List[Dict]:
    want = set(langs) | {"en"}
    return [b for b in manifest().get("bible", [])
            if b.get("ship", True) and (b["lang"] in want or b["lang"].split("-")[0] in want)]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(4 * 2**20), b""):
            h.update(block)
    return h.hexdigest()


# --------------------------------------------------------------------- downloading (build side)
def download(url: str, dest: Path, size: Optional[int] = None, log: Callable[[str], None] = print) -> Path:
    import httpx

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    if dest.exists() and (size is None or dest.stat().st_size == size):
        log(f"  have {dest.name}")
        return dest
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    tok = os.environ.get("HF_TOKEN")
    if tok and "huggingface.co" in url:
        headers["Authorization"] = f"Bearer {tok}"
    for attempt in range(5):
        try:
            with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=60) as r:
                if r.status_code == 416:
                    break
                r.raise_for_status()
                mode = "ab" if r.status_code == 206 else "wb"
                with open(part, mode) as fh:
                    done, t0 = (have if mode == "ab" else 0), time.time()
                    for chunk in r.iter_bytes(1 << 20):
                        fh.write(chunk)
                        done += len(chunk)
                        if size and time.time() - t0 > 5:
                            log(f"  {dest.name}: {done * 100 // size}%")
                            t0 = time.time()
            break
        except Exception as exc:
            log(f"  retry {attempt + 1} for {dest.name}: {exc}")
            time.sleep(3 * (attempt + 1))
            have = part.stat().st_size if part.exists() else 0
            headers = {"Range": f"bytes={have}-"} if have else {}
    else:
        raise RuntimeError(f"download failed: {url}")
    os.replace(part, dest)
    if size and dest.stat().st_size != size:
        raise RuntimeError(f"{dest.name}: expected {size} bytes, got {dest.stat().st_size}")
    return dest


def fetch_artifact(a: Dict, root: Path, log=print) -> List[Path]:
    kind = a["kind"]
    dest = root / a["dest"]
    if kind == "model":
        return [download(a["url"], dest, a.get("size"), log)]
    if kind == "model-dir":
        base = f"https://huggingface.co/{a['repo']}/resolve/main/"
        return [download(base + f, dest / f, None, log) for f in a["files"]]
    if kind == "voice":
        return [download(a["base"] + ".onnx", dest.with_suffix(".onnx"), None, log),
                download(a["base"] + ".onnx.json", Path(str(dest) + ".onnx.json"), None, log)]
    if kind == "pypi-extract":
        tmp = root / ".tmp-pypi"
        tmp.mkdir(parents=True, exist_ok=True)
        subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "-d", str(tmp), a["package"]], check=True)
        whl = sorted(tmp.glob("*.whl"))[-1]
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(whl) as z:
            dest.write_bytes(z.read(a["member"]))
        shutil.rmtree(tmp, ignore_errors=True)
        return [dest]
    if kind == "python-model":
        from huggingface_hub import snapshot_download  # installed for bundle builds only
        p = snapshot_download(a["repo"], cache_dir=str(dest))
        return [Path(p)]
    raise ValueError(f"unknown artifact kind {kind}")


def build(profile: str, out: Path, langs: List[str], binaries: Optional[Path] = None,
          requirements: Optional[Path] = None, log=print) -> Path:
    payload = out / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    problems: List[str] = []
    for a in artifacts_for(profile):
        if a.get("redistribute") == "check":
            problems.append(f"{a['id']}: license not cleared for redistribution; skipped")
            continue
        log(f"model: {a['id']}")
        try:
            fetch_artifact(a, payload, log)
        except Exception as exc:
            problems.append(f"{a['id']}: {exc}")
    for b in bibles_for(profile, langs):
        ext = {"usfm": ".zip", "vpl": ".zip", "reftab": ".txt"}[b["format"]]
        log(f"bible: {b['id']}")
        try:
            download(b["url"], payload / "bibles" / f"{b['id']}{ext}", None, log)
        except Exception as exc:
            problems.append(f"bible {b['id']} ({b['url']}): {exc}")
    if requirements and requirements.exists():
        log("python wheels")
        r = subprocess.run([sys.executable, "-m", "pip", "download", "-r", str(requirements), "-d",
                            str(payload / "wheels")])
        if r.returncode:
            problems.append("some python wheels failed to download")
    if binaries and binaries.exists():
        shutil.copytree(binaries, payload / "bin", dirs_exist_ok=True)
    else:
        problems.append("no prebuilt binaries supplied (--binaries); the installer will try to build them")
    app = payload / "app"
    if app.exists():
        shutil.rmtree(app)
    src_root = PKG_DIR.parent
    shutil.copytree(src_root / "pentecost_box", app / "pentecost_box",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for extra in ("pyproject.toml", "README.md", "install", "requirements", "THIRD_PARTY_LICENSES.md"):
        p = src_root / extra
        if p.is_dir():
            shutil.copytree(p, app / extra, dirs_exist_ok=True)
        elif p.exists():
            shutil.copy2(p, app / extra)
    lock = write_lock(out, profile, problems)
    log(f"bundle ready: {out} ({lock['total_gb']} GB, {len(lock['files'])} files)")
    for p in problems:
        log("  ! " + p)
    return out


def write_lock(out: Path, profile: str, problems: List[str]) -> Dict:
    files = {}
    total = 0
    for p in sorted((out / "payload").rglob("*")):
        if p.is_file() and not p.name.endswith(".part"):
            rel = p.relative_to(out / "payload").as_posix()
            files[rel] = {"sha256": sha256(p), "size": p.stat().st_size}
            total += p.stat().st_size
    lock = {"profile": profile, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "files": files,
            "total_gb": round(total / 2**30, 2), "problems": problems,
            "licenses": [{k: a.get(k) for k in ("id", "license", "redistribute")} for a in artifacts_for(profile)]}
    (out / "bundle.lock.json").write_text(json.dumps(lock, indent=1), "utf-8")
    return lock


def verify(bundle: Path, log=print) -> List[str]:
    lock = json.loads((bundle / "bundle.lock.json").read_text("utf-8"))
    bad = []
    for rel, meta in lock["files"].items():
        p = bundle / "payload" / rel
        if not p.exists():
            bad.append(f"missing: {rel}")
        elif p.stat().st_size != meta["size"] or sha256(p) != meta["sha256"]:
            bad.append(f"damaged: {rel}")
    log(f"checked {len(lock['files'])} files: {'all good' if not bad else f'{len(bad)} problem(s)'}")
    return bad


# --------------------------------------------------------------------- sealing
def _key(passphrase: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=2 ** 17, r=8, p=1).derive(passphrase.encode("utf-8"))


class _SealWriter(io.RawIOBase):
    def __init__(self, fh: BinaryIO, key: bytes, prefix: bytes):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.fh, self.aes, self.prefix, self.n, self.buf = fh, AESGCM(key), prefix, 0, bytearray()

    def writable(self):
        return True

    def write(self, b) -> int:
        self.buf += b
        while len(self.buf) >= CHUNK:
            self._emit(bytes(self.buf[:CHUNK]), False)
            del self.buf[:CHUNK]
        return len(b)

    def _emit(self, data: bytes, last: bool) -> None:
        nonce = self.prefix + struct.pack(">I", self.n)
        ct = self.aes.encrypt(nonce, data, b"L" if last else b"C")
        self.fh.write(struct.pack(">IB", len(ct), int(last)) + ct)
        self.n += 1

    def close(self) -> None:
        if not self.closed:
            self._emit(bytes(self.buf), True)
            self.buf.clear()
        super().close()


class _SealReader(io.RawIOBase):
    def __init__(self, fh: BinaryIO, key: bytes, prefix: bytes):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.fh, self.aes, self.prefix, self.n, self.buf, self.done = fh, AESGCM(key), prefix, 0, b"", False

    def readable(self):
        return True

    def readinto(self, b) -> int:
        while not self.buf and not self.done:
            head = self.fh.read(5)
            if len(head) < 5:
                raise ValueError("sealed file is truncated")
            ln, last = struct.unpack(">IB", head)
            nonce = self.prefix + struct.pack(">I", self.n)
            self.buf = self.aes.decrypt(nonce, self.fh.read(ln), b"L" if last else b"C")
            self.n += 1
            self.done = bool(last)
        n = min(len(b), len(self.buf))
        b[:n] = self.buf[:n]
        self.buf = self.buf[n:]
        return n


def seal(bundle: Path, out_file: Path, passphrase: str, log=print) -> Path:
    if len(passphrase) < 12:
        raise ValueError("use a passphrase of at least 12 characters")
    salt, prefix = secrets.token_bytes(16), secrets.token_bytes(8)
    key = _key(passphrase, salt)
    with open(out_file, "wb") as fh:
        fh.write(SEAL_MAGIC + salt + prefix)
        w = _SealWriter(fh, key, prefix)
        with tarfile.open(fileobj=w, mode="w|") as tar:
            tar.add(bundle / "bundle.lock.json", arcname="bundle.lock.json")
            tar.add(bundle / "payload", arcname="payload")
        w.close()
    log(f"sealed: {out_file} ({out_file.stat().st_size / 2**30:.2f} GB)")
    return out_file


def unseal(in_file: Path, dest: Path, passphrase: str, log=print) -> Path:
    with open(in_file, "rb") as fh:
        head = fh.read(len(SEAL_MAGIC) + 24)
        if head[:len(SEAL_MAGIC)] != SEAL_MAGIC:
            raise ValueError("not a sealed bundle")
        salt, prefix = head[len(SEAL_MAGIC):len(SEAL_MAGIC) + 16], head[len(SEAL_MAGIC) + 16:]
        r = io.BufferedReader(_SealReader(fh, _key(passphrase, salt), prefix), buffer_size=CHUNK)
        dest.mkdir(parents=True, exist_ok=True)
        try:
            with tarfile.open(fileobj=r, mode="r|") as tar:
                for m in tar:
                    target = (dest / m.name).resolve()
                    if not str(target).startswith(str(dest.resolve())) or m.issym() or m.islnk():
                        raise ValueError(f"unsafe path in bundle: {m.name}")
                    tar.extract(m, dest)
        except Exception as exc:
            if "InvalidTag" in type(exc).__name__ or "InvalidTag" in repr(exc):
                raise ValueError("wrong passphrase, or the file was changed") from None
            raise
    log(f"unsealed into {dest}")
    return dest


# --------------------------------------------------------------------- installing (target side)
def install_payload(bundle: Path, install_dir: Path, log=print) -> None:
    payload = bundle / "payload"
    for sub in ("models", "bin", "bibles", "library"):
        src = payload / sub
        if src.exists():
            log(f"copying {sub}")
            shutil.copytree(src, install_dir / sub, dirs_exist_ok=True)
    if os.name != "nt":
        for p in (install_dir / "bin").rglob("*"):
            if p.is_file() and (p.suffix == "" or p.suffix == ".so" or ".so." in p.name):
                p.chmod(0o755)


def import_bibles(install_dir: Path, db_path: Path, log=print) -> int:
    from .scripture.importers import READERS
    from .scripture.store import BibleInfo, BibleStore
    store = BibleStore(db_path)
    n = 0
    for b in manifest().get("bible", []):
        for ext in (".zip", ".txt"):
            f = install_dir / "bibles" / f"{b['id']}{ext}"
            if f.exists():
                info = BibleInfo(b["id"], b["lang"], b["name"], b["abbrev"], b["license"], b["copyright"],
                                 b["url"], b.get("versification", "eng"), 0)
                count = store.add_bible(info, READERS[b["format"]](f))
                log(f"bible {b['id']}: {count} verses")
                n += 1
    store.close()
    return n
