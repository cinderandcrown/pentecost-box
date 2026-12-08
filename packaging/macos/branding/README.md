# Pentecost Box branding — Fire from Heaven

The macOS app icon is the chosen mark: tongues of fire falling from a burst
of heavenly light into one bright flame, gold on charcoal.

## Art credit

The 1024×1024 source, [`source/fire-from-heaven-1024.jpg`](source/fire-from-heaven-1024.jpg),
is **AI-generated**. It was generated for Cinder and Crown. It is original and uses
no third-party assets. (Ownership under any particular generator's terms is not
asserted here.)

SHA-256 of the source JPEG (unchanged from the file that was approved):

```
2da3123e4d6a973a66e77684a7cd3c2495718f3fecbccc94a75e8f49f2adc505
```

Do not edit that JPEG. To rebuild the icon set, menu-bar PNGs, `.icns`, and this
folder's preview, run:

```bash
python3 packaging/macos/branding/build_icons.py
```

Needs Pillow and `rsvg-convert` (the `librsvg2-bin` package on Debian/Ubuntu). The
script never writes over the source JPEG.

## App icon

The art is masked — not redrawn — into the macOS 11+ icon grid:

- 1024×1024 canvas, transparent outside the shape
- 824×824 body, centered (100 px margin on each side)
- Rounded rectangle, corner radius 185.4
- A soft drop shadow (offset 14 px down, blur 16, 40% black) so the dark icon lifts
  off a light desktop
- Built at 4× and scaled down with Lanczos so the corners stay clean

The 1024 master is [`icon-1024.png`](icon-1024.png). The Xcode asset catalog lives at
[`../PentecostBox/Assets.xcassets/AppIcon.appiconset`](../PentecostBox/Assets.xcassets/AppIcon.appiconset)
(16, 32, 128, 256 and 512 points, at @1x and @2x). A fallback
[`../PentecostBox/AppIcon.icns`](../PentecostBox/AppIcon.icns) is also built, for
bundles assembled without the asset-catalog compile step. `Info.plist` sets both
`CFBundleIconName` and `CFBundleIconFile` to `AppIcon`.

## Menu-bar icon

A hand-drawn monochrome template (black on transparent) of the same motif: one
flame with three small falling tongues above it. The vector source is
[`menubar/MenuBarFlame.svg`](menubar/MenuBarFlame.svg); a PDF copy is
[`menubar/MenuBarFlame.pdf`](menubar/MenuBarFlame.pdf).

The catalog imageset
[`../PentecostBox/Assets.xcassets/MenuBarFlame.imageset`](../PentecostBox/Assets.xcassets/MenuBarFlame.imageset)
ships 18×18 (@1x) and 36×36 (@2x) PNGs with `template-rendering-intent` set to
`template`. The menu-bar extra uses `Image("MenuBarFlame")` with
`.renderingMode(.template)`. On a healthy server the glyph stays system black or
white; it dims while starting or stopped, and tints flame-orange if the server
fails.

The shape was checked at 16, 18 and 36 px on a Linux machine (composited on light
and dark). It has not been seen in a real macOS menu bar.

## Brand colors

Sampled from the source art. The brief's target hex is noted where it differs.

| Name | Hex | Where it was sampled | Brief target |
|---|---|---|---|
| Charcoal | `#242424` | Most common background pixel | `#1F1F1F` |
| Gold | `#F7B82D` | Mid-body of the main flame | `#F5B53B` |
| Flame orange | `#E68A33` | A falling tongue / outer flame | `#E8892B` |
| White-hot | `#FFFBD6` | Heavenly light burst, top center | `#FFF4D6` |

The same values live in:

- `PentecostBox/Sources/BrandColors.swift` (`PBoxColor` / `PBoxColor.ns`)
- `PentecostBox/Assets.xcassets/{Charcoal,Gold,FlameOrange,WhiteHot}.colorset`

They are used in the existing menu (status text color, menu-bar tint on failure)
and in the standard macOS About panel, not in a redesigned UI.

## Preview

[`preview.png`](preview.png) shows the icon at 1024, 256, 64, 32 and 16, the
menu-bar glyph on light and dark bars, and the four color swatches.

## What has not been tested

No Mac, no Xcode. The catalog, the `.icns` in Finder and the Dock, template
rendering in the menu bar, the About panel, and status tints are untested on
real hardware.
