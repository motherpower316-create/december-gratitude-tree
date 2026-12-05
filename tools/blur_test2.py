# -*- coding: utf-8 -*-
"""카드 안 글자를 모두 감춘 채로(유리만) 카드 뒤 선명도를 재서 backdrop-filter 가 실제로 먹는지 확인."""
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="gt-blur2-")
os.environ["DATA_DIR"] = TMP
os.environ.setdefault("ADMIN_TOKEN", "x")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as gt  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from PIL import Image  # noqa: E402

ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "artifacts", "gt-intro-donate-bold")
PORT = 5120
srv = make_server("127.0.0.1", PORT, gt.app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.4)

VARIANTS = [
    ("asis", ""),
    ("noanim", ".intro.guide-on .guide-wrap{animation:none !important;}"),
    ("nobf", ".guide-card{backdrop-filter:none !important;-webkit-backdrop-filter:none !important;}"),
    ("noanim_nobf", ".intro.guide-on .guide-wrap{animation:none !important;}"
                    ".guide-card{backdrop-filter:none !important;-webkit-backdrop-filter:none !important;}"),
]
HIDE = ".guide-card .guide-body{visibility:hidden !important;} .guide-bow{visibility:hidden !important;}"


def energy(path, box, step=3):
    im = Image.open(path).convert("L").crop(box)
    w, h = im.size
    px = im.load()
    t = n = 0
    for y in range(1, h - 1, step):
        for x in range(1, w - 1, step):
            t += abs(px[x, y] - px[x + 1, y]) + abs(px[x, y] - px[x, y + 1])
            n += 1
    return round(t / max(n, 1), 2)


with sync_playwright() as p:
    b = p.chromium.launch()
    for name, css in VARIANTS:
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        pg = ctx.new_page()
        pg.goto("http://127.0.0.1:%d/" % PORT, wait_until="load")
        pg.wait_for_timeout(1600)
        if css:
            pg.add_style_tag(content=css)
        pg.add_style_tag(content=HIDE)
        pg.wait_for_timeout(300)
        path = os.path.join(ART, "glass-%s.png" % name)
        pg.screenshot(path=path)
        # 카드 안쪽 가운데(글자 없는) 영역 — 2x 픽셀 기준
        print("%-12s card-area=%s" % (name, energy(path, (200, 700, 600, 1300))))
        ctx.close()
    b.close()
srv.shutdown()
