"""Make a contact sheet (one PNG) from a finished tutorial MP4, to check captions and layout by eye.
  python tutorials/playwright/contact_sheet.py docs/tutorials/media/03-listener-phone.mp4 out.png [frames=12]
"""
import subprocess, sys, tempfile
from pathlib import Path
from PIL import Image


def main():
    src, out = sys.argv[1], sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src]))
    tmp = Path(tempfile.mkdtemp())
    ims = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        f = tmp / f"{i}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=960:-1", str(f)], check=True)
        ims.append(Image.open(f))
    cols = 3; rows = (n + cols - 1) // cols
    w, h = ims[0].size
    sheet = Image.new("RGB", (w * cols, h * rows), "black")
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * w, (i // cols) * h))
    sheet.save(out)
    print(f"{src}: {dur:.1f}s -> {out}")


if __name__ == "__main__":
    main()
