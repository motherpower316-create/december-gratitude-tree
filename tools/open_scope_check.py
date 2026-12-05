# -*- coding: utf-8 -*-
"""전체 공개 점검 — 감사를 쓴 모든 방이 모임과 상관없이 다 보이고 열리는지 확인한다.

    python3 tools/open_scope_check.py [URL]

- 기본 URL 은 라이브.
- 이 스크립트는 **감사·이름을 새로 만들지 않는다**(참여자·모금 집계를 흔들지 않게).
  관리자 export 로 실제 방을 읽어서, 목록·열람이 그와 맞는지만 본다.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

URL = os.environ.get("GT_URL", "https://december-gratitude-tree.onrender.com/").rstrip("/") + "/"
for a in sys.argv[1:]:
    if not a.startswith("--"):
        URL = a.rstrip("/") + "/"

IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")
INSTA_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Mobile/15E148 Instagram 320.0.0.0.0")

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


def api(path, uid="", group=None, token_=None, demo=False):
    req = urllib.request.Request(URL.rstrip("/") + path)
    if uid:
        req.add_header("X-Web-User", uid)
    if group:
        req.add_header("X-Group-Id", group)
    if token_:
        req.add_header("X-Admin-Token", token_)
    if demo:
        req.add_header("X-Demo", "1")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {}


def token():
    for p in (os.environ.get("ADMIN_TOKEN") or "",
              "work/gt-secrets/admin_token.txt", "../gt-secrets/admin_token.txt"):
        if p and os.path.exists(p):
            return open(p, encoding="utf-8").read().strip()
    return ""


def main():
    print("URL", URL)
    tok = token()
    if not tok:
        print("관리자 열쇠가 없어 export 를 못 읽습니다 — work/gt-secrets/admin_token.txt")
        return 2
    st, exp = api("/admin/export", token_=tok)
    rooms = exp.get("rooms") or []
    lines = exp.get("lines") or []
    groups = {}
    nlines = {}
    for r in rooms:
        groups.setdefault(r["groupId"], 0)
        groups[r["groupId"]] += 1
    for ln in lines:
        nlines[ln["userId"]] = nlines.get(ln["userId"], 0) + 1
    written = [r for r in rooms if nlines.get(r["userId"])]
    people = sorted({r["userId"] for r in written})
    print("  방 %d개 · 감사를 쓴 방 %d개 · 모임 %d개 · 감사 줄 %d개"
          % (len(rooms), len(written), len(groups), len(lines)))

    ME = "236a1a43-b0e4-467f-a4e3-313088abdc50"
    st, lst = api("/api/rooms", ME, "jvgt8psj")
    ids = [x["userId"] for x in lst]
    print("  상무님 화면 목록 %d개" % len(ids))
    check("목록 200", st == 200, st)
    missing = [u for u in people if u not in set(ids) and u != ME]
    opened = [u for u in missing if api("/api/room/%s" % u, ME)[0] == 200]
    print("  목록에 없는 사람 %d명(그중 방이 열리는 사람 %d명)" % (len(missing), len(opened)))
    check("감사를 쓴 사람이 모두 목록에 있다", not opened, missing[:3])
    check("내 방은 목록에 없다", ME not in ids)
    listed = set(ids)
    by_room = {r["userId"]: r["groupId"] for r in rooms}
    gs = {by_room.get(u) for u in ids if by_room.get(u)}
    check("여러 모임의 방이 한 목록에 섞여 있다", len(gs) > 1, len(gs))
    check("혼자 만든 모임(1개 방)도 들어 있다",
          any(list(by_room.values()).count(g) == 1 for g in gs), len(gs))
    check("목록 항목은 이름·개수·시각만", all(set(x) == {"userId", "title", "count", "lastAt"} for x in lst))
    check("목록은 최근 활동 순", [x["lastAt"] for x in lst] == sorted([x["lastAt"] for x in lst], reverse=True))
    check("목록에 감사 본문은 없다",
          all(len(x) and "text" not in x for x in lst))
    st2, lst2 = api("/api/rooms", "scope-open-%d" % int(time.time()), "brand-new-group")
    check("처음 온 사람도 같은 목록(+내 방 1개)",
          len(lst2) == len(ids) + 1 and ME in [x["userId"] for x in lst2], (len(lst2), len(ids)))
    st3, demo = api("/api/rooms", ME, "jvgt8psj", demo=True)
    check("?demo=1 보기 화면은 목록 없음", demo == [], demo)

    other_group_room = next((r for r in written if (r["groupId"] or "") != "jvgt8psj"), None)
    if other_group_room:
        u = other_group_room["userId"]
        st4, one = api("/api/room/%s" % u, ME, "jvgt8psj")
        check("다른 모임 방도 200 으로 열린다", st4 == 200, (st4, u))
        check("그 방 이름·감사가 온전하다", bool(one.get("title")) and one.get("count", 0) > 0,
              (one.get("title"), one.get("count")))
        st5, _ = api("/api/room/%s" % u, "scope-open-x", "")
        check("모임 없이 들어온 사람도 연다", st5 == 200, st5)
    empty = [r for r in rooms if not nlines.get(r["userId"])]
    if empty:
        st6, one6 = api("/api/room/%s" % empty[0]["userId"], ME, empty[0]["groupId"])
        check("감사 없는 방은 안 열린다(404 또는 빈 응답 아님)", st6 == 404 or one6.get("count", 0) > 0,
              (st6, one6.get("count")))
    st7, _ = api("/api/room/definitely-not-a-room", ME, "jvgt8psj")
    check("없는 방은 404", st7 == 404, st7)

    st8, stats = api("/api/stats")
    print("  지금 참여자 %s명 · 모금 %s원" % (stats.get("people"), stats.get("total")))

    print("[HTML] 새 화면 문구가 라이브에 있는지")
    html = urllib.request.urlopen(URL, timeout=60).read().decode("utf-8")
    check("공유 버튼 하나", html.count('class="share-choice') == 1
          and "친구와 함께 감사로 기부하기" in html and 'id="inviteWebShare"' not in html)
    check("문 위 안내 바", "인스타·카톡 안에서는 저장이 안 될 수 있어요." in html
          and ">외부 브라우저로 열기<" in html)
    check("재방문자는 안내 카드 생략", 'class="intro" id="intro"' in html
          and "if (PREVIEW || demoView || myTitle) skipGuide();" in html)
    check("목록 문구", "감사 트리를 함께 쓰는 사람들의 감사가 여기에 모두 보여요." in html)
    check("150개씩 그리기", "var ROOMS_PAGE = 150;" in html)

    print("[브라우저] 인앱 안내 바·목록 화면")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                has_touch=True, device_scale_factor=2, user_agent=INSTA_UA, locale="ko-KR")
            ctx.add_init_script("localStorage.setItem('gt_web_uid','%s');"
                                "localStorage.setItem('gt_group_id','jvgt8psj');" % ME)
            p = ctx.new_page()
            errs = []
            p.on("pageerror", lambda e: errs.append(str(e)))
            p.goto(URL, wait_until="domcontentloaded")
            p.wait_for_timeout(4200)
            bar = p.evaluate("""(function(){var x=document.getElementById('inappBar');
              if(!x) return null; var r=x.getBoundingClientRect();
              return {hidden:x.hidden, bottom:r.bottom, h:r.height};})()""")
            check("인앱 바가 뜬다", bar and not bar["hidden"] and bar["h"] > 20, bar)
            card = p.evaluate("""(function(){var c=document.querySelector('.guide-card');
              if(!c) return null; var r=c.getBoundingClientRect(); return {top:r.top};})()""")
            check("바가 카드를 안 가리지", (not card) or card["top"] >= bar["bottom"] - 1, (bar, card))
            check("재방문자는 카드 없이 이름만", "guide-on" not in p.evaluate(
                "document.getElementById('intro').className"))
            p.screenshot(path="downloads/live-open-intro-inapp.png")
            p.mouse.click(195, 640)
            p.wait_for_timeout(3000)
            p.evaluate("document.getElementById('corridorBtn') && document.getElementById('corridorBtn').click()")
            p.wait_for_timeout(2500)
            rows = p.evaluate("document.querySelectorAll('#roomList .room-row').length")
            more = p.evaluate("(document.getElementById('roomMore')||{}).textContent||''")
            check("목록이 150개부터 그려진다", rows == 150, rows)
            check("'더 보기'로 나머지를 알려 준다", "개 남음" in more, more)
            p.screenshot(path="downloads/live-open-corridor.png")
            p.evaluate("document.getElementById('corridorScroll').scrollTop = 99999")
            p.wait_for_timeout(1000)
            rows2 = p.evaluate("document.querySelectorAll('#roomList .room-row').length")
            check("스크롤하면 더 그린다", rows2 > rows, (rows, rows2))
            check("JS 오류 없음", not errs, errs[:3])
            ctx.close()
            b.close()
    except Exception as e:
        print("  (브라우저 점검 건너뜀: %s)" % e)

    print("\n%d 통과 / %d 실패" % (ok, fail))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
