# -*- coding: utf-8 -*-
"""문 열기 전 안내 카드 측정 — 넘침·글씨 크기·콘솔 오류·스크린샷.

    python3 tools/measure_intro.py <tag> [viewport...]

예: python3 tools/measure_intro.py before 390x844 375x667 360x740
결과: artifacts/gt-intro-donate-bold/<tag>-<w>x<h>.png, <tag>-report.json
"""
import json
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="gt-measure-")
os.environ["DATA_DIR"] = TMP
os.environ.setdefault("ADMIN_TOKEN", "measure-token")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as gt  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 5117
ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "artifacts", "gt-intro-donate-bold")
os.makedirs(ART, exist_ok=True)

tag = sys.argv[1] if len(sys.argv) > 1 else "run"
sizes = []
for a in sys.argv[2:]:
    w, h = a.lower().split("x")
    sizes.append((int(w), int(h)))
if not sizes:
    sizes = [(390, 844), (375, 667), (360, 740)]

srv = make_server("127.0.0.1", PORT, gt.app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.5)


def probe(page):
    return page.evaluate("""() => {
      const q = s => document.querySelector(s);
      const card = q('.guide-card'), body = q('.guide-body'), txt = q('.gd-txt'),
            don = q('.guide-donate'), wrap = q('.guide-wrap'), guide = q('.intro-guide');
      const r = e => { const b = e.getBoundingClientRect();
        return {top:+b.top.toFixed(1),bottom:+b.bottom.toFixed(1),left:+b.left.toFixed(1),
                right:+b.right.toFixed(1),w:+b.width.toFixed(1),h:+b.height.toFixed(1)}; };
      const cs = e => getComputedStyle(e);
      const tcs = txt ? cs(txt) : null;
      const doncs = don ? cs(don) : null;
      const b = body, c = card;
      return {
        viewport: {w: innerWidth, h: innerHeight},
        card: r(c), cardMaxH: cs(c).maxHeight, cardPadTop: cs(c).paddingTop,
        body: {box: r(b), scrollH: b.scrollHeight, clientH: b.clientHeight,
               overflow: b.scrollHeight - b.clientHeight},
        guide: r(guide),
        cardBottomOverflow: +(c.getBoundingClientRect().bottom - innerHeight).toFixed(1),
        guideBottomOverflow: +(guide.getBoundingClientRect().bottom - innerHeight).toFixed(1),
        doc: {scrollH: document.documentElement.scrollHeight,
              clientH: document.documentElement.clientHeight,
              bodyScrollH: document.body.scrollHeight},
        gdTxt: tcs ? {fontSize: tcs.fontSize, lineHeight: tcs.lineHeight, color: tcs.color,
                      letterSpacing: tcs.letterSpacing} : null,
        gdBold: q('.gd-txt b') ? {color: cs(q('.gd-txt b')).color,
                                  fontWeight: cs(q('.gd-txt b')).fontWeight,
                                  fontSize: cs(q('.gd-txt b')).fontSize} : null,
        donate: don ? Object.assign(r(don), {bg: doncs.backgroundImage,
                 border: doncs.borderTopColor, radius: doncs.borderTopLeftRadius}) : null,
        steps: Array.from(document.querySelectorAll('.guide-steps li')).map(li => r(li)),
        wrapStyle: wrap ? {animation: cs(wrap).animationName, transform: cs(wrap).transform,
                           willChange: cs(wrap).willChange} : null,
        cardBackdrop: cs(c).backdropFilter || cs(c).webkitBackdropFilter,
        cardBgLayer: cs(c).backgroundImage,
        name: q('#guideName') ? r(q('#guideName')) : null,
        cta: q('#guideCta') ? r(q('#guideCta')) : null,
        title: q('.guide-title') ? r(q('.guide-title')) : null,
        stepsBox: q('.guide-steps') ? r(q('.guide-steps')) : null
      };
    }""")


report = {}
with sync_playwright() as p:
    browser = p.chromium.launch(args=["--force-color-profile=srgb"])
    for (w, h) in sizes:
        ctx = browser.new_context(viewport={"width": w, "height": h},
                                  device_scale_factor=2, is_mobile=True, has_touch=True,
                                  user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                                              "Mobile/15E148 Safari/604.1"))
        page = ctx.new_page()
        msgs, errs = [], []
        page.on("console", lambda m: msgs.append({"type": m.type, "text": m.text[:400]}))
        page.on("pageerror", lambda e: errs.append(str(e)[:400]))
        page.goto("http://127.0.0.1:%d/" % PORT, wait_until="load")
        page.wait_for_timeout(1600)  # 카드 등장 애니메이션(.78s) 뒤
        first = probe(page)
        page.screenshot(path=os.path.join(ART, "%s-%dx%d.png" % (tag, w, h)))
        # 애니메이션 뒤 상태를 한 번 더 (transform 확정 여부)
        page.wait_for_timeout(600)
        after = probe(page)
        # 스크롤해도 넘치는지: guide-body 안 스크롤 필요 여부
        report["%dx%d" % (w, h)] = {
            "first": first, "after": after,
            "console": msgs, "pageerrors": errs,
            "consoleErrors": [m for m in msgs if m["type"] == "error"],
        }
        print("[%dx%d] card h=%.1f body scroll=%d client=%d overflow=%d cardBottomOverflow=%.1f gd=%.2fpx %s afterTransform=%s"
              % (w, h, first["card"]["h"], first["body"]["scrollH"], first["body"]["clientH"],
                 first["body"]["overflow"], first["cardBottomOverflow"],
                 float(first["gdTxt"]["fontSize"].replace("px", "")), first["gdTxt"]["color"],
                 after["wrapStyle"]["transform"]))
        print("        console errors:", [m["text"] for m in msgs if m["type"] == "error"], errs)
        ctx.close()
    browser.close()

srv.shutdown()
with open(os.path.join(ART, "%s-report.json" % tag), "w") as f:
    json.dump(report, f, ensure_ascii=False, indent=2)
print("saved", os.path.join(ART, "%s-report.json" % tag))
