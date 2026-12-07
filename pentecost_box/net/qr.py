"""QR codes and the box's address, all generated on the box (segno, pure Python)."""
from __future__ import annotations

import io
import socket
import subprocess
from typing import List

import segno


def _esc(s: str) -> str:
    return "".join("\\" + c if c in '\\;,:"' else c for c in s)


def wifi_payload(ssid: str, password: str = "", hidden: bool = False) -> str:
    """Standard Wi-Fi QR format that iOS and Android cameras understand."""
    kind = "WPA" if password else "nopass"
    p = f"WIFI:T:{kind};S:{_esc(ssid)};"
    if password:
        p += f"P:{_esc(password)};"
    if hidden:
        p += "H:true;"
    return p + ";"


def svg(data: str, scale: int = 8, dark: str = "#111", light: str = "#fff") -> str:
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="svg", scale=scale, dark=dark, light=light, xmldecl=False)
    return buf.getvalue().decode("utf-8")


def local_ips() -> List[str]:
    ips: List[str] = []
    # works offline: a UDP "connect" sends no packet, it only picks the outbound interface
    for probe in ("10.255.255.255", "192.168.255.255"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((probe, 1))
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
        except OSError:
            pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    if not ips:
        try:
            out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2).stdout.split()
            ips += [i for i in out if "." in i and not i.startswith("127.")]
        except (OSError, subprocess.SubprocessError):
            pass
    # prefer private LAN ranges, which is what an offline access point hands out
    ips.sort(key=lambda i: (not i.startswith(("192.168.", "10.", "172.")), i))
    return ips or ["127.0.0.1"]


def listen_url(port: int, override: str = "") -> str:
    if override:
        return override
    ip = local_ips()[0]
    return f"http://{ip}/" if port == 80 else f"http://{ip}:{port}/"
