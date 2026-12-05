# -*- coding: utf-8 -*-
"""이용 집계 점검 — 페이지가 실제로 핑을 보내고, 공유 버튼이 종류별로 세지는지 확인한다.

    python3 tools/viz_check.py [URL] [--token=...]

- 기본 URL 은 라이브.  ADMIN_TOKEN 은 환경변수나 work/gt-secrets/admin_token.txt.
- 브라우저는 점검용 UID(방 없음)로 열기만 한다 — 감사·이름을 만들지 않는다.
- 마지막에 /admin/dashboard 를 폰 크기로 열어 스크린샷을 downloads/ 에 남긴다.
"""
import json
import os
import re
import sys
import urllib.request

from playwright.sync_api import sync_playwright

URL = os.environ.get("GT_URL", "https://december-gratitude-tree.onrender.com/").rstrip("/") + "/"
TOK = os.environ.get("ADMIN_TOKEN", "")
for a in sys.argv[1:]:
    if a.startswith("--token="):
        TOK = a.split("=", 1)[1]
    elif not a.startswith("--"):
        URL = a.rstrip("/") + "/"

IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")
INSTA_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Mobile/15E148 Instagram 320.0.0.0.1 (iPhone15,2; iOS 17_5)")

ok = 0
fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print("  ok   %s" % name)
    else:
        fail += 1
        print("  FAIL %s — %s" % (name, extra))


def token():
    if TOK:
        return TOK
    for p in ("work/gt-secrets/admin_token.txt", "../gt-secrets/admin_token.txt",
              os.path.join(os.path.dirname(__file__), "../../gt-secrets/admin_token.txt")):
        if os.path.exists(p):
            return open(p, encoding="utf-8").read().strip()
    return ""


def dash_json(tok):
    req = urllib.request.Request(URL.rstrip("/") + "/admin/dashboard.json")
    req.add_header("X-Admin-Token", tok)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def new_ctx(browser, uid, ua=IPHONE_UA, capture=False):
    c = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                            has_touch=True, device_scale_factor=2, user_agent=ua, locale="ko-KR")
    c.add_init_script("localStorage.setItem('gt_web_uid', '%s');"
                      "localStorage.setItem('gt_group_id', 'vizchk');" % uid)
    if capture:
        c.add_init_script("""
        (function(){ window.__copied=[];
          function grab(t){ window.__copied.push(String(t)); return Promise.resolve(); }
          try { Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:grab}}); }
          catch(e){ try{ navigator.clipboard.writeText=grab; }catch(e2){} }
        })();""")
    p = c.new_page()
    posts = {"ping": [], "share": []}
    p.on("request", lambda r: (posts["ping"].append(r) if "/api/ping" in r.url else
                               posts["share"].append(r) if "/api/share" in r.url else None))
    errs = []
    p.on("pageerror", lambda e: errs.append(str(e)))
    return c, p, posts, errs


def shares(posts):
    out = []
    for r in posts["share"]:
        try:
            out.append(json.loads(r.post_data or "{}").get("kind"))
        except Exception:
            pass
    return out


def main():
    tok = token()
    if not tok:
        print("ADMIN_TOKEN 이 필요합니다")
        return 2
    print("URL", URL)
    before = dash_json(tok)
    print("  전: 지금 %s명 · 오늘 방문 %s명 · 누적 공유 %s번"
          % (before["live"], before["todayUV"], before["shareTotalSum"]))

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        print("[1] 페이지를 열면 핑이 나간다")
        c, page, posts, errs = new_ctx(browser, "viz-chk-a")
        page.goto("%s?group=vizchk" % URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        check("열자마자 핑 1번", len(posts["ping"]) >= 1, len(posts["ping"]))
        check("핑 본문에 개인정보 없음", all("text" not in (r.post_data or "") for r in posts["ping"]))
        check("JS 오류 없음", not errs, errs[:3])
        page.evaluate("document.getElementById('corridorBtn') && document.getElementById('corridorBtn').click()")
        page.wait_for_timeout(1500)
        page.evaluate("document.getElementById('inviteCopy') && document.getElementById('inviteCopy').click()")
        page.wait_for_timeout(700)
        check("친구 초대 복사 → invite", "invite" in shares(posts), shares(posts))
        c.close()

        print("[2] 인앱 배너 복사 → inapp")
        c, page, posts, errs = new_ctx(browser, "viz-chk-b", ua=INSTA_UA, capture=True)
        page.goto("%s?group=vizchk" % URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3200)
        page.evaluate("document.getElementById('inappCopy').click()")
        page.wait_for_timeout(800)
        check("인앱 배너 복사 → inapp", "inapp" in shares(posts), shares(posts))
        copied = page.evaluate("window.__copied || []")
        check("복사된 건 기본 주소", copied and "?" not in copied[-1], copied)
        c.close()

        print("[3] 내 복구 링크 복사 → recover")
        c, page, posts, errs = new_ctx(browser, "viz-chk-c", capture=True)
        page.goto("%s?group=vizchk" % URL, wait_until="domcontentloaded")
        page.wait_for_timeout(2600)
        page.evaluate("document.getElementById('recordsBtn').click()")
        page.wait_for_timeout(400)
        page.evaluate("document.getElementById('meLinkBtn').click()")
        page.wait_for_timeout(600)
        check("복구 링크 복사 → recover", "recover" in shares(posts), shares(posts))
        c.close()

        print("[4] 대시보드 숫자")
        after = dash_json(tok)
        check("지금 보는 사람이 늘었다", after["live"] >= before["live"], (before["live"], after["live"]))
        check("오늘 공유가 늘었다", after["shareTodaySum"] >= before["shareTodaySum"] + 3,
              (before["shareTodaySum"], after["shareTodaySum"]))
        check("버튼별로 나뉜다", all(after["shareToday"].get(k, 0) >= 1
                                 for k in ("invite", "inapp", "recover")), after["shareToday"])
        check("참여 전환 숫자가 있다", isinstance(after.get("emptyRooms"), int)
              and isinstance(after.get("people"), int), (after.get("people"), after.get("emptyRooms")))
        check("그룹별 방문에 vizchk", any(g["group"] == "vizchk" for g in after["groups"]),
              after["groups"][:3])
        check("이름·감사 내용은 집계에 없다", "viz-chk" not in json.dumps(after))

        page = browser.new_context(viewport={"width": 390, "height": 844},
                                   device_scale_factor=3, locale="ko-KR").new_page()
        page.goto("%s/admin/dashboard?token=%s" % (URL, tok), wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        page.screenshot(path="downloads/live-dashboard.png", full_page=True)
        txt = page.inner_text("body")
        check("대시보드 화면에 지금·방문자·공유", "지금 보고 있는 사람" in txt and "오늘 방문자" in txt
              and "누적 공유" in txt, txt[:80])
        print("  스크린샷 downloads/live-dashboard.png")
        browser.close()

    print("\n%d 통과 / %d 실패" % (ok, fail))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
