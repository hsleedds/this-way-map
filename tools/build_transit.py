#!/usr/bin/env python3
"""이쪽이에요 / This Way — 대중교통 조각 만들기 (표준 라이브러리만).

형식·규칙: docs/TRANSIT_CONTRACT.md(약속) · docs/TRANSIT_FORMAT.md(자세히).
출력:  <out>/transit/routes.json, <out>/transit/13/{x}/{y}.json, <out>/transit/meta.json

출처(키는 환경 변수로만, 없으면 그 출처는 건너뜀):
  DATA_GO_KR_KEY    공공데이터포털
    - 서울특별시_노선정보조회 서비스   http://ws.bus.go.kr/api/rest/busRouteInfo/
        getBusRouteList?strSrch=<숫자>   노선 목록(배차 term, 첫차·막차)
        getStaionByRoute?busRouteId=     노선별 경유 정류소(좌표·순번·회차지 transYn)
    - 국토교통부_(TAGO)_버스노선정보   https://apis.data.go.kr/1613000/BusRouteInfoInqireService/
        getCtyCodeList · getRouteNoList · getRouteInfoIem(배차 평일·토·일) · getRouteAcctoThrghSttnList
      (경기 = 도시코드 31xxx. 정류소 좌표는 경유 정류소 목록에 있어 TAGO 버스정류소정보는 v1에 안 씀)
  SEOUL_OPENAPI_KEY 서울 열린데이터광장  http://openapi.seoul.go.kr:8088/<KEY>/json/<서비스>/<시작>/<끝>/
        subwayStationMaster            서울시 역사마스터 정보(역 좌표)
        SearchInfoBySubwayNameService  서울시 지하철역 정보 검색(역명)(외부코드 FR_CODE·영문 이름)
        (v1.1) 지하철 출구·엘리베이터 — 서비스 이름은 --exit-service / --elev-service (기본값·확인 상태는
        TRANSIT_FORMAT.md 6장). 응답 필드는 여러 이름을 받아 줌(parse_exit_rows).
  공휴일: data/holidays_kr.json → <out>/transit/holidays.json 그대로 복사(day_type 규칙은 transit_ref.py).

파싱 함수(parse_*)는 모두 순수 함수 — tests/test_transit.py가 tests/transit_fixture/raw.json으로 시험.

사용:
  python3 tools/build_transit.py --out site                       # 실제(Actions, 키 필요)
  python3 tools/build_transit.py --out /tmp/t --offline tests/transit_fixture/raw.json
"""
import argparse
import datetime
import hashlib
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

Z = 13
R = 6371008.8
WALK_FACTOR = 1.3
PACE = 0.9                 # m/s, 조각 안 xfer 초의 기준 걸음
XFER_MAX_M = 300           # 걷는 거리(직선×1.3) 한도
XFER_MAX_PER_STOP = 8
STATION_XFER_S = 240       # 지하철 같은 역 다른 호선
STATION_SAME_MAX_M = 600   # 같은 이름 역을 같은 역으로 볼 직선 거리
ATTR = "출처: 공공데이터포털·서울 열린데이터광장(공공누리 1유형)"

SEOUL_BUS = "http://ws.bus.go.kr/api/rest/busRouteInfo"
TAGO = "https://apis.data.go.kr/1613000/BusRouteInfoInqireService"
SEOUL_OPEN = "http://openapi.seoul.go.kr:8088"

# 서울 버스 routeType → (이름, 색)
SEOUL_RTYPE = {1: ("공항", "#00A0E9"), 2: ("마을", "#5BB025"), 3: ("간선", "#3D5BAB"),
               4: ("지선", "#5BB025"), 5: ("순환", "#F2B70A"), 6: ("광역", "#E60012"),
               7: ("인천", "#3D5BAB"), 8: ("경기", "#3D5BAB"), 0: ("공용", "#888888")}
SUBWAY_COLOR = {"1호선": "#0052A4", "2호선": "#00A84D", "3호선": "#EF7C1C", "4호선": "#00A5DE",
                "5호선": "#996CAC", "6호선": "#CD7C2F", "7호선": "#747F00", "8호선": "#E6186C",
                "9호선": "#BDB092", "신분당선": "#D4003B", "경의중앙선": "#77C4A3",
                "수인분당선": "#F5A200", "공항철도": "#0090D2", "경춘선": "#0C8E72"}
SUBWAY_CIRCULAR = {"2호선"}
# 지하철 배차(분) v1 어림값: [출퇴근, 그 밖]. 시간표 자료를 붙이면 바꿈.
SUBWAY_HW_DEFAULT = {"wk": [4, 7], "sa": [6, 8], "su": [7, 9]}
SUBWAY_HW = {"2호선": {"wk": [3, 6], "sa": [5, 7], "su": [6, 8]}}
SUBWAY_FIRST, SUBWAY_LAST = "05:30", "24:00"
# v1.1 출구·엘리베이터 (서울 열린데이터광장). 빈 문자열이면 그 자료는 안 받음.
SEOUL_EXIT_SERVICE = ""               # 지하철 출입구 위치(번호·좌표) — 서비스 이름 확인 뒤 채움
SEOUL_ELEV_SERVICE = "tbTraficElvtr"  # 「서울시 지하철역 엘리베이터 위치정보」
EXIT_STATION_MAX_M = 400   # 출구 ↔ 역(정류장) 직선 한도
ELEV_EXIT_MAX_M = 40       # 엘리베이터 ↔ 출구 직선 한도(이 안이면 그 출구에 엘리베이터 표시)
HOLIDAYS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "holidays_kr.json")


def rnd(x):
    """반올림(0.5는 올림) — 세 앱과 같은 규칙."""
    return int(math.floor(x + 0.5))


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(h)))


def tile_of(lat, lon, z=Z):
    n = 1 << z
    x = (lon + 180.0) / 360.0 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return int(math.floor(x)), int(math.floor(y))


def hhmm(s):
    """'20150101043000' · '0430' · 430 · '04:30' → '04:30' (모르면 None)."""
    if s is None:
        return None
    s = str(s).strip().replace(":", "")
    if len(s) >= 12 and s.isdigit():
        s = s[8:12]
    if not s.isdigit() or not 3 <= len(s) <= 4:
        return None
    s = s.zfill(4)
    h, m = int(s[:2]), int(s[2:])
    if h > 29 or m > 59:
        return None
    return "%02d:%02d" % (h, m)


def norm_first_last(first, last):
    """막차가 첫차보다 이르면 다음날 → +24시간("00:30" → "24:30"). 둘 다 있어야 바꿈."""
    if not first or not last:
        return first, last
    fh, fm = (int(v) for v in first.split(":"))
    lh, lm = (int(v) for v in last.split(":"))
    if lh * 60 + lm < fh * 60 + fm:
        lh += 24
    return first, "%02d:%02d" % (lh, lm)


def as_list(x):
    if x is None or x == "":
        return []
    return x if isinstance(x, list) else [x]


def to_int(x, default=0):
    try:
        return int(float(str(x).strip()))
    except (TypeError, ValueError):
        return default


# ------------------------------------------------------------------ 받기

class Fetcher:
    """요청 → JSON. offline(dict: 키 → 응답)이 있으면 그것만 씀. 키 값은 기록·캐시 이름에 넣지 않음."""

    def __init__(self, offline=None, cache_dir=None, max_calls=20000):
        self.offline = offline
        self.cache_dir = cache_dir
        self.max_calls = max_calls
        self.calls = 0
        self.errors = []
        self.fails = {}       # 출처별 연속 실패 수 — 5번 연속 실패하면 그 출처는 그만(해외 IP 차단 등)
        self.ok = {}
        self.dead = set()
        self.t0 = time.time()
        self.budget_s = float(os.environ.get("TRANSIT_TIME_BUDGET_S", "2400"))   # 전체 40분 넘으면 그만(받은 것까지로 조각 만듦)

    @staticmethod
    def key(src, op, params):
        return "%s:%s?%s" % (src, op, "&".join("%s=%s" % (k, params[k]) for k in sorted(params)))

    def get(self, src, op, params):
        k = self.key(src, op, params)
        if self.offline is not None:
            return self.offline.get(k)
        path = None
        if self.cache_dir:
            path = os.path.join(self.cache_dir, hashlib.sha1(k.encode()).hexdigest() + ".json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        if self.calls >= self.max_calls:
            self.errors.append("호출 한도 " + k)
            return None
        if src in self.dead:
            return None
        if time.time() - self.t0 > self.budget_s:
            if "시간 한도" not in self.errors:
                self.errors.append("시간 한도")
            return None
        url = self._url(src, op, params)
        if url is None:
            return None
        data = None
        for attempt in range(2):
            self.calls += 1
            try:
                with urllib.request.urlopen(url, timeout=12) as r:
                    data = json.loads(r.read().decode("utf-8"))
                break
            except Exception as e:  # noqa: BLE001 — 키가 든 URL은 남기지 않음
                if attempt == 1:
                    self.errors.append("%s:%s %s" % (src, op, type(e).__name__))
                time.sleep(1)
        if data is None:
            self.fails[src] = self.fails.get(src, 0) + 1
            if self.fails[src] >= 5 and not self.ok.get(src):
                self.dead.add(src)
                self.errors.append("%s 처음부터 5번 연속 실패 → 이 출처 건너뜀" % src)
                print("transit: %s 연결 안 됨 → 건너뜀" % src, flush=True)
        else:
            self.fails[src] = 0
            self.ok[src] = self.ok.get(src, 0) + 1
            if self.calls % 100 == 0:
                print("transit: 호출 %d번, 성공 %s, %.0f초" % (self.calls, dict(self.ok), time.time() - self.t0), flush=True)
        time.sleep(0.05)
        if data is not None and path:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        return data

    @staticmethod
    def _url(src, op, params):
        if src == "seoulbus":
            key = os.environ.get("DATA_GO_KR_KEY")
            if not key:
                return None
            q = dict(params, serviceKey=key, resultType="json")
            return "%s/%s?%s" % (SEOUL_BUS, op, urllib.parse.urlencode(q))
        if src == "tago":
            key = os.environ.get("DATA_GO_KR_KEY")
            if not key:
                return None
            q = dict(params, serviceKey=key, _type="json")
            return "%s/%s?%s" % (TAGO, op, urllib.parse.urlencode(q))
        if src == "seoulopen":
            key = os.environ.get("SEOUL_OPENAPI_KEY")
            if not key:
                return None
            return "%s/%s/json/%s/%s/%s/" % (SEOUL_OPEN, urllib.parse.quote(key), op, params["start"], params["end"])
        return None


# ------------------------------------------------------------------ 파싱 (순수)

def seoulbus_items(resp):
    if not resp:
        return []
    if str((resp.get("msgHeader") or {}).get("headerCd", "0")) not in ("0", "4"):
        return []
    return as_list((resp.get("msgBody") or {}).get("itemList"))


def parse_seoul_route_list(resp):
    out = []
    for it in seoulbus_items(resp):
        rt = to_int(it.get("routeType"), 0)
        if rt == 9:  # 폐지
            continue
        out.append({"id": str(it["busRouteId"]), "name": str(it.get("busRouteNm", "")).strip(),
                    "rtype": rt, "term": to_int(it.get("term"), 0),
                    "first": hhmm(it.get("firstBusTm")), "last": hhmm(it.get("lastBusTm"))})
    return out


def parse_seoul_route_stations(resp):
    """경유 정류소 → [{node, ars, name, lat, lon, turn}] 순번 순. arsId '0'(미정차 가상 정류소)·좌표 없음은 뺌."""
    rows = []
    for it in seoulbus_items(resp):
        ars = str(it.get("arsId", "")).strip()
        lat, lon = float(it.get("gpsY") or 0), float(it.get("gpsX") or 0)
        rows.append((to_int(it.get("seq")), {
            "node": str(it.get("station")), "ars": ars, "name": str(it.get("stationNm", "")).strip(),
            "lat": lat, "lon": lon, "turn": str(it.get("transYn", "N")).upper() == "Y",
            "skip": ars in ("", "0") or lat == 0 or lon == 0}))
    rows.sort(key=lambda r: r[0])
    return [r[1] for r in rows]


def split_at_turn(stations):
    """회차지(turn) 기준으로 [가는 길, 오는 길]. 회차지는 두 쪽에 다 들어감. 없으면 한 방향."""
    for i, s in enumerate(stations):
        if s["turn"] and 0 < i < len(stations) - 1:
            return [stations[:i + 1], stations[i:]]
    return [stations]


def tago_items(resp):
    if not resp:
        return []
    r = resp.get("response") or {}
    if str((r.get("header") or {}).get("resultCode", "00")) not in ("00", "0"):
        return []
    items = (r.get("body") or {}).get("items")
    if not isinstance(items, dict):
        return []
    return as_list(items.get("item"))


def tago_total(resp):
    try:
        return int(resp["response"]["body"]["totalCount"])
    except (KeyError, TypeError, ValueError):
        return 0


def parse_tago_cities(resp, prefixes=("31",)):
    return [str(it["citycode"]) for it in tago_items(resp) if str(it.get("citycode", "")).startswith(prefixes)]


def parse_tago_route_list(resp):
    return [{"id": str(it["routeid"]), "name": str(it.get("routeno", "")).strip(), "kind": str(it.get("routetp", "")),
             "first": hhmm(it.get("startvehicletime")), "last": hhmm(it.get("endvehicletime"))}
            for it in tago_items(resp)]


def parse_tago_route_info(resp):
    items = tago_items(resp)
    if not items:
        return {}
    it = items[0]
    return {"wk": to_int(it.get("intervaltime"), 0), "sa": to_int(it.get("intervalsattime"), 0),
            "su": to_int(it.get("intervalsuntime"), 0),
            "first": hhmm(it.get("startvehicletime")), "last": hhmm(it.get("endvehicletime"))}


def parse_tago_route_stops(resp):
    """→ {방향(updowncd): [정류소…]} nodeord 순."""
    rows = []
    for it in tago_items(resp):
        rows.append((to_int(it.get("updowncd")), to_int(it.get("nodeord")), {
            "node": str(it.get("nodeid")), "ars": str(it.get("nodeno", "") or ""), "name": str(it.get("nodenm", "")).strip(),
            "lat": float(it.get("gpslati") or 0), "lon": float(it.get("gpslong") or 0), "turn": False,
            "skip": not it.get("gpslati") or not it.get("gpslong")}))
    rows.sort(key=lambda r: (r[0], r[1]))
    out = {}
    for d, _, s in rows:
        out.setdefault(d, []).append(s)
    return out


def seoulopen_rows(resp, op):
    body = (resp or {}).get(op) or {}
    code = str(((body.get("RESULT") or {}).get("CODE")) or "INFO-000")
    if code != "INFO-000":
        return []
    return as_list(body.get("row"))


def norm_line(s):
    s = str(s or "").strip()
    if s[:2].isdigit() and s[0] == "0":
        s = s[1:]
    return s


def norm_station(s):
    s = str(s or "").strip()
    if "(" in s:
        s = s[:s.index("(")]
    if s.endswith("역") and len(s) > 1:
        s = s[:-1]
    return s.strip()


# 역사마스터 ROUTE(철도 노선 이름) → 역명 검색 LINE_NUM(승객용 호선 이름) (12-08 실제 응답으로 확인)
MASTER_LINE_ALIAS = {
    "7호선(인천)": "7호선", "9호선(연장)": "9호선", "신분당선(연장)": "신분당선", "신분당선(연장2)": "신분당선",
    "경부선": "1호선", "경원선": "1호선", "경인선": "1호선", "장항선": "1호선",
    "안산선": "4호선", "과천선": "4호선", "진접선": "4호선", "일산선": "3호선", "별내선": "8호선",
    "분당선": "수인분당선", "수인선": "수인분당선", "중앙선": "경의선", "경의중앙선": "경의선",
    "공항철도1호선": "공항철도", "김포골드라인": "김포도시철도", "에버라인선": "용인경전철",
    "우이신설선": "우이신설경전철", "의정부선": "의정부경전철", "인천1호선": "인천선", "수도권 광역급행철도": "GTX-A",
}


def master_line(route):
    line = norm_line(route)
    return MASTER_LINE_ALIAS.get(line, line)


def parse_subway(master_rows, info_rows):
    """역사마스터(좌표) + 역명 검색(FR_CODE·영문) → [{cd, line, name, en, fr, lat, lon}]. 좌표 없는 역은 뺌."""
    pos = {}
    for r in master_rows:
        try:
            pos[(master_line(r.get("ROUTE")), norm_station(r.get("BLDN_NM")))] = (float(r["LAT"]), float(r["LOT"]))
        except (KeyError, TypeError, ValueError):
            continue
    out = []
    for r in info_rows:
        line, name = norm_line(r.get("LINE_NUM")), norm_station(r.get("STATION_NM"))
        p = pos.get((line, name))
        if not p:
            continue
        out.append({"cd": str(r.get("STATION_CD")), "line": line, "name": name,
                    "en": str(r.get("STATION_NM_ENG") or "").strip(), "fr": str(r.get("FR_CODE") or "").strip(),
                    "lat": p[0], "lon": p[1]})
    return out


def _fr_split(fr):
    """'211-1' → ('-211', 1) · 'P549' → ('P', 549) · '233' → ('', 233)."""
    if "-" in fr:
        a, b = fr.split("-", 1)
        return "-" + a, to_int(b)
    pre = ""
    while fr and not fr[0].isdigit():
        pre, fr = pre + fr[0], fr[1:]
    return pre, to_int(fr)


def subway_paths(stations, circular=False):
    """한 호선 역 → 순서 목록들(본선 + 지선). 외부코드(FR_CODE) 차례로 어림. 본선 = 가장 큰 무리.
    지선('211-k' 또는 글자 머리 'P549')은 본선의 갈라지는 역(211, 또는 번호가 바로 아래인 역)에서 시작."""
    groups = {}
    for s in stations:
        pre, num = _fr_split(s["fr"])
        groups.setdefault(pre, []).append((num, s["cd"], s))
    if not groups:
        return []
    main_key = max(sorted(groups), key=lambda k: len(groups[k]))
    main = [x[2] for x in sorted(groups[main_key], key=lambda x: (x[0], x[1]))]
    paths = [main + ([main[0]] if circular and len(main) > 2 else [])]
    for k in sorted(groups):
        if k == main_key:
            continue
        br = [x[2] for x in sorted(groups[k], key=lambda x: (x[0], x[1]))]
        junction = None
        if k.startswith("-"):
            base = to_int(k[1:])
            junction = next((m for m in main if _fr_split(m["fr"])[1] == base), None)
        else:
            first = _fr_split(br[0]["fr"])[1]
            lower = [m for m in main if _fr_split(m["fr"])[1] < first]
            junction = lower[-1] if lower else None
        paths.append(([junction] if junction else []) + br)
    return paths


def _first(row, names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return v
    return None


def row_latlon(row):
    """LAT/LOT · YCRD/XCRD · LAT/LNG · NODE_WKT 'POINT(경도 위도)' → (위도, 경도) 또는 None (한국 범위만)."""
    wkt = _first(row, ("NODE_WKT", "WKT", "GEOM"))
    cands = []
    if wkt and "POINT" in str(wkt).upper():
        try:
            inner = str(wkt)[str(wkt).index("(") + 1:str(wkt).rindex(")")].replace(",", " ").split()
            cands.append((float(inner[1]), float(inner[0])))
        except (ValueError, IndexError):
            pass
    for la, lo in (("LAT", "LOT"), ("LAT", "LNG"), ("LAT", "LON"), ("YCRD", "XCRD"), ("Y", "X"),
                   ("CRDNT_Y", "CRDNT_X"), ("LATITUDE", "LONGITUDE")):
        try:
            cands.append((float(row[la]), float(row[lo])))
        except (KeyError, TypeError, ValueError):
            continue
    for lat, lon in cands:
        if 33 <= lat <= 39 and 124 <= lon <= 132:
            return lat, lon
    return None


def exit_no(text):
    """'3번 출입구' · '3' · '2-1번출구' · 'Exit 4' → '3' · '3' · '2-1' · '4' (없으면 '')."""
    t = str(text or "")
    i = 0
    while i < len(t) and not t[i].isdigit():
        i += 1
    j = i
    while j < len(t) and (t[j].isdigit() or (t[j] == "-" and j + 1 < len(t) and t[j + 1].isdigit())):
        j += 1
    return t[i:j]


def _yes(v):
    return str(v or "").strip().upper() in ("Y", "YES", "1", "TRUE", "O", "있음", "설치")


def parse_exit_rows(rows, kind):
    """출구(kind='exit')·엘리베이터(kind='elev') 행 → [{st_cd, st, line, no, lat, lon, flags}].
    좌표 없는 행은 뺌. 엘리베이터 행: 출구 번호가 적혀 있으면 no(아니면 '')."""
    out = []
    for r in rows:
        p = row_latlon(r)
        if not p:
            continue
        st = norm_station(_first(r, ("SBWY_STN_NM", "STATION_NM", "STN_NM", "BLDN_NM", "역명", "STTN_NM")) or "")
        cd = str(_first(r, ("SBWY_STN_CD", "STATION_CD", "STN_CD", "BLDN_ID")) or "").strip()
        line = norm_line(_first(r, ("SBWY_ROUT_LN", "LINE_NUM", "ROUTE", "LINE", "호선")) or "")
        no = exit_no(_first(r, ("EXIT_NO", "ENTRC_NO", "EXIT_NM", "ENTRC_NM", "EXIT", "출입구번호", "출구번호")))
        if kind == "elev":
            flags = 1
        else:
            flags = (1 if _yes(_first(r, ("ELVTR_YN", "ELVT_YN", "EV_YN", "엘리베이터"))) else 0) | \
                    (2 if _yes(_first(r, ("ESCLTR_YN", "ESCL_YN", "ES_YN", "에스컬레이터"))) else 0)
        if not st and not cd:
            continue
        out.append({"st_cd": cd, "st": st, "line": line, "no": no, "lat": p[0], "lon": p[1], "flags": flags})
    return out


def attach_exits(stops, exits, elevs):
    """지하철 정류장마다 ex = [[번호, a, o, flags]] (번호 순, 같은 번호는 하나).
    - 출구는 역 코드(M+코드)가 맞거나, 역 이름(norm_station)이 같고 직선 400 m 안인 지하철 정류장 모두에 붙음
      (같은 역 다른 호선이 같은 출구를 씀).
    - 엘리베이터: 같은 역 출구 가운데 직선 40 m 안 가장 가까운 출구에 flags |= 1. 출구 번호가 적힌
      엘리베이터는 그 번호 출구에 |= 1(없으면 그 자리를 그 번호 출구로 더함). 둘 다 아니면 버림(역 안 엘리베이터일 수 있음).
    → 붙은 출구 수."""
    subway = [s for s in stops.values() if s["k"] == "subway"]
    by_name = {}
    for s in subway:
        by_name.setdefault(norm_station(s["n"]), []).append(s)

    def targets(e):
        out = []
        if e["st_cd"] and ("M" + e["st_cd"]) in stops:
            base = stops["M" + e["st_cd"]]
            out = [s for s in by_name.get(norm_station(base["n"]), [])
                   if haversine(s["lat"], s["lon"], e["lat"], e["lon"]) <= EXIT_STATION_MAX_M]
            return out or [base]
        return [s for s in by_name.get(e["st"], []) if haversine(s["lat"], s["lon"], e["lat"], e["lon"]) <= EXIT_STATION_MAX_M]

    ex = {}   # stop id → {번호: [no, lat, lon, flags]}
    for e in exits:
        if not e["no"]:
            continue
        for s in targets(e):
            ex.setdefault(s["id"], {}).setdefault(e["no"], [e["no"], e["lat"], e["lon"], 0])[3] |= e["flags"]
    for v in elevs:
        for s in targets(v):
            mine = ex.setdefault(s["id"], {})
            if v["no"]:
                mine.setdefault(v["no"], [v["no"], v["lat"], v["lon"], 0])[3] |= 1
                continue
            near = sorted((haversine(x[1], x[2], v["lat"], v["lon"]), x[0]) for x in mine.values())
            if near and near[0][0] <= ELEV_EXIT_MAX_M:
                mine[near[0][1]][3] |= 1
    n = 0
    for sid, mine in ex.items():
        if not mine:
            continue
        keyf = lambda k: (to_int(k.split("-")[0], 9999), to_int(k.split("-")[1], 0) if "-" in k else 0, k)  # noqa: E731
        stops[sid]["ex"] = [[k, rnd(mine[k][1] * 1e6), rnd(mine[k][2] * 1e6), mine[k][3]] for k in sorted(mine, key=keyf)]
        n += len(mine)
    return n


# ------------------------------------------------------------------ 모으기

class Network:
    def __init__(self):
        self.stops = {}    # id → dict
        self.routes = []   # dict

    def add_stop(self, sid, name, lat, lon, kind, no="", en=""):
        if sid not in self.stops:
            self.stops[sid] = {"id": sid, "n": name, "ne": en, "lat": lat, "lon": lon, "k": kind, "no": no}
        return sid

    def add_route(self, rid, name, kind, color, dirs, hw, first, last):
        clean = []
        for stops in dirs:
            seq = []
            for s in stops:
                if not seq or seq[-1] != s:
                    seq.append(s)
            if len(seq) >= 2:
                clean.append(seq)
        if not clean or not hw:
            return
        first, last = norm_first_last(first or "05:00", last or "23:00")
        self.routes.append({"id": rid, "name": name, "type": kind, "color": color, "dirs": clean,
                            "hw": hw, "first": first, "last": last})


def bus_hw(term_wk, term_sa=0, term_su=0):
    """배차(분). 출퇴근·그 밖 따로 없으면 같은 값. 토·일 없으면 평일×1.2·×1.3(어림)."""
    if term_wk <= 0:
        return None
    sa = term_sa if term_sa > 0 else rnd(term_wk * 1.2)
    su = term_su if term_su > 0 else rnd(term_wk * 1.3)
    return {"wk": [term_wk, term_wk], "sa": [sa, sa], "su": [su, su]}


def run_seconds(kind, a, b):
    d = haversine(a["lat"], a["lon"], b["lat"], b["lon"])
    if kind == "subway":
        return max(60, rnd(d / 10.0 + 25))
    return max(30, rnd(d * WALK_FACTOR / 4.5 + 15))


def collect_seoul_bus(f, net, log):
    routes = {}
    for digit in "0123456789":
        for r in parse_seoul_route_list(f.get("seoulbus", "getBusRouteList", {"strSrch": digit})):
            routes.setdefault(r["id"], r)
    for rid in sorted(routes):
        r = routes[rid]
        st = parse_seoul_route_stations(f.get("seoulbus", "getStaionByRoute", {"busRouteId": rid}))
        dirs = []
        for part in split_at_turn(st):
            dirs.append([net.add_stop("S" + s["node"], s["name"], s["lat"], s["lon"], "bus", s["ars"])
                         for s in part if not s["skip"]])
        sub, color = SEOUL_RTYPE.get(r["rtype"], ("", "#3D5BAB"))
        net.add_route("B" + rid, r["name"], "bus", color, dirs, bus_hw(r["term"]), r["first"], r["last"])
    log["seoulbus_routes"] = len(routes)


def collect_tago(f, net, log, prefixes=("31",)):
    cities = parse_tago_cities(f.get("tago", "getCtyCodeList", {}), prefixes)
    n = 0
    for city in cities:
        routes, page = [], 1
        while True:
            resp = f.get("tago", "getRouteNoList", {"cityCode": city, "numOfRows": 1000, "pageNo": page})
            got = parse_tago_route_list(resp)
            routes += got
            if not got or page * 1000 >= tago_total(resp):
                break
            page += 1
        for r in sorted(routes, key=lambda r: r["id"]):
            info = parse_tago_route_info(f.get("tago", "getRouteInfoIem", {"cityCode": city, "routeId": r["id"]}))
            by_dir = parse_tago_route_stops(f.get("tago", "getRouteAcctoThrghSttnList",
                                                  {"cityCode": city, "routeId": r["id"], "numOfRows": 1000, "pageNo": 1}))
            dirs = []
            for d in sorted(by_dir):
                dirs.append([net.add_stop("T" + s["node"], s["name"], s["lat"], s["lon"], "bus", s["ars"])
                             for s in by_dir[d] if not s["skip"]])
            hw = bus_hw(info.get("wk", 0), info.get("sa", 0), info.get("su", 0))
            net.add_route("T" + r["id"], r["name"], "bus", "#3D5BAB", dirs, hw,
                          info.get("first") or r["first"], info.get("last") or r["last"])
            n += 1
    log["tago_cities"] = len(cities)
    log["tago_routes"] = n


def collect_seoul_subway(f, net, log):
    raw_m = f.get("seoulopen", "subwayStationMaster", {"start": 1, "end": 1000})
    raw_i = f.get("seoulopen", "SearchInfoBySubwayNameService", {"start": 1, "end": 1000})
    master = seoulopen_rows(raw_m, "subwayStationMaster")
    info = seoulopen_rows(raw_i, "SearchInfoBySubwayNameService")
    # 진단(값 없이 모양만): 응답 맨 위 열쇠·결과 코드·첫 줄 열쇠
    def _shape(raw, op, rows):
        if raw is None:
            return "응답 없음(연결 실패)"
        top = list(raw.keys())[:5] if isinstance(raw, dict) else type(raw).__name__
        body = raw.get(op) if isinstance(raw, dict) else None
        code = ((body or {}).get("RESULT") or raw.get("RESULT") or {}) if isinstance(raw, dict) else {}
        return {"top": top, "code": code.get("CODE") if isinstance(code, dict) else None,
                "msg": (code.get("MESSAGE") or "")[:80] if isinstance(code, dict) else None,
                "rows": len(rows), "row_keys": sorted(rows[0].keys())[:20] if rows else []}
    log["subway_shape"] = {"master": _shape(raw_m, "subwayStationMaster", master),
                           "info": _shape(raw_i, "SearchInfoBySubwayNameService", info)}
    print("transit: 지하철 응답 모양", json.dumps(log["subway_shape"], ensure_ascii=False), flush=True)
    stations = parse_subway(master, info)
    # 진단: 짝이 안 맞는 역 이름(공개 역 이름뿐, 비밀 없음) 몇 개씩
    try:
        mk = {(master_line(r.get("ROUTE")), norm_station(r.get("BLDN_NM"))) for r in master}
        ik = {(norm_line(r.get("LINE_NUM")), norm_station(r.get("STATION_NM"))) for r in info}
        log["subway_unmatched"] = {"master_only": sorted(mk - ik)[:25], "info_only": sorted(ik - mk)[:25],
                                   "master_lines": sorted({k[0] for k in mk})[:40], "info_lines": sorted({k[0] for k in ik})[:40]}
        print("transit: 지하철 짝 안 맞음", json.dumps(log["subway_unmatched"], ensure_ascii=False), flush=True)
    except Exception:  # noqa: BLE001
        pass
    by_line = {}
    for s in stations:
        by_line.setdefault(s["line"], []).append(s)
    for line in sorted(by_line):
        paths = subway_paths(by_line[line], line in SUBWAY_CIRCULAR)
        dirs = []
        for p in paths:
            ids = [net.add_stop("M" + s["cd"], s["name"] + "역", s["lat"], s["lon"], "subway", "", s["en"]) for s in p]
            dirs += [ids, ids[::-1]]
        net.add_route("L" + line, line, "subway", SUBWAY_COLOR.get(line, "#888888"), dirs,
                      SUBWAY_HW.get(line, SUBWAY_HW_DEFAULT), SUBWAY_FIRST, SUBWAY_LAST)
    log["subway_stations"] = len(stations)
    log["subway_lines"] = len(by_line)


def seoulopen_all(f, op, max_rows=10000):
    """1000행씩 끝까지(list_total_count) 받기."""
    rows, start = [], 1
    while start <= max_rows:
        resp = f.get("seoulopen", op, {"start": start, "end": start + 999})
        got = seoulopen_rows(resp, op)
        rows += got
        total = to_int(((resp or {}).get(op) or {}).get("list_total_count"), 0)
        if not got or start + 999 >= total:
            break
        start += 1000
    return rows


def collect_exits(f, log, exit_service, elev_service):
    """→ (출구 목록, 엘리베이터 목록). 서비스 이름이 비면 건너뜀."""
    exits = parse_exit_rows(seoulopen_all(f, exit_service), "exit") if exit_service else []
    elevs = parse_exit_rows(seoulopen_all(f, elev_service), "elev") if elev_service else []
    log["exit_rows"] = len(exits)
    log["elev_rows"] = len(elevs)
    return exits, elevs


# ------------------------------------------------------------------ 내보내기

def transfers(stops):
    """[(from, to, 초)] — 걷기: 직선×1.3 ≤ 300 m, 가까운 8곳. 지하철 같은 이름 역(600 m 안) = 240초."""
    cell = 0.003
    grid = {}
    for s in stops.values():
        grid.setdefault((int(math.floor(s["lat"] / cell)), int(math.floor(s["lon"] / cell))), []).append(s)
    out = []
    for sid in sorted(stops):
        a = stops[sid]
        ci, cj = int(math.floor(a["lat"] / cell)), int(math.floor(a["lon"] / cell))
        walk, station = [], []
        for di in (-2, -1, 0, 1, 2):
            for dj in (-2, -1, 0, 1, 2):
                for b in grid.get((ci + di, cj + dj), ()):
                    if b["id"] == sid:
                        continue
                    d = haversine(a["lat"], a["lon"], b["lat"], b["lon"])
                    if (a["k"] == b["k"] == "subway" and d <= STATION_SAME_MAX_M
                            and norm_station(a["n"]) == norm_station(b["n"])):
                        station.append(b["id"])
                    elif rnd(d * WALK_FACTOR) <= XFER_MAX_M:
                        walk.append((rnd(d * WALK_FACTOR), b["id"]))
        walk.sort()
        for bid in sorted(station):
            out.append((sid, bid, STATION_XFER_S))
        for m, bid in walk[:XFER_MAX_PER_STOP]:
            out.append((sid, bid, rnd(m / PACE)))
    return out


def write(net, out_dir, made, sources, exits=(), elevs=(), holidays_path=HOLIDAYS):
    tdir = os.path.join(out_dir, "transit")
    os.makedirs(tdir, exist_ok=True)
    used = set()
    serving = {}
    routes_out = []
    for r in sorted(net.routes, key=lambda r: r["id"]):
        dirs = []
        for seq in r["dirs"]:
            run = [run_seconds(r["type"], net.stops[a], net.stops[b]) for a, b in zip(seq, seq[1:])]
            dirs.append({"to": net.stops[seq[-1]]["n"], "stops": seq, "run": run})
            for s in seq:
                used.add(s)
                serving.setdefault(s, set()).add(r["id"])
        routes_out.append({"id": r["id"], "name": r["name"], "type": r["type"], "color": r["color"], "dirs": dirs,
                           "hw": r["hw"], "first": r["first"], "last": r["last"]})
    stops = {k: v for k, v in net.stops.items() if k in used}
    n_exits = attach_exits(stops, exits, elevs)
    doc = {"v": 1, "made": made, "attr": ATTR, "routes": routes_out}
    with open(os.path.join(tdir, "routes.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))

    tiles = {}
    for s in stops.values():
        tiles.setdefault(tile_of(s["lat"], s["lon"]), {"stops": [], "xfer": []})["stops"].append(s)
    tile_by_stop = {s["id"]: tile_of(s["lat"], s["lon"]) for s in stops.values()}
    xf = transfers(stops)
    for a, b, sec in xf:
        tiles[tile_by_stop[a]]["xfer"].append([a, b, sec])
    total = 0
    for (x, y), t in sorted(tiles.items()):
        st = []
        for s in sorted(t["stops"], key=lambda s: s["id"]):
            o = {"id": s["id"], "n": s["n"]}
            if s["ne"]:
                o["ne"] = s["ne"]
            o.update({"a": rnd(s["lat"] * 1e6), "o": rnd(s["lon"] * 1e6), "k": s["k"], "r": sorted(serving[s["id"]])})
            if s["no"]:
                o["no"] = s["no"]
            if s.get("ex"):
                o["ex"] = s["ex"]
            st.append(o)
        d = os.path.join(tdir, str(Z), str(x))
        os.makedirs(d, exist_ok=True)
        body = json.dumps({"v": 1, "z": Z, "x": x, "y": y, "stops": st, "xfer": t["xfer"]},
                          ensure_ascii=False, separators=(",", ":"))
        total += len(body.encode())
        with open(os.path.join(d, "%d.json" % y), "w", encoding="utf-8") as f:
            f.write(body)
    hol_years = []
    if holidays_path and os.path.exists(holidays_path):
        with open(holidays_path, encoding="utf-8") as f:
            hol = json.load(f)
        with open(os.path.join(tdir, "holidays.json"), "w", encoding="utf-8") as f:
            json.dump(hol, f, ensure_ascii=False, separators=(",", ":"))
        hol_years = hol.get("years", [])
    meta = {"v": 1, "made": made, "attr": ATTR, "sources": sources, "z": Z,
            "routes": len(routes_out), "stops": len(stops), "tiles": len(tiles), "xfer": len(xf),
            "exits": n_exits, "stations_with_exits": sum(1 for s in stops.values() if s.get("ex")),
            "holidays_years": hol_years,
            "bytes_routes": os.path.getsize(os.path.join(tdir, "routes.json")), "bytes_tiles": total}
    with open(os.path.join(tdir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return meta


def build(out_dir, fetcher, made=None, tago_prefixes=("31",), exit_service=SEOUL_EXIT_SERVICE,
          elev_service=SEOUL_ELEV_SERVICE, holidays_path=HOLIDAYS):
    made = made or datetime.date.today().isoformat()
    net, log, sources = Network(), {}, []
    exits, elevs = [], []
    offline = fetcher.offline is not None
    if offline or os.environ.get("DATA_GO_KR_KEY"):
        collect_seoul_bus(fetcher, net, log)
        sources.append("서울특별시_노선정보조회 서비스(공공데이터포털)")
        if tago_prefixes:   # (HS 12-08 01:53 「일단 서울만」) 기본은 비어 있음 → 경기·지방 TAGO 안 받음
            collect_tago(fetcher, net, log, tago_prefixes)
            sources.append("국토교통부_(TAGO)_버스노선정보(공공데이터포털)")
    else:
        print("DATA_GO_KR_KEY 없음 → 버스 건너뜀", file=sys.stderr)
    if offline or os.environ.get("SEOUL_OPENAPI_KEY"):
        collect_seoul_subway(fetcher, net, log)
        sources.append("서울시 역사마스터 정보·지하철역 정보(서울 열린데이터광장)")
        exits, elevs = collect_exits(fetcher, log, exit_service, elev_service)
        if exits or elevs:
            sources.append("서울시 지하철 출입구·엘리베이터 위치(서울 열린데이터광장)")
    else:
        print("SEOUL_OPENAPI_KEY 없음 → 지하철 건너뜀", file=sys.stderr)
    if not net.routes:
        print("노선이 하나도 없음 → 아무것도 쓰지 않음", file=sys.stderr)
        return None
    meta = write(net, out_dir, made, sources, exits, elevs, holidays_path)
    meta["log"] = log
    meta["calls"] = fetcher.calls
    meta["errors"] = fetcher.errors[:20]
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", help="raw.json(요청 키 → 응답) — 시험용")
    ap.add_argument("--cache", help="받은 응답 저장 폴더(다시 실행 때 재사용)")
    ap.add_argument("--max-calls", type=int, default=20000)
    ap.add_argument("--tago-prefix", default="", help="TAGO 도시코드 머리(쉼표). 31 = 경기. 비우면 TAGO 안 받음(지금 서울만, HS 12-08)")
    ap.add_argument("--made")
    ap.add_argument("--exit-service", default=os.environ.get("SEOUL_EXIT_SERVICE", SEOUL_EXIT_SERVICE),
                    help="서울 열린데이터광장 지하철 출입구 서비스 이름(빈 값 = 안 받음)")
    ap.add_argument("--elev-service", default=os.environ.get("SEOUL_ELEV_SERVICE", SEOUL_ELEV_SERVICE),
                    help="서울 열린데이터광장 지하철역 엘리베이터 서비스 이름(빈 값 = 안 받음)")
    ap.add_argument("--holidays", default=HOLIDAYS)
    a = ap.parse_args()
    offline = None
    if a.offline:
        with open(a.offline, encoding="utf-8") as f:
            offline = json.load(f)
    meta = build(a.out, Fetcher(offline, a.cache, a.max_calls), a.made, tuple(p for p in a.tago_prefix.split(",") if p),
                 a.exit_service, a.elev_service, a.holidays)
    print(json.dumps(meta, ensure_ascii=False, indent=1))
    return 0 if meta else 1


if __name__ == "__main__":
    sys.exit(main())
