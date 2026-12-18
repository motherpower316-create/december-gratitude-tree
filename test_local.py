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
check("편지 인사말", "안녕하세요 박미안입니다" in html and "하준맘 박미안이에요" not in html)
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

print("[1b-2] 문 열기 전 안내창 — 100원 기부 안내")
# 안내창(#introGuide) 안에만 기부 안내 줄이 있어야 한다.
guide = html.split('id="introGuide"', 1)[1].split('class="guide-cta', 1)[0]
check("안내창 배치", "<div class=\"intro-guide\" id=\"introGuide\"" in html)
check("기부 안내 줄 요소", 'id="guideDonate"' in guide and 'class="guide-donate"' in guide)
check("감사 하나에 100원", "감사 하나에 <b>100원</b>씩" in guide)
check("완주 시 2,700원", "완주 시 <b>2,700원</b>" in guide)
check("기부 문구", "아픈 아이들에게 기부돼요" in guide)
check("기부 안내 강조 스타일", ".guide-donate .gd-txt b{" in html and "color:#FFD79C" in html)
check("기부 줄 글씨 확대·금빛 문장", ".guide-donate .gd-txt{flex:1 1 auto;min-width:0;" in html
      and "font-size:13.5px" in html and "color:#FFE2B4" in html)
check("기부 띠 금빛 테두리", "border:1px solid rgba(250,212,158,.66)" in html)
# 유리 블러는 조상에 transform·animation 이 걸리면 통째로 무시된다 — 등장 애니메이션은 카드 안 내용에만
check("카드 조상에 애니메이션 없음", ".intro.guide-on .guide-wrap{animation" not in html
      and "guideCardIn" not in html and ".intro.guide-on .guide-body{animation:guideBodyIn" in html)
check("블러 없는 기기용 바탕막", "rgba(28,16,10,.45)" in html and "@supports not ((-webkit-backdrop-filter" in html)
check("카드 유리 블러 유지", "backdrop-filter:blur(16px) saturate(1.06)" in html)
check("기부 안내는 목록 바로 아래", guide.index('</ol>') < guide.index('id="guideDonate"')
      < guide.index('id="guideName"'))
check("완주 2,700원 = 21일 적립 규칙", (21 * 100) + (100 * min(4, 21 // 5)) + 200 == 2700,
      21 * 100 + 100 * min(4, 21 // 5) + 200)

print("[1c] 공유하기 하나 · 공유 창 바 하나('친구와 함께 감사로 기부하기')")
hud = html.split('<div class="hud-actions">')[1].split("</div>")[0]
check("상단 알약 3개(공유·기록·음악)", hud.count('class="pill') == 3, hud.count('class="pill'))
check("잊지 않게 알림 받기 바 — 🔔 포함", 'class="alarm-bar"' in html and "🔔" in html
      and "잊지 않게 알림 받기" in html and 'href="api/alarm.ics"' in html)
hud_block = html.split('<div class="hud hud-top">')[1].split('<div class="visit-bar"')[0]
check("알림 바는 상단 맨 위·알약 줄 위", hud_block.index('class="alarm-bar"') < hud_block.index('hud-actions'))
check("알림 바 크림·금빛 스타일", '.alarm-bar{' in html and '#FFF8E8' in html
      and 'font-size:15px' in html and 'height:42px' in html)
check("상단 공유하기 알약", 'id="inviteBtn"' in hud and ">공유하기<" in hud)
check("친구 초대·웹 공유 알약은 없음", 'id="webShareBtn"' not in html
      and ">친구 초대<" not in html and ">웹 공유<" not in html)
invite_block = html.split('id="inviteModal"')[1].split('id="alarmModal"')[0]
check("공유 창은 바 하나", invite_block.count('class="share-choice') == 1 and 'id="inviteShare"' in html)
check("바 문구는 상무님 표현 그대로", "친구와 함께 감사로 기부하기" in html)
check("보조 설명 한 줄", "이 링크로 들어온 친구의 감사가 내 트리에 함께 보여요" in html)
check("웹만 공유 버튼은 사라졌다", "내 감사는 숨기고 웹만 추천하기" not in html
      and 'id="inviteWebShare"' not in html and "shareCleanTree" not in html)
check("공유는 초대 링크", "var url = inviteUrl();" in html and "navigator.share" in html
      and "초대 링크를 복사했어요" in html)
check("공유 시트 제목이 기부 취지", "title: '친구와 함께 감사로 기부하기'" in html)
check("공유 본문에 기부 한 줄", "감사 한 줄이 아픈 아이들에게 기부가 돼요" in html)
check("공유 버튼 연결", "$('inviteShare').addEventListener('click', shareInvite)" in html)

print("[1c-2] 문 화면 위 '외부 브라우저로 열기' 안내 바")
check("안내 바는 문 화면 위(본문 맨 앞)", html.index('id="inappBar"') < html.index('id="intro"')
      and html.index('id="inappBar"') < html.index('id="bgm"'))
check("문구 그대로", "인스타·카톡 안에서는 저장이 안 될 수 있어요." in html)
check("버튼 그대로", 'id="inappCopy"' in html and ">외부 브라우저로 열기<" in html)
check("홈 화면 추가 안내 한 줄", "열린 화면에서 '홈 화면에 추가'를 누르면 앱처럼 열려요" in html)
check("복사 후 토스트", "주소를 복사했어요. 사파리·크롬에 붙여 열어 주세요" in html)
check("우회 스킴 없음", "instagram://" not in html and "kakaotalk://" not in html)
check("문 화면을 바 높이만큼 내린다", "body.inapp-on .intro-scene{" in html
      and "--inapp-h, 72px" in html)
check("iOS 사파리 홈 화면 한 줄 모드", "홈 화면에 추가하면 앱처럼 열려요" in html
      and "(display-mode: standalone)" in html)
check("닫기 기억(인앱·홈 각각)", "gt_inapp_off" in html and "gt_home_off" in html)

print("[1c-3] 재방문자는 안내 카드 없이 문만 눌러 입장")
check("안내 카드는 기본이 닫힘", '<div class="intro" id="intro">' in html)
check("이름이 있으면 카드를 건너뛴다", "if (PREVIEW || demoView || myTitle) skipGuide();" in html
      and "function showGuide()" in html and "function skipGuide()" in html)
check("서버 응답 전에는 문을 열지 않는다", "var guideKnown = false;" in html
      and "if (!guideKnown || guideOn || inGuide(ev)) return;" in html)
check("서버가 없으면 카드를 보여 준다", "guideKnown = true;\n        showGuide();" in html)
check("서버가 늦으면 2.5초 뒤 카드", "}, 2500);" in html and "if (guideKnown) return;" in html)

print("[1d] 감사 10자 제한·글자 수 안내")
check("10자 규칙 상수", "MIN_CHARS = 10" in html)
check("실시간 글자 수", "MIN_CHARS + '자 이상 · 지금 ' + n + '자'" in html
      and "MIN_CHARS + '자 이상 적어 주세요'" in html)
check("짧은 감사 안내", "MIN_CHARS + '자 이상 적어 주세요 (현재 ' + short + '자)'" in html)
check("짧아도 단추는 눌린다(누르면 이유를 보여 준다)",
      "btn.disabled = filledLines() < LINES_MAX;" in html)
check("글자 수 안내 글씨 확대", ".line.single .line-count{font-size:13.5px" in html
      and ".line-count.short{color:#FFAD93" in html)

print("[1e] 상단 참여자 요약·완주 가드")
check("상단 둘째 줄 요소", 'id="hudStatSub"' in html and "hud-stat-sub" in html)
check("전체 참여자 문구", "function friendLine" in html
      and "'미안이 친구들 <b>' + (Number(people) || 0) + '명</b>이 '" in html
      and "(past ? '함께했습니다' : '함께하고 있어요')" in html
      and "sub.innerHTML = friendLine(people)" in html)
check("편지 요약 줄", 'id="dnSum"' in html and "sum.innerHTML = friendLine(lastStatsPeople)" in html)
check("완주·10일 이상 숫자는 빼고 한 줄로", "명 참여 · 21일 완주 " not in html and "명 · 10일 이상 " not in html
      and 'id="endedSum"' in html and "sum.innerHTML = friendLine(lastStatsPeople)" in html)
check("완주 가드 함수", "function finishUnlocked" in html and "ornamentCount() >= SLOT_TOTAL" in html)
check("완주 가드 문구", "21일을 모두 채운 완주자만 인증서를 받을 수 있어요." in html)
check("showDone·showCert 모두 가드", html.count("if (!finishUnlocked()) { toast(NOT_FINISHED); return; }") == 2,
      html.count("if (!finishUnlocked()) { toast(NOT_FINISHED); return; }"))
check("미리보기 이름 파라미터", "var PREVIEW_NAME = ''" in html
      and "myTitle = PREVIEW_NAME || (PREVIEW === 'ended' ? '미안이' : '하준맘')" in html)
check("둘러보기 링크는 내 ID를 바꾸지 않는다", "var demoView = false" in html and "if (!demoView) localStorage.setItem(WEB_UID_KEY, WEB_UID)" in html)

print("[1g] 상장 이름 강조 · 마무리 인사 · 인스타 링크")
# 1) 상장 이름만 딥 버건디
check("상장 이름 span", '<span class="cert-who">' in html and ".cert-who{color:#7c1521;}" in html)
check("상장 이름 줄이 span 으로 다시 그려진다", "who.className = 'cert-who'" in html and "nm.appendChild(who)" in html)
check("캔버스도 이름만 버건디", "function drawCertName" in html and "function runText" in html
      and "parts = [full.slice(0, at), name, full.slice(at + name.length)]" in html)
check("캔버스 이름 줄은 전용 함수로", "if (sel === '.cert-name') { drawCertName(paper.querySelector('.cert-name')); return; }" in html)
# 2) 26일 이후 미완주자 마무리 인사
check("마무리 모달 요소", 'id="endedModal"' in html and 'id="endedLead"' in html
      and 'id="endedSum"' in html and 'id="endedRecords"' in html and 'id="endedClose"' in html)
check("마무리 인사도 같은 인사", "안녕하세요 박미안입니다" in html
      and html.count("안녕하세요 박미안입니다") >= 2, html.count("안녕하세요 박미안입니다"))
check("인증서 안 열림 안내", "21일 완주를 채우지 못해 완주 인증서는 열리지 않지만," in html
      and "그동안 적어 둔 감사는 언제든 다시 열어볼 수 있어요." in html)
check("마무리 안내 요소에 id", 'id="endedQuote"' in html and "$('endedQuote')" in html)
check("기부 금액 안내(일수 상관없이 전액)", "+ days + '일 동안 감사를 남기며 모으신 ' + wonTxt(myEarn().total)"
      in html and "은 아픈 아이들에게 꼭 기부됩니다." in html and "if (days > 0)" in html)
check("10일 제한 문구는 없다", "10일 이상 채우지 못해" not in html
      and "10일 이상만" not in html)
check("10일 = 1,200원 기준", "var EARN_PER = 100, EARN_STEP = 5, EARN_BONUS = 100" in html
      and "var bonus = EARN_BONUS * Math.min(4, Math.floor(n / EARN_STEP));" in html
      and (10 * 100 + 100 * min(4, 10 // 5)) == 1200)
check("미리보기 일수 파라미터", "var PREVIEW_DAYS = 10" in html and "days=(\\d{1,2})" in html
      and "previewFill().slice(0, PREVIEW_DAYS)" in html)
check("마무리 화면 참여 현황은 과거형", "sum.innerHTML = friendLine(lastStatsPeople, true)" in html
      and '미안이 친구들 <b>0</b>명이 함께했습니다' in html)
check("종료 판정은 1일차+21일", "function isCampaignEnded" in html and "s + SLOT_TOTAL * 86400000" in html)
check("미완주자에게만 (완주자는 산타·편지·인증서 먼저)", "if (Math.min(SLOT_TOTAL, entries.length) >= SLOT_TOTAL) return;" in html
      and "function armEnded" in html and "armEnded(1600)" in html)
check("세션당 한 번만", "gt_v8_ended_seen" in html and "sessionStorage.setItem(KEY_ENDED" in html)
check("?preview=ended 지원", "PREVIEW === 'ended'" in html and "미리보기 · 마무리 인사" in html
      and "setTimeout(showEnded, 350)" in html)
check("기록 패널 열기", "$('endedRecords').addEventListener('click', function () { hideEnded(); openRecords(); })" in html)
check("하트 이모지 없음", not any(h in html for h in ("♥", "❤", "💗", "💖", "💕")))
# 3) 개발자 인스타그램 링크 — 마무리 화면 + 완주 편지
INSTA = 'href="https://www.instagram.com/hajunmom_daily" target="_blank" rel="noopener noreferrer"'
check("마무리 화면 인스타 링크", 'id="endedInsta"' in html and INSTA in html)
check("완주 편지 인스타 링크", 'id="doneInsta"' in html and "개발자 인스타그램 구경가기" in html
      and html.count(INSTA) >= 2, html.count(INSTA))
check("편지 링크도 편지 버튼 모양", "a.lt-btn{text-decoration:none;" in html)
check("기부 전달·인증 안내 문구", "기부 전달 및 인증은 하준맘 인스타그램에서 확인하세요." in html
      and html.count("기부 전달 및 인증은 하준맘 인스타그램에서 확인하세요.") == 2,
      html.count("기부 전달 및 인증은 하준맘 인스타그램에서 확인하세요."))
check("안내 문구가 두 화면 링크 위에", 'class="lt-insta-note"' in html and 'class="ended-insta-note"' in html)

print("[1h] 12월 26일 이후 — 감사 여정 마감 잠금")
check("마감 판정 함수", "function isCampaignEnded" in html and "kstTodayUTC() >= s + SLOT_TOTAL * 86400000" in html)
check("1일차를 모르면 개막일 12/5 기준", "if (s == null) s = Date.UTC(2026, 11, 5);" in html)
check("마감 안내 문구", "12월 25일로 감사 여정이 마감되었어요." in html)
check("장식 누를 때 막는다", "if (!full && isCampaignEnded()) { toast(ENDED_MSG); return; }" in html)
check("감사 쓰기 창도 막는다", "if (isCampaignEnded()) { toast(ENDED_MSG); return; }" in html)
check("지난 날짜 소급도 같은 길에서 막힌다", "openSheetNew(null, o.id, null, miss[0])" in html
      and "function openSheetNew(pos, ornType, draftLines, dayISO) {" in html)
check("저장 직전 한 번 더 막는다", "자리를 고르는 사이 자정이 지났을 수 있다" in html)
check("트레이 안내도 마감 문구", "} else if (isCampaignEnded() && !full) {" in html)
check("완주자 편지·인증서는 그대로", "function finishUnlocked" in html
      and html.count("if (!finishUnlocked()) { toast(NOT_FINISHED); return; }") == 2)
check("기록 보기는 잠그지 않는다", "endedRecords').addEventListener('click', function () { hideEnded(); openRecords(); }" in html)
check("12/5 + 21일 = 12/26 00:00",
      (datetime(2026, 12, 5, tzinfo=timezone.utc) + timedelta(days=21)).date().isoformat() == "2026-12-26")

print("[1f] 인앱 브라우저 안내 — 상단 바 하나로 통합")
check("인앱 안내띠 요소", 'id="inappBar"' in html and 'id="inappClose"' in html)
check("인앱 안내 문구", "인스타·카톡 안에서는 저장이 안 될 수 있어요." in html)
check("인앱 바 버튼은 '외부 브라우저로 열기'", '>외부 브라우저로 열기<' in html)
check("인앱 UA 감지", "function inappNotice" in html and "navigator.userAgent" in html
      and all(t in html for t in ("KAKAOTALK", "Instagram", "FBAN", "FBAV", "NAVER", "Line\\/", "Twitter")))
check("일반 브라우저는 숨김(기본 hidden)", 'class="inapp-bar" id="inappBar" hidden' in html)
check("닫기 기억", "gt_inapp_off" in html)

print("[1i] BGM 자동재생 — 아이폰에서 문을 열면 음악이 난다")
check("audio 태그에 곡 주소가 처음부터 박혀 있다",
      '<audio id="bgm" src="bgm-jazz.mp3" loop preload="auto" playsinline></audio>' in html)
check("음악 저장 키 v12 (기본 켜짐으로 한 번 초기화)", "var KEY_MUSIC = 'gt_v12_music';" in html)
check("같은 곡이면 src 를 다시 대입하지 않는다",
      "function bgmTrackName()" in html and "if (bgmTrackName() !== want) {" in html)
check("load() 는 곡이 바뀔 때만", "bgm.load();" in html
      and html.split("function bgmSetTrack", 1)[1].split("bgm.addEventListener('ended'", 1)[0].count("bgm.load();") == 1)
check("첫 제스처를 pointerdown·touchstart 부터 듣는다",
      "['pointerdown', 'touchstart', 'pointerup', 'touchend', 'click', 'keydown']" in html)
check("재생에 성공해야 리스너를 걷는다",
      "function disarmBgmRetry()" in html and "paintMusic(); disarmBgmRetry(); fadeBgmUp();" in html)
check("실패하면 다시 걸어 둔다", "musicOn = false; bgmBlocked = true; paintMusic(); armBgmRetry();" in html
      and "if (!musicOffByUser) { bgmBlocked = true; armBgmRetry(); }" in html)
check("시작 볼륨 0.25 (0 에서 올리지 않는다)", "var BGM_START_VOL = 0.25;" in html and "bgm.volume = 0;" not in html)
check("문 영상 뒤·앱 복귀 때 스스로 다시 켠다", "function ensureBgm()" in html
      and "setTimeout(ensureBgm, 900);" in html and "d.addEventListener('pageshow'" in html)
check("사용자가 끈 뒤에는 터치해도 켜지 않는다", "if (musicOffByUser) { disarmBgmRetry(); return; }" in html
      and "if (musicOffByUser) return;" in html)
check("검사용 상태 훅", "window.__gtAudio = function ()" in html)
check("BGM 점검 스크립트", os.path.exists("tools/bgm_check.py"))

print("[1j] 매일 감사 알람 — .ics 캘린더")
r = c.get("/api/alarm.ics")
ics = r.get_data(as_text=True)
ct = r.headers.get("Content-Type", "")
check(".ics 200", r.status_code == 200, r.status_code)
check(".ics 는 text/calendar", ct.startswith("text/calendar"), ct)
check(".ics 파일 이름 헤더", 'filename="gratitude-alarm.ics"' in r.headers.get("Content-Disposition", ""),
      r.headers.get("Content-Disposition"))
check("VCALENDAR·VEVENT", ics.startswith("BEGIN:VCALENDAR") and "BEGIN:VEVENT" in ics
      and ics.strip().endswith("END:VCALENDAR"))
check("제목", "SUMMARY:오늘의 감사 한 줄 쓰기" in ics)
check("매일 반복·12월 25일까지", "RRULE:FREQ=DAILY;UNTIL=20261225T145959Z" in ics)
check("한국시간 20:00~20:10", "DTSTART;TZID=Asia/Seoul:" in ics and "T200000" in ics and "T201000" in ics
      and "TZID:Asia/Seoul" in ics)
check("정각 알림", "TRIGGER:PT0M" in ics and "BEGIN:VALARM" in ics)
check("주소", "https://december-gratitude-tree.onrender.com" in ics)
check("줄바꿈 CRLF", "\r\n" in ics)
check("알람 버튼", 'id="alarmBtn"' in html and "잊지 않게 알림 받기" in html
      and 'href="api/alarm.ics"' in html)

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
check("목록에 내 방은 안 들어간다(화면이 따로 넣는다)", all(x["userId"] != "u1" for x in rooms), rooms)
check("다른 모임 사람도 목록에 보인다(전체 공개)", any(x["userId"] == "u2" for x in rooms), rooms)
r = c.get("/api/room/u2", headers=H("u1", "g1"))
check("다른 모임 방도 열린다(전체 공개)", r.status_code == 200, r.status_code)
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

print("[8b] 공유 링크 — 남의 방으로 들어가지 않는다(프런트 규칙 + 방 제목 주인)")
check("?me= 는 이 폰에 주인이 없을 때만",
      "var meLinkRestored = !!(meFromLink && !savedUid && !demoView);" in html
      and "} else if (meLinkRestored) {" in html)
check("이미 주인이 있으면 링크 주인으로 안 바꿈",
      "var meLinkForeign = !!(meFromLink && savedUid && !demoView && savedUid !== meFromLink);" in html
      and "} else if (meLinkForeign) {\n      /* 내 방이 이미 있는 폰 — 링크의 주인으로 바꾸지 않는다. */\n      WEB_UID = savedUid;" in html)
check("남의 링크에 딸린 모임으로도 안 감아탄다", "if (meLinkForeign) groupFromLink = '';" in html)
check("저장이 막힌 브라우저는 링크 주인을 안 이어받음",
      "WEB_UID = demoView ? (meFromLink || newWebUid()) : newWebUid();" in html)
check("주소의 ?me= 는 지운다", "mu.searchParams.delete('me');" in html)
check("한 줄 안내", "'지인분 트리 링크라 내 트리로 열었어요'" in html)
check("인앱 배너 복사는 깨끗한 기본 주소",
      "var url = cleanTreeUrl();" in html.split("$('inappCopy')", 1)[1].split("})();", 1)[0])
inapp_block = html.split("$('inappCopy')", 1)[1].split("})();", 1)[0]
check("인앱 배너는 복구·초대 링크를 복사하지 않는다",
      "myRoomUrl()" not in inapp_block and "inviteUrl()" not in inapp_block)
check("인앱 배너 문구", "열린 화면에서 '홈 화면에 추가'를 누르면 앱처럼 열려요" in html
      and ">외부 브라우저로 열기<" in html)
check("복구 버튼은 내 기기 전용이라고 밝힌다",
      "내 폰이 바뀌었을 때만 쓰는 링크예요. 친구에게 보내는 링크가 아니에요." in html
      and "내 폰 복구용 링크를 복사했어요. 친구에게는 보내지 마세요" in html)
check("친구 초대 링크에는 me= 가 없다", "/[?&]me=/.test(inviteUrl())" in html
      or "u.searchParams.delete('me');" in html)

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

print("[11] /api/stats — 전체 참여자 합계")

def stats_of(headers=None):
    r = c.get("/api/stats", headers=headers or {})
    return r.get_json()

# 지금까지 쌓인 방: u1 2일 · u21 21일 · uold 21일 · u2 1일 · ub 2일 · uc 21일
st = stats_of()
check("전체 참여자 6명 + 기본 참여자 13,935명", st.get("people") == gt.PEOPLE_BASE + 6, st)
check("21일 완주 3명", st.get("finished") == 3, st)
check("10일 이상 3명", st.get("tenPlus") == 3, st)
check("첫날부터 전액 합산 8,600원 + 기본 후원금 100만 원",
      st.get("total") == gt.DONATION_BASE + 8600, st)

# 모임을 넘겨도·다른 모임으로 들어와도 같은 전체 합계
check("group 파라미터를 넘겨도 전체 합계",
      stats_of(H("u1", "g1")) == st, stats_of(H("u1", "g1")))
check("모임 없이 들어와도 전체 합계", stats_of(H("guest", "")) == st, stats_of(H("guest", "")))

# 첫날부터 합산 — 9일(1,000원)도 합계에 바로 들어간다
c.get("/admin/set-start?token=test-token-123&group=gstat&date=" + START5)
r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("s9_%d" % i, 8 - i) for i in range(9)]}),
           headers=H("us9", "gstat"))
check("9일 참여자 저장 200", r.status_code == 200, r.get_data(as_text=True)[:200])
st = stats_of()
check("참여자 7명으로 늘어난다(+ 기본 참여자 13,935명)", st.get("people") == gt.PEOPLE_BASE + 7, st)
check("9일 1,000원을 더한다 → 기본 후원금 + 9,600원",
      st.get("total") == gt.DONATION_BASE + 9600, st)
check("완주·10일 이상은 그대로", st.get("finished") == 3 and st.get("tenPlus") == 3, st)

r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("s10_%d" % i, 9 - i) for i in range(10)]}),
           headers=H("us10", "gstat"))
check("10일 참여자 저장 200", r.status_code == 200, r.get_data(as_text=True)[:200])
st = stats_of()
check("참여자 8명으로 늘어난다(+ 기본 참여자 13,935명)", st.get("people") == gt.PEOPLE_BASE + 8, st)
check("10일 이상 4명", st.get("tenPlus") == 4, st)
check("10일 1,200원을 더한다 → 기본 후원금 + 10,800원",
      st.get("total") == gt.DONATION_BASE + 10800, st)
check("기본 후원금 845만 원(100만+친구들 300만+100만+추가 345만)", gt.DONATION_BASE == 8450000, gt.DONATION_BASE)
check("기본 참여자 13,935명", gt.PEOPLE_BASE == 13935, gt.PEOPLE_BASE)
check("1일 차부터 기부 합산", gt.MIN_DONATION_DAYS == 1, gt.MIN_DONATION_DAYS)
check("감사 본문은 응답에 없다", "감사" not in json.dumps(st, ensure_ascii=False), st)

# 저장 응답에 최신 합계가 실린다 + ?fresh=1 은 5초 캐시를 건너뛴다
st_before = stats_of()
r = c.post("/api/entries", data=json.dumps({"entries": [day_entry("sfresh", 0)]}), headers=H("usf", "gfresh"))
saved = r.get_json() or {}
check("저장 응답에 stats", isinstance(saved.get("stats"), dict), saved)
check("응답 합계가 바로 반영", saved.get("stats", {}).get("people") == st_before.get("people") + 1,
      (saved.get("stats"), st_before))
check("응답 합계에 본문은 없다", "감사" not in json.dumps(saved.get("stats") or {}, ensure_ascii=False),
      saved.get("stats"))
gt._stats_cache["at"] = int(time.time() * 1000)
gt._stats_cache["data"] = {"total": 1, "people": 1, "finished": 0, "tenPlus": 0}
fresh = c.get("/api/stats?fresh=1").get_json()
check("fresh=1 은 캐시를 건너뛴다", fresh.get("people") == st_before.get("people") + 1, fresh)
check("fresh=1 결과는 캐시에 다시 담긴다", gt._stats_cache["data"] == fresh, gt._stats_cache)

print("[12] 대량 접속 대비 — WAL·통계 5초 캐시")
con = gt._db()
try:
    mode = con.execute("PRAGMA journal_mode").fetchone()[0]
finally:
    con.close()
check("SQLite WAL 켜짐", str(mode).lower() == "wal", mode)
check("통계 캐시 TTL 5초", gt.STATS_TTL_MS == 5000, gt.STATS_TTL_MS)

gt._stats_invalidate()
first = stats_of()
at1 = gt._stats_cache["at"]
same = stats_of()
check("5초 안에는 DB를 다시 읽지 않는다", same == first and gt._stats_cache["at"] == at1, (same, first))

# API를 거치지 않은 직접 쓰기 → 캐시는 그대로(옛 값)
con = gt._db()
now_ms = int(time.time() * 1000)
con.execute("INSERT OR REPLACE INTO rooms (user_id, group_id, title, updated_at) VALUES ('ucache','gcache','',?)", (now_ms,))
con.execute("INSERT OR REPLACE INTO ornaments (user_id, group_id, orn_id, pos, slot, orn, x, y, depth, created_at)"
            " VALUES ('ucache','gcache','oc1',0,0,'04',50,40,0.5,?)", (now_ms,))
con.execute("INSERT OR REPLACE INTO lines (user_id, group_id, orn_id, pos, line_id, text, q, created_at)"
            " VALUES ('ucache','gcache','oc1',0,'l1','캐시 확인용 감사','',?)", (now_ms,))
con.commit()
con.close()
check("캐시가 살아 있는 동안은 옛 숫자", stats_of() == first, stats_of())

# TTL이 지나면 다시 센다
gt._stats_cache["at"] = 0
fresh = stats_of()
check("TTL 5초가 지나면 새 숫자", fresh.get("people") == first.get("people") + 1, (fresh, first))

# 앱이 감사를 저장하면 캐시를 바로 비운다
r = c.post("/api/entries", data=json.dumps({"entries": [entry("cache2", "캐시 무효화 감사")]}), headers=H("ucache2", "gcache"))
check("새 감사 저장 200", r.status_code == 200, r.get_data(as_text=True)[:200])
check("저장 직후 캐시를 비운다", gt._stats_cache["data"] is None, gt._stats_cache)
check("저장한 참여자가 바로 반영", stats_of().get("people") == fresh.get("people") + 1, stats_of())

print("[13] 관리자 현황(/admin/dashboard)")
import re as _re


def dash_val(page, elem):
    m = _re.search(r'id="%s"[^>]*>([^<]*)<' % elem, page)
    return (m.group(1) or "").replace(",", "").strip() if m else ""


check("열쇠 없으면 403", c.get("/admin/dashboard").status_code == 403)
check("틀린 열쇠 403", c.get("/admin/dashboard?token=nope").status_code == 403)
r = c.get("/admin/dashboard?token=test-token-123")
h = r.get_data(as_text=True)
check("맞는 열쇠 200", r.status_code == 200, r.status_code)
check("HTML 로 온다", "text/html" in (r.headers.get("Content-Type") or ""), r.headers.get("Content-Type"))
check("폰에서 캐시하지 않는다", "no-store" in (r.headers.get("Cache-Control") or ""),
      r.headers.get("Cache-Control"))
check("헤더 토큰도 통한다",
      c.get("/admin/dashboard", headers={"X-Admin-Token": "test-token-123"}).status_code == 200)
check("모바일 메타", 'name="viewport"' in h and "width=device-width" in h)
check("카드 네 장", all(t in h for t in ("참여자", "모금액", "21일 완주", "쓴 감사")))
check("새로고침 버튼", 'id="refreshBtn"' in h and "새로고침" in h)
check("자동 새로고침 30초", 'id="autoRefresh"' in h and "setInterval(reload,30000)" in h)
check("마지막 조회 시각", "마지막 조회" in h and "(한국 시간)" in h)
check("날짜별 추이 표", "날짜별 추이" in h and "<th>새 참여</th>" in h
      and "<th>누적 모금</th>" in h)
check("오늘 한국 날짜", "오늘 " + gt._day_label(datetime.now(gt.KST).date()) in h)

st = c.get("/api/stats?fresh=1").get_json()
exp_lines = len(c.get("/admin/export?token=test-token-123").get_json()["lines"])
check("참여자 수 = 통계", dash_val(h, "vPeople") == str(st["people"]), (dash_val(h, "vPeople"), st))
check("모금액 = 통계", dash_val(h, "vTotal") == str(st["total"]), (dash_val(h, "vTotal"), st["total"]))
check("완주자 = 통계", dash_val(h, "vFinished") == str(st["finished"]), (dash_val(h, "vFinished"), st))
check("쓴 감사 = 줄 수", dash_val(h, "vGratitudes") == str(exp_lines),
      (dash_val(h, "vGratitudes"), exp_lines))
check("오늘 숫자가 나온다", dash_val(h, "vTodayPeople").isdigit()
      and dash_val(h, "vTodayGratitudes").isdigit(), h[:200])
check("감사 원문은 안 나온다", "캐시 무효화 감사" not in h and "캐시 확인용 감사" not in h)
check("방 제목도 안 나온다", "미안이" not in h)

check("JSON 열쇠 없으면 403", c.get("/admin/dashboard.json").status_code == 403)
rj = c.get("/admin/dashboard.json?token=test-token-123")
check("JSON 200", rj.status_code == 200, rj.status_code)
jd = rj.get_json()
check("JSON 참여자 = 통계", jd.get("people") == st["people"], (jd.get("people"), st))
check("추이 '새 참여'는 실제 인원 그대로(기본 11,935명은 누적에만)",
      sum(r["people"] for r in jd["trend"]) == st["people"] - gt.PEOPLE_BASE,
      (sum(r["people"] for r in jd["trend"]), st["people"]))
check("최신 날짜가 맨 위", jd["trend"][0]["date"] == jd["today"], jd["trend"][0])
check("누적 모금은 날짜가 갈수록 늘어난다",
      all(jd["trend"][i + 1]["total"] <= jd["trend"][i]["total"]
          for i in range(len(jd["trend"]) - 1)), jd["trend"][:3])
check("최소 일주일치 날짜", len(jd["trend"]) >= 7, len(jd["trend"]))
check("JSON 에 감사 본문 없음", "캐시 무효화 감사" not in json.dumps(jd, ensure_ascii=False))

print("[14] 초기화 주소는 없다 — 실수로 지워지지 않게")
check("reset-db 로는 지울 수 없다",
      c.post("/admin/reset-db?token=test-token-123&confirm=YES_CLEAR_TEST_DATA").status_code
      in (404, 405), c.post("/admin/reset-db").status_code)
check("데이터는 그대로", c.get("/api/stats?fresh=1").get_json()["people"] == st["people"],
      c.get("/api/stats?fresh=1").get_json())

print("[15] 점검용 방 — 제목 주인 규칙·빈 방 정리(집계 숫자를 흔들지 않게 맨 끝에서)")
# 방 제목은 그 방 주인 것만 바뀐다(서버는 헤더의 X-Web-User 만 본다).
c.post("/api/entries", data=json.dumps({"title": "방주인A",
      "entries": [entry("ta", "방 주인 A 의 감사입니다")]}), headers=H("room-a", "g1"))
c.post("/api/entries", data=json.dumps({"title": "방주인B",
      "entries": [entry("tb", "방 주인 B 의 감사입니다")]}), headers=H("room-b", "g1"))
c.post("/api/entries", data=json.dumps({"title": "침입자", "userId": "room-a",
      "entries": [entry("tb2", "방 주인 B 의 두번째 감사", days_ago=1)]}), headers=H("room-b", "g1"))
r = c.get("/api/room/room-a", headers=H("room-a", "g1"))
check("남의 uid 를 본문에 넣어도 남의 방 제목은 안 바뀐다",
      r.get_json().get("title") == "방주인A", r.get_json().get("title"))
r = c.get("/api/room/room-b", headers=H("room-b", "g1"))
check("내 방 제목만 바뀐다", r.get_json().get("title") == "침입자", r.get_json().get("title"))
check("남의 방 감사도 그대로", c.get("/api/room/room-a", headers=H("room-a", "g1"))
      .get_json().get("count") == 1)

print("[15b] 빈 방만 지울 수 있다")
check("열쇠 없으면 403", c.post("/admin/delete-empty-room?group=g1&user=room-a").status_code == 403)
c.post("/api/entries", data=json.dumps({"title": "빈방"}), headers=H("empty-1", "chk-room"))
r = c.post("/admin/delete-empty-room?token=test-token-123&group=g1&user=room-a")
check("감사 글이 있는 방은 409", r.status_code == 409, r.get_data(as_text=True)[:120])
check("그 방은 그대로", c.get("/api/room/room-a", headers=H("room-a", "g1")).status_code == 200)
r = c.post("/admin/delete-empty-room?token=test-token-123&group=chk-room&user=empty-1")
check("빈 방은 지운다", r.status_code == 200 and r.get_json().get("deleted") == 1,
      r.get_data(as_text=True)[:120])
check("지운 방은 사라짐", c.get("/api/me", headers=H("empty-1", "chk-room")).get_json()["title"] == "")


print("[16] 친구들 감사 — 같은 모임이면 전부 보인다(1촌 제한 없음)")
G = "rel1"
def save_rel(uid, title, ref=None, text="\uad00\uacc4 \uc810\uac80 \uac10\uc0ac\uc785\ub2c8\ub2e4"):
    body = {"title": title, "entries": [entry("r" + uid, text)]}
    if ref:
        body["refUid"] = ref
    return c.post("/api/entries", data=json.dumps(body), headers=H(uid, G)).status_code
check("상무 방 만들기", save_rel("me1", "나") == 200)
check("초대한 지인 방 만들기(from=나)", save_rel("friend1", "지인", ref="me1") == 200)
check("초대한 지인의 또 다른 초대(from=지인)", save_rel("friend2", "지인의친구", ref="friend1") == 200)
check("관계 없는 제3자 방", save_rel("stranger1", "모르는사람") == 200)

def ids(uid, group=G):
    return sorted(x["userId"] for x in c.get("/api/rooms", headers=H(uid, group)).get_json())

check("같은 모임의 방 전부", set(["friend1", "friend2", "stranger1"]) <= set(ids("me1")), ids("me1"))
check("제3자도 전부 본다", set(["friend1", "friend2", "me1"]) <= set(ids("stranger1")), ids("stranger1"))
check("초대 관계와 상관없이 보인다(2촌도 포함)", "friend2" in ids("me1"))
check("내 방은 목록에 안 들어간다(화면이 따로 넣는다)", "me1" not in ids("me1"))
check("제3자도 내 방을 연다", c.get("/api/room/me1", headers=H("stranger1", G)).status_code == 200)
check("제3자도 지인 방을 연다", c.get("/api/room/friend1", headers=H("stranger1", G)).status_code == 200)
check("2촌 방도 열린다", c.get("/api/room/friend2", headers=H("me1", G)).status_code == 200)
check("다른 모임에서도 내 방을 연다(모임 제한 없음)",
      c.get("/api/room/me1", headers=H("outsider", "other-group")).status_code == 200)
check("다른 모임에서도 같은 목록을 본다",
      ids("outsider", "other-group") == ids("outsider"), (len(ids("outsider", "other-group")), len(ids("outsider"))))
check("모임 없이(기본 주소) 들어와도 같은 목록", ids("nout", "") == ids("nout"), len(ids("nout")))
check("없는 방은 404", c.get("/api/room/no-such-room", headers=H("me1", G)).status_code == 404)
c.post("/api/entries", data=json.dumps({"title": "이름만", "entries": []}), headers=H("nameonly", G))
check("이름만 있는 방은 404", c.get("/api/room/nameonly", headers=H("me1", G)).status_code == 404)
check("이름만 있는 방은 목록에도 없다", "nameonly" not in ids("me1"))
_check_multi = c.post("/api/entries", data=json.dumps({"title": "옛방이름", "entries": [entry("mm", "옛 모임 감사입니다")]}), headers=H("multi", "g-old"))
c.post("/api/entries", data=json.dumps({"title": "새방이름", "entries": []}), headers=H("multi", "g-new"))
_ids_multi = [x for x in c.get("/api/rooms", headers=H("me1", G)).get_json() if x["userId"] == "multi"]
check("새 모임에 이름만 남겨도 옛 감사가 보인다", len(_ids_multi) == 1 and _ids_multi[0]["count"] == 1,
      _ids_multi)
check("그 방을 열면 옛 모임 감사가 나온다",
      c.get("/api/room/multi", headers=H("me1", G)).get_json().get("count") == 1)
check("목록에는 감사 본문이 없다",
      "관계 점검 감사입니다" not in c.get("/api/rooms", headers=H("me1", G))
      .get_data(as_text=True))
_rooms = c.get("/api/rooms", headers=H("me1", G)).get_json()
check("목록 항목은 이름·개수·시각만", all(set(x) == {"userId", "title", "count", "lastAt"} for x in _rooms))
check("목록은 최근 활동 순", [x["lastAt"] for x in _rooms] == sorted([x["lastAt"] for x in _rooms], reverse=True))
r = c.get("/api/rooms", headers={"X-Web-User": "me1", "X-Group-Id": G, "X-Demo": "1"})
check("?demo=1 보기 화면은 친구 목록을 안 받는다", r.get_json() == [], r.get_json())

print("[16b] 초대 관계(ref_uid)는 적히기만 하고 노출 범위에는 안 쓴다")
import sqlite3  # noqa: E402
def refs_of(group):
    con = sqlite3.connect(os.path.join(TMP, "gratitude.sqlite3"))
    try:
        return dict(con.execute("SELECT user_id, ref_uid FROM rooms WHERE group_id = ?", (group,)).fetchall())
    finally:
        con.close()
refs = refs_of(G)
check("from= 은 그대로 적혀 있다", refs.get("friend1") == "me1" and refs.get("friend2") == "friend1", refs)
save_rel("friend1", "지인", ref="stranger1")
check("이미 있는 방의 초대 관계는 안 바뀐다", refs_of(G).get("friend1") == "me1", refs_of(G).get("friend1"))
check("ref 가 바뀌어도 목록은 그대로(전부 보인다)",
      set(["friend1", "friend2", "stranger1"]) <= set(ids("me1")), ids("me1"))
save_rel("selfref", "나", ref="selfref")
check("자기 자신을 초대로 적지 않는다", refs_of(G).get("selfref") == "", refs_of(G).get("selfref"))

print("[16c] 옛 방 채우기(/admin/backfill-ref) — 데이터만 채우고 노출은 그대로")
check("열쇠 없으면 403", c.post("/admin/backfill-ref?group=rel1&ref=me1").status_code == 403)
c.post("/api/entries", data=json.dumps({"title": "옛방", "entries": [entry("rold", "초대 관계 없이 만든 옛 감사")]}), headers=H("oldroom", G))
check("옛 방도 목록에 보인다", "oldroom" in ids("me1"), ids("me1"))
r = c.post("/admin/backfill-ref?token=test-token-123&group=rel1&ref=me1")
check("채우기 성공", r.status_code == 200 and r.get_json().get("updated", 0) >= 1, r.get_data(as_text=True)[:160])
check("채운 뒤에도 목록 그대로", "oldroom" in ids("me1"), ids("me1"))
con2 = sqlite3.connect(os.path.join(TMP, "gratitude.sqlite3"))
other_refs = dict(con2.execute("SELECT user_id, ref_uid FROM rooms WHERE group_id <> ?", (G,)).fetchall())
con2.close()
check("다른 모임의 초대 관계는 안 건드린다", all(v != "me1" or k == "loadme" for k, v in other_refs.items()
      ) if other_refs else True, other_refs)
check("옛 방 감사는 그대로", c.get("/api/room/oldroom", headers=H("me1", G)).get_json().get("count") == 1)

print("[17] 목록 상한 5,000 — 감사를 쓴 방으로 채우고, 본문은 안 싣는다")
check("서버 목록 상한 5,000", gt.MAX_ROOMS == 5000, gt.MAX_ROOMS)
check("화면은 150개씩 그린다", "var ROOMS_PAGE = 150;" in html and "function showMoreRooms" in html
      and "more.id = 'roomMore'" in html)
check("스크롤하면 이어서 그린다", "addEventListener('scroll'" in html and "showMoreRooms();" in html)
G17 = "many1"
names = []
for i in range(55):
    uid = "m%02d" % i
    st = c.post("/api/entries", data=json.dumps({"title": "친구%d" % i,
          "refUid": "bigme", "entries": [entry("o" + uid, "많은 친구 점검 감사 %d" % i)]} ),
          headers=H(uid, G17)).status_code
    if st == 200:
        names.append(uid)
check("친구 방 55개 만들기", len(names) == 55, len(names))
lst = c.get("/api/rooms", headers=H("bigme", G17)).get_json()
lst_ids = set(x["userId"] for x in lst)
check("상한 안이면 전부 나온다(50에서 안 잘림)", set(names) <= lst_ids, (len(names), len(lst_ids)))
check("빈 방이 섞여 목록이 줄지 않는다", all(x["count"] >= 1 for x in lst))
check("한 사람이 여러 모임에 있어도 목록엔 한 번만",
      len(lst_ids) == len(lst), (len(lst), len(lst_ids)))


print("[18] 이용 집계 — 접속·공유·전환")
check("핑 주소", "api/ping" in html and "startVisitHeartbeat" in html)
check("40~60초마다·화면이 보일 때만", "}, 45000);" in html and "if (!d.hidden) pingVisit();" in html)
check("핑은 실패해도 조용히", ".catch(function () {});" in html)
check("공유 집계 주소", "api/share" in html and "'invite'" in html and "'inapp'" in html
      and "'recover'" in html and "'clean'" not in html)
before_empty = c.get("/admin/dashboard.json?token=test-token-123").get_json()["emptyRooms"]
c.post("/api/ping", headers=H("visit-a", "gv"))
c.post("/api/ping", headers=H("visit-b", "gv"))
c.post("/api/ping", headers=H("visit-a", "gv"))
c.post("/api/ping", headers=H("visit-a", "gv2"))
c.post("/api/ping", headers={"X-Web-User": "visit-demo", "X-Group-Id": "gv", "X-Demo": "1"})
check("핑은 없어도 200", c.post("/api/ping").status_code == 200)
check("핑은 방을 만들지 않는다",
      all(x["userId"] != "visit-a" for x in c.get("/api/rooms", headers=H("visit-a", "gv")).get_json()))
dash = c.get("/admin/dashboard.json?token=test-token-123").get_json()
check("지금 보고 있는 사람 = 서로 다른 브라우저", dash["live"] >= 2, dash["live"])
check("데모 보기는 안 센다", dash["todayUV"] >= 2 and "visit-demo" not in json.dumps(dash))
check("누적 방문자", dash["totalUV"] >= 2, dash["totalUV"])
check("그룹별 방문에 gv", any(g["group"] == "gv" and g["visitors"] >= 2 for g in dash["groups"]),
      dash["groups"][:3])
for kind, uid in (("invite", "visit-a"), ("inapp", "visit-a"), ("recover", "visit-b"),
                  ("bogus", "visit-b")):
    c.post("/api/share", data=json.dumps({"kind": kind}), headers=H(uid, "gv"))
dash = c.get("/admin/dashboard.json?token=test-token-123").get_json()
check("오늘 공유 합계", dash["shareTodaySum"] >= 4, dash["shareToday"])
check("이상한 값은 초대 공유로", dash["shareToday"].get("invite", 0) >= 2, dash["shareToday"])
check("버튼별 구분", dash["shareToday"].get("inapp") == 1 and dash["shareToday"].get("recover") == 1,
      dash["shareToday"])
check("누적 공유", dash["shareTotalSum"] >= dash["shareTodaySum"], dash["shareTotalSum"])
check("그룹별 공유에 gv", any(g["group"] == "gv" and g["shares"] >= 4 for g in dash["shareGroups"]),
      dash["shareGroups"][:3])
c.post("/api/entries", data=json.dumps({"title": "이름만"}), headers=H("nameroom", "gv"))
dash2 = c.get("/admin/dashboard.json?token=test-token-123").get_json()
check("방만 만들고 안 쓴 사람", dash2["emptyRooms"] >= before_empty + 1, (before_empty, dash2["emptyRooms"]))
hr = c.get("/admin/dashboard?token=test-token-123").get_data(as_text=True)
check("대시보드에 지금 보는 사람", "지금 보고 있는 사람" in hr)
check("대시보드에 방문자·공유", "오늘 방문자" in hr and "누적 공유" in hr and "어느 버튼" in hr)
check("대시보드에 참여 전환", "방만 만들고 안 쓴 사람" in hr)
check("대시보드에 그룹별 표", "그룹별" in hr)
check("대시보드에 이름은 안 나온다", "이름만" not in hr and "방주인A" not in hr)

print("\n%d 통과 / %d 실패" % (ok, fail))
shutil.rmtree(TMP, ignore_errors=True)
raise SystemExit(1 if fail else 0)
