"""Known HDMI capture devices, so Setup can name them and say what each needs.

Elgato's own Windows driver page (help.elgato.com article 360027961152, read 2026-12-02) lists these as
"UVC Device", meaning plug-and-play with Windows' built-in drivers; their HDMI audio then shows up as a
normal audio input and needs no SDK:
    Cam Link 4K, Cam Link, Game Capture HD60 X, HD60 S+, 4K X, 4K S, Neo
and these as needing Elgato's driver download on Windows:
    Game Capture HD, HD60, HD60 S, 4K60 S+, and the internal cards (Cam Link Pro, 4K Pro, 4K60 Pro, HD60 Pro)
Linux support for each model was not confirmed from a primary source; UVC devices are expected to
work through the standard kernel drivers, and the installer's check tells you on the spot.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class CaptureModel:
    vendor: str
    model: str
    pattern: str
    uvc: bool
    note: str = ""


ELGATO = [
    CaptureModel("Elgato", "Cam Link 4K", r"cam\s*link\s*4k", True),
    CaptureModel("Elgato", "Cam Link Pro", r"cam\s*link\s*pro", False, "PCIe card: needs Elgato's driver on Windows."),
    CaptureModel("Elgato", "Cam Link", r"cam\s*link", True),
    CaptureModel("Elgato", "Game Capture HD60 X", r"hd\s*60\s*x", True),
    CaptureModel("Elgato", "Game Capture HD60 S+", r"hd\s*60\s*s\s*\+|hd60\s*s\s*plus", True),
    CaptureModel("Elgato", "Game Capture HD60 S", r"hd\s*60\s*s\b", False, "Needs Elgato's driver on Windows."),
    CaptureModel("Elgato", "Game Capture 4K60 S+", r"4k\s*60\s*s\s*\+", False, "Needs Elgato's driver on Windows."),
    CaptureModel("Elgato", "Game Capture 4K X", r"4k\s*x\b", True),
    CaptureModel("Elgato", "Game Capture 4K S", r"4k\s*s\b", True),
    CaptureModel("Elgato", "Game Capture Neo", r"\bneo\b", True),
    CaptureModel("Elgato", "4K60 Pro / 4K Pro / HD60 Pro", r"(4k\s*60|4k|hd\s*60)\s*pro", False,
                 "PCIe card: needs Elgato's driver on Windows."),
]
# Cameras that stream over USB-C in "webcam" mode (USB Video/Audio Class) show up as an ordinary
# audio input, no capture card needed. Whether a given camera sends audio over USB depends on the
# model and firmware; the box simply lists whatever input the camera presents.
USB_CAMERA = re.compile(r"nikon|\bred\b|komodo|raptor|\bz\s?\d|canon|sony|lumix|blackmagic|webcam", re.I)
GENERIC_HDMI = re.compile(r"capture|hdmi|uvc|usb video|ms2109|macrosilicon|avermedia|magewell", re.I)


def identify(name: str) -> Optional[CaptureModel]:
    n = name.lower()
    if "elgato" in n or "cam link" in n or "game capture" in n:
        for m in ELGATO:
            if re.search(m.pattern, n):
                return m
        return CaptureModel("Elgato", "capture device", "", True)
    if USB_CAMERA.search(name):
        return CaptureModel("", "USB camera", "", True, "camera")
    if GENERIC_HDMI.search(name):
        return CaptureModel("", "HDMI capture device", "", True)
    return None


def advice(name: str) -> str:
    m = identify(name)
    if not m:
        return ""
    if m.note == "camera":
        return (f"{name}: a camera sending audio straight over USB. Pick it, set channel to -1, and press Test "
                "input. If the meter stays silent, the camera is not sending audio over USB; use its HDMI out "
                "through a capture device, or the soundboard.")
    if m.uvc:
        return (f"{m.vendor + ' ' if m.vendor else ''}{m.model}: plug-and-play, no driver needed. "
                "Set channel to -1 to mix both HDMI audio channels.")
    return f"{m.vendor} {m.model}: {m.note} Install Elgato's capture utility once, then pick it here."
