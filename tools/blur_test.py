# -*- coding: utf-8 -*-
"""블러가 왜 안 먹는지 실험 — 같은 페이지에서 조건만 바꿔 카드 뒤 영역의 선명도(엣지 에너지)를 잰다."""
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="gt-blur-")
os.environ["DATA_DIR"] = TMP
os.environ.setdefault("ADMIN_TOKEN", "x")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as gt  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from PIL import Image  # noqa: E402

ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "artifacts", "gt-intro-donate-bold")
PORT = 5118
srv = make_server("127.0.0.1", PORT, gt.app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.4)

VARIANTS = {
    # 이름: (CSS 주입, 애니메이션 끝난 뒤로 기다릴지)
    "A_asis": "",
    "B_noanim": ".intro.guide-on .guide-wrap{animation:none !important;}",
    "C_noanim_transform": ".intro.guide-on .guide-wrap{animation:none !important;transform:none !important;}",
    "D_anim_then_none": (".intro.guide-on .guide-wrap{animation:none !important;transform:none !important;}"
                         ".guide-card{backdrop-filter:none !important;-webkit-backdrop-filter:none !important;}"),
}


def edge_energy(path, box):
    im = Image.open(path).convert("L").crop(box)
    w, h = im.size
    px = im.load()
    tot = 0
    n = 0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            c = px[x, y]
            tot += abs(c - px[x + 1, y]) + abs(c - px[x, y + 1])
            n += 1
    return round(tot / max(n, 1), 2)


with sync_playwright() as p:
    b = p.chromium.launch()
    for name, css in VARIANTS.items():
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.goto("http://127.0.0.1:%d/" % PORT, wait_until="load")
        pg.wait_for_timeout(1500)
        if css:
            pg.add_style_tag(content=css)
            pg.wait_for_timeout(400)
        path = os.path.join(ART, "blurtest-%s.png" % name)
        pg.screenshot(path=path)
        st = pg.evaluate("""() => { const w=document.querySelector('.guide-wrap'), c=document.querySelector('.guide-card');
          return {anim:getComputedStyle(w).animationName, tr:getComputedStyle(w).transform,
                  bf:getComputedStyle(c).backdropFilter}; }""")
        # 카드 안, 문 사진이 비치는 넓은 영역(2x 픽셀)
        e = edge_energy(path, (200, 980, 700, 1180))
        print("%-20s anim=%s tr=%s bf=%s edge=%s" % (name, st["anim"], st["tr"], st["bf"], e))
        ctx.close()
    b.close()
srv.shutdown()
