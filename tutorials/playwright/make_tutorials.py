"""One command: record every church tutorial with Playwright, then build the finished MP4s and the README GIF.

  python tutorials/playwright/make_tutorials.py                 # everything
  python tutorials/playwright/make_tutorials.py 03-listener-phone 04-bilingual-service

Output: docs/tutorials/media/*.mp4, docs/tutorials/media/listener-flow.gif, docs/tutorials/img/<tutorial>/*.jpg
Raw recordings and step screenshots go to $TUT_OUT (default tutorials/playwright/output, git-ignored).
Setup and requirements: tutorials/playwright/README.md
"""
import shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def need(tool):
    if not shutil.which(tool):
        sys.exit(f"'{tool}' was not found on PATH. See tutorials/playwright/README.md.")


def main():
    need("ffmpeg"); need("ffprobe")
    ids = sys.argv[1:]
    r = subprocess.run([sys.executable, str(HERE / "record.py"), *ids], cwd=str(HERE))
    if r.returncode:
        sys.exit("recording failed")
    r = subprocess.run([sys.executable, str(HERE / "postprocess.py"), *ids], cwd=str(HERE))
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
