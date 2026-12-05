# -*- coding: utf-8 -*-
"""공유 링크 점검 — 남의 복구 링크(?me=)로 남의 방에 들어가지 않는지 실제 브라우저로 확인한다.

    python3 tools/me_link_check.py [URL]

- 기본 URL 은 라이브(https://december-gratitude-tree.onrender.com).
- 점검용 모임 코드·방 2개를 만들고, 끝나면 그 빈 방만 지운다(감사 글은 만들지 않는다).
  지우려면 ADMIN_TOKEN 이 필요하다: 환경변수 또는 work/gt-secrets/admin_token.txt.
- 확인 항목 (brief a~d)
  (a) 새 브라우저 + 남의 &me= 링크 → 그 방 복구, 이름 칸은 그 방 주인 이름
  (b) 내 방이 있는 브라우저 + 남의 &me= 링크 → 내 방·내 이름 유지, 상대 방 제목 그대로
  (c) 친구 초대 링크(?group=) → 이름 칸이 빈 상태로 시작
  (d) 인앱 배너 '초대 링크 복사' → 복사된 URL 에 me= 없음
  (e) 내 복구 링크 복사 → me= 가 있고 내 UID
"""
import json
import os
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

URL = os.environ.get("GT_URL", "https://december-gratitude-tree.onrender.com/").rstrip("/") + "/"
for a in sys.argv[1:]:
    if not a.startswith("--"):
        URL = a.rstrip("/") + "/"

TS = time.strftime("%m%d%H%M%S")
GROUP = "melinkchk-" + TS
GROUP_OTHER = "melinkfar-" + TS
UID_A = "chkA" + TS          # 내 폰(이미 내 방이 있는 사람)
UID_B = "chkB" + TS          # 지인(링크 주인)
NAME_A = "가나"
NAME_B = "다라"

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
    t = os.environ.get("ADMIN_TOKEN") or ""
    if t:
        return t
    for p in ("work/gt-secrets/admin_token.txt", "../gt-secrets/admin_token.txt",
              os.path.join(os.path.dirname(__file__), "../../gt-secrets/admin_token.txt")):
        if os.path.exists(p):
            return open(p, encoding="utf-8").read().strip()
    return ""


def api(path, uid=None, group=None, body=None, token_=None):
    req = urllib.request.Request(URL.rstrip("/") + path)
    if uid:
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


STORE_UID = "localStorage.setItem('gt_web_uid', %s); localStorage.setItem('gt_group_id', %s);"
CAPTURE = """
(function () {
  window.__copied = [];
  function grab(t) { window.__copied.push(String(t)); return Promise.resolve(); }
  try {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true, value: { writeText: grab, readTerm: grab }
    });
  } catch (e) {
    try { navigator.clipboard.writeText = grab; } catch (e2) {}
  }
})();
"""


def new_ctx(browser, uid=None, group=None, ua=IPHONE_UA, capture=False):
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
        device_scale_factor=2, user_agent=ua, locale="ko-KR")
    if uid:
        ctx.add_init_script(STORE_UID % ("'%s'" % uid, "'%s'" % group))
    if capture:
        ctx.add_init_script(CAPTURE)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
    return ctx, page, errors


STATE = """() => ({
  uid: localStorage.getItem('gt_web_uid'),
  group: localStorage.getItem('gt_group_id'),
  title: (document.getElementById('titleText') || {}).textContent || '',
  intro_name: (document.getElementById('introNameInput') || {}).value || '',
  toast: ((document.getElementById('toast') || {}).textContent || '').trim(),
  toast_on: !!(document.getElementById('toast') || {}).classList &&
            document.getElementById('toast').classList.contains('show'),
  url: location.href,
  me: (function () {
    var m = /[?&]me=([^&]*)/.exec(location.search || '');
    return m ? m[1] : '';
  })(),
  groupParam: (function () {
    var m = /[?&]group=([^&]*)/.exec(location.search || '');
    return m ? m[1] : '';
  })(),
  inapp: (function () {
    var b = document.getElementById('inappBar');
    return b ? !b.hidden : false;
  })(),
  inappTxt: ((document.querySelector('.inapp-txt') || {}).textContent || '').trim(),
  inappBtn: ((document.getElementById('inappCopy') || {}).textContent || '').trim()
})"""


def wait_ready(page, ms=3200):
    page.wait_for_timeout(ms)


def main():
    print("URL", URL)
    print("점검용 모임", GROUP, "· 지인 방", UID_B)
    tok = token()

    # 점검용 빈 방 두 개(감사 글 없음 → 참여자·모금 집계에 안 들어간다)
    st1, _ = api("/api/entries", uid=UID_A, group=GROUP, body={"title": NAME_A})
    st2, _ = api("/api/entries", uid=UID_B, group=GROUP, body={"title": NAME_B})
    check("점검용 방 만들기", st1 == 200 and st2 == 200, (st1, st2))
    _, me_b0 = api("/api/me", uid=UID_B, group=GROUP)
    check("지인 방 제목 초기값", me_b0.get("title") == NAME_B, me_b0.get("title"))

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        print("[a] 새 브라우저 + 지인의 복구 링크 → 그 방이 복구된다")
        ctx, page, errs = new_ctx(browser)
        page.goto("%s?group=%s&me=%s" % (URL, GROUP, UID_B), wait_until="domcontentloaded")
        wait_ready(page)
        s = page.evaluate(STATE)
        check("링크 주인으로 복구(localStorage)", s["uid"] == UID_B, s["uid"])
        check("주소에서 me= 를 지운다", s["me"] == "", s["url"])
        check("그 방 제목이 화면에 온다", s["title"] == NAME_B, s["title"])
        check("이름 칸은 그 방 주인 이름(내 방 복구이므로 맞다)", s["intro_name"] == NAME_B, s["intro_name"])
        check("모임은 링크의 모임", s["groupParam"] == GROUP and s["group"] == GROUP,
              (s["groupParam"], s["group"]))
        check("경고 토스트 없음", "지인분 트리" not in s["toast"], s["toast"])
        check("JS 오류 없음", not errs, errs[:3])
        page.screenshot(path="downloads/me-link-a-fresh.png")
        ctx.close()

        print("[b] 내 방이 있는 브라우저 + 지인의 복구 링크 → 내 방 그대로")
        ctx, page, errs = new_ctx(browser, uid=UID_A, group=GROUP)
        page.goto("%s?group=%s&me=%s" % (URL, GROUP_OTHER, UID_B), wait_until="domcontentloaded")
        wait_ready(page, 4200)
        s = page.evaluate(STATE)
        check("내 UID 그대로", s["uid"] == UID_A, s["uid"])
        check("내 모임 그대로(링크 모임으로 안 감)", s["group"] == GROUP, s["group"])
        check("주소의 모임도 내 모임", s["groupParam"] == GROUP, s["groupParam"])
        check("주소에서 me= 를 지운다", s["me"] == "", s["url"])
        check("내 이름 그대로", s["title"] == NAME_A, s["title"])
        check("이름 칸에 지인 이름이 안 들어간다", s["intro_name"] != NAME_B, s["intro_name"])
        check("한 줄 안내가 뜬다", "지인분 트리 링크라 내 트리로 열었어요" in s["toast"],
              (s["toast"], s["toast_on"]))
        _, me_a = api("/api/me", uid=UID_A, group=GROUP)
        check("서버의 내 방 제목 그대로", me_a.get("title") == NAME_A, me_a.get("title"))
        _, me_b = api("/api/me", uid=UID_B, group=GROUP)
        check("서버의 지인 방 제목 그대로", me_b.get("title") == NAME_B, me_b.get("title"))
        check("JS 오류 없음", not errs, errs[:3])
        page.screenshot(path="downloads/me-link-b-own-room.png")
        ctx.close()

        print("[c] 친구 초대 링크(?group=) → 이름 칸이 빈 상태")
        ctx, page, errs = new_ctx(browser)
        page.goto("%s?group=%s" % (URL, GROUP), wait_until="domcontentloaded")
        wait_ready(page)
        s = page.evaluate(STATE)
        check("이름 칸이 비어 있다", s["intro_name"] == "", s["intro_name"])
        check("주소에 me= 없음", s["me"] == "", s["url"])
        check("새 UID(지인 방 주인이 아님)", s["uid"] and s["uid"] != UID_B, s["uid"])
        check("빈 방이라 기본 제목", s["title"] == "My Gratitude", s["title"])
        check("JS 오류 없음", not errs, errs[:3])
        ctx.close()

        print("[d] 인앱 배너 '초대 링크 복사' → me= 없는 초대 링크")
        ctx, page, errs = new_ctx(browser, uid=UID_A, group=GROUP, ua=INSTA_UA, capture=True)
        page.goto("%s?group=%s&me=%s" % (URL, GROUP, UID_B), wait_until="domcontentloaded")
        wait_ready(page, 3800)
        s = page.evaluate(STATE)
        check("인앱 배너가 보인다", s["inapp"] is True, s["inapp"])
        check("배너 문구에 '각자 자기 트리' 취지", "복사한 주소로 들어가면 각자 자기 트리가 열려요" in s["inappTxt"],
              s["inappTxt"])
        check("버튼 이름이 '주소 복사'", s["inappBtn"] == "주소 복사", s["inappBtn"])
        page.click("#inappCopy")
        page.wait_for_timeout(600)
        copied = page.evaluate("window.__copied || []")
        check("복사된 링크가 있다", bool(copied), copied)
        if copied:
            u = copied[-1]
            check("복사된 URL 에 me= 없음", "me=" not in u, u)
            check("복사된 URL 에 group·from 없음(깨끗한 기본 주소)",
                  "group=" not in u and "from=" not in u, u)
            check("복사된 URL = 사이트 기본 주소", u.split("?")[0].rstrip("/") == URL.rstrip("/"), u)
            check("복사된 URL 에 지인 UID 없음", UID_B not in u and UID_A not in u, u)
        check("안내 토스트", "주소를 복사했어요" in page.evaluate(STATE)["toast"],
              page.evaluate(STATE)["toast"])
        check("JS 오류 없음", not errs, errs[:3])
        page.screenshot(path="downloads/me-link-d-inapp.png")
        ctx.close()

        print("[e] '내 감사 복구 링크 복사' → me= 가 있는 내 복구 링크")
        ctx, page, errs = new_ctx(browser, uid=UID_A, group=GROUP, capture=True)
        page.goto("%s?group=%s" % (URL, GROUP), wait_until="domcontentloaded")
        wait_ready(page, 2200)
        page.evaluate("document.getElementById('recordsBtn').click()")
        page.wait_for_timeout(500)
        page.evaluate("document.getElementById('meLinkBtn').click()")
        page.wait_for_timeout(500)
        copied = page.evaluate("window.__copied || []")
        check("복구 링크가 복사된다", bool(copied), copied)
        if copied:
            u = copied[-1]
            check("복구 링크에 me=내 UID", ("me=%s" % UID_A) in u, u)
            check("복구 링크는 친구용이 아님을 알린다",
                  "친구에게는 보내지 마세요" in page.evaluate(STATE)["toast"],
                  page.evaluate(STATE)["toast"])
        check("JS 오류 없음", not errs, errs[:3])
        ctx.close()
        browser.close()

    # 점검용 빈 방 정리
    if tok:
        for uid in (UID_A, UID_B):
            st, out = api("/admin/delete-empty-room?group=%s&user=%s" % (GROUP, uid), token_=tok)
            check("점검용 방 정리 %s" % uid, st == 200 and out.get("deleted") == 1, (st, out))
        _, me_b = api("/api/me", uid=UID_B, group=GROUP)
        check("정리 확인 — 지인 방 사라짐", me_b.get("title") == "", me_b.get("title"))
    else:
        print("  skip 점검용 방 정리 — ADMIN_TOKEN 없음")

    print("\n%d 통과 / %d 실패" % (ok, fail))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
