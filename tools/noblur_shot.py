# -*- coding: utf-8 -*-
"""블러를 끈 상태(구형·버그 기기 흉내) 스크린샷 — 카드가 그대로 읽히는지 눈으로 본다."""
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="gt-nobf-")
os.environ["DATA_DIR"] = TMP
os.environ.setdefault("ADMIN_TOKEN", "x")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as gt  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "artifacts", "gt-intro-donate-bold")
NOBF = ".guide-card{-webkit-backdrop-filter:none !important;backdrop-filter:none !important;}"
PORT = 5140
srv = make_server("127.0.0.1", PORT, gt.app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.5)

with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in ((390, 844), (375, 667)):
        ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                            is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.goto("http://127.0.0.1:%d/" % PORT, wait_until="load")
        pg.wait_for_timeout(1500)
        pg.screenshot(path=os.path.join(ART, "fallback-blur-%dx%d.png" % (w, h)))
        pg.add_style_tag(content=NOBF)
        pg.wait_for_timeout(300)
        pg.screenshot(path=os.path.join(ART, "fallback-noblur-%dx%d.png" % (w, h)))
        print("shot", w, h)
        ctx.close()
    b.close()
srv.shutdown()
print("done")
