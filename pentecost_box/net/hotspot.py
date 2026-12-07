"""Optional built-in hotspot on Linux rigs (Jetson, GX10) with NetworkManager.

The recommended setup is a separate access point. When there is none, this creates a WPA2 hotspot
in NetworkManager's "shared" mode and makes every DNS name point at the box, so phones that join
open the listening page by themselves (captive portal).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import List

DNSMASQ_DIR = Path("/etc/NetworkManager/dnsmasq-shared.d")
CAPTIVE_CONF = "address=/#/10.42.0.1\n"     # NetworkManager's default shared-mode gateway


def nmcli_available() -> bool:
    return shutil.which("nmcli") is not None


def hotspot_commands(ssid: str, password: str, ifname: str = "wlan0") -> List[List[str]]:
    con = "pentecost-hotspot"
    return [
        ["nmcli", "connection", "delete", con],
        ["nmcli", "connection", "add", "type", "wifi", "ifname", ifname, "con-name", con, "autoconnect", "yes",
         "ssid", ssid, "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg", "ipv4.method", "shared",
         "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password],
        ["nmcli", "connection", "up", con],
    ]


def start_hotspot(ssid: str, password: str, ifname: str = "wlan0", captive: bool = True) -> List[str]:
    """Needs root. Returns a log of what happened. Called by the installer and the console."""
    if len(password) < 8:
        raise ValueError("Wi-Fi password must be at least 8 characters")
    log = []
    if captive:
        try:
            DNSMASQ_DIR.mkdir(parents=True, exist_ok=True)
            (DNSMASQ_DIR / "pentecost-captive.conf").write_text(CAPTIVE_CONF)
            log.append("captive portal DNS set")
        except OSError as exc:
            log.append(f"captive portal not set: {exc}")
    for i, cmd in enumerate(hotspot_commands(ssid, password, ifname)):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 and i > 0:
            log.append(f"failed: {' '.join(cmd[:3])}: {r.stderr.strip()}")
            break
        log.append(f"ok: {' '.join(cmd[:3])}")
    return log


def stop_hotspot() -> None:
    subprocess.run(["nmcli", "connection", "down", "pentecost-hotspot"], capture_output=True)
