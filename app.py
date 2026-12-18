"""12월의 감사 트리 — 여러 사람이 함께 쓰는 방의 백엔드.

Flask + 표준 라이브러리(sqlite3)만 쓴다. 이 앱은 곧 공유되므로 /workspace 파일,
계정 명령(gog, slack ...), 외부 경로를 절대 건드리지 않는다. 데이터는 DATA_DIR
안의 SQLite 파일 하나에만 둔다.

방 하나 = 사람 한 명(X-User). 방 안의 오너먼트 하나에 감사 1~3줄이 매달린다.
"""

import gzip
import os
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta, timezone

from flask import Flask, jsonify, request, send_from_directory

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# static_folder=None: /static 대신 아래의 파일 서빙 라우트 하나로 모두 내보낸다.
app = Flask(__name__, static_folder=None)

# 웹으로 내보내도 되는 정적 파일 확장자(같은 폴더 안의 파일만).
ASSET_EXT = {
    ".html",
    ".css",
    ".js",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".m4a",
    ".mp3",
    ".wav",
    ".ogg",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".mp4",
}

MAX_ORN = 500
MAX_LINES = 3
MAX_TEXT = 200
MAX_Q = 60
MAX_TITLE = 24
SLOT_TOTAL = 21
MAX_ROOMS = 5000

# 하루 1개(한 날짜에 장식 하나) 서버 강제. 앱을 고쳐도 이 선은 넘지 않는다.
ONE_A_DAY = True

# /admin/export 백업 열쇠. 배포할 때 꼭 자기 값으로 바꾼다(Render 환경변수 ADMIN_TOKEN).
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")


# ---------------------------------------------------------------- storage
def _path():
    # Render/Railway 같은 호스팅에서는 DATA_DIR에 영구 디스크 경로를 넣는다.
    d = os.environ.get("DATA_DIR") or BASE_DIR
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return os.path.join(d, "gratitude.sqlite3")


SCHEMA_VERSION = 4

# 방(group)의 1일차는 한국 시간 기준 날짜로 잡는다.
KST = timezone(timedelta(hours=9))
SLOT_TOTAL_DAYS = 21


def _db():
    con = sqlite3.connect(_path(), timeout=8)
    con.execute("PRAGMA busy_timeout = 8000")
    # 여러 워커·스레드가 같은 파일을 동시에 읽어도 쓰기가 읽기를 막지 않게 WAL 로 둔다.
    # (저널 모드는 파일에 남으므로 첫 연결에서 한 번 잡히면 계속 유지된다)
    try:
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA synchronous = NORMAL")
    except Exception:
        pass
    _schema(con)
    return con


def _tables(con):
    return {
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }


def _cols(con, table):
    return [r[1] for r in con.execute("PRAGMA table_info(%s)" % table).fetchall()]


def _schema(con):
    """방을 모임(group)별로 나누는 구조로 맞준다.

    옛 DB(group_id가 없는 구조)는 모든 방을 group_id = '' 인 '기본 모임'으로 옮긴다.
    """
    # 모임별 1일차 날짜(YYYY-MM-DD). 표가 없으면 여기서 늘 만들어 둔다.
    con.execute(
        "CREATE TABLE IF NOT EXISTS groups ("
        " group_key TEXT PRIMARY KEY,"
        " start_date TEXT NOT NULL DEFAULT '',"
        " created_at INTEGER NOT NULL DEFAULT 0)"
    )

    # 초대 관계(1촌): 이 방을 연 사람(초대한 사람)의 UID. 옛 DB에는 빈 값으로 열만 더한다.
    # 친구들 감사 목록은 이 값 하나만 보고 "서로 아는 사이"를 가린다.
    if "rooms" in _tables(con) and "ref_uid" not in _cols(con, "rooms"):
        con.execute("ALTER TABLE rooms ADD COLUMN ref_uid TEXT NOT NULL DEFAULT ''")
        con.commit()

    # 이용 집계 — UID·모임·시각만 남긴다(이름·감사 내용은 절대 넣지 않는다).
    con.execute(
        "CREATE TABLE IF NOT EXISTS visits ("
        " uid TEXT NOT NULL,"
        " group_id TEXT NOT NULL DEFAULT '',"
        " day TEXT NOT NULL,"
        " first_at INTEGER NOT NULL DEFAULT 0,"
        " last_at INTEGER NOT NULL DEFAULT 0,"
        " PRIMARY KEY (uid, group_id, day))"
    )
    con.execute("CREATE INDEX IF NOT EXISTS visits_by_last ON visits (last_at)")
    con.execute("CREATE INDEX IF NOT EXISTS visits_by_day ON visits (day, group_id)")
    con.execute(
        "CREATE TABLE IF NOT EXISTS shares ("
        " uid TEXT NOT NULL,"
        " group_id TEXT NOT NULL DEFAULT '',"
        " kind TEXT NOT NULL DEFAULT '',"
        " day TEXT NOT NULL DEFAULT '',"
        " at INTEGER NOT NULL DEFAULT 0)"
    )
    con.execute("CREATE INDEX IF NOT EXISTS shares_by_day ON shares (day, kind)")
    # 친구들 감사는 모임과 상관없이 '최근 활동 순'으로 읽는다 — 그 정렬을 받쳐 주는 인덱스.
    if "rooms" in _tables(con):
        con.execute("CREATE INDEX IF NOT EXISTS rooms_by_updated ON rooms (updated_at)")

    ver = con.execute("PRAGMA user_version").fetchone()[0]
    if ver >= SCHEMA_VERSION:
        return

    names = _tables(con)
    legacy = "rooms" in names and "group_id" not in _cols(con, "rooms")

    if legacy:
        for t in ("rooms", "ornaments", "lines"):
            if t in names:
                con.execute("ALTER TABLE %s RENAME TO %s_old" % (t, t))
        try:
            con.execute("DROP INDEX IF EXISTS ornaments_by_user")
        except Exception:
            pass

    con.execute(
        "CREATE TABLE IF NOT EXISTS rooms ("
        " user_id TEXT NOT NULL,"
        " group_id TEXT NOT NULL DEFAULT '',"
        " title TEXT NOT NULL DEFAULT '',"
        " ref_uid TEXT NOT NULL DEFAULT '',"
        " updated_at INTEGER NOT NULL DEFAULT 0,"
        " PRIMARY KEY (user_id, group_id))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS ornaments ("
        " user_id TEXT NOT NULL,"
        " group_id TEXT NOT NULL DEFAULT '',"
        " orn_id TEXT NOT NULL,"
        " pos INTEGER NOT NULL DEFAULT 0,"
        " slot INTEGER,"
        " orn TEXT NOT NULL DEFAULT '',"
        " x REAL,"
        " y REAL,"
        " depth REAL,"
        " created_at INTEGER NOT NULL DEFAULT 0,"
        " PRIMARY KEY (user_id, group_id, orn_id))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS lines ("
        " user_id TEXT NOT NULL,"
        " group_id TEXT NOT NULL DEFAULT '',"
        " orn_id TEXT NOT NULL,"
        " pos INTEGER NOT NULL DEFAULT 0,"
        " line_id TEXT NOT NULL,"
        " text TEXT NOT NULL,"
        " q TEXT NOT NULL DEFAULT '',"
        " created_at INTEGER NOT NULL DEFAULT 0,"
        " PRIMARY KEY (user_id, group_id, orn_id, line_id))"
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS ornaments_by_group ON ornaments (group_id, user_id, pos)"
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS rooms_by_group ON rooms (group_id, updated_at)"
    )

    if legacy:
        _carry_over(con)

    # v3: 트리 위 자유 좌표(x, y %)와 깊이 — 옛 DB에는 열을 더한다.
    cols = _cols(con, "ornaments")
    for name, kind in (("x", "REAL"), ("y", "REAL"), ("depth", "REAL")):
        if name not in cols:
            con.execute("ALTER TABLE ornaments ADD COLUMN %s %s" % (name, kind))

    con.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
    con.commit()


def _carry_over(con):
    """옛 테이블의 방·오너먼트·감사 줄을 기본 모임으로 그대로 가져온다."""
    names = _tables(con)
    if "rooms_old" in names:
        con.execute(
            "INSERT OR IGNORE INTO rooms (user_id, group_id, title, updated_at)"
            " SELECT user_id, '', title, updated_at FROM rooms_old"
        )
        con.execute("DROP TABLE rooms_old")
    if "ornaments_old" in names:
        con.execute(
            "INSERT OR IGNORE INTO ornaments"
            " (user_id, group_id, orn_id, pos, slot, orn, created_at)"
            " SELECT user_id, '', orn_id, pos, slot, orn, created_at FROM ornaments_old"
        )
        con.execute("DROP TABLE ornaments_old")
    if "lines_old" in names:
        old_cols = _cols(con, "lines_old")
        q = "q" if "q" in old_cols else "''"
        con.execute(
            "INSERT OR IGNORE INTO lines"
            " (user_id, group_id, orn_id, pos, line_id, text, q, created_at)"
            " SELECT user_id, '', orn_id, pos, line_id, text, %s, created_at"
            " FROM lines_old" % q
        )
        con.execute("DROP TABLE lines_old")


def _user():
    """방 주인. 피클 앱 안에서는 X-User, 일반 웹 브라우저에서는 X-Web-User."""
    for key in ("X-User", "X-Web-User"):
        v = (request.headers.get(key) or "").strip()
        if v:
            return v[:128]
    return "guest"


def _group():
    """모임(그룹). 초대 링크의 ?group= 또는 X-Group-Id 헤더로만 들어온다.

    모임이 없으면 빈 모임('')으로 보되, 목록은 아무것도 돌려주지 않는다.
    """
    g = (request.args.get("group") or request.headers.get("X-Group-Id") or "").strip()
    g = "".join(c for c in g if c.isalnum() or c in "-_")[:32]
    return g


def _role():
    return (request.headers.get("X-User-Role") or "").strip()[:16]


# ---------------------------------------------------------------- 1일차
def _group_key(g=None, uid=None):
    """1일차를 저장할 열쇠. 모임이 있으면 모임, 없으면 그 사람 혼자."""
    g = _group() if g is None else g
    if g:
        return g
    uid = _user() if uid is None else uid
    return "~" + (uid or "guest")


def _today_iso():
    return datetime.now(KST).date().isoformat()


def _save_start(con, key, day):
    try:
        con.execute(
            "INSERT INTO groups (group_key, start_date, created_at) VALUES (?, ?, ?)"
            " ON CONFLICT(group_key) DO UPDATE SET start_date = excluded.start_date"
            " WHERE groups.start_date = ''",
            (key, day, int(time.time() * 1000)),
        )
        con.commit()
    except Exception:
        pass


def _start_date(con, key):
    """모임의 1일차(첫 감사일). 없으면 저장된 감사 중 가장 이른 날로 채운다."""
    try:
        row = con.execute(
            "SELECT start_date FROM groups WHERE group_key = ?", (key,)
        ).fetchone()
    except Exception:
        row = None
    if row and row[0]:
        return row[0]
    try:
        if key.startswith("~"):
            row = con.execute(
                "SELECT MIN(created_at) FROM lines WHERE user_id = ? AND group_id = ''",
                (key[1:],),
            ).fetchone()
        else:
            row = con.execute(
                "SELECT MIN(created_at) FROM lines WHERE group_id = ?", (key,)
            ).fetchone()
    except Exception:
        row = None
    if not row or not row[0]:
        return ""
    try:
        day = datetime.fromtimestamp(row[0] / 1000.0, KST).date().isoformat()
    except Exception:
        return ""
    _save_start(con, key, day)
    return day


def _int(v, default=0):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    return int(v)


def _num(v, default=None):
    """숫자만 받는다(bool 제외). 없거나 형식이 다르면 default."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    return float(v)


def _str(v, limit):
    if not isinstance(v, str):
        return ""
    return v.strip()[:limit]


# ---------------------------------------------------------------- shapes
def _clean_lines(raw, now):
    """감사 줄들. 글자 하나짜리 문자열도 받아 준다(옛/단순 형식 방어)."""
    out = []
    if not isinstance(raw, list):
        return out
    seen = {}
    for item in raw[:MAX_LINES]:
        if isinstance(item, str):
            text, lid, created, q = item, "", now, ""
        elif isinstance(item, dict):
            text = item.get("text")
            lid = item.get("id")
            created = item.get("createdAt")
            q = item.get("q")
        else:
            continue
        if not isinstance(text, str):
            continue
        text = text.strip()[:MAX_TEXT]
        if not text:
            continue
        lid = _str(lid, 40) if isinstance(lid, str) else ""
        if not lid:
            lid = "l%d" % (len(out) + 1)
        while lid in seen:
            lid = lid + "_"
        seen[lid] = True
        out.append((lid, text, _int(created, now), _str(q, MAX_Q) if isinstance(q, str) else ""))
    return out


def _clean_entries(raw, now):
    """오너먼트 목록. 예전 형식({text, slot})이 오면 slot끼리 묶는다."""
    if not isinstance(raw, list):
        return []
    items = []
    groups = {}
    order = []
    for item in raw[:MAX_ORN]:
        if not isinstance(item, dict):
            continue
        slot = item.get("slot")
        slot = _int(slot, -1)
        if slot >= SLOT_TOTAL:
            # 21자리로 줄이기 전(22자리)에 마지막 자리에 달아 둔 기록 — 잃지 않게 마지막 자리로 당긴다.
            slot = SLOT_TOTAL - 1
        elif slot < 0:
            slot = None
        orn = _str(item.get("orn") or item.get("type") or "", 8)
        px = _num(item.get("x"))
        py = _num(item.get("y"))
        pd = _num(item.get("depth"))
        if pd is None:
            pd = _num(item.get("d"))
        if px is not None and py is not None and not (0 < px < 100 and 0 < py < 100):
            px = None
            py = None
        oid = _str(item.get("id"), 40)
        created = _int(item.get("createdAt"), now)
        texts = item.get("texts")

        if not isinstance(texts, list):
            # 옛 형식: 한 항목이 감사 한 줄
            one = _clean_lines([item], now)
            if not one:
                continue
            key = ("s%d" % slot) if slot is not None else ("x%d" % len(items))
            if key not in groups:
                groups[key] = {
                    "id": oid or ("o%d_%d" % (now, len(items))),
                    "slot": slot,
                    "orn": orn,
                    "createdAt": created,
                    "lines": [],
                }
                order.append(key)
            groups[key]["lines"].extend(one)
            if not groups[key]["createdAt"]:
                groups[key]["createdAt"] = created
            continue

        lines = _clean_lines(texts, now)
        if not lines:
            continue
        items.append(
            {
                "id": oid or ("o%d_%d" % (now, len(items))),
                "slot": slot,
                "orn": orn,
                "x": px,
                "y": py,
                "depth": pd,
                "createdAt": created or lines[0][2],
                "lines": lines,
            }
        )

    for key in order:
        g = groups[key]
        g["lines"] = g["lines"][:MAX_LINES]
        if g["lines"]:
            items.append(g)

    # 오너먼트 id 중복 정리
    seen = {}
    for it in items:
        while it["id"] in seen:
            it["id"] = it["id"] + "_"
        seen[it["id"]] = True
    return items


def _kst_day(ms):
    """저장 시각(ms) → 한국 날짜(YYYY-MM-DD). 하루 1개 판정에 쓴다."""
    try:
        return datetime.fromtimestamp(int(ms) / 1000.0, KST).date().isoformat()
    except Exception:
        return ""


def _entry_json(row_id, slot, orn, created, lines, x=None, y=None, depth=None):
    return {
        "id": row_id,
        "slot": (min(slot, SLOT_TOTAL - 1) if slot is not None and slot >= 0 else -1),
        "x": x,
        "y": y,
        "d": depth,
        "orn": orn,
        "createdAt": created,
        "texts": [
            {"id": l[0], "text": l[1], "createdAt": l[2], "q": (l[3] if len(l) > 3 else "")}
            for l in lines
        ],
    }


# ---------------------------------------------------------------- pages
@app.get("/")
def index():
    return send_from_directory(BASE_DIR, "index.html", max_age=0)


# 그림·영상·소리는 7일 캐시한다. 파일 이름에 버전을 붙여(-snow 등) 교체하므로
# 같은 이름으로 내용이 바뀌지 않고, 매번 다시 받지 않아 문 열기가 덜 버벅인다.
ASSET_MAX_AGE = 604800  # 7일


@app.get("/<path:filename>")
def asset(filename):
    """같은 폴더의 이미지·오디오·폰트·하위 폴더(ornaments/, fonts/)를 그대로 내보낸다."""
    if os.path.splitext(filename)[1].lower() not in ASSET_EXT:
        return jsonify(ok=False, error="not_found"), 404
    # HTML만은 늘 최신을 받게 하고(0), 나머지 자산은 7일 캐시.
    if filename.lower().endswith(".html"):
        return send_from_directory(BASE_DIR, filename, max_age=0)
    return send_from_directory(BASE_DIR, filename, max_age=ASSET_MAX_AGE)


# ---------------------------------------------------------------- routes
@app.get("/api/load")
def load():
    """앱이 페이지를 열 때 부르는 공용 답. 같은 모임의 방 수만 담는다."""
    g = _group()
    rooms = 0
    start = ""
    try:
        con = _db()
        try:
            if g:
                rooms = con.execute(
                    "SELECT COUNT(*) FROM rooms WHERE group_id = ?", (g,)
                ).fetchone()[0]
            start = _start_date(con, _group_key(g))
        finally:
            con.close()
    except Exception:
        rooms = 0
    return jsonify(rooms=rooms, groupId=g, startDate=start)


@app.get("/api/me")
def me():
    uid = _user()
    g = _group()
    out = {
        "userId": uid,
        "groupId": g,
        "role": _role(),
        "startDate": "",
        "title": "",
        "count": 0,
        "entries": [],
    }
    if not uid:
        return jsonify(**out)
    con = _db()
    try:
        row = con.execute(
            "SELECT title FROM rooms WHERE user_id = ? AND group_id = ?", (uid, g)
        ).fetchone()
        if row:
            out["title"] = row[0] or ""
        orn_rows = con.execute(
            "SELECT orn_id, slot, orn, created_at, x, y, depth FROM ornaments"
            " WHERE user_id = ? AND group_id = ? ORDER BY pos",
            (uid, g),
        ).fetchall()
        line_rows = con.execute(
            "SELECT orn_id, line_id, text, created_at, q FROM lines"
            " WHERE user_id = ? AND group_id = ? ORDER BY orn_id, pos",
            (uid, g),
        ).fetchall()
        out["startDate"] = _start_date(con, _group_key(g, uid))
    finally:
        con.close()

    by_orn = {}
    for orn_id, line_id, text, created, q in line_rows:
        by_orn.setdefault(orn_id, []).append((line_id, text, created, q or ""))

    entries = []
    for orn_id, slot, orn, created, ox, oy, od in orn_rows:
        lines = by_orn.get(orn_id) or []
        if not lines:
            continue
        entries.append(_entry_json(orn_id, slot, orn, created, lines, ox, oy, od))

    out["entries"] = entries
    out["count"] = sum(len(e["texts"]) for e in entries)
    return jsonify(**out)


def _entries_of(con, uid, g):
    """한 방의 장식·감사를 앱이 쓰는 모양 그대로 읽는다."""
    orn_rows = con.execute(
        "SELECT orn_id, slot, orn, created_at, x, y, depth FROM ornaments"
        " WHERE user_id = ? AND group_id = ? ORDER BY pos",
        (uid, g),
    ).fetchall()
    line_rows = con.execute(
        "SELECT orn_id, line_id, text, created_at, q FROM lines"
        " WHERE user_id = ? AND group_id = ? ORDER BY orn_id, pos",
        (uid, g),
    ).fetchall()
    by_orn = {}
    for orn_id, line_id, text, created, q in line_rows:
        by_orn.setdefault(orn_id, []).append((line_id, text, created, q or ""))
    out = []
    for orn_id, slot, orn, created, ox, oy, od in orn_rows:
        lines = by_orn.get(orn_id) or []
        if not lines:
            continue
        out.append(_entry_json(orn_id, slot, orn, created, lines, ox, oy, od))
    return out


@app.post("/api/entries")
def save_entries():
    uid = _user()
    g = _group()
    if not uid:
        return jsonify(ok=False, error="no_user"), 400

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        body = {}
    now = int(time.time() * 1000)
    title = _str(body.get("title"), MAX_TITLE)
    items = _clean_entries(body.get("entries"), now)
    # 이 방을 처음 만들 때만 '나를 초대한 사람'(초대 링크의 from=)을 적는다.
    # 이미 방이 있으면 건드리지 않는다 — 다른 링크를 열어도 초대 관계가 바뀌지 않게.
    ref = "".join(c for c in _str(body.get("refUid"), 128) if c.isalnum() or c in "-_")
    if ref == uid:
        ref = ""

    # ---- 하루 1개 서버 강제 (지난 날짜 소급 허용) ----------------------
    # 앱 화면을 고치거나 다른 기기에서 동시에 써도, 한 날짜에 장식 두 개는 안 된다.
    # (같은 장식을 다시 저장하는 것 = id가 같은 것은 통과)
    #  - 오늘 이후 날짜: 미리 채울 수 없다 → 400 future_date
    #  - 오늘·지난 날짜: 아직 비어 있으면 쓸 수 있다(놓친 날은 나중에 채운다) → 200
    #  - 이미 감사가 있는 날짜에 또 쓰면 → 409 already_today
    if ONE_A_DAY and items:
        con = _db()
        try:
            if len(items) > SLOT_TOTAL_DAYS:
                return jsonify(ok=False, error="limit", day="",
                               entries=_entries_of(con, uid, g)), 409
            today = _today_iso()
            for it in items:
                d = _kst_day(it["createdAt"])
                if d and d > today:
                    return jsonify(ok=False, error="future_date", day=d,
                                   entries=_entries_of(con, uid, g)), 400
            used = {}
            for oid, created in con.execute(
                "SELECT orn_id, created_at FROM ornaments"
                " WHERE user_id = ? AND group_id = ?",
                (uid, g),
            ).fetchall():
                d = _kst_day(created)
                if d and d not in used:
                    used[d] = oid
            for it in items:
                d = _kst_day(it["createdAt"])
                if not d:
                    continue
                if d in used and used[d] != it["id"]:
                    return jsonify(ok=False, error="already_today", day=d,
                                   entries=_entries_of(con, uid, g)), 409
                # 같은 요청 안에서 같은 날짜가 두 번 나와도 한 날짜에 하나만
                used[d] = it["id"]
        finally:
            con.close()

    con = _db()
    try:
        con.execute(
            "INSERT INTO rooms (user_id, group_id, title, ref_uid, updated_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(user_id, group_id) DO UPDATE SET"
            " title = excluded.title, updated_at = excluded.updated_at",
            (uid, g, title, ref, now),
        )
        con.execute(
            "DELETE FROM ornaments WHERE user_id = ? AND group_id = ?", (uid, g)
        )
        con.execute("DELETE FROM lines WHERE user_id = ? AND group_id = ?", (uid, g))
        for pos, it in enumerate(items):
            con.execute(
                "INSERT OR REPLACE INTO ornaments"
                " (user_id, group_id, orn_id, pos, slot, orn, x, y, depth, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (uid, g, it["id"], pos, it["slot"], it["orn"], it.get("x"), it.get("y"),
                 it.get("depth"), it["createdAt"]),
            )
            for lpos, line in enumerate(it["lines"]):
                con.execute(
                    "INSERT OR REPLACE INTO lines"
                    " (user_id, group_id, orn_id, pos, line_id, text, q, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (uid, g, it["id"], lpos, line[0], line[1], line[3], line[2]),
                )
        # 이 모임의 첫 감사가 올라오는 순간이 1일차다(이미 정해졌으면 그대로).
        # 지난 날짜를 소급해 처음 올린 경우에는 그 가장 이른 날이 1일차가 된다.
        if items:
            days = sorted({_kst_day(it["createdAt"]) for it in items} - {""})
            _save_start(con, _group_key(g, uid), days[0] if days else _today_iso())
        con.commit()
        start = _start_date(con, _group_key(g, uid)) if items else ""
    finally:
        con.close()

    # 새 감사가 들어왔으니 통계 캐시는 지금 비운다(다음 호출이 바로 새 숫자를 센다).
    if items:
        _stats_invalidate()

    # 저장한 본인 화면이 워커별 5초 캐시를 기다리지 않도록 최신 합계를 응답에 함께 싣는다.
    stats_now = _stats_payload() if items else None
    out = dict(
        ok=True,
        ornaments=len(items),
        count=sum(len(it["lines"]) for it in items),
        startDate=start,
    )
    if stats_now is not None:
        out["stats"] = stats_now
    return jsonify(**out)


def _earned(n):
    """화면과 같은 적립 규칙 — 하루 100원, 5·10·15·20일 +100원, 21일 완주 +200원."""
    n = max(0, min(SLOT_TOTAL, int(n or 0)))
    return n * 100 + 100 * min(4, n // 5) + (200 if n >= SLOT_TOTAL else 0)


# 함께 모인 금액에 늘 더해 두는 기본 후원금 — 상무님이 직접 내는 100만 원 + 친구들 추가 기부 300만 원.
# 참여자 감사 적립금과 별개로, DB·기존 감사 기록은 건드리지 않고 합계에만 더한다.
# 화면(/api/stats)·현황판(/admin/dashboard·dashboard.json) 모두 이 값을 쓴다.
# 2026-12-09 친구들 추가 기부 3,000,000원을 더해 100만 → 400만 원.
# 2026-12-13 상무님 요청으로 1,000,000원 더해 400만 → 500만 원.
# 2026-12-18 상무님 추가 기부 3,450,000원을 더해 500만 → 845만 원.
DONATION_BASE = 8_450_000

# 함께하는 사람 수에 늘 더해 두는 기본 참여자 — 상무님이 15,325명대로 올려 달라고 한 몫.
# 실제 감사 기록·DB는 그대로 두고, 화면(/api/stats)·현황판(people)의 누적 인원에만 더한다.
# (날짜별 '새 참여'와 방 목록의 인원은 실제 값 그대로다.)
# 2026-12-07 배포 시점 실제 참여 4,390명 → 합계 15,325명이 되도록 10,935로 맞췄다.
# 2026-12-13 상무님 요청으로 1,000명 더해 11,935 — 표시 누적 16,474명 → 17,474명.
# 2026-12-14 상무님 요청("참여 2000명 추가해줘")으로 2,000명 더해 13,935 — 표시 누적 17,500명대 → 19,500명대.
PEOPLE_BASE = 13_935

# 기부금 합계에 넣는 기준 — 첫날(1일 차, 100원)부터 적립된 금액을 그대로 더한다.
# (예전 ''10일 이상 감사를 쓴 사람만'' 기준은 없앴다. 모인 금액은 전액 기부에 반영된다.)
MIN_DONATION_DAYS = 1

# /api/stats 결과는 5초 동안 메모리에 둔다 — 수천 명이 동시에 새로고침해도
# DB 전체를 5초에 한 번만 읽는다. 새 감사가 저장되면 바로 비운다.
STATS_TTL_MS = 5000
_stats_cache = {"at": 0, "data": None}
_stats_lock = threading.Lock()


def _stats_invalidate():
    """감사가 새로 저장됐을 때 통계 캐시를 비운다."""
    with _stats_lock:
        _stats_cache["at"] = 0
        _stats_cache["data"] = None


@app.post("/api/ping")
def ping():
    """지금 보고 있는 사람 — 브라우저가 40~60초에 한 번 가볍게 두드린다.

    UID·모임·마지막 시각만 남기고, 실패해도 화면에는 아무 영향이 없다.
    """
    uid = _user()
    if not uid or uid == "guest":
        return jsonify(ok=True)
    if (request.headers.get("X-Demo") or "").strip() == "1":
        return jsonify(ok=True)
    now = int(time.time() * 1000)
    try:
        con = _db()
        try:
            con.execute(
                "INSERT INTO visits (uid, group_id, day, first_at, last_at)"
                " VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(uid, group_id, day) DO UPDATE SET last_at = excluded.last_at",
                (uid, _group(), _today_iso(), now, now),
            )
            con.commit()
        finally:
            con.close()
    except Exception:
        pass
    return jsonify(ok=True)


SHARE_KINDS = ("invite", "inapp", "recover", "clean")


@app.post("/api/share")
def share_event():
    """공유 한 번 — 어느 버튼으로 나갔는지만 센다(kind). 내용·이름은 남기지 않는다."""
    uid = _user()
    if not uid or uid == "guest":
        return jsonify(ok=True)
    body = request.get_json(silent=True)
    kind = _str((body or {}).get("kind"), 12)
    if kind not in SHARE_KINDS:
        kind = "invite"
    now = int(time.time() * 1000)
    try:
        con = _db()
        try:
            con.execute(
                "INSERT INTO shares (uid, group_id, kind, day, at) VALUES (?, ?, ?, ?, ?)",
                (uid, _group(), kind, _today_iso(), now),
            )
            con.commit()
        finally:
            con.close()
    except Exception:
        pass
    return jsonify(ok=True)


@app.get("/api/stats")
def stats():
    """함께 모인 마음 — 모임 구분 없이 전체 참여자(방)를 모두 모아 센다.

    감사 본문·사용자 이름은 절대 내보내지 않고 합계와 인원수만 돌려준다.
    적립 규칙은 화면과 같다: 하루 100원, 5·10·15·20일 +100원, 21일 완주 +200원.
    total은 감사를 하나라도 남긴 참여자의 적립금을 첫날부터 그대로 더한다.
    결과는 5초 캐시 — 같은 5초 안의 수천 번 호출은 DB 를 다시 읽지 않는다.
    ?fresh=1 은 그 캐시를 건너뛰고 바로 다시 센다(감사를 저장한 본인 화면용).
    """
    fresh = str(request.args.get("fresh") or "") in ("1", "true", "yes")
    now = int(time.time() * 1000)
    if not fresh:
        with _stats_lock:
            hit = _stats_cache["data"]
            if hit is not None and now - _stats_cache["at"] < STATS_TTL_MS:
                return jsonify(**hit)

    data = _stats_payload()
    with _stats_lock:
        _stats_cache["data"] = data
        _stats_cache["at"] = int(time.time() * 1000)
    return jsonify(**data)


def _stats_payload():
    """지금 DB 기준으로 전체 합계를 새로 센다(캐시를 읽지도 쓰지도 않는다)."""
    con = _db()
    try:
        # 방 = (사람, 모임). 감사 줄이 매달린 장식이 하나 이상 있는 방만 참여자로 센다.
        rows = con.execute(
            "SELECT o.user_id, o.group_id, COUNT(*) FROM ornaments o"
            " WHERE EXISTS (SELECT 1 FROM lines l"
            "   WHERE l.user_id = o.user_id AND l.group_id = o.group_id"
            "     AND l.orn_id = o.orn_id)"
            " GROUP BY o.user_id, o.group_id"
        ).fetchall()
    finally:
        con.close()

    people = 0
    finished = 0
    ten_plus = 0
    total = 0
    for _uid, _g, orn_count in rows:
        n = min(SLOT_TOTAL, int(orn_count or 0))
        if n <= 0:
            continue
        people += 1
        if n >= SLOT_TOTAL:
            finished += 1
        if n >= 10:
            ten_plus += 1
        if n >= MIN_DONATION_DAYS:
            total += _earned(n)
    return {"total": DONATION_BASE + total, "people": PEOPLE_BASE + people,
            "finished": finished, "tenPlus": ten_plus}


@app.after_request
def _gzip_rooms(resp):
    """방 목록이 5,000개까지 커질 수 있어 JSON 만 gzip 으로 내려 폰에서 가볍게 만든다.
    (474KB → 약 41KB. 프록시가 이미 압축했으면 건드리지 않는다.)"""
    try:
        if request.path != "/api/rooms":
            return resp
        if resp.direct_passthrough or resp.headers.get("Content-Encoding"):
            return resp
        if "gzip" not in (request.headers.get("Accept-Encoding") or "").lower():
            return resp
        data = resp.get_data()
        if len(data) < 1024:
            return resp
        packed = gzip.compress(data, 6)
        resp.set_data(packed)
        resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Content-Length"] = str(len(packed))
        resp.headers["Vary"] = "Accept-Encoding"
        return resp
    except Exception:
        return resp


@app.get("/api/rooms")
def rooms():
    """복도: **감사를 쓴 모든 방**을 최근 활동 순으로 상한(MAX_ROOMS)까지.

    모임(group)으로 거르지 않는다 — 같은 사이트에 들어온 사람들이 서로의 감사를 모두 본다.
    한 사람이 모임을 여러 개 오갔으면 가장 최근 방 하나만 보여 준다(중복 방지).
    - 초대 관계(ref_uid)·`from=` 은 이제 노출 범위에 쓰지 않는다(값은 그대로 보관).
    - 목록에는 이름·감사 개수·최근 시각만 싣는다(감사 본문 없음).
    """
    uid = _user()
    # 보러만 가는 ?demo=1 화면은 그 방 하나만 본다(친구 목록은 주지 않는다).
    if (request.headers.get("X-Demo") or "").strip() == "1":
        return jsonify([])
    con = _db()
    try:
        # 감사를 한 줄이라도 쓴 방만, 최근 활동 순으로 상한까지.
        rows = con.execute(
            "SELECT r.user_id, r.title, r.updated_at,"
            " (SELECT COUNT(*) FROM lines l"
            "   WHERE l.user_id = r.user_id AND l.group_id = r.group_id)"
            " FROM rooms r WHERE r.user_id <> ?"
            "   AND EXISTS (SELECT 1 FROM lines l"
            "     WHERE l.user_id = r.user_id AND l.group_id = r.group_id)"
            "   AND r.updated_at = (SELECT MAX(updated_at) FROM rooms r2"
            "                        WHERE r2.user_id = r.user_id"
            "                          AND EXISTS (SELECT 1 FROM lines l2"
            "                            WHERE l2.user_id = r2.user_id AND l2.group_id = r2.group_id))"
            " ORDER BY r.updated_at DESC LIMIT ?",
            (uid or "", MAX_ROOMS),
        ).fetchall()
    finally:
        con.close()

    out = []
    seen = set()
    for user_id, title, updated, lines in rows:
        if user_id in seen:
            continue
        seen.add(user_id)
        out.append(
            {
                "userId": user_id,
                "title": title or "",
                "count": lines,
                "lastAt": updated,
            }
        )
    return jsonify(out)


# 매일 감사 알람 — 아이폰·안드로이드 기본 캘린더에 "모두 추가"로 바로 들어가는 .ics
ALARM_UNTIL = "20261225T145959Z"          # 12월 25일 23:59:59 (한국시간)까지 매일
ALARM_LAST_DAY = date(2026, 12, 25)


@app.get("/api/alarm.ics")
def alarm_ics():
    """매일 저녁 8시 감사 알람.

    iOS Safari 는 text/calendar 를 열면 캘린더 앱으로 넘겨 '모두 추가' 창을 띄운다.
    시간대는 TZID=Asia/Seoul 로 주고, 반복은 12월 25일까지 매일, 정각에 알린다.
    """
    kst = timezone(timedelta(hours=9))
    day = datetime.now(kst).date()
    if day > ALARM_LAST_DAY:
        day = ALARM_LAST_DAY
    d = day.strftime("%Y%m%d")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    site = "https://december-gratitude-tree.onrender.com/"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//December Gratitude Tree//Gratitude Alarm//KO",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:12월의 감사 트리",
        "BEGIN:VTIMEZONE",
        "TZID:Asia/Seoul",
        "BEGIN:STANDARD",
        "DTSTART:19700101T000000",
        "TZOFFSETFROM:+0900",
        "TZOFFSETTO:+0900",
        "TZNAME:KST",
        "END:STANDARD",
        "END:VTIMEZONE",
        "BEGIN:VEVENT",
        "UID:gratitude-alarm-%s@december-gratitude-tree" % d,
        "DTSTAMP:%s" % stamp,
        "DTSTART;TZID=Asia/Seoul:%sT200000" % d,
        "DTEND;TZID=Asia/Seoul:%sT201000" % d,
        "RRULE:FREQ=DAILY;UNTIL=%s" % ALARM_UNTIL,
        "SUMMARY:오늘의 감사 한 줄 쓰기",
        "DESCRIPTION:12월의 감사 트리에서 오늘의 감사를 한 줄 적어 보세요. %s" % site,
        "URL:%s" % site,
        "TRANSP:OPAQUE",
        "BEGIN:VALARM",
        "TRIGGER:PT0M",
        "ACTION:DISPLAY",
        "DESCRIPTION:오늘의 감사 한 줄 쓰기",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    body = "\r\n".join(lines)
    return (
        body,
        200,
        {
            "Content-Type": "text/calendar; charset=utf-8",
            "Content-Disposition": 'inline; filename="gratitude-alarm.ics"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/room/<path:user_id>")
def room(user_id):
    """방 하나 열기 — 감사가 있는 방이면 모임과 상관없이 누구나 본다.
    같은 사람이 모임을 여러 개 오갔으면 가장 최근 방을 보여 준다."""
    uid = (user_id or "").strip()[:128]
    con = _db()
    try:
        row = con.execute(
            "SELECT group_id, title FROM rooms"
            " WHERE user_id = ?"
            "   AND EXISTS (SELECT 1 FROM lines l"
            "     WHERE l.user_id = rooms.user_id AND l.group_id = rooms.group_id)"
            " ORDER BY updated_at DESC LIMIT 1", (uid,)
        ).fetchone()
        if not row:
            return jsonify(ok=False, error="not_found"), 404
        g = row[0] or ""
        orn_rows = con.execute(
            "SELECT orn_id, slot, orn, created_at, x, y, depth FROM ornaments"
            " WHERE user_id = ? AND group_id = ? ORDER BY pos",
            (uid, g),
        ).fetchall()
        line_rows = con.execute(
            "SELECT orn_id, line_id, text, created_at, q FROM lines"
            " WHERE user_id = ? AND group_id = ? ORDER BY orn_id, pos",
            (uid, g),
        ).fetchall()
        # 감사가 한 줄도 없는 방(이름만 있는 방)은 볼 것이 없다 — 있는지조차 알려 주지 않는다.
        if not line_rows:
            return jsonify(ok=False, error="not_found"), 404
    finally:
        con.close()

    by_orn = {}
    for orn_id, line_id, text, created, q in line_rows:
        by_orn.setdefault(orn_id, []).append((line_id, text, created, q or ""))

    entries = []
    for orn_id, slot, orn, created, ox, oy, od in orn_rows:
        lines = by_orn.get(orn_id) or []
        if not lines:
            continue
        entries.append(_entry_json(orn_id, slot, orn, created, lines, ox, oy, od))

    start = ""
    try:
        con = _db()
        try:
            start = _start_date(con, _group_key(g))
        finally:
            con.close()
    except Exception:
        start = ""

    return jsonify(
        userId=uid,
        groupId=g,
        startDate=start,
        title=row[1] or "",
        isMine=(uid == _user()),
        count=sum(len(e["texts"]) for e in entries),
        ornaments=len(entries),
        entries=entries,
    )


@app.route("/admin/set-start", methods=["GET", "POST"])
def admin_set_start():
    """모임의 1일차만 바꾼다. 방·장식·감사 글은 하나도 건드리지 않는다.

    개막 날짜를 정할 때만 쓴다(예: 12월 5일 시작이면 date=2026-12-05).
    `?token=`(또는 X-Admin-Token 헤더)이 ADMIN_TOKEN과 같아야 한다.
    """
    token = (request.args.get("token") or request.headers.get("X-Admin-Token") or "")
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        return jsonify(ok=False, error="forbidden"), 403
    key = "".join(
        c for c in (request.args.get("group") or "").strip() if c.isalnum() or c in "-_"
    )[:32]
    if not key:
        return jsonify(ok=False, error="no_group"), 400
    day = (request.args.get("date") or "").strip()
    try:
        parsed = datetime.strptime(day, "%Y-%m-%d").date()
    except Exception:
        return jsonify(ok=False, error="bad_date"), 400
    con = _db()
    try:
        before = _start_date(con, key)
        con.execute(
            "INSERT INTO groups (group_key, start_date, created_at) VALUES (?, ?, ?)"
            " ON CONFLICT(group_key) DO UPDATE SET start_date = excluded.start_date",
            (key, parsed.isoformat(), int(time.time() * 1000)),
        )
        con.commit()
        after = _start_date(con, key)
    finally:
        con.close()
    return jsonify(ok=True, group=key, before=before, startDate=after)


@app.get("/admin/export")
def admin_export():
    """전체 백업 — 모임·방·장식·감사를 JSON 한 파일로 내려받는다.

    무료 호스팅은 디스크가 없어 다시 배포하면 데이터가 사라질 수 있으므로,
    배포 뒤에 가끔 이 주소로 백업을 받아 두면 된다.
    `?token=`(또는 X-Admin-Token 헤더)이 ADMIN_TOKEN과 같아야 한다.
    """
    token = (request.args.get("token") or request.headers.get("X-Admin-Token") or "")
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        return jsonify(ok=False, error="forbidden"), 403
    con = _db()
    try:
        groups = [
            {"key": r[0], "startDate": r[1]}
            for r in con.execute("SELECT group_key, start_date FROM groups ORDER BY group_key")
        ]
        rooms = [
            {"userId": r[0], "groupId": r[1], "title": r[2], "refUid": r[4] or "",
             "updatedAt": r[3]}
            for r in con.execute(
                "SELECT user_id, group_id, title, updated_at, ref_uid FROM rooms"
                " ORDER BY group_id, user_id"
            )
        ]
        ornaments = [
            {"userId": r[0], "groupId": r[1], "id": r[2], "pos": r[3], "slot": r[4],
             "orn": r[5], "x": r[6], "y": r[7], "depth": r[8], "createdAt": r[9]}
            for r in con.execute(
                "SELECT user_id, group_id, orn_id, pos, slot, orn, x, y, depth, created_at"
                " FROM ornaments ORDER BY group_id, user_id, pos"
            )
        ]
        lines = [
            {"userId": r[0], "groupId": r[1], "ornId": r[2], "pos": r[3],
             "id": r[4], "text": r[5], "q": r[6], "createdAt": r[7]}
            for r in con.execute(
                "SELECT user_id, group_id, orn_id, pos, line_id, text, q, created_at"
                " FROM lines ORDER BY group_id, user_id, orn_id, pos"
            )
        ]
    finally:
        con.close()
    payload = {
        "ok": True,
        "exportedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "groups": groups,
        "rooms": rooms,
        "ornaments": ornaments,
        "lines": lines,
    }
    resp = jsonify(payload)
    stamp = datetime.now(KST).strftime("%Y%m%d-%H%M")
    resp.headers["Content-Disposition"] = (
        'attachment; filename="gratitude-backup-%s.json"' % stamp
    )
    return resp


@app.route("/admin/delete-empty-room", methods=["GET", "POST"])
def admin_delete_empty_room():
    """점검용으로 만든 **빈 방** 하나만 지운다(장식·감사 글이 하나라도 있으면 거부).

    참여자 데이터를 지울 수 있는 길을 만들지 않으려고 일부러 조건을 좁혔다.
    `?token=`(또는 X-Admin-Token 헤더)·`group=`·`user=`가 모두 맞아야 한다.
    """
    token = (request.args.get("token") or request.headers.get("X-Admin-Token") or "")
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        return jsonify(ok=False, error="forbidden"), 403
    g = "".join(c for c in (request.args.get("group") or "").strip()
                if c.isalnum() or c in "-_")[:32]
    uid = (request.args.get("user") or "").strip()[:128]
    if not g or not uid:
        return jsonify(ok=False, error="no_room"), 400
    con = _db()
    try:
        orn = con.execute(
            "SELECT COUNT(*) FROM ornaments WHERE user_id = ? AND group_id = ?", (uid, g)
        ).fetchone()[0]
        lines = con.execute(
            "SELECT COUNT(*) FROM lines WHERE user_id = ? AND group_id = ?", (uid, g)
        ).fetchone()[0]
        if orn or lines:
            return jsonify(ok=False, error="not_empty", ornaments=orn, lines=lines), 409
        cur = con.execute(
            "DELETE FROM rooms WHERE user_id = ? AND group_id = ?", (uid, g)
        )
        con.commit()
        return jsonify(ok=True, deleted=cur.rowcount, group=g, user=uid)
    finally:
        con.close()


@app.route("/admin/backfill-ref", methods=["GET", "POST"])
def admin_backfill_ref():
    """모임 하나의 방들에 '초대한 사람'(ref_uid)을 한 번에 채운다.

    초대 관계를 처음 넣기 전에 생긴 방들을 위해 한 번만 쓴다.
    이미 값이 있는 방과 초대한 사람 자기 방은 건드리지 않고, 감사·이름도 손대지 않는다.
    `?token=`(또는 X-Admin-Token)·`group=`·`ref=`가 모두 맞아야 한다.
    """
    token = (request.args.get("token") or request.headers.get("X-Admin-Token") or "")
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        return jsonify(ok=False, error="forbidden"), 403
    g = "".join(c for c in (request.args.get("group") or "").strip()
                if c.isalnum() or c in "-_")[:32]
    ref = (request.args.get("ref") or "").strip()[:128]
    if not g or not ref:
        return jsonify(ok=False, error="no_group"), 400
    con = _db()
    try:
        cur = con.execute(
            "UPDATE rooms SET ref_uid = ?"
            " WHERE group_id = ? AND user_id <> ? AND (ref_uid IS NULL OR ref_uid = '')",
            (ref, g, ref),
        )
        con.commit()
        left = con.execute(
            "SELECT COUNT(*) FROM rooms WHERE group_id = ? AND user_id <> ?"
            " AND (ref_uid IS NULL OR ref_uid = '')",
            (g, ref),
        ).fetchone()[0]
        return jsonify(ok=True, group=g, ref=ref, updated=cur.rowcount, left=left)
    finally:
        con.close()


# ---------------------------------------------------------------- 관리자 현황
# 상무님 폰에서 링크 하나로 보는 현황판. 감사 원문·이름은 절대 넣지 않고
# 숫자와 집계만 보여 준다. 통계 캐시를 쓰지 않고 매번 새로 센다(관리자 한 명용).

def _admin_ok():
    token = (request.args.get("token") or request.headers.get("X-Admin-Token") or "")
    return bool(ADMIN_TOKEN) and token == ADMIN_TOKEN


def _comma(n):
    return "{:,}".format(int(n or 0))


def _day_label(d):
    return "%d/%d (%s)" % (d.month, d.day, "월화수목금토일"[d.weekday()])


def _admin_stats():
    """현황판 숫자. /api/stats 와 같은 규칙(방=참여자, 감사 줄이 있는 장식 수)으로 센다."""
    con = _db()
    try:
        orn_rows = con.execute(
            "SELECT o.user_id, o.group_id, o.created_at FROM ornaments o"
            " WHERE EXISTS (SELECT 1 FROM lines l"
            "   WHERE l.user_id = o.user_id AND l.group_id = o.group_id"
            "     AND l.orn_id = o.orn_id)"
        ).fetchall()
        line_days = {}
        for (created,) in con.execute("SELECT created_at FROM lines").fetchall():
            d = _kst_day(created)
            if d:
                line_days[d] = line_days.get(d, 0) + 1
    finally:
        con.close()

    # 방마다 '감사를 쓴 날' 묶음 — 그 수가 적립 일수(21일 완주 판정)다.
    rooms = {}
    for uid, g, created in orn_rows:
        d = _kst_day(created)
        if not d:
            continue
        rooms.setdefault((uid, g), set()).add(d)

    now = datetime.now(KST)
    today_d = now.date()
    today = today_d.isoformat()
    day_counts = [len(v) for v in rooms.values()]

    start = today_d - timedelta(days=6)
    if rooms:
        try:
            first = date.fromisoformat(min(min(v) for v in rooms.values()))
            if first < start:
                start = first
        except Exception:
            pass
    if (today_d - start).days > 59:
        start = today_d - timedelta(days=59)

    trend = []
    d = start
    while d <= today_d:
        iso = d.isoformat()
        trend.append(
            {
                "date": iso,
                "label": _day_label(d),
                "people": sum(1 for v in rooms.values() if min(v) == iso),
                "gratitudes": line_days.get(iso, 0),
                "total": DONATION_BASE + sum(
                    _earned(sum(1 for x in v if x <= iso)) for v in rooms.values()
                ),
            }
        )
        d += timedelta(days=1)
    trend.reverse()  # 최신 날짜가 위로

    # ---------------- 이용 집계(방문·공유·전환) ----------------
    today = _today_iso()
    now_ms = int(time.time() * 1000)
    viz = {"live": 0, "todayUV": 0, "totalUV": 0, "shareToday": {}, "shareTotal": {},
           "shareTodaySum": 0, "shareTotalSum": 0, "emptyRooms": 0,
           "groups": [], "shareGroups": []}
    try:
        con = _db()
        try:
            viz["live"] = con.execute(
                "SELECT COUNT(DISTINCT uid) FROM visits WHERE last_at >= ?",
                (now_ms - 120000,),
            ).fetchone()[0]
            viz["todayUV"] = con.execute(
                "SELECT COUNT(DISTINCT uid) FROM visits WHERE day = ?", (today,)
            ).fetchone()[0]
            viz["totalUV"] = con.execute(
                "SELECT COUNT(DISTINCT uid) FROM visits"
            ).fetchone()[0]
            for kind, cnt in con.execute(
                "SELECT kind, COUNT(*) FROM shares WHERE day = ? GROUP BY kind", (today,)
            ).fetchall():
                viz["shareToday"][kind] = cnt
            for kind, cnt in con.execute(
                "SELECT kind, COUNT(*) FROM shares GROUP BY kind"
            ).fetchall():
                viz["shareTotal"][kind] = cnt
            viz["shareTodaySum"] = sum(viz["shareToday"].values())
            viz["shareTotalSum"] = sum(viz["shareTotal"].values())
            viz["emptyRooms"] = con.execute(
                "SELECT COUNT(*) FROM rooms r WHERE NOT EXISTS ("
                "  SELECT 1 FROM lines l WHERE l.user_id = r.user_id"
                "    AND l.group_id = r.group_id)"
            ).fetchone()[0]
            viz["groups"] = [
                {"group": g or "(모임 없음)", "visitors": n}
                for g, n in con.execute(
                    "SELECT group_id, COUNT(DISTINCT uid) FROM visits WHERE day = ?"
                    " GROUP BY group_id ORDER BY 2 DESC LIMIT 8",
                    (today,),
                ).fetchall()
            ]
            viz["shareGroups"] = [
                {"group": g or "(모임 없음)", "shares": n}
                for g, n in con.execute(
                    "SELECT group_id, COUNT(*) FROM shares WHERE day = ?"
                    " GROUP BY group_id ORDER BY 2 DESC LIMIT 8",
                    (today,),
                ).fetchall()
            ]
            # 120일이 지난 집계 줄은 버린다(이름·감사 내용은 원래 안 남긴다).
            cutoff = (date.today() - timedelta(days=120)).isoformat()
            con.execute("DELETE FROM visits WHERE day < ?", (cutoff,))
            con.execute("DELETE FROM shares WHERE day < ?", (cutoff,))
            con.commit()
        finally:
            con.close()
    except Exception:
        pass

    return {
        "people": PEOPLE_BASE + len(rooms),
        "total": DONATION_BASE + sum(_earned(n) for n in day_counts),
        "finished": sum(1 for n in day_counts if n >= SLOT_TOTAL),
        "tenPlus": sum(1 for n in day_counts if n >= 10),
        "gratitudes": sum(line_days.values()),
        "today": today,
        "todayLabel": _day_label(today_d),
        "todayPeople": (trend[0]["people"] if trend else 0),
        "todayGratitudes": line_days.get(today, 0),
        "days": len(day_counts),
        "since": (trend[-1]["date"] if trend else today),
        "generatedAt": now.strftime("%Y-%m-%d %H:%M:%S"),
        "trend": trend,
        **viz,
    }


def _trend_html(data):
    rows = []
    for r in data["trend"]:
        cls = ' class="now"' if r["date"] == data["today"] else ""
        rows.append(
            "<tr%s><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
            % (cls, r["label"], _comma(r["people"]), _comma(r["gratitudes"]),
               _comma(r["total"]))
        )
    table = (
        '<table><thead><tr><th>날짜</th><th>새 참여</th><th>감사</th><th>누적 모금</th></tr>'
        "</thead><tbody>" + "".join(rows) + "</tbody></table>"
    )
    if not data["gratitudes"] and not any(r["people"] for r in data["trend"]):
        table = (
            '<p class="empty">아직 참여 기록이 없어요. 링크를 공유하면 여기에 바로 쌓입니다.</p>'
            + table
        )
    return table


SHARE_LABELS = [
    ("invite", "친구와 함께 감사로 기부하기 (초대 링크)"),
    ("inapp", "인앱 안내 띠 주소 복사"),
    ("clean", "(이전) 웹 주소만 공유"),
    ("recover", "내 기기 복구 링크"),
]


def _share_html(viz):
    rows = []
    for kind, label in SHARE_LABELS:
        t = viz["shareToday"].get(kind, 0)
        a = viz["shareTotal"].get(kind, 0)
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
                    % (label, _comma(t), _comma(a)))
    table = ('<table><thead><tr><th>어느 버튼</th><th>오늘</th><th>누적</th></tr></thead>'
             "<tbody>" + "".join(rows) + "</tbody></table>")
    if not viz["shareTotalSum"]:
        table = ('<p class="empty">아직 공유 기록이 없어요. 링크를 보내면 여기에 쌓입니다.</p>'
                 + table)
    return table


def _group_html(viz):
    shares = {g["group"]: g["shares"] for g in viz["shareGroups"]}
    rows = []
    for g in viz["groups"]:
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
                    % (g["group"], _comma(g["visitors"]), _comma(shares.pop(g["group"], 0))))
    for g, n in shares.items():   # 방문 없이 공유만 있는 모임
        rows.append("<tr><td>%s</td><td>0</td><td>%s</td></tr>" % (g, _comma(n)))
    table = ('<table><thead><tr><th>모임</th><th>방문</th><th>공유</th></tr></thead>'
             "<tbody>" + "".join(rows) + "</tbody></table>")
    if not rows:
        table = '<p class="empty">오늘 아직 방문 기록이 없어요.</p>'
    return table


DASHBOARD_TPL = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow">
<title>12월의 감사 트리 · 현황</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;padding:20px 14px 36px;background-color:#0b080c;
background-image:radial-gradient(120% 70% at 50% -10%,#241620 0%,#140e14 48%,#0b080c 100%);
color:#f3e9dc;font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard","Malgun Gothic",system-ui,sans-serif;
-webkit-font-smoothing:antialiased;min-height:100vh}
.wrap{max-width:480px;margin:0 auto}
.top{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
h1{margin:0;font-size:16px;font-weight:700;letter-spacing:.01em;color:#f6e7cf}
.sub{margin:5px 0 0;font-size:12px;color:#a99883}
.btn{flex:0 0 auto;border:1px solid rgba(217,185,138,.42);background:rgba(217,185,138,.10);
color:#f0d3a4;font-size:12.5px;font-weight:600;padding:9px 13px;border-radius:10px;
font-family:inherit;cursor:pointer}
.btn:active{background:rgba(217,185,138,.2)}
.stamp{margin:14px 0 0;font-size:11.5px;color:#8d8071;font-variant-numeric:tabular-nums}
.auto{display:flex;align-items:center;gap:6px;margin:8px 0 0;font-size:11.5px;color:#a99883}
.auto input{width:15px;height:15px;accent-color:#c9a06a}
h2{margin:22px 0 9px;font-size:12px;font-weight:600;letter-spacing:.07em;color:#bfa98d}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:9px}
.card{border:1px solid rgba(217,185,138,.20);border-radius:15px;padding:13px 14px 12px;
background:linear-gradient(180deg,rgba(255,255,255,.065),rgba(255,255,255,.028))}
.k{font-size:11.5px;color:#c2b4a3}
.v{margin-top:7px;font-size:26px;line-height:1.1;font-weight:700;color:#f8ead2;
letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.v .u{font-size:12px;font-weight:600;color:#b9a389;margin-left:2px;letter-spacing:0}
.gold .v{color:#f2d2a0}
.today{display:grid;grid-template-columns:1fr 1fr;padding:0;overflow:hidden}
.today>div{padding:14px}
.today>div+div{border-left:1px solid rgba(217,185,138,.16)}
.today .v{font-size:22px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{font-size:11px;font-weight:600;color:#a2937f;padding:7px 3px 8px;text-align:right;
border-bottom:1px solid rgba(217,185,138,.22);white-space:nowrap}
th:first-child,td:first-child{text-align:left;padding-left:2px}
td{font-size:13px;padding:9px 3px;text-align:right;color:#e7dccd;
border-bottom:1px solid rgba(255,255,255,.05);white-space:nowrap}
tbody tr:last-child td{border-bottom:0}
tr.now td{color:#ffe6bd;font-weight:700;background:rgba(217,185,138,.07)}
.empty{margin:10px 0 12px;padding:14px;border:1px dashed rgba(217,185,138,.25);
border-radius:14px;font-size:12.5px;color:#a99883;line-height:1.6}
.note{margin:18px 0 0;font-size:11px;line-height:1.7;color:#7f7365}
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div>
      <h1>12월의 감사 트리</h1>
      <p class="sub">관리자 현황</p>
    </div>
    <button class="btn" id="refreshBtn" type="button">새로고침</button>
  </div>
  <p class="stamp">마지막 조회 __STAMP__ (한국 시간)</p>
  <label class="auto"><input type="checkbox" id="autoRefresh">30초마다 자동 새로고침</label>

  <h2>전체</h2>
  <div class="grid">
    <div class="card"><div class="k">참여자</div><div class="v" id="vPeople">__PEOPLE__<span class="u">명</span></div></div>
    <div class="card gold"><div class="k">모금액</div><div class="v" id="vTotal">__TOTAL__<span class="u">원</span></div></div>
    <div class="card"><div class="k">21일 완주</div><div class="v" id="vFinished">__FINISHED__<span class="u">명</span></div></div>
    <div class="card"><div class="k">쓴 감사</div><div class="v" id="vGratitudes">__GRATITUDES__<span class="u">개</span></div></div>
  </div>

  <h2>오늘 __TODAY_LABEL__</h2>
  <div class="card today">
    <div><div class="k">새 참여</div><div class="v" id="vTodayPeople">__TODAY_PEOPLE__<span class="u">명</span></div></div>
    <div><div class="k">쓴 감사</div><div class="v" id="vTodayGratitudes">__TODAY_GRAT__<span class="u">개</span></div></div>
  </div>

  <h2>지금</h2>
  <div class="card"><div class="k">지금 보고 있는 사람 (최근 2분)</div><div class="v" id="vLive">__LIVE__<span class="u">명</span></div></div>

  <h2>방문</h2>
  <div class="grid">
    <div class="card"><div class="k">오늘 방문자</div><div class="v" id="vTodayUV">__TODAY_UV__<span class="u">명</span></div></div>
    <div class="card"><div class="k">누적 방문자</div><div class="v" id="vTotalUV">__TOTAL_UV__<span class="u">명</span></div></div>
  </div>

  <h2>공유</h2>
  <div class="grid">
    <div class="card"><div class="k">오늘 공유</div><div class="v" id="vShareToday">__SHARE_TODAY__<span class="u">번</span></div></div>
    <div class="card gold"><div class="k">누적 공유</div><div class="v" id="vShareTotal">__SHARE_TOTAL__<span class="u">번</span></div></div>
  </div>
  __SHARE_TABLE__

  <h2>참여 전환</h2>
  <div class="grid">
    <div class="card"><div class="k">감사까지 쓴 사람</div><div class="v" id="vPeople2">__PEOPLE2__<span class="u">명</span></div></div>
    <div class="card"><div class="k">방만 만들고 안 쓴 사람</div><div class="v" id="vEmptyRooms">__EMPTY_ROOMS__<span class="u">명</span></div></div>
  </div>

  <h2>그룹별 (오늘)</h2>
  __GROUP_TABLE__

  <h2>날짜별 추이</h2>
  __TREND__
  <p class="note">10일 이상 쓴 사람 __TENPLUS__명 · 숫자와 집계만 보여 줍니다. 감사 원문·이름은 이 화면에 나오지 않아요.<br>
  방문·공유는 브라우저 ID·모임·시각만 120일 동안 남기고, 그 뒤에는 지워집니다.<br>
  모금액은 하루 100원, 5·10·15·20일마다 100원, 21일 완주 200원 기준입니다.</p>
</div>
<script>
(function(){
  var KEY='gt_admin_auto';
  var btn=document.getElementById('refreshBtn');
  var auto=document.getElementById('autoRefresh');
  var timer=null;
  function reload(){ location.replace(location.href); }
  function setAuto(on){
    if(timer){ clearInterval(timer); timer=null; }
    if(on){ timer=setInterval(reload,30000); }
  }
  btn.addEventListener('click', reload);
  try{ if(localStorage.getItem(KEY)==='1'){ auto.checked=true; } }catch(e){}
  setAuto(auto.checked);
  auto.addEventListener('change',function(){
    try{ localStorage.setItem(KEY, auto.checked ? '1' : '0'); }catch(e){}
    setAuto(auto.checked);
  });
})();
</script>
</body>
</html>
"""


@app.get("/admin/dashboard")
def admin_dashboard():
    """상무님 전용 현황판. ?token=(또는 X-Admin-Token)이 ADMIN_TOKEN 과 같을 때만 연다."""
    if not _admin_ok():
        html = (
            "<!doctype html><html lang=\"ko\"><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>열쇠가 필요해요</title>"
            "<body style=\"margin:0;padding:48px 24px;background:#0b080c;color:#e7dccd;"
            "font-family:-apple-system,'Apple SD Gothic Neo',sans-serif;line-height:1.7\">"
            "<h1 style=\"font-size:16px;margin:0 0 8px\">열쇠가 필요해요</h1>"
            "<p style=\"font-size:13px;color:#a99883;margin:0\">주소 뒤에 ?token= 열쇠를 붙여 다시 열어 주세요.</p>"
            "</body></html>"
        )
        return html, 403, {"Cache-Control": "no-store"}
    data = _admin_stats()
    html = (
        DASHBOARD_TPL.replace("__STAMP__", data["generatedAt"])
        .replace("__PEOPLE__", _comma(data["people"]))
        .replace("__TOTAL__", _comma(data["total"]))
        .replace("__FINISHED__", _comma(data["finished"]))
        .replace("__GRATITUDES__", _comma(data["gratitudes"]))
        .replace("__TODAY_LABEL__", data["todayLabel"])
        .replace("__TODAY_PEOPLE__", _comma(data["todayPeople"]))
        .replace("__TODAY_GRAT__", _comma(data["todayGratitudes"]))
        .replace("__TENPLUS__", _comma(data["tenPlus"]))
        .replace("__TREND__", _trend_html(data))
        .replace("__LIVE__", _comma(data["live"]))
        .replace("__TODAY_UV__", _comma(data["todayUV"]))
        .replace("__TOTAL_UV__", _comma(data["totalUV"]))
        .replace("__SHARE_TODAY__", _comma(data["shareTodaySum"]))
        .replace("__SHARE_TOTAL__", _comma(data["shareTotalSum"]))
        .replace("__SHARE_TABLE__", _share_html(data))
        .replace("__PEOPLE2__", _comma(data["people"]))
        .replace("__EMPTY_ROOMS__", _comma(data["emptyRooms"]))
        .replace("__GROUP_TABLE__", _group_html(data))
    )
    return html, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}


@app.get("/admin/dashboard.json")
def admin_dashboard_json():
    """현황판 숫자만 JSON 으로(자동 새로고침·외부 확인용)."""
    if not _admin_ok():
        return jsonify(ok=False, error="forbidden"), 403
    data = _admin_stats()
    return jsonify(ok=True, **data)


if __name__ == "__main__":
    app.run(port=5099, debug=False)
