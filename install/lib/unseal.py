"""Standalone unsealer for a sealed Pentecost Box bundle (data.bin). Needs only `cryptography`.
Same format as pentecost_box/bundle.py; kept separate so a sealed drive carries no program code
outside the sealed file.   python unseal.py data.bin DEST_DIR   (asks for the passphrase)
"""
import getpass
import io
import struct
import sys
import tarfile
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"PBXV1\0"


class Reader(io.RawIOBase):
    def __init__(self, fh, key, prefix):
        self.fh, self.aes, self.prefix, self.n, self.buf, self.done = fh, AESGCM(key), prefix, 0, b"", False

    def readable(self):
        return True

    def readinto(self, b):
        while not self.buf and not self.done:
            ln, last = struct.unpack(">IB", self.fh.read(5))
            self.buf = self.aes.decrypt(self.prefix + struct.pack(">I", self.n), self.fh.read(ln), b"L" if last else b"C")
            self.n += 1
            self.done = bool(last)
        n = min(len(b), len(self.buf))
        b[:n] = self.buf[:n]
        self.buf = self.buf[n:]
        return n


def main(src, dest, pw=None):
    pw = pw or getpass.getpass("Passphrase: ")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fh:
        head = fh.read(len(MAGIC) + 24)
        if head[:len(MAGIC)] != MAGIC:
            sys.exit("not a sealed bundle")
        salt, prefix = head[len(MAGIC):len(MAGIC) + 16], head[len(MAGIC) + 16:]
        key = Scrypt(salt=salt, length=32, n=2 ** 17, r=8, p=1).derive(pw.encode("utf-8"))
        try:
            with tarfile.open(fileobj=io.BufferedReader(Reader(fh, key, prefix), 64 << 20), mode="r|") as tar:
                for m in tar:
                    t = (dest / m.name).resolve()
                    if not str(t).startswith(str(dest.resolve())) or m.issym() or m.islnk():
                        sys.exit(f"unsafe path in bundle: {m.name}")
                    tar.extract(m, dest)
        except Exception as exc:
            if "InvalidTag" in repr(exc):
                sys.exit("wrong passphrase, or the file was changed")
            raise
    print(f"unsealed into {dest}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
