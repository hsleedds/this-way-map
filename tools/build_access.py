#!/usr/bin/env python3
"""이쪽이에요 / This Way — 서울 걷기 접근성 자료 모으기 (표준 라이브러리만).

HS 12-12 「카카오·네이버·구글 없이 그 수준의 정확도 — 필요한 공공 데이터를 다 모으자」.
엘리베이터·리프트·횡단보도·육교·지하보도·무더위/한파 쉼터·역 안 편의시설을 한 파일로.

출처 (출처마다 따로 — 하나가 실패해도 나머지는 계속):
  a. 서울 열린데이터광장 (키 SEOUL_OPENAPI_KEY)
     http://openapi.seoul.go.kr:8088/<KEY>/json/<서비스>/<시작>/<끝>/  한 번에 1000행, list_total_count까지.
       tbTraficElvtr    지하철역 엘리베이터  NODE_WKT "POINT(경도 위도)", SBWY_STN_NM      → elev
       tbTraficEntrcLft 출입구 리프트        같은 모양                                 → lift
       tbTraficCrsng    횡단보도(노드+링크)  LNKG_WKT LINESTRING 만 (처음·끝 점)         → cross
       tbTraficBrdge    육교                 LINESTRING                               → bridge
       tbTraficUndpass  역 연결 지하보도      LINESTRING + SBWY_STN_NM, LIFT, ELVT      → under
       TbGtnHwcwP       무더위쉼터           LAT, LON, R_AREA_NM, OPR_START_TIME/END   → heat
       TbGtnCwP         한파쉼터             XCRD/YCRD = EPSG:5186(아래 tm_inverse) 또는 LAT/LON → cold
     결과 코드 INFO-100(인증키 오류)이면 그 키의 서울 출처를 모두 건너뜀, INFO-200(자료 없음)은 빈 것.
  b. 공공데이터포털 서울교통공사 (키 DATA_GO_KR_KEY, 디코딩 키를 serviceKey 로)
     https://apis.data.go.kr/B553766/facility/getFcElvtr · getFcEsctr · getFcRstrm(화장실) · getFcNrsrm(수유실)   — 15143841 편의시설위치정보
     https://apis.data.go.kr/B553766/wksn/getWksnElvtr · getWksnWhcllift(휠체어리프트)                          — 15143843 교통약자이용정보
     ?serviceKey=&dataType=JSON&numOfRows=1000&pageNo=N  — **열 이름 미확인** → COL_* 여러 이름, 첫 행 열 이름을 meta 에 남김.
     HTTP 401/403·SERVICE_KEY_IS_NOT_REGISTERED 면 「15143841/15143843 활용신청 필요」 한 줄 남기고 그 데이터셋 건너뜀.

출력: <out>/access/seoul.json (형식: docs/TRANSIT_FORMAT.md 9장, 자료가 하나라도 있을 때만), <out>/access/meta.json (개수·받기 기록, 늘)
  좌표는 소수 6자리, 서울 범위(위도 37.40–37.72, 경도 126.75–127.20) 밖은 뺌(st_fac 은 좌표 없음).
  키 값은 기록·캐시 파일 이름에 넣지 않음(캐시 이름 = access-<sha1(출처|서비스|쪽)>.json).

사용:
  python3 tools/build_access.py --out site --cache /tmp/transit_raw               # 실제(Actions)
  python3 tools/build_access.py --out /tmp/a --offline tests/access_fixture/raw.json --made 2026-12-12
"""
import argparse
import datetime
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_fastexit import _find, find_items, is_auth_error  # noqa: E402
from build_fastxfer import fx_line  # noqa: E402
from build_transit import norm_station  # noqa: E402

ATTR = "출처: 서울 열린데이터광장·서울교통공사(공공데이터포털), 공공누리 1유형"
SEOUL_OPEN = "http://openapi.seoul.go.kr:8088"
METRO = "https://apis.data.go.kr/B553766"
PER_PAGE = 1000
MAX_CALLS = 40          # 출처 하나당 (횡단보도 약 31,000행 → 32번)
TIME_CAP = 20 * 60      # 전체 20분
BBOX = (37.40, 37.72, 126.75, 127.20)   # 위도 min, max, 경도 min, max

# (출력 이름, 서울 서비스 이름)
SEOUL_SOURCES = (("elev", "tbTraficElvtr"), ("lift", "tbTraficEntrcLft"), ("cross", "tbTraficCrsng"),
                 ("bridge", "tbTraficBrdge"), ("under", "tbTraficUndpass"),
                 ("heat", "TbGtnHwcwP"), ("cold", "TbGtnCwP"))
# (st_fac 종류 t, 오퍼레이션, 데이터셋 번호)
METRO_SOURCES = (("elev", "/facility/getFcElvtr", "15143841"), ("esc", "/facility/getFcEsctr", "15143841"),
                 ("wc", "/facility/getFcRstrm", "15143841"), ("nurse", "/facility/getFcNrsrm", "15143841"),
                 ("elev", "/wksn/getWksnElvtr", "15143843"), ("wlift", "/wksn/getWksnWhcllift", "15143843"))

# 서울 열린데이터 열(여러 이름)
COL_PT = ("NODE_WKT", "WKT", "POINT_WKT")
COL_LN = ("LNKG_WKT", "LINK_WKT", "WKT", "NODE_WKT")
COL_SNAME = ("SBWY_STN_NM", "STN_NM", "STATION_NM", "SBWY_STNS_NM")
COL_LIFT = ("LIFT", "LIFT_YN", "WHCL_LIFT", "LFT")
COL_ELVT = ("ELVT", "ELVTR", "ELVT_YN", "ELVTR_YN", "ELEVATOR")
COL_LAT = ("LAT", "LA", "YCRD_WGS", "LATITUDE")
COL_LON = ("LON", "LOT", "LNG", "LO", "XCRD_WGS", "LONGITUDE")
COL_X5186 = ("XCRD", "X_CRD", "XCOORD", "X")
COL_Y5186 = ("YCRD", "Y_CRD", "YCOORD", "Y")
COL_NAME = ("R_AREA_NM", "AREA_NM", "FCLT_NM", "SHLT_NM", "RSTR_NM", "NM")
COL_T0 = ("OPR_START_TIME", "OPER_BGNG_TM", "WKDY_OPER_BGNG_TM", "OPR_BGNG_TM", "START_TIME")
COL_T1 = ("OPR_END_TIME", "OPER_END_TM", "WKDY_OPER_END_TM", "OPR_END_TM", "END_TIME")

# 서울교통공사 열(미확인 — 첫 실행 meta 의 cols 를 보고 맞출 것)
COL_LINE = ("lineNm", "lnNm", "line", "lineNo", "호선", "호선명", "LINE_NM")
COL_STN = ("stnNm", "stinNm", "statnNm", "stationNm", "역명", "STN_NM")
COL_EXIT = ("vcntEntrcNo", "vcntEntrc", "entrcNo", "exitNo", "출입구번호", "출구번호", "인접출입구")
COL_DTL = ("dtlPstn", "dtlPsitn", "instlPstn", "pstn", "상세위치", "설치위치")
COL_BFLR = ("bgngFlr", "bgngFlrNm", "strtFlr", "시작층")
COL_EFLR = ("endFlr", "endFlrNm", "종료층")
COL_SFLR = ("stnFlr", "flr", "층", "설치층")
COL_GRND = ("grndUdgdSe", "grndUdgdSeNm", "지상지하구분")
COL_GATE = ("gateInoutSe", "gateInotSe", "gateInoutSeNm", "inoutSe", "게이트내외구분", "내외부구분")
COL_OP = ("oprtngSitu", "oprtngSituNm", "oprtnSitu", "operSttus", "운행상태", "운영상태")


class AuthError(Exception):
    pass


def _first(row, names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return str(v).strip()
    return ""


# ---------------------------------------------------------------- EPSG:5186 (순수 파이썬)
# Korea 2000 / Central Belt 2010: GRS80, 원점 위도 38°, 경도 127°, 축척 1, 가산 동 200,000 · 북 600,000
GRS80_A = 6378137.0
GRS80_F = 1 / 298.257222101
TM_LAT0, TM_LON0, TM_K0, TM_FE, TM_FN = 38.0, 127.0, 1.0, 200000.0, 600000.0
_E2 = GRS80_F * (2 - GRS80_F)
_EP2 = _E2 / (1 - _E2)


def _meridian(phi):
    e2 = _E2
    return GRS80_A * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * phi
                      - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * phi)
                      + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * phi)
                      - (35 * e2 ** 3 / 3072) * math.sin(6 * phi))


_M0 = _meridian(math.radians(TM_LAT0))


def tm_forward(lat, lon):
    """위도·경도(도) → EPSG:5186 (x 동, y 북) 미터. (Snyder 8-9~8-10)"""
    phi, lam = math.radians(lat), math.radians(lon)
    lam0 = math.radians(TM_LON0)
    n = GRS80_A / math.sqrt(1 - _E2 * math.sin(phi) ** 2)
    t = math.tan(phi) ** 2
    c = _EP2 * math.cos(phi) ** 2
    a = (lam - lam0) * math.cos(phi)
    m = _meridian(phi)
    x = TM_K0 * n * (a + (1 - t + c) * a ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * _EP2) * a ** 5 / 120)
    y = TM_K0 * (m - _M0 + n * math.tan(phi) * (a * a / 2 + (5 - t + 9 * c + 4 * c * c) * a ** 4 / 24
                                                 + (61 - 58 * t + t * t + 600 * c - 330 * _EP2) * a ** 6 / 720))
    return x + TM_FE, y + TM_FN


def tm_inverse(x, y):
    """EPSG:5186 (x 동, y 북) 미터 → (위도, 경도) 도. (Snyder 8-18~8-25)"""
    m = _M0 + (y - TM_FN) / TM_K0
    mu = m / (GRS80_A * (1 - _E2 / 4 - 3 * _E2 ** 2 / 64 - 5 * _E2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - _E2)) / (1 + math.sqrt(1 - _E2))
    phi1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
            + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
            + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    s1, c1 = math.sin(phi1), math.cos(phi1)
    cc = _EP2 * c1 ** 2
    t1 = math.tan(phi1) ** 2
    n1 = GRS80_A / math.sqrt(1 - _E2 * s1 ** 2)
    r1 = GRS80_A * (1 - _E2) / (1 - _E2 * s1 ** 2) ** 1.5
    d = (x - TM_FE) / (n1 * TM_K0)
    lat = phi1 - (n1 * math.tan(phi1) / r1) * (d * d / 2 - (5 + 3 * t1 + 10 * cc - 4 * cc * cc - 9 * _EP2) * d ** 4 / 24
                                                + (61 + 90 * t1 + 298 * cc + 45 * t1 * t1 - 252 * _EP2 - 3 * cc * cc) * d ** 6 / 720)
    lon = math.radians(TM_LON0) + (d - (1 + 2 * t1 + cc) * d ** 3 / 6
                                   + (5 - 2 * cc + 28 * t1 - 3 * cc * cc + 8 * _EP2 + 24 * t1 * t1) * d ** 5 / 120) / c1
    return math.degrees(lat), math.degrees(lon)


# ---------------------------------------------------------------- 좌표 읽기
def _num(v):
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def in_seoul(lat, lng):
    return BBOX[0] <= lat <= BBOX[1] and BBOX[2] <= lng <= BBOX[3]


def _ll(a, b):
    """WKT 의 (경도, 위도) 한 쌍 → (위도, 경도). 순서가 뒤집혀 있으면 바로잡음."""
    if a < 90 < b:
        a, b = b, a
    return round(b, 6), round(a, 6)


def wkt_points(s):
    """'POINT(127.0 37.5)' · 'LINESTRING(127 37.5, 127.1 37.6)' · 'MULTILINESTRING((…),(…))' → [(위도, 경도), …]."""
    s = str(s or "")
    nums = re.findall(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", s)
    return [_ll(float(a), float(b)) for a, b in nums]


def wkt_kind(s):
    m = re.match(r"\s*([A-Za-z]+)", str(s or ""))
    return m.group(1).upper() if m else ""


def row_point(r):
    """NODE_WKT POINT → (위도, 경도) 또는 None."""
    for n in COL_PT:
        v = r.get(n)
        if v and wkt_kind(v) == "POINT":
            p = wkt_points(v)
            if p:
                return p[0]
    lat, lng = _num(_first(r, COL_LAT)), _num(_first(r, COL_LON))
    if lat is not None and lng is not None:
        return _ll(lng, lat)
    return None


def row_line(r):
    """LINESTRING 처음·끝 → (위도1, 경도1, 위도2, 경도2) 또는 None (POINT 행은 None)."""
    for n in COL_LN:
        v = r.get(n)
        if v and wkt_kind(v) in ("LINESTRING", "MULTILINESTRING"):
            p = wkt_points(v)
            if len(p) >= 2 and p[0] != p[-1]:
                return p[0] + p[-1]
    return None


def row_5186(r):
    """LAT/LON(WGS84) 먼저, 없으면 XCRD/YCRD(EPSG:5186) → (위도, 경도) 또는 None."""
    lat, lng = _num(_first(r, COL_LAT)), _num(_first(r, COL_LON))
    if lat is not None and lng is not None and lat != 0:
        return _ll(lng, lat)
    x, y = _num(_first(r, COL_X5186)), _num(_first(r, COL_Y5186))
    if x is None or y is None:
        return None
    if 120 < x < 135 and 30 < y < 45:        # 이미 경위도
        return _ll(x, y)
    if 30 < x < 45 and 120 < y < 135:
        return _ll(y, x)
    if x > y:                                # 북·동 순서로 온 경우(서울: 동 약 18~22만, 북 약 53~57만)
        x, y = y, x
    if not (50000 < x < 400000 and 300000 < y < 900000):
        return None
    la, lo = tm_inverse(x, y)
    return round(la, 6), round(lo, 6)


def yn(v):
    """'Y' · '1' · 2 · '있음' → 1, 'N' · '0' · '' · '없음' → 0."""
    s = str(v if v is not None else "").strip().upper()
    if s in ("Y", "YES", "O", "TRUE", "있음", "유"):
        return 1
    n = _num(s)
    return 1 if n is not None and n > 0 else 0


def hhmm(v):
    """'0900' · '9:00' · '09:00:00' · 900 → '09:00' (모르면 '')."""
    s = str(v if v is not None else "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})", s) or re.match(r"^(\d{1,2})(\d{2})$", s)
    if not m:
        return ""
    h, mi = int(m.group(1)), int(m.group(2))
    return "%02d:%02d" % (h, mi) if 0 <= h <= 24 and 0 <= mi < 60 else ""


def hours(r):
    a, b = hhmm(_first(r, COL_T0)), hhmm(_first(r, COL_T1))
    return "%s-%s" % (a, b) if a and b else ""


# ---------------------------------------------------------------- 서울 열린데이터 행 → 출력
def parse_seoul(name, rows):
    """순수 함수. → (목록, 통계)."""
    st = {"in": len(rows), "out_bbox": 0, "bad": 0, "dup": 0}
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict):
            st["bad"] += 1
            continue
        if name in ("elev", "lift"):
            p = row_point(r)
            item = [p[0], p[1], norm_station(_first(r, COL_SNAME))] if p else None
            k = tuple(item[:2]) if item else None
        elif name in ("cross", "bridge", "under"):
            ln = row_line(r)
            if ln is None:
                st["bad"] += 1      # 노드(POINT) 행 등
                continue
            a, b = ln[:2], ln[2:]
            if b < a:               # 방향 없는 선 — 겹침 지우기용으로 순서 맞춤
                a, b = b, a
            item = [a[0], a[1], b[0], b[1]]
            if name == "under":
                item += [norm_station(_first(r, COL_SNAME)), yn(_first(r, COL_LIFT)), yn(_first(r, COL_ELVT))]
            k = tuple(item[:4])
        else:                       # heat, cold
            p = row_5186(r) if name == "cold" else row_point(r)
            item = [p[0], p[1], _first(r, COL_NAME)[:40], hours(r)] if p else None
            k = tuple(item[:3]) if item else None
        if item is None:
            st["bad"] += 1
            continue
        if not all(in_seoul(item[i], item[i + 1]) for i in ((0, 2) if name in ("cross", "bridge", "under") else (0,))):
            st["out_bbox"] += 1
            continue
        if k in seen:
            st["dup"] += 1
            continue
        seen.add(k)
        out.append(item)
    out.sort()
    st["rows"] = len(out)
    return out, st


# ---------------------------------------------------------------- 서울교통공사 행 → st_fac
def gate(v):
    s = str(v or "").strip().lower()
    if not s:
        return ""
    if "외" in s or "out" in s:
        return "out"
    if "내" in s or s.startswith("in"):
        return "in"
    return ""


def floor_text(r):
    b, e = _first(r, COL_BFLR), _first(r, COL_EFLR)
    if b and e and b != e:
        return "%s→%s" % (b, e)
    f = _first(r, COL_SFLR) or b or e
    g = _first(r, COL_GRND)
    if f and g and g not in f:
        return g + f
    return f


def parse_metro(t, rows):
    """순수 함수. → (st_fac 목록, 통계)."""
    st = {"in": len(rows), "bad": 0, "dup": 0}
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict):
            st["bad"] += 1
            continue
        l = fx_line(_first(r, COL_LINE))
        s = norm_station(_first(r, COL_STN))
        if not s:
            st["bad"] += 1
            continue
        x = _first(r, COL_EXIT)
        m = re.search(r"\d+(?:-\d+)?", x)
        x = (m.group(0).lstrip("0") or "0") if m else ""
        d = _first(r, COL_DTL)
        fl = floor_text(r)
        if fl and fl not in d:
            d = (d + " (" + fl + ")") if d else fl
        d = re.sub(r"\s+", " ", d).strip()[:60]
        item = {"t": t, "l": l, "s": s, "x": x, "d": d, "g": gate(_first(r, COL_GATE)),
                "op": _first(r, COL_OP)[:12]}
        k = (t, l, s, x, d, item["g"])
        if k in seen:
            st["dup"] += 1
            continue
        seen.add(k)
        out.append(item)
    st["rows"] = len(out)
    return out, st


# ---------------------------------------------------------------- 받기
class Fetcher:
    """offline(dict) 이면 그것만: 열쇠 'seoul:<서비스>:<시작>' · 'metro:<오퍼레이션>:<쪽>' → 응답
    ({"_http":401} 이나 글자도 됨, 없으면 None). 실제로는 캐시 → 호출(출처별 한도·전체 시간 한도).
    키 값은 기록·캐시 이름에 넣지 않음."""

    def __init__(self, offline=None, cache_dir=None, max_calls=MAX_CALLS, seoul_key=None, data_key=None,
                 time_cap=TIME_CAP):
        self.offline = offline
        self.cache_dir = cache_dir
        self.max_calls = max_calls
        self.seoul_key = seoul_key
        self.data_key = data_key
        self.deadline = time.monotonic() + time_cap
        self.calls = {}

    def timed_out(self):
        return time.monotonic() > self.deadline

    def get(self, src, name, page):
        k = "%s:%s:%d" % (src, name, page)
        if self.offline is not None:
            self.calls[name] = self.calls.get(name, 0) + 1
            resp = self.offline.get(k)
            status = resp.get("_http", 200) if isinstance(resp, dict) else 200
            self._check_auth(src, status, resp, name)
            return resp if isinstance(resp, dict) and "_http" not in resp else None
        path = None
        if self.cache_dir:
            path = os.path.join(self.cache_dir, "access-" + hashlib.sha1(k.encode()).hexdigest() + ".json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        if self.timed_out():
            print("access: 시간 한도 %d분 → %s 멈춤" % (TIME_CAP // 60, name), flush=True)
            return None
        if self.calls.get(name, 0) >= self.max_calls:
            print("access: %s 호출 한도 %d" % (name, self.max_calls), flush=True)
            return None
        if src == "seoul":
            start = (page - 1) * PER_PAGE + 1
            url = "%s/%s/json/%s/%d/%d/" % (SEOUL_OPEN, urllib.parse.quote(self.seoul_key or "", safe=""),
                                            name, start, start + PER_PAGE - 1)
        else:
            url = METRO + name + "?" + urllib.parse.urlencode(
                {"serviceKey": self.data_key, "dataType": "JSON", "numOfRows": PER_PAGE, "pageNo": page})
        data = None
        for attempt in range(2):
            self.calls[name] = self.calls.get(name, 0) + 1
            status, text = 0, ""
            try:
                with urllib.request.urlopen(url, timeout=30) as r:
                    status, text = r.status, r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:   # 키가 든 URL은 남기지 않음
                status = e.code
                try:
                    text = e.read().decode("utf-8", "replace")
                except Exception:  # noqa: BLE001
                    text = ""
            except Exception as e:  # noqa: BLE001
                print("access: 연결 오류 %s (%s)" % (type(e).__name__, name), flush=True)
                time.sleep(1)
                continue
            try:
                body = json.loads(text)
            except ValueError:
                body = text
            self._check_auth(src, status, body, name)
            if status == 200 and isinstance(body, dict):
                data = body
                break
            print("access: %s → HTTP %s %s" % (name, status, "JSON 아님" if isinstance(body, str) else ""), flush=True)
            if status in (400, 404, 405, 500) or isinstance(body, str):
                break
            time.sleep(1)
        if data is not None and path and not seoul_error(data):
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        return data

    @staticmethod
    def _check_auth(src, status, body, name):
        if src == "seoul":
            if status in (401, 403) or seoul_error(body) == "INFO-100":
                raise AuthError("서울 열린데이터 인증키 오류 (%s)" % name)
        elif is_auth_error(status, body):
            raise AuthError("HTTP %s %s" % (status, name))


def seoul_error(resp):
    """서울 열린데이터 결과 코드(INFO-000 정상이면 '')."""
    if not isinstance(resp, dict):
        return ""
    res = resp.get("RESULT")
    if res is None:
        for v in resp.values():
            if isinstance(v, dict) and "RESULT" in v:
                res = v["RESULT"]
                break
    code = str((res or {}).get("CODE") or "INFO-000")
    return "" if code == "INFO-000" else code


def fetch_seoul(f, service):
    """1000행씩 list_total_count 까지 → (행들, 처음 결과 코드)."""
    rows, page, code = [], 1, ""
    while True:
        resp = f.get("seoul", service, page)
        code = code or seoul_error(resp)
        body = (resp or {}).get(service) or {}
        got = body.get("row") or []
        if isinstance(got, dict):
            got = [got]
        rows += got
        try:
            total = int(body.get("list_total_count") or 0)
        except (TypeError, ValueError):
            total = 0
        if not got or page * PER_PAGE >= total or page >= 200:
            break
        page += 1
    return rows, code


def fetch_metro(f, op):
    rows, page = [], 1
    while True:
        resp = f.get("metro", op, page)
        got = find_items(resp)
        rows += got
        try:
            total = int(_find(resp, ("totalCount", "total_count")) or 0)
        except (TypeError, ValueError):
            total = 0
        if not got or page * PER_PAGE >= total or page >= 50:
            break
        page += 1
    return rows


# ---------------------------------------------------------------- 만들기
def cols_of(rows, n=50):
    """앞 n행 열 이름 합(값 없음) — 첫 실행 뒤 COL_* 맞추기용."""
    ks = set()
    for r in rows[:n]:
        if isinstance(r, dict):
            ks.update(r.keys())
    return sorted(ks)


def build(out_dir, f, made=None, use_seoul=True, use_metro=True):
    """→ meta(dict). 자료가 하나라도 있으면 access/seoul.json 을 씀. 출처 하나가 실패해도 나머지는 계속."""
    made = made or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    doc = {"v": 1, "made": made, "attr": ATTR}
    log = {}
    for name, _svc in SEOUL_SOURCES:
        doc[name] = []
    doc["st_fac"] = []

    seoul_dead = not use_seoul
    for name, svc in SEOUL_SOURCES:
        if seoul_dead:
            log[svc] = {"skip": "SEOUL_OPENAPI_KEY 없음" if not use_seoul else "인증키 오류"}
            continue
        if f.timed_out():
            log[svc] = {"skip": "시간 한도"}
            continue
        try:
            rows, code = fetch_seoul(f, svc)
        except AuthError as e:
            print("access: %s → 서울 열린데이터 출처 모두 건너뜀" % e, flush=True)
            log[svc] = {"skip": "인증키 오류"}
            seoul_dead = True
            continue
        except Exception as e:  # noqa: BLE001  출처 하나의 실패는 나머지를 막지 않음
            print("access: %s 오류 %s → 건너뜀" % (svc, type(e).__name__), flush=True)
            log[svc] = {"skip": "오류 " + type(e).__name__}
            continue
        items, st = parse_seoul(name, rows)
        doc[name] = items
        st["calls"] = f.calls.get(svc, 0)
        if code:
            st["code"] = code
        if rows:
            st["cols"] = cols_of(rows)
        log[svc] = st
        print("access: %s → %s %d개 (받은 행 %d, 범위 밖 %d, 못 읽음 %d)"
              % (svc, name, len(items), st["in"], st["out_bbox"], st["bad"]), flush=True)

    dead = set()
    for t, op, ds in METRO_SOURCES:
        if not use_metro:
            log[op] = {"skip": "DATA_GO_KR_KEY 없음"}
            continue
        if ds in dead:
            log[op] = {"skip": ds + " 활용신청 필요"}
            continue
        if f.timed_out():
            log[op] = {"skip": "시간 한도"}
            continue
        try:
            rows = fetch_metro(f, op)
        except AuthError as e:
            print("access: 15143841/15143843 활용신청 필요 (%s, 데이터셋 %s) → 건너뜀" % (e, ds), flush=True)
            log[op] = {"skip": ds + " 활용신청 필요"}
            dead.add(ds)
            continue
        except Exception as e:  # noqa: BLE001
            print("access: %s 오류 %s → 건너뜀" % (op, type(e).__name__), flush=True)
            log[op] = {"skip": "오류 " + type(e).__name__}
            continue
        items, st = parse_metro(t, rows)
        doc["st_fac"] += items
        st["calls"] = f.calls.get(op, 0)
        if rows:
            st["cols"] = cols_of(rows)
            print("access: %s 첫 행 열 이름 %s" % (op, json.dumps(st["cols"], ensure_ascii=False)), flush=True)
        log[op] = st
        print("access: %s → st_fac %s %d개 (받은 행 %d)" % (op, t, len(items), st["in"]), flush=True)

    # 같은 시설이 두 데이터셋(편의시설·교통약자)에 다 있으면 하나만
    seen, fac = set(), []
    for it in doc["st_fac"]:
        k = (it["t"], it["l"], it["s"], it["x"], it["d"], it["g"])
        if k not in seen:
            seen.add(k)
            fac.append(it)
    doc["st_fac"] = sorted(fac, key=lambda r: (r["l"], r["s"], r["t"], r["x"], r["d"], r["g"], r["op"]))

    counts = {k: len(doc[k]) for k in [n for n, _ in SEOUL_SOURCES] + ["st_fac"]}
    meta = {"v": 1, "made": made, "attr": ATTR, "counts": counts, "log": log}
    adir = os.path.join(out_dir, "access")
    os.makedirs(adir, exist_ok=True)
    meta["written"] = sum(counts.values()) > 0
    if meta["written"]:
        with open(os.path.join(adir, "seoul.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
        meta["bytes"] = os.path.getsize(os.path.join(adir, "seoul.json"))
    else:
        print("access: 모은 자료 없음 → access/seoul.json 안 씀(meta.json 만)", flush=True)
    with open(os.path.join(adir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", help="raw.json('seoul:<서비스>:<쪽>' · 'metro:<오퍼레이션>:<쪽>' → 응답) — 시험용")
    ap.add_argument("--cache", help="받은 응답 저장 폴더")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS, help="출처 하나당 호출 한도")
    ap.add_argument("--made", help="만든 날(시험용, 기본 오늘 UTC)")
    a = ap.parse_args()
    offline = None
    if a.offline:
        with open(a.offline, encoding="utf-8") as fh:
            offline = json.load(fh)
    sk, dk = os.environ.get("SEOUL_OPENAPI_KEY"), os.environ.get("DATA_GO_KR_KEY")
    use_seoul, use_metro = (True, True) if offline is not None else (bool(sk), bool(dk))
    if not (use_seoul or use_metro):
        print("access: SEOUL_OPENAPI_KEY·DATA_GO_KR_KEY 없음 → 건너뜀", flush=True)
        return 0
    if not use_seoul:
        print("access: SEOUL_OPENAPI_KEY 없음 → 서울 열린데이터 건너뜀", flush=True)
    if not use_metro:
        print("access: DATA_GO_KR_KEY 없음 → 서울교통공사 건너뜀", flush=True)
    meta = build(a.out, Fetcher(offline, a.cache, a.max_calls, sk, dk), a.made, use_seoul, use_metro)
    print("access:", json.dumps({"counts": meta["counts"], "bytes": meta.get("bytes", 0)}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
