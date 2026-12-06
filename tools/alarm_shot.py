# -*- coding: utf-8 -*-
"""알림 바 미리보기 — 로컬 임시 DB 에 방 하나를 만들고 폰 화면(390×844)으로 찍는다.

    cd work/gt-web-edit && python3 tools/alarm_shot.py [outdir] [--inapp]

라이브 데이터는 건드리지 않는다(임시 DATA_DIR). 인앱(인스타·카톡) UA 는 --inapp.
"""
import json
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="gt-alarm-")
os.environ["DATA_DIR"] = TMP
os.environ.setdefault("ADMIN_TOKEN", "x")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as gt  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

PORT = 5131
OUT = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "artifacts/gt-alarm-bar"
INAPP = "--inapp" in sys.argv
NOBAR = "--nobar" in sys.argv
os.makedirs(OUT, exist_ok=True)

DAY = 86400000
now = int(time.time() * 1000)


def entry(oid, text, days_ago, x, y):
    t = now - days_ago * DAY
    return {"id": oid, "slot": 0, "orn": "04", "x": x, "y": y, "d": 0.5,
            "createdAt": t, "texts": [{"id": oid + "-l", "text": text, "createdAt": t}]}


H = {"X-Web-User": "u_alarm", "X-Group-Id": "g_alarm", "Content-Type": "application/json"}
c = gt.app.test_client()
c.post("/api/entries", data=json.dumps({
    "title": "하준맘",
    "entries": [
        entry("a1", "하준이가 오늘 처음으로 혼자 신발을 신었어요", 6, 46, 42),
        entry("a2", "남편이 새벽에 몰래 커피를 내려 줬어요", 5, 54, 49),
        entry("a3", "오늘 회의가 일찍 끝나서 하준이랑 오래 놀았어요", 4, 50, 33),
        entry("a4", "엄마가 보내 준 김치가 정말 맛있었어요", 3, 44, 55),
        entry("a5", "창밖에 눈이 와서 한참을 바라봤어요", 2, 56, 38),
    ],
}), headers=H)

srv = make_server("127.0.0.1", PORT, gt.app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.4)

URL = "http://127.0.0.1:%d/?group=g_alarm&me=u_alarm" % PORT
UA_IN = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
         "(KHTML, like Gecko) Mobile/15E148 Instagram 320.0.0.0")
UA_SAFARI = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                        is_mobile=True, has_touch=True,
                        user_agent=UA_IN if INAPP else UA_SAFARI)
    if NOBAR:
        ctx.add_init_script("try{localStorage.setItem('gt_home_off','1')}catch(e){}")
    pg = ctx.new_page()
    pg.goto(URL, wait_until="networkidle")
    time.sleep(1.2)
    # 문 열기 — 안내 카드가 있으면 이름을 넣고 CTA, 없으면 문을 누른다(여러 번 시도).
    for i in range(6):
        try:
            if pg.evaluate("() => {var g=document.querySelector('#introGuide'); return !!g && g.getAttribute('aria-hidden') === 'false';}"):
                pg.fill("#introNameInput", "하준맘")
                pg.click("#guideCta")
            else:
                pg.mouse.click(120, 660)
        except Exception as e:
            print("enter try", i, e)
        time.sleep(2.0)
        if pg.evaluate("() => document.body.classList.contains('entered')"):
            break
    time.sleep(2.0)
    tag = "inapp" if INAPP else ("nobar" if NOBAR else "normal")
    pg.screenshot(path=os.path.join(OUT, tag + ".png"))
    # 알림 버튼 위치·크기·겹침 확인
    box = pg.evaluate("""() => {
        function r(sel){var el=document.querySelector(sel); if(!el) return null;
          var b=el.getBoundingClientRect(); return {x:b.x,y:b.y,w:b.width,h:b.height,fs:getComputedStyle(el).fontSize};}
        var orns=[...document.querySelectorAll('.orn')].map(function(o){var b=o.getBoundingClientRect();
          return {x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height)};});
        return {alarm:r('#alarmBtn'), hud:r('.hud-top'), row2:r('.hud-row2'), actions:r('.hud-actions'),
                topper:r('#topper'), orns:orns, scrollH:document.body.scrollHeight};
    }""")
    print(json.dumps(box, ensure_ascii=False, indent=1))
    if INAPP:
        try:
            pg.click("#alarmBtn")
            time.sleep(1.0)
            pg.screenshot(path=os.path.join(OUT, "inapp-modal.png"))
        except Exception as e:
            print("alarm click:", e)
    b.close()
srv.shutdown()
print("saved:", OUT)
