"""Record the church tutorials with Playwright.

  python tutorials/playwright/record.py                 # all tutorials
  python tutorials/playwright/record.py 03-listener-phone

Output: $TUT_OUT (default tutorials/playwright/output)/raw/<tutorial>/*.webm plus raw/<tutorial>.json (step times),
and step screenshots in $TUT_OUT/shots/<tutorial>/.
"""
import json, shutil, sys, time, traceback

from common import OUT, RAW, SHOTS
from flows import FLOWS


def main():
    ids = sys.argv[1:] or list(FLOWS)
    results = {}
    for tid in ids:
        print(f"== {tid}", flush=True)
        t0 = time.time()
        shutil.rmtree(RAW / tid, ignore_errors=True)
        shutil.rmtree(SHOTS / tid, ignore_errors=True)
        try:
            r = FLOWS[tid]()
            r["ok"] = all(not m["errors"] for m in r["takes"])
            r["seconds"] = round(time.time() - t0, 1)
        except Exception as e:
            traceback.print_exc()
            r = {"id": tid, "ok": False, "error": str(e).splitlines()[0][:300], "takes": []}
        results[tid] = r
        print(f"   {'OK' if r['ok'] else 'FAILED'} in {round(time.time() - t0, 1)} s", flush=True)
    prev = {}
    if (RAW / "record-results.json").exists():
        prev = json.loads((RAW / "record-results.json").read_text())
    prev.update(results)
    (RAW / "record-results.json").write_text(json.dumps(prev, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
