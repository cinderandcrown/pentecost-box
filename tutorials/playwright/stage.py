"""Helpers to drive the real console and listener pages inside the tutorial stage page."""
import time
from common import Take, click


class Stage:
    def __init__(self, take: Take, base: str, layout: str):
        self.take, self.base = take, base
        self.page = take.page
        self.page.goto(f"{base}/tutorial/stage?layout={layout}")
        self.page.wait_for_load_state()
        time.sleep(1.5)

    def frame(self, fid):
        for _ in range(40):
            el = self.page.query_selector(f"#{fid}")
            fr = el.content_frame() if el else None
            if fr:
                return fr
            time.sleep(0.25)
        raise RuntimeError(f"frame {fid} not found")


def frame_click(page, fr, selector, pause=0.6):
    """Click inside an iframe, moving the visible pointer to the right spot on the stage."""
    loc = fr.locator(selector).first
    loc.scroll_into_view_if_needed()
    box = loc.bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=25)
        time.sleep(0.35)
    loc.click()
    time.sleep(pause)


def frame_type(page, fr, selector, text, delay=110):
    loc = fr.locator(selector).first
    box = loc.bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=20)
    loc.click()
    loc.press_sequentially(text, delay=delay)
