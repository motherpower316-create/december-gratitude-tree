# -*- coding: utf-8 -*-
"""BGM 자동재생 점검 — 플레이라이트 모바일(390×844)로 세 시나리오를 실제로 확인한다.

    python3 tools/bgm_check.py [URL] [--engine=chromium|webkit|both]

- chromium: --autoplay-policy=document-user-activation-required 로 iOS 처럼
  '사용자 제스처 없이는 소리 있는 재생 금지'를 그대로 만든다.
- webkit  : iOS 와 같은 엔진 계열(설치돼 있으면).
"""
import os
import sys

from playwright.sync_api import sync_playwright

NAME = os.environ.get("GT_TEST_NAME", "미연")
SCALE = float(os.environ.get("GT_WAIT_SCALE", "1"))   # 느린 라이브 서버에서는 2~3 으로


def W(ms):
    return int(ms * SCALE)

URL = "http://127.0.0.1:5099/"
ENGINES = ["chromium"]
for a in sys.argv[1:]:
    if a.startswith("--engine="):
        v = a.split("=", 1)[1]
        ENGINES = ["chromium", "webkit"] if v == "both" else [v]
    elif not a.startswith("--"):
        URL = a

IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")

# <audio>.load() 가 몇 번 불렸는지 센다 — 첫 제스처 안에서 load() 를 부르면 iOS 가 재생을 막는다
COUNT_LOAD = """
window.__loadCalls = 0;
(function () {
  var orig = HTMLMediaElement.prototype.load;
  HTMLMediaElement.prototype.load = function () { window.__loadCalls++; return orig.apply(this, arguments); };
})();
"""

# 아이폰 인앱 브라우저처럼, 정해진 시간까지는 play() 가 계속 막히게 만든다
BLOCK_PLAY = """
(function () {
  window.__blockPlayUntil = performance.now() + 8000;
  var orig = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    if (performance.now() < window.__blockPlayUntil) {
      var e = new Error('NotAllowedError');
      e.name = 'NotAllowedError';
      return Promise.reject(e);
    }
    return orig.apply(this, arguments);
  };
})();
"""

STATE = """() => {
  var b = document.getElementById('bgm');
  var btn = document.getElementById('musicBtn');
  return {
    paused: b.paused, ready: b.readyState, t: Math.round((b.currentTime || 0) * 10) / 10,
    srcAttr: b.getAttribute('src'), track: (window.__gtAudio ? window.__gtAudio().track : ''),
    volume: b.volume, btn: btn ? btn.textContent.trim() : '',
    stored: localStorage.getItem('gt_v12_music'),
    audio: window.__gtAudio ? window.__gtAudio() : null,
    loadCalls: window.__loadCalls, intro: document.getElementById('intro').className,
    entered: document.body.classList.contains('entered'),
    guide: document.getElementById('intro').classList.contains('guide-on')
  };
}"""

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


def new_page(browser, block_play=False):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                              has_touch=True, device_scale_factor=3, user_agent=IPHONE_UA,
                              locale="ko-KR")
    ctx.add_init_script(COUNT_LOAD)
    if block_play:
        ctx.add_init_script(BLOCK_PLAY)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
    return ctx, page, errors


STAGES = os.environ.get("GT_STAGES", "1234")


def run(engine, browser):
    if "1" in STAGES or "3" in STAGES:
        stage13(engine, browser)
    if "2" in STAGES:
        stage2(engine, browser)
    if "4" in STAGES:
        stage4(engine, browser)


def stage13(engine, browser):
    print("[%s] (1) 첫 방문 — 이름 적고 '감사의 문 열기'" % engine)
    ctx, page, errors = new_page(browser)
    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(W(2500))
    s0 = page.evaluate(STATE)
    check("HTML 에 src 가 박혀 있다", (s0["srcAttr"] or "").endswith("bgm-jazz.mp3"), s0["srcAttr"])
    check("곡이 미리 받아져 있다(readyState>=2)", s0["ready"] >= 2, s0)
    check("곡 이름이 bgm-jazz.mp3", s0["track"] == "bgm-jazz.mp3", s0["track"])
    check("문 앞에서는 아직 음악이 안 난다", s0["paused"] is True and s0["btn"] == "음악 켜기", s0)
    page.fill("#introNameInput", NAME)
    page.click("#guideCta")
    page.wait_for_timeout(W(6500))          # 문 영상(약 5.2초)이 끝나고 거실이 뜰 때까지
    s1 = page.evaluate(STATE)
    check("문을 열면 음악이 난다", s1["paused"] is False, s1)
    check("musicOn = true", bool((s1["audio"] or {}).get("musicOn")), s1["audio"] or {})
    check("버튼이 '음악 끄기'", s1["btn"] == "음악 끄기", s1["btn"])
    check("볼륨이 올라와 있다", s1["volume"] >= 0.25, s1["volume"])
    check("문 영상 뒤에도 끊기지 않고 이어진다", s1["t"] > 4.0, s1["t"])
    check("거실 화면까지 들어왔다", s1["entered"] is True, s1["intro"])
    check("첫 제스처에서 load() 를 부르지 않는다", s1["loadCalls"] == s0["loadCalls"],
          (s0["loadCalls"], s1["loadCalls"]))

    print("[%s] (3) 사용자가 직접 끄면 꺼진 채로 남는다" % engine)
    page.click("#musicBtn")
    page.wait_for_timeout(W(700))
    s2 = page.evaluate(STATE)
    check("음악이 꺼진다", s2["paused"] is True, s2)
    check("저장값이 off", s2["stored"] == "off", s2["stored"])
    check("버튼이 '음악 켜기'", s2["btn"] == "음악 켜기", s2["btn"])
    check("다시 켤 리스너도 걷혔다", (s2["audio"] or {}).get("armed") is False, s2["audio"])
    page.mouse.click(195, 500)
    page.mouse.click(195, 420)
    page.wait_for_timeout(W(1500))
    s3 = page.evaluate(STATE)
    check("화면을 더 눌러도 다시 켜지지 않는다", s3["paused"] is True and s3["stored"] == "off", s3)
    check("버튼도 '음악 켜기' 그대로", s3["btn"] == "음악 켜기", s3["btn"])

    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(W(2500))
    s4 = page.evaluate(STATE)
    check("새로고침해도 꺼진 채 시작", s4["paused"] is True and s4["stored"] == "off", s4)
    page.click("#guideCta")
    page.wait_for_timeout(W(2000))
    s5 = page.evaluate(STATE)
    check("문을 다시 열어도 꺼진 채", s5["paused"] is True and s5["btn"] == "음악 켜기", s5)
    page.click("#musicBtn")
    page.wait_for_timeout(W(1200))
    s6 = page.evaluate(STATE)
    check("버튼으로 다시 켜면 난다", s6["paused"] is False and s6["stored"] == "on", s6)
    check("JS 오류 없음", not errors, errors[:4])
    ctx.close()


def stage2(engine, browser):
    print("[%s] (2) 이미 문이 열린 상태 — 막혔던 음악이 한 번 탭에 켜진다" % engine)
    ctx, page, errors = new_page(browser, block_play=True)
    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(W(2000))
    page.fill("#introNameInput", NAME)
    page.click("#guideCta")
    page.wait_for_timeout(W(8500))          # 인트로가 끝난 뒤에도 play() 가 계속 막힌 상태
    b0 = page.evaluate(STATE)
    check("막힌 동안에는 음악이 안 난다", b0["paused"] is True, b0)
    check("다시 켤 리스너가 걸려 있다", (b0["audio"] or {}).get("armed") is True, b0["audio"])
    check("버튼은 '음악 켜기'", b0["btn"] == "음악 켜기", b0["btn"])
    check("문은 이미 열려 있다", b0["entered"] is True, b0["intro"])
    page.mouse.click(195, 500)           # 트리 쪽을 한 번 탭
    page.wait_for_timeout(W(1500))
    b1 = page.evaluate(STATE)
    check("트리를 한 번 누르면 음악이 켜진다", b1["paused"] is False, b1)
    check("musicOn = true · 버튼 '음악 끄기'",
          bool((b1["audio"] or {}).get("musicOn")) and b1["btn"] == "음악 끄기", b1["audio"] or {})
    check("JS 오류 없음", not errors, errors[:4])
    ctx.close()


def stage4(engine, browser):
    print("[%s] (4) 문 영상에 밀려 멈췄어도 스스로 돌아온다" % engine)
    ctx, page, errors = new_page(browser)
    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(W(2000))
    page.fill("#introNameInput", NAME)
    page.click("#guideCta")
    page.wait_for_timeout(W(1300))
    page.evaluate("document.getElementById('bgm').pause()")   # 영상·통화로 잠깐 멈춘 상황
    page.wait_for_timeout(120)          # 멈춘 직후에 읽는다(곧 스스로 돌아오므로)
    m0 = page.evaluate(STATE)
    check("멈췄다", m0["paused"] is True, m0)
    page.wait_for_timeout(W(5200))
    m1 = page.evaluate(STATE)
    check("문이 열린 뒤 스스로 다시 난다", m1["paused"] is False, m1)
    check("버튼도 '음악 끄기'", m1["btn"] == "음악 끄기", m1["btn"])
    check("JS 오류 없음", not errors, errors[:4])
    ctx.close()


with sync_playwright() as p:
    for engine in ENGINES:
        bt = getattr(p, engine)
        if engine == "chromium":
            browser = bt.launch(args=["--autoplay-policy=document-user-activation-required"])
        else:
            browser = bt.launch()
        try:
            run(engine, browser)
        finally:
            browser.close()

print("\n%d 통과 / %d 실패" % (ok, fail))
raise SystemExit(1 if fail else 0)
