# -*- coding: utf-8 -*-
"""감사 트리 로컬 점검 — 서버 안전장치(하루 1개 409 · 방 분리 · 백업 · 자산)를 한 번에 확인.

    cd work/gt-web-edit && python3 test_local.py

임시 폴더에만 쓰고, 실제 gratitude.sqlite3 는 건드리지 않는다.
"""
import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone

TMP = tempfile.mkdtemp(prefix="gt-test-")
os.environ["DATA_DIR"] = TMP
os.environ["ADMIN_TOKEN"] = "test-token-123"

import app as gt  # noqa: E402

gt.app.config.update(TESTING=True)
c = gt.app.test_client()

ok = 0
fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print("  ok   %s" % name)
    else:
        fail += 1
        print("  FAIL %s %s" % (name, extra))


def H(uid, g=""):
    return {"X-Web-User": uid, "X-Group-Id": g, "Content-Type": "application/json"}


DAY = 86400000


def entry(oid, text, days_ago=0, slot=0):
    t = int(time.time() * 1000) - days_ago * DAY
    return {"id": oid, "slot": slot, "orn": "04", "x": 50.0, "y": 40.0, "d": 0.5,
            "createdAt": t, "texts": [{"id": oid + "-l", "text": text, "createdAt": t}]}


print("[1] 페이지·자산")
r = c.get("/")
check("index 200", r.status_code == 200 and "감사" in r.get_data(as_text=True), r.status_code)
check("room 이미지 200", c.get("/room-snow.jpg").status_code == 200)
check("app.py 는 안 열린다", c.get("/app.py").status_code == 404)

print("[1b] 완주 편지·인증서")
html = r.get_data(as_text=True)
check("편지 인사말", "하준맘 박미안이에요" in html)
check("인증서 열기 버튼", 'id="certOpenBtn"' in html and "나의 감사 완주 인증서 받기" in html)
check("21일 돌아보기 버튼", 'id="doneBtn"' in html and "21일간의 내 감사 돌아보기" in html)
check("기부금 박스", 'id="dnMine"' in html and 'id="dnAll"' in html and "나의 감사로 이어진 기부금" in html)
check("인증서 모달", 'id="certModal"' in html and 'id="certName"' in html and 'id="certDonation"' in html)
check("상장 문구", "THE GRATITUDE PROJECT" in html and "21 Days of Gratitude" in html
      and "행복을 채워낸" in html and "감사 완주 인증서" in html)
check("상장 표·서명", "감사를 실천한 날" in html and "감사로 이어진 기부금" in html
      and "Mian" in html and "DECEMBER" in html)
check("상장 다운로드 링크", 'id="certSave"' in html and "인증서 이미지 저장" in html
      and "certDraw" in html and "toBlob" in html)
check("상장 그림 자산", c.get("/cert-stamp.png").status_code == 200
      and c.get("/cert-seal.png").status_code == 200)
check("쿠폰 티켓 제거", "rebuyforyou" not in html and "20% OFF" not in html)
check("빼기로 한 문장 없음", "이렇게 좋은 일까지 함께하게" not in html)

print("[1c] 웹만 공유")
check("상단 웹 공유 버튼", 'id="webShareBtn"' in html and 'class="pill pill-share"' in html)
check("초대 창 웹 공유 버튼", 'id="inviteWebShare"' in html and "내 감사 안 보이고 웹만 추천하기" in html)
check("깨끗한 주소 공유 함수", "cleanTreeUrl" in html and "location.origin + location.pathname" in html)
check("복사 안내 문구", "내 감사는 보이지 않는 새 트리 주소가 복사됐어요" in html)

print("[1d] 감사 15자 제한")
check("15자 규칙 상수", "MIN_CHARS = 15" in html)
check("실시간 글자 수", "공백 제외 ' + n + ' / ' + MIN_CHARS + '자" in html)
check("짧은 감사 안내", "공백 제외 ' + MIN_CHARS + '자 이상 적어 주세요 (현재 ' + short + '/' + MIN_CHARS + '자)" in html)

print("[2] 저장·불러오기")
r = c.post("/api/entries", data=json.dumps({"title": "미안이", "entries": [entry("a1", "첫 감사")]}), headers=H("u1", "g1"))
check("첫 저장 200", r.status_code == 200, r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("u1", "g1"))
d = r.get_json()
check("내 방에 감사 1개", d["count"] == 1 and d["title"] == "미안이", d)
check("1일차가 잡힌다", bool(d["startDate"]), d["startDate"])

print("[3] 하루 1개 서버 강제")
r = c.post("/api/entries", data=json.dumps({"entries": [entry("a1", "첫 감사"), entry("a2", "같은 날 두 번째")]}), headers=H("u1", "g1"))
check("같은 날 두 번째 → 409", r.status_code == 409, r.status_code)
check("409 이유가 already_today", (r.get_json() or {}).get("error") == "already_today", r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("u1", "g1"))
check("서버 기록은 1개 그대로", r.get_json()["count"] == 1, r.get_json()["count"])

r = c.post("/api/entries", data=json.dumps({"entries": [entry("a1", "첫 감사")]}), headers=H("u1", "g1"))
check("같은 장식 다시 저장은 통과", r.status_code == 200, r.status_code)

print("[4] 다음 날은 된다")
r = c.post("/api/entries", data=json.dumps({"entries": [entry("a1", "첫 감사"), entry("a2", "어제 감사", 1)]}), headers=H("u1", "g1"))
check("오늘+어제 200", r.status_code == 200, r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("u1", "g1"))
check("감사 2개", r.get_json()["count"] == 2, r.get_json()["count"])

print("[5] 21일 상한")
many = [entry("b%d" % i, "감사 %d" % i, 30 - i) for i in range(22)]
r = c.post("/api/entries", data=json.dumps({"entries": many}), headers=H("u21", "g1"))
check("22개 → 409 limit", r.status_code == 409 and r.get_json()["error"] == "limit", r.status_code)
r = c.post("/api/entries", data=json.dumps({"entries": many[:21]}), headers=H("u21", "g1"))
check("21개는 200", r.status_code == 200, r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("u21", "g1"))
check("21개가 그대로 저장", r.get_json()["count"] == 21, r.get_json()["count"])

print("[5b] 옛 22자리 기록(slot 21) 호환 — 사라지지 않고 마지막 자리로")
legacy = [entry("l%d" % i, "옛 감사 %d" % i, 30 - i, slot=i) for i in range(20)]
legacy.append(entry("l20", "옛 감사 20", 5, slot=21))   # 22자리 시절의 마지막 자리
r = c.post("/api/entries", data=json.dumps({"entries": legacy}), headers=H("uold", "g1"))
check("옛 22자리 21개 저장 200", r.status_code == 200, r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("uold", "g1"))
jx = r.get_json()
check("옛 기록 21개 유지", jx["count"] == 21, jx["count"])
check("옛 slot 21은 20으로 당겨져 남는다",
      sorted(e["slot"] for e in jx["entries"]) == list(range(21)),
      [e["slot"] for e in jx["entries"]])

print("[6] 방 분리·모임 분리")
c.post("/api/entries", data=json.dumps({"entries": [entry("x1", "다른 모임 감사")]}), headers=H("u2", "g2"))
r = c.get("/api/rooms", headers=H("u1", "g1"))
rooms = r.get_json()
check("g1에는 g1 사람만", all(x["userId"] != "u2" for x in rooms) and any(x["userId"] == "u1" for x in rooms), rooms)
r = c.get("/api/room/u2", headers=H("u1", "g1"))
check("남의 모임 방은 404", r.status_code == 404, r.status_code)
r = c.get("/api/room/u1", headers=H("u1", "g1"))
check("내 방 isMine", r.get_json().get("isMine") is True, r.get_json().get("isMine"))
r = c.get("/api/me", headers=H("guest", ""))
check("다른 사람은 내 감사를 못 본다", r.get_json()["count"] == 0, r.get_json()["count"])

print("[7] 백업(/admin/export)")
check("열쇠 없으면 403", c.get("/admin/export").status_code == 403)
check("틀린 열쇠 403", c.get("/admin/export?token=nope").status_code == 403)
r = c.get("/admin/export?token=test-token-123")
j = r.get_json()
check("백업 200", r.status_code == 200, r.status_code)
check("백업에 감사 줄이 들어 있다", j and len(j["lines"]) >= 3, len(j.get("lines") or []))
check("첨부 파일 이름", "attachment" in (r.headers.get("Content-Disposition") or ""), r.headers.get("Content-Disposition"))
check("헤더 토큰도 통한다", c.get("/admin/export", headers={"X-Admin-Token": "test-token-123"}).status_code == 200)

print("[8] ?me= 복구는 프런트가 처리 — 서버는 X-Web-User 만 본다")
r = c.get("/api/me", headers=H("u1", "g1"))
check("복구한 id 그대로 내 방", r.get_json()["count"] == 2, r.get_json()["count"])

print("[9] 1일차 바꾸기(/admin/set-start)")
check("열쇠 없으면 403", c.get("/admin/set-start?group=g1&date=2026-12-05").status_code == 403)
check("날짜 형식 틀리면 400",
      c.get("/admin/set-start?token=test-token-123&group=g1&date=nope").status_code == 400)
check("모임 없으면 400", c.get("/admin/set-start?token=test-token-123&date=2026-12-05").status_code == 400)
r = c.get("/admin/set-start?token=test-token-123&group=g1&date=2026-12-05")
check("1일차 변경 200", r.status_code == 200 and r.get_json().get("startDate") == "2026-12-05",
      r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("u1", "g1"))
check("앱이 새 1일차를 받는다", r.get_json()["startDate"] == "2026-12-05", r.get_json()["startDate"])
check("감사 글은 그대로 남는다", r.get_json()["count"] == 2, r.get_json()["count"])
r = c.get("/admin/export?token=test-token-123")
check("백업의 startDate도 2026-12-05",
      any(g["key"] == "g1" and g["startDate"] == "2026-12-05" for g in r.get_json()["groups"]),
      r.get_json()["groups"])

print("[10] 지난 날짜 소급 · 미래 날짜 금지 · 같은 날짜 중복")
KSTZ = timezone(timedelta(hours=9))
TODAY = datetime.now(KSTZ).date()


def day_entry(oid, days_ago, text="그날의 감사"):
    """며칠 전(한국시간 정오)에 쓴 것으로 하는 감사 하나. days_ago=-1 이면 내일."""
    dd = TODAY - timedelta(days=days_ago)
    ms = int(datetime(dd.year, dd.month, dd.day, 12, 0, tzinfo=KSTZ).timestamp() * 1000)
    return {"id": oid, "slot": 0, "orn": "04", "x": 50.0, "y": 40.0, "d": 0.5,
            "createdAt": ms,
            "texts": [{"id": oid + "-l", "text": text, "createdAt": ms}]}


# 캠페인이 며칠 진행된 모임 — 1일차는 5일 전으로 정해 둔다(실제 개막일
START5 = (TODAY - timedelta(days=5)).isoformat()
c.get("/admin/set-start?token=test-token-123&group=gback&date=" + START5)

r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("bf3", 3)]}), headers=H("ub", "gback"))
check("지난 날짜 소급 저장 200", r.status_code == 200, r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("ub", "gback"))
db = r.get_json()
check("소급한 날짜 그대로 저장",
      [e["createdAt"] for e in db["entries"]] == [day_entry("bf3", 3)["createdAt"]], db["entries"])
check("1일차는 그대로(5일 전)", db["startDate"] == START5, db["startDate"])

# 소급한 날 + 오늘 감사를 함께 저장
r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("bf3", 3), entry("bt0", "오늘 감사")]}),
           headers=H("ub", "gback"))
check("소급 + 오늘 함께 200", r.status_code == 200, r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("ub", "gback"))
check("감사 2개가 남는다", r.get_json()["count"] == 2, r.get_json()["count"])
check("1일차는 여전히 5일 전", r.get_json()["startDate"] == START5, r.get_json()["startDate"])

# 같은 지난 날짜에 둘 → 409 already_today
r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("dup1", 4), day_entry("dup2", 4)]}),
           headers=H("ub", "gback"))
check("지난 날짜 중복 → 409", r.status_code == 409, r.status_code)
check("이유가 already_today", (r.get_json() or {}).get("error") == "already_today", r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("ub", "gback"))
check("중복 거절 뒤 2개 그대로", r.get_json()["count"] == 2, r.get_json()["count"])

# 이미 있는 날짜(3일 전)에 또 → 409
r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("bf3", 3), day_entry("bf3b", 3)]}),
           headers=H("ub", "gback"))
check("저장된 지난 날짜에 또 → 409", r.status_code == 409 and r.get_json()["error"] == "already_today",
      r.status_code)

# 미래 날짜는 400 future_date
r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("fut1", -1)]}), headers=H("uf", "gfut"))
check("미래 날짜 400", r.status_code == 400, r.status_code)
check("이유가 future_date", (r.get_json() or {}).get("error") == "future_date", r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("uf", "gfut"))
check("미래 날짜는 저장되지 않는다", r.get_json()["count"] == 0, r.get_json()["count"])

# 소급해서 21일을 다 채우면 완주로 인정(상한은 그대로)
fill = [day_entry("full%d" % i, 20 - i) for i in range(21)]
r = c.post("/api/entries", data=json.dumps({"entries": fill}), headers=H("uc", "gback"))
check("소급 포함 21개 200", r.status_code == 200, r.get_data(as_text=True)[:200])
r = c.get("/api/me", headers=H("uc", "gback"))
check("21개가 그대로", r.get_json()["count"] == 21, r.get_json()["count"])
r = c.post("/api/entries", data=json.dumps({"entries": fill + [day_entry("full21", 21)]}),
           headers=H("uc", "gback"))
check("22개는 여전히 409 limit", r.status_code == 409 and r.get_json()["error"] == "limit", r.status_code)

print("\n%d 통과 / %d 실패" % (ok, fail))
shutil.rmtree(TMP, ignore_errors=True)
raise SystemExit(1 if fail else 0)
