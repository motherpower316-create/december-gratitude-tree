# -*- coding: utf-8 -*-
"""블러가 살아 있을 때 / 꺼졌을 때(구형·버그 기기 흉내) 두 장씩 찍어 읽히는지 본다.

컨테이너 메모리가 빠듯해 페이지 하나를 새로고침하며 찍는다(크래시 대비 재시도 포함).
"""
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="gt-fb-")
os.environ["DATA_DIR"] = TMP
os.environ.setdefault("ADMIN_TOKEN", "x")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as gt  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "artifacts", "gt-intro-donate-bold")
NOBF = ".guide-card{-webkit-backdrop-filter:none !important;backdrop-filter:none !important;}"
PORT = 5122
srv = make_server("127.0.0.1", PORT, gt.app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.4)


def shoot(browser, w, h, tag, css):
    for attempt in range(3):
        try:
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True)
            pg = ctx.new_page()
            pg.goto("http://127.0.0.1:%d/" % PORT, wait_until="load")
            pg.wait_for_timeout(1500)
            if css:
                pg.add_style_tag(content=css)
                pg.wait_for_timeout(250)
            pg.screenshot(path=os.path.join(ART, "fallback-%s-%dx%d.png" % (tag, w, h)))
            ctx.close()
            print("shot", tag, w, h)
            return True
        except Exception as e:
            print("retry", tag, w, h, type(e).__name__, str(e)[:80])
            time.sleep(1)
    return False


with sync_playwright() as p:
    for _ in range(3):
        try:
            b = p.chromium.launch()
            break
        except Exception:
            time.sleep(2)
    okc = 0
    for w, h in ((390, 844), (375, 667), (360, 740)):
        for tag, css in (("blur", ""), ("noblur", NOBF)):
            okc += 1 if shoot(b, w, h, tag, css) else 0
    b.close()
srv.shutdown()
print("done", okc)
