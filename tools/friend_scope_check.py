# -*- coding: utf-8 -*-
"""친구들 감사 1촌 점검 — '모르는 사람'에게는 감사가 보이지 않는지 실제 서버·브라우저로 확인한다.

    python3 tools/friend_scope_check.py [URL] --group=<모임> --me=<상무님 UID>

- 기본 URL 은 라이브.
- 이 스크립트는 **감사·이름을 새로 만들지 않는다**(참여자·모금 집계를 흔들지 않게).
  이미 있는 방(모임)만 읽어서 누가 누구를 보는지 확인한다.
- 브라우저에서는 (1) 초대 링크에 from=내 UID 가 붙는지, (2) 목록에 1촌만 뜨는지,
  (3) 관계없는 사람 화면에는 빈 안내가 뜨는지 본다.
"""
import json
import os
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

URL = os.environ.get("GT_URL", "https://december-gratitude-tree.onrender.com/").rstrip("/") + "/"
GROUP = os.environ.get("GT_GROUP", "")
ME = os.environ.get("GT_ME", "")
for a in sys.argv[1:]:
    if a.startswith("--group="):
        GROUP = a.split("=", 1)[1]
    elif a.startswith("--me="):
        ME = a.split("=", 1)[1]
    elif not a.startswith("--"):
        URL = a.rstrip("/") + "/"

IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")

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


def api(path, uid, group=None, body=None, token_=None):
    req = urllib.request.Request(URL.rstrip("/") + path)
    req.add_header("X-Web-User", uid)
    if group:
        req.add_header("X-Group-Id", group)
    if token_:
        req.add_header("X-Admin-Token", token_)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=data, timeout=30) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {}


def token():
    t = os.environ.get("ADMIN_TOKEN") or ""
    if t:
        return t
    for p in ("work/gt-secrets/admin_token.txt", "../gt-secrets/admin_token.txt",
              os.path.join(os.path.dirname(__file__), "../../gt-secrets/admin_token.txt")):
        if os.path.exists(p):
            return open(p, encoding="utf-8").read().strip()
    return ""


def main():
    if not GROUP or not ME:
        print("--group=, --me= 가 필요합니다")
        return 2
    print("URL", URL, "· 모임", GROUP, "· 내 UID", ME)
    tok = token()
    st, me = api("/api/me", ME, GROUP)
    check("내 방이 있다", st == 200 and bool(me.get("title")), (st, me.get("title")))
    st, exp = api("/admin/export", ME, token_=tok)
    rooms = {r["userId"]: r for r in (exp.get("rooms") or []) if r["groupId"] == GROUP}
    print("  이 모임 방 %d개" % len(rooms))
    mine = [u for u in rooms if u == ME]
    nlines = {}
    for ln in exp.get("lines") or []:
        if ln.get("groupId") == GROUP:
            nlines[ln.get("userId")] = nlines.get(ln.get("userId"), 0) + 1
    inviters = [u for u, r in rooms.items() if r.get("refUid") == ME]
    listed = [u for u in inviters if nlines.get(u)]   # 목록에는 감사를 쓴 방만 나온다
    others = [u for u in rooms if u != ME and u not in inviters]
    print("  내가 초대한 방 %d개(그중 감사 쓴 방 %d개) · 관계없는 방 %d개"
          % (len(inviters), len(listed), len(others)))
    print("  내 방: %s" % (mine[0][:13] if mine else "없음"))

    print("[1] 내 화면 — 초대한 지인만 보인다")
    st, lst = api("/api/rooms", ME, GROUP)
    ids = sorted(x["userId"] for x in lst)
    check("목록은 200", st == 200, st)
    check("내 방은 목록에 없다(화면이 따로 넣는다)", ME not in ids)
    check("목록 = 내가 초대한 방 중 감사를 쓴 방과 정확히 같다", ids == sorted(listed),
          (len(ids), len(listed)))
    check("같은 모임의 관계없는 방은 안 보인다", all(u not in ids for u in others), ids)
    stranger = "scopechk-%d" % int(time.time())
    st2, lst2 = api("/api/rooms", stranger, GROUP)
    check("관계없는 사람에게는 아무도 안 보인다", lst2 == [], lst2)
    check("관계없는 사람은 내 방을 못 연다", api("/api/room/%s" % ME, stranger, GROUP)[0] == 404)
    if inviters:
        one = inviters[0]
        check("관계없는 사람은 지인 방도 못 연다", api("/api/room/%s" % one, stranger, GROUP)[0] == 404)
        st3, lst3 = api("/api/rooms", one, GROUP)
        ids3 = [x["userId"] for x in lst3]
        check("지인 화면에는 내 방이 보인다(1촌 양방향)", ME in ids3, ids3)
        expect3 = sorted([u for u, r in rooms.items()
                          if r.get("refUid") == one and u != one] + [ME])
        check("지인 화면 = 그가 초대한 방 + 나(1촌만)", sorted(ids3) == expect3, (ids3, expect3))
        check("지인 화면에 2촌(지인의 지인)은 없다",
              all(u not in ids3 for u in others if rooms[u].get("refUid") != one), ids3)
        check("지인은 내 방을 연다", api("/api/room/%s" % ME, one, GROUP)[0] == 200)
        check("나는 지인의 방을 연다", api("/api/room/%s" % one, ME, GROUP)[0] == 200)

    print("[2] 브라우저 — 초대 링크에 from=내 UID, 목록은 1촌만")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        def ctx_for(uid, capture=False):
            c = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                    has_touch=True, device_scale_factor=2,
                                    user_agent=IPHONE_UA, locale="ko-KR")
            c.add_init_script("localStorage.setItem('gt_web_uid', '%s');"
                              "localStorage.setItem('gt_group_id', '%s');" % (uid, GROUP))
            if capture:
                c.add_init_script("""
                (function(){ window.__copied=[];
                  function grab(t){ window.__copied.push(String(t)); return Promise.resolve(); }
                  try { Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:grab}}); }
                  catch(e){ try{ navigator.clipboard.writeText=grab; }catch(e2){} }
                })();""")
            p = c.new_page()
            errs = []
            p.on("pageerror", lambda e: errs.append(str(e)))
            return c, p, errs

        c, page, errs = ctx_for(ME, capture=True)
        page.goto("%s?group=%s" % (URL, GROUP), wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        page.evaluate("document.getElementById('corridorBtn') && document.getElementById('corridorBtn').click()")
        page.wait_for_timeout(1800)
        page.evaluate("document.getElementById('inviteCopy') && document.getElementById('inviteCopy').click()")
        page.wait_for_timeout(700)
        copied = page.evaluate("window.__copied || []")
        check("초대 링크를 복사했다", bool(copied), copied)
        if copied:
            u = copied[-1]
            check("초대 링크에 from=내 UID", ("from=%s" % ME) in u, u)
            check("초대 링크에 me= 없음", "me=" not in u, u)
        rows = page.evaluate("Array.from(document.querySelectorAll('#roomList .room-row')).map(function(b){return b.textContent.trim()})")
        check("화면 목록 = 내 방 + 초대한 지인", len(rows) == len(listed) + 1,
              (len(rows), len(listed)))
        check("JS 오류 없음", not errs, errs[:3])
        page.screenshot(path="downloads/friend-scope-mine.png")
        c.close()

        c, page, errs = ctx_for(stranger)
        page.goto("%s?group=%s" % (URL, GROUP), wait_until="domcontentloaded")
        page.wait_for_timeout(2800)
        page.evaluate("document.getElementById('corridorBtn') && document.getElementById('corridorBtn').click()")
        page.wait_for_timeout(1600)
        rows = page.evaluate("Array.from(document.querySelectorAll('#roomList .room-row')).map(function(b){return b.textContent.trim()})")
        txt = page.evaluate("(document.getElementById('corridorInvite')||{}).textContent||''")
        check("관계없는 사람 화면에는 방이 하나도 없다", rows == [], rows)
        check("빈 안내 문구", "아직 초대한 친구의 감사가 없어요" in txt, txt[:80])
        check("JS 오류 없음", not errs, errs[:3])
        page.screenshot(path="downloads/friend-scope-stranger.png")
        c.close()

        c, page, errs = ctx_for(ME)
        page.goto("%s?group=%s&demo=1&me=%s" % (URL, GROUP, ME), wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        page.evaluate("document.getElementById('corridorBtn') && document.getElementById('corridorBtn').click()")
        page.wait_for_timeout(1500)
        rows = page.evaluate("Array.from(document.querySelectorAll('#roomList .room-row')).map(function(b){return b.textContent.trim()})")
        check("?demo=1 보기 화면에는 친구 목록이 없다(내 방 한 줄만)", len(rows) <= 1, rows)
        c.close()
        print("[3] 새로 들어온 사람 — 초대 링크의 from 이 서버에 적힌다")
        c = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                has_touch=True, device_scale_factor=2,
                                user_agent=IPHONE_UA, locale="ko-KR")
        page = c.new_page()
        posts = []
        page.on("request", lambda r: posts.append(r) if ("/api/entries" in r.url and r.method == "POST") else None)
        page.goto("%s?group=%s&from=%s" % (URL, GROUP, ME), wait_until="domcontentloaded")
        page.wait_for_timeout(2600)
        page.fill("#introNameInput", "점검손님")
        page.evaluate("document.getElementById('guideCta').click()")
        page.wait_for_timeout(2200)
        newuid = page.evaluate("localStorage.getItem('gt_web_uid') || ''")
        body = {}
        for r in posts:
            try:
                body = json.loads(r.post_data or "{}")
            except Exception:
                body = {}
            if body.get("refUid"):
                break
        check("새 방 저장 요청에 from 이 refUid 로 실린다", body.get("refUid") == ME, body.get("refUid"))
        check("새 UID 가 생겼다", bool(newuid) and newuid not in (ME, stranger), newuid)
        if newuid:
            check("초대한 사람은 새 방을 연다(1촌)", api("/api/room/%s" % newuid, ME, GROUP)[0] == 200)
            check("관계없는 사람은 새 방을 못 연다", api("/api/room/%s" % newuid, stranger, GROUP)[0] == 404)
            if tok:
                st, out = api("/admin/delete-empty-room?group=%s&user=%s" % (GROUP, newuid), ME, token_=tok)
                check("점검용 빈 방 정리", st == 200 and out.get("deleted") == 1, (st, out))
        c.close()
        browser.close()

    print("\n%d 통과 / %d 실패" % (ok, fail))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
