#!/usr/bin/env python3
"""Build Pentecost Box macOS icons, the menu-bar glyph, and the branding sheet.

Run from anywhere:

    python3 packaging/macos/branding/build_icons.py

This never modifies branding/source/fire-from-heaven-1024.jpg. It masks a copy
of that art into the macOS 824-on-1024 rounded-rect icon grid, writes the
AppIcon.appiconset and a fallback AppIcon.icns, rasterizes the hand-drawn
menu-bar SVG, and composes branding/preview.png.

Needs: Pillow, and rsvg-convert (librsvg) for the SVG → PNG/PDF step.
"""

from __future__ import annotations

import io
import json
import struct
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
MAC_DIR = HERE.parent
SOURCE_JPG = HERE / "source" / "fire-from-heaven-1024.jpg"
ICON_1024_PNG = HERE / "icon-1024.png"
PREVIEW_PNG = HERE / "preview.png"
MENUBAR_SVG = HERE / "menubar" / "MenuBarFlame.svg"
MENUBAR_PDF = HERE / "menubar" / "MenuBarFlame.pdf"

ASSETS = MAC_DIR / "PentecostBox" / "Assets.xcassets"
APPICONSET = ASSETS / "AppIcon.appiconset"
MENUBARSET = ASSETS / "MenuBarFlame.imageset"
ICNS_PATH = MAC_DIR / "PentecostBox" / "AppIcon.icns"

# Apple's macOS 11+ app icon grid (1024 canvas).
CANVAS = 1024
BODY = 824
# 824 × 0.225 ≈ 185.4, the usual corner radius for this grid.
CORNER_RADIUS = 185.4
SUPERSAMPLE = 4

# Subtle drop shadow, in 1024-canvas pixels.
SHADOW_OFFSET = (0, 14)
SHADOW_BLUR = 16
SHADOW_OPACITY = 0.40

# Sampled from the Fire from Heaven art (see branding/README.md).
CHARCOAL = (0x24, 0x24, 0x24)       # #242424
GOLD = (0xF7, 0xB8, 0x2D)           # #F7B82D
FLAME_ORANGE = (0xE6, 0x8A, 0x33)   # #E68A33
WHITE_HOT = (0xFF, 0xFB, 0xD6)      # #FFFBD6

APPICON_SIZES = [
    # (point size, scale, filename)
    (16, 1, "icon_16x16.png"),
    (16, 2, "icon_16x16@2x.png"),
    (32, 1, "icon_32x32.png"),
    (32, 2, "icon_32x32@2x.png"),
    (128, 1, "icon_128x128.png"),
    (128, 2, "icon_128x128@2x.png"),
    (256, 1, "icon_256x256.png"),
    (256, 2, "icon_256x256@2x.png"),
    (512, 1, "icon_512x512.png"),
    (512, 2, "icon_512x512@2x.png"),
]


def die(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def rounded_rect_mask(size: int, radius: float) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    # Pillow treats the lower-right corner as inclusive.
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def mask_macos_icon(art: Image.Image) -> Image.Image:
    """Scale the 1024 art into an 824 body, round-rect mask, shadow, 1024 canvas."""
    ss = SUPERSAMPLE
    canvas_px = CANVAS * ss
    body_px = BODY * ss
    radius_px = CORNER_RADIUS * ss
    margin = (canvas_px - body_px) // 2

    body_rgb = art.convert("RGB").resize((body_px, body_px), Image.Resampling.LANCZOS)
    mask = rounded_rect_mask(body_px, radius_px)
    body = body_rgb.convert("RGBA")
    body.putalpha(mask)

    shadow = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    shadow_alpha = Image.new("L", (canvas_px, canvas_px), 0)
    ox = margin + SHADOW_OFFSET[0] * ss
    oy = margin + SHADOW_OFFSET[1] * ss
    # Apply opacity to the mask before blur so the shadow is a soft black.
    faded = mask.point(lambda a: int(a * SHADOW_OPACITY))
    shadow_alpha.paste(faded, (ox, oy))
    shadow.putalpha(shadow_alpha)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=SHADOW_BLUR * ss))

    canvas = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    canvas = Image.alpha_composite(canvas, shadow)
    layer = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    layer.paste(body, (margin, margin), body)
    canvas = Image.alpha_composite(canvas, layer)
    return canvas.resize((CANVAS, CANVAS), Image.Resampling.LANCZOS)


def save_png(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=True)


def write_appiconset(master: Image.Image) -> None:
    APPICONSET.mkdir(parents=True, exist_ok=True)
    # Clear previous generated PNGs so renamed files cannot linger.
    for old in APPICONSET.glob("*.png"):
        old.unlink()

    images_json = []
    for points, scale, name in APPICON_SIZES:
        px = points * scale
        sized = master.resize((px, px), Image.Resampling.LANCZOS)
        save_png(sized, APPICONSET / name)
        images_json.append(
            {
                "filename": name,
                "idiom": "mac",
                "scale": f"{scale}x",
                "size": f"{points}x{points}",
            }
        )

    contents = {
        "images": images_json,
        "info": {"author": "xcode", "version": 1},
    }
    (APPICONSET / "Contents.json").write_text(
        json.dumps(contents, indent=2) + "\n", encoding="utf-8"
    )


def write_icns(master: Image.Image, path: Path) -> None:
    """Write a modern PNG-in-ICNS file (iconutil-equivalent, works on Linux).

    Includes the 16–1024 PNG icon types used by current macOS, including the
    16-pixel 'icp4' type that Pillow's built-in ICNS writer leaves out.
    """
    # type code -> pixel size
    types = [
        (b"icp4", 16),
        (b"icp5", 32),
        (b"icp6", 64),
        (b"ic07", 128),
        (b"ic08", 256),
        (b"ic09", 512),
        (b"ic10", 1024),
        (b"ic11", 32),    # 16@2x
        (b"ic12", 64),    # 32@2x
        (b"ic13", 256),   # 128@2x
        (b"ic14", 512),   # 256@2x
    ]
    pngs: dict[int, bytes] = {}
    for _code, size in types:
        if size not in pngs:
            buf = io.BytesIO()
            master.resize((size, size), Image.Resampling.LANCZOS).save(buf, "PNG")
            pngs[size] = buf.getvalue()

    header_size = 8
    entries = []
    for code, size in types:
        data = pngs[size]
        entries.append((code, header_size + len(data), data))

    file_length = header_size
    file_length += header_size + header_size * len(entries)  # TOC
    file_length += sum(length for _c, length, _d in entries)

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fp:
        fp.write(b"icns")
        fp.write(struct.pack(">i", file_length))
        fp.write(b"TOC ")
        fp.write(struct.pack(">i", header_size + len(entries) * header_size))
        for code, length, _data in entries:
            fp.write(code)
            fp.write(struct.pack(">i", length))
        for code, length, data in entries:
            fp.write(code)
            fp.write(struct.pack(">i", length))
            fp.write(data)


def rsvg_convert(svg: Path, dest: Path, *, width: int | None = None, fmt: str = "png") -> None:
    cmd = ["rsvg-convert", "-f", fmt]
    if width is not None:
        cmd += ["-w", str(width), "-h", str(width)]
    cmd += [str(svg), "-o", str(dest)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError:
        die("rsvg-convert not found (install librsvg2-bin)")
    except subprocess.CalledProcessError as exc:
        die(f"rsvg-convert failed: {exc.stderr or exc.stdout or exc}")


def write_menubar_imageset() -> None:
    MENUBARSET.mkdir(parents=True, exist_ok=True)
    for old in MENUBARSET.glob("*"):
        if old.name != "Contents.json":
            old.unlink()

    png_1x = MENUBARSET / "MenuBarFlame.png"
    png_2x = MENUBARSET / "MenuBarFlame@2x.png"
    rsvg_convert(MENUBAR_SVG, png_1x, width=18, fmt="png")
    rsvg_convert(MENUBAR_SVG, png_2x, width=36, fmt="png")
    MENUBAR_PDF.parent.mkdir(parents=True, exist_ok=True)
    rsvg_convert(MENUBAR_SVG, MENUBAR_PDF, fmt="pdf")

    contents = {
        "images": [
            {"filename": "MenuBarFlame.png", "idiom": "mac", "scale": "1x"},
            {"filename": "MenuBarFlame@2x.png", "idiom": "mac", "scale": "2x"},
        ],
        "info": {"author": "xcode", "version": 1},
        "properties": {"template-rendering-intent": "template"},
    }
    (MENUBARSET / "Contents.json").write_text(
        json.dumps(contents, indent=2) + "\n", encoding="utf-8"
    )


def write_assets_catalog() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "Contents.json").write_text(
        json.dumps({"info": {"author": "xcode", "version": 1}}, indent=2) + "\n",
        encoding="utf-8",
    )

    colors = {
        "Charcoal": CHARCOAL,
        "Gold": GOLD,
        "FlameOrange": FLAME_ORANGE,
        "WhiteHot": WHITE_HOT,
    }
    for name, rgb in colors.items():
        folder = ASSETS / f"{name}.colorset"
        folder.mkdir(parents=True, exist_ok=True)
        components = {
            "red": f"{rgb[0] / 255:.10f}".rstrip("0").rstrip(".") ,
            "green": f"{rgb[1] / 255:.10f}".rstrip("0").rstrip("."),
            "blue": f"{rgb[2] / 255:.10f}".rstrip("0").rstrip("."),
            "alpha": "1.000",
        }
        payload = {
            "colors": [
                {
                    "color": {"color-space": "srgb", "components": components},
                    "idiom": "universal",
                }
            ],
            "info": {"author": "xcode", "version": 1},
        }
        (folder / "Contents.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _checkerboard(size: tuple[int, int], cell: int = 16) -> Image.Image:
    w, h = size
    img = Image.new("RGB", (w, h), (240, 240, 240))
    draw = ImageDraw.Draw(img)
    alt = (208, 208, 208)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if ((x // cell) + (y // cell)) % 2 == 0:
                draw.rectangle((x, y, x + cell - 1, y + cell - 1), fill=alt)
    return img


def _glyph_on(path: Path, bg: tuple[int, int, int], fg: tuple[int, int, int],
              box: int, glyph_size: int) -> Image.Image:
    """Place the menu-bar glyph (black+alpha) tinted to fg, centered in box."""
    src = Image.open(path).convert("RGBA")
    if src.size != (glyph_size, glyph_size):
        src = src.resize((glyph_size, glyph_size), Image.Resampling.LANCZOS)
    tinted = Image.new("RGBA", src.size, fg + (0,))
    tinted.putalpha(src.split()[-1])
    canvas = Image.new("RGBA", (box, box), bg + (255,))
    x = (box - glyph_size) // 2
    y = (box - glyph_size) // 2
    canvas.alpha_composite(tinted, (x, y))
    return canvas.convert("RGB")


def write_preview(master: Image.Image) -> None:
    width = 1280
    margin = 56
    bg = (248, 247, 243)
    ink = CHARCOAL
    muted = (90, 90, 90)

    title_font = _font(36, bold=True)
    sub_font = _font(18, bold=False)
    label_font = _font(13, bold=True)
    body_font = _font(13, bold=False)
    small_font = _font(11, bold=False)

    # Measure a tall canvas, then crop to content at the end.
    canvas = Image.new("RGB", (width, 2600), bg)
    draw = ImageDraw.Draw(canvas)
    x0 = margin
    y = 48

    draw.text((x0, y), "Pentecost Box", font=title_font, fill=ink)
    y += 48
    draw.text(
        (x0, y),
        "Fire from Heaven  ·  macOS branding",
        font=sub_font,
        fill=GOLD,
    )
    y += 44

    # --- 1024 icon on a checkerboard so the transparent margin and shadow show.
    draw.text((x0, y), "App icon  ·  1024 × 1024  (824 body, radius 185.4, centered)",
              font=label_font, fill=muted)
    y += 26
    board = _checkerboard((1024 + 24, 1024 + 24), cell=24)
    board_x = (width - board.width) // 2
    canvas.paste(board, (board_x, y))
    # Paste the icon (RGBA) onto the checkerboard with a 12 px inset.
    icon = master.convert("RGBA")
    layer = Image.new("RGBA", board.size, (0, 0, 0, 0))
    layer.paste(icon, (12, 12), icon)
    canvas.paste(Image.alpha_composite(board.convert("RGBA"), layer).convert("RGB"), (board_x, y))
    y += board.height + 36

    # --- Smaller sizes
    draw.text((x0, y), "Dock and Finder sizes  ·  256, 64, 32, 16", font=label_font, fill=muted)
    y += 26
    sizes = [256, 64, 32, 16]
    gap = 36
    tiles = []
    for size in sizes:
        pad = 12 if size >= 64 else 8
        tile = _checkerboard((size + pad * 2, size + pad * 2), cell=8 if size > 32 else 4)
        sized = master.resize((size, size), Image.Resampling.LANCZOS)
        layer = Image.new("RGBA", tile.size, (0, 0, 0, 0))
        layer.paste(sized, (pad, pad), sized)
        tile = Image.alpha_composite(tile.convert("RGBA"), layer).convert("RGB")
        tiles.append((size, tile))
    row_icon_h = max(t.height for _s, t in tiles)
    cursor = x0
    for size, tile in tiles:
        canvas.paste(tile, (cursor, y + (row_icon_h - tile.height)))
        label = f"{size} px"
        tw = draw.textlength(label, font=small_font)
        draw.text(
            (cursor + (tile.width - tw) / 2, y + row_icon_h + 8),
            label,
            font=small_font,
            fill=muted,
        )
        cursor += tile.width + gap
    y += row_icon_h + 36

    # --- Menu-bar glyph on light and dark bars
    draw.text(
        (x0, y),
        "Menu-bar template  ·  18 pt glyph on a light bar and a dark bar",
        font=label_font,
        fill=muted,
    )
    y += 26
    bar_w = width - 2 * margin
    bar_h = 36
    glyph_2x = MENUBARSET / "MenuBarFlame@2x.png"
    glyph_1x = MENUBARSET / "MenuBarFlame.png"

    def paste_glyph(bar: Image.Image, glyph_path: Path, fg: tuple[int, int, int], x: int) -> None:
        g = Image.open(glyph_path).convert("RGBA")
        tinted = Image.new("RGBA", g.size, fg + (0,))
        tinted.putalpha(g.split()[-1])
        y_g = (bar.height - g.height) // 2
        bar.alpha_composite(tinted, (x, y_g))

    def menu_bar(bg_color: tuple[int, int, int], fg: tuple[int, int, int], caption: str, y_pos: int) -> int:
        # 28 px bar: @1x 18 pt icon on the left, @2x 18 pt (36 px) would be a
        # retina menu bar, so a second 44 px-tall strip is drawn for @2x below
        # this helper — here we show the 18 px icon in a typical 28 px bar.
        bar = Image.new("RGBA", (bar_w, 28), bg_color + (255,))
        paste_glyph(bar, glyph_1x, fg, 20)
        d = ImageDraw.Draw(bar)
        d.text((20 + 18 + 12, 6), caption + "   ·   18 pt @1x", font=small_font, fill=fg)
        canvas.paste(bar.convert("RGB"), (x0, y_pos))
        return y_pos + 28

    def menu_bar_retina(bg_color: tuple[int, int, int], fg: tuple[int, int, int], caption: str, y_pos: int) -> int:
        # 44 px bar holds the 36 px (@2x) glyph, as on a retina menu bar at 18 pt.
        bar = Image.new("RGBA", (bar_w, 44), bg_color + (255,))
        paste_glyph(bar, glyph_2x, fg, 20)
        d = ImageDraw.Draw(bar)
        d.text((20 + 36 + 12, 12), caption + "   ·   18 pt @2x", font=small_font, fill=fg)
        canvas.paste(bar.convert("RGB"), (x0, y_pos))
        return y_pos + 44

    y = menu_bar((236, 236, 236), (0, 0, 0), "Light menu bar", y) + 8
    y = menu_bar_retina((236, 236, 236), (0, 0, 0), "Light menu bar", y) + 14
    y = menu_bar((30, 30, 30), (255, 255, 255), "Dark menu bar", y) + 8
    y = menu_bar_retina((30, 30, 30), (255, 255, 255), "Dark menu bar", y) + 36

    # --- Color swatches
    draw = ImageDraw.Draw(canvas)
    draw.text((x0, y), "Brand colors  ·  sampled from the art", font=label_font, fill=muted)
    y += 26
    swatches = [
        ("Charcoal", "#242424", CHARCOAL, (255, 255, 255)),
        ("Gold", "#F7B82D", GOLD, CHARCOAL),
        ("Flame orange", "#E68A33", FLAME_ORANGE, (255, 255, 255)),
        ("White-hot", "#FFFBD6", WHITE_HOT, CHARCOAL),
    ]
    sw_w = (width - 2 * margin - 3 * 20) // 4
    sw_h = 92
    for i, (name, hexcode, fill, text_color) in enumerate(swatches):
        sx = x0 + i * (sw_w + 20)
        draw.rounded_rectangle((sx, y, sx + sw_w, y + sw_h), radius=12, fill=fill)
        draw.text((sx + 16, y + 22), name, font=label_font, fill=text_color)
        draw.text((sx + 16, y + 48), hexcode, font=body_font, fill=text_color)
    y += sw_h + 40

    # --- Notes
    notes = [
        "The 1024×1024 source art (branding/source/fire-from-heaven-1024.jpg) is AI-generated.",
        "It was generated for Cinder and Crown. It is original and uses no third-party assets.",
        "The icon is a Pillow mask of that art (not a regeneration). The menu-bar glyph is a hand-drawn SVG.",
        "Nothing here has been opened in Xcode or viewed in the macOS menu bar or Dock.",
    ]
    for line in notes:
        draw.text((x0, y), line, font=body_font, fill=muted)
        y += 20

    y += 24
    # Crop to content with bottom margin
    cropped = canvas.crop((0, 0, width, y + margin))
    save_png(cropped, PREVIEW_PNG)
    print(f"preview {cropped.size[0]}×{cropped.size[1]} → {PREVIEW_PNG}")


def main() -> None:
    if not SOURCE_JPG.is_file():
        die(f"missing source art: {SOURCE_JPG}")
    if not MENUBAR_SVG.is_file():
        die(f"missing menu-bar SVG: {MENUBAR_SVG}")

    art = Image.open(SOURCE_JPG)
    if art.size != (1024, 1024):
        die(f"source art must be 1024×1024, got {art.size}")

    print("masking macOS icon…")
    master = mask_macos_icon(art)
    save_png(master, ICON_1024_PNG)
    print(f"  {ICON_1024_PNG}")

    write_appiconset(master)
    print(f"  {APPICONSET} ({len(APPICON_SIZES)} PNGs)")

    write_icns(master, ICNS_PATH)
    print(f"  {ICNS_PATH} ({ICNS_PATH.stat().st_size} bytes)")

    write_menubar_imageset()
    print(f"  {MENUBARSET}")
    print(f"  {MENUBAR_PDF}")

    write_assets_catalog()
    print(f"  {ASSETS}")

    print("composing preview…")
    write_preview(master)
    print("done")


if __name__ == "__main__":
    main()
