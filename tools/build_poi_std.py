#!/usr/bin/env python3
"""이쪽이에요 / This Way — 전국 표준데이터 장소 층 모으기 (표준 라이브러리만).

HS 12-12: 어르신 걷기·밤길·여행 검색에 쓸 「전국 ○○ 표준데이터」(공공데이터포털)를 한 파일로.
  꼭: 육교 · 보안등(밤길 밝기) · 도시공원 · 교통약자이동지원센터 · 공공시설개방
  관광·검색: 관광안내소 · 박물관미술관 · 향토유산(구 향토문화유적) · 문화축제 · 공연행사 · 도서관
  선택: 무료급식소 · 건강증진센터 · 자전거대여소

출처: 공공데이터포털 표준데이터 Open API (키 DATA_GO_KR_KEY, 디코딩 키를 serviceKey 로)
  https://api.data.go.kr/openapi/<엔드포인트>?serviceKey=&pageNo=N&numOfRows=1000&type=json
  응답 {"response":{"header":{"resultCode":"00"},"body":{"items":[…],"totalCount":"…"}}}, 열 이름은 camelCase
  (latitude · longitude · parkNm · fcltyNm · fstvlNm …) — 일부만 확인됨 → 열 이름을 여러 개 받고, 첫 행 열 이름을 meta 에 남김.
  **데이터셋마다 활용신청(자동 승인)이 따로 필요.** HTTP 401/403·SERVICE_KEY_IS_NOT_REGISTERED 면
  「<데이터셋 번호> 활용신청 필요」 한 줄 남기고 그 출처만 건너뜀. resultCode 03(자료 없음)은 빈 층.

출력: <out>/poi/kr_std.json (형식: docs/TRANSIT_FORMAT.md 10장, 자료가 하나라도 있을 때만)
      <out>/poi/meta.json (개수·출처별 기록·건너뛴 이유, 늘)
      보안등이 LIGHT_MAX_BYTES(15 MB)를 넘으면 <out>/poi/light/{x}/{y}.json (z13 조각)으로 나누고 kr_std.json 에는 light_tiles 만.
  좌표는 소수 6자리(보안등은 5자리 + 20 m 격자에 하나), 한국 범위(위도 33.0–38.7, 경도 124.5–132.0) 밖은 뺌.
  키 값은 기록·캐시 파일 이름에 넣지 않음(캐시 이름 = poi-<sha1(std:<엔드포인트>:<쪽>)>.json).
  보안등은 작은 층을 다 받은 뒤 마지막에(남은 시간만큼) — 못 다 받으면 meta partial, 다음 실행이 캐시로 이어 받음.

사용:
  python3 tools/build_poi_std.py --out site --cache /tmp/transit_raw                 # 실제(Actions)
  python3 tools/build_poi_std.py --out /tmp/p --offline tests/poi_fixture/raw.json --made 2026-12-12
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
from build_transit import tile_of  # noqa: E402

ATTR = "출처: 공공데이터포털 전국 표준데이터(공공누리 1유형·저작자표시)"
API = "https://api.data.go.kr/openapi/"
PER_PAGE = 1000
MAX_CALLS = 60           # 출처 하나당 (보안등 빼고 — 가장 큰 도시공원·공공시설개방도 수만 행 이하)
LIGHT_CALLS = 2500       # 보안등 (행 수 미확인, 수십만~백만대 예상)
TIME_CAP = 25 * 60       # 전체 25분
LIGHT_MAX_BYTES = 15 * 1000 * 1000
LIGHT_Z = 13
LIGHT_GRID_M = 20.0
KR = (33.0, 38.7, 124.5, 132.0)   # 위도 min, max, 경도 min, max (제주·독도 포함)

# (층, 데이터셋 번호, 엔드포인트, 모양) — 순서대로 받음, 보안등은 늘 마지막.
#   모양: name · phone · region · type · dates  (위도·경도 뒤에 붙는 칸)
SOURCES = (
    ("bridge", "15025444", "tn_pubr_public_overpass_api", ("name",)),
    ("park", "15012890", "tn_pubr_public_cty_park_info_api", ("name",)),
    ("mobility", "15028207", "tn_pubr_public_tfcwker_mvmn_cnter_api", ("name", "phone", "region")),
    ("pubfac", "15013117", "tn_pubr_public_pblfclt_opn_info_api", ("name", "type")),
    ("tour_info", "15013112", "tn_pubr_public_trsmic_api", ("name", "phone")),
    ("museum", "15017323", "tn_pubr_public_museum_artgr_info_api", ("name", "type")),
    ("heritage", "15021147", "tn_pubr_public_nvpc_cltur_relics_api", ("name", "type")),
    ("festival", "15013104", "tn_pubr_public_cltur_fstvl_api", ("name", "dates")),
    ("show", "15013106", "tn_pubr_public_pblprfr_event_info_api", ("name", "dates")),
    ("library", "15013109", "tn_pubr_public_lbrry_api", ("name", "type")),
    ("meal", "15013107", "tn_pubr_public_free_mlsv_api", ("name", "phone")),
    ("health", "15021137", "tn_pubr_public_hp_cnter_api", ("name", "phone")),
    ("bike", "15017319", "tn_pubr_public_bcycl_lend_api", ("name",)),
    ("light", "15017320", "tn_pubr_public_scrty_lmp_api", ()),
)
LAYERS = tuple(s[0] for s in SOURCES)

# 열 이름(여러 개 — 앞쪽이 먼저). 확인된 것: latitude/longitude, parkNm, fcltyNm/fcltyType(박물관), fstvlNm/fstvlStartDate.
COL_LAT = ("latitude", "LATITUDE", "lat", "la", "위도")
COL_LNG = ("longitude", "LONGITUDE", "lng", "lon", "lo", "경도")
COL_NAME = {
    "bridge": ("ovrpassNm", "overpassNm", "ovrpasNm", "ovpsNm", "fcltyNm", "육교명"),
    "park": ("parkNm", "공원명"),
    "mobility": ("tfcwkerMvmnCnterNm", "cnterNm", "centerNm", "fcltyNm", "교통약자이동지원센터명", "센터명"),
    "pubfac": ("opnFcltyNm", "fcltyNm", "opnPlaceNm", "개방시설명"),
    "tour_info": ("trsmicNm", "trsmicnterNm", "tourInfoNm", "fcltyNm", "관광안내소명"),
    "museum": ("fcltyNm", "시설명"),
    "heritage": ("nvpcNm", "nvpcClturRelicsNm", "clturRelicsNm", "hrtgNm", "향토유산명", "향토문화유적명"),
    "festival": ("fstvlNm", "축제명"),
    "show": ("eventNm", "evntNm", "pblprfrEventNm", "행사명"),
    "library": ("lbrryNm", "libNm", "도서관명"),
    "meal": ("fcltyNm", "mlsvNm", "시설명"),
    "health": ("hpCnterNm", "hlthPrmotnCnterNm", "cnterNm", "fcltyNm", "건강증진센터명"),
    "bike": ("bcyclLendNm", "lendNm", "bcyclLendPlaceNm", "fcltyNm", "자전거대여소명"),
}
COL_TYPE = {
    "pubfac": ("opnFcltyType", "opnFcltySe", "opnFcltyTy", "fcltyType", "fcltySe", "개방시설유형구분"),
    "museum": ("fcltyType", "fcltySe", "museumArtgrSe", "박물관미술관구분"),
    "heritage": ("nvpcSe", "nvpcKnd", "nvpcType", "clturRelicsSe", "향토유산구분", "향토유산종류"),
    "library": ("lbrrySe", "lbrryType", "libType", "도서관유형"),
}
COL_PHONE = ("rsrvtPhoneNumber", "rsvtPhoneNumber", "resvePhoneNumber", "cnterPhoneNumber", "phoneNumber",
             "operPhoneNumber", "telno", "전화번호", "예약전화번호", "안내소전화번호")
COL_START = ("fstvlStartDate", "eventStartDate", "evntStartDate", "startDate", "행사시작일자", "축제시작일자")
COL_END = ("fstvlEndDate", "eventEndDate", "evntEndDate", "endDate", "행사종료일자", "축제종료일자")
COL_ADDR = ("rdnmadr", "lnmadr", "소재지도로명주소", "소재지지번주소")
COL_SIDO = ("ctprvnNm", "시도명")
COL_SGG = ("signguNm", "시군구명")
# 이름을 못 찾을 때 「…Nm」 중에서 빼는 것(기관·지역 이름)
NOT_NAME = ("institutionNm", "operInstitutionNm", "mngInstitutionNm", "ctprvnNm", "signguNm", "mnnstNm",
            "auspcInstt", "operInsttNm", "chrgDeptNm", "relateInstt", "suprtInstt", "insttNm")


class AuthError(Exception):
    pass


def _first(row, names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _num(v):
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def in_kr(lat, lng):
    return KR[0] <= lat <= KR[1] and KR[2] <= lng <= KR[3]


def row_ll(r):
    """위도·경도 → (위도, 경도) 또는 None. 서로 바뀌어 있으면 바로잡음, 한국 범위 밖은 None."""
    a, b = _num(_first(r, COL_LAT)), _num(_first(r, COL_LNG))
    if a is None or b is None or a == 0 or b == 0:
        return None
    if a > 90 and b < 90:
        a, b = b, a
    return (a, b) if in_kr(a, b) else None


def pick_name(layer, r):
    v = _first(r, COL_NAME.get(layer, ()))
    if not v:   # 모르는 열 이름 — 「…Nm」 중 기관·지역 이름이 아닌 첫 값
        for k, x in r.items():
            if isinstance(k, str) and k.endswith("Nm") and k not in NOT_NAME and x not in (None, ""):
                v = str(x).strip()
                break
    return re.sub(r"\s+", " ", v)[:40]


def pick_phone(r):
    v = _first(r, COL_PHONE)
    if not v:
        for k, x in r.items():
            if isinstance(k, str) and ("phone" in k.lower() or "telno" in k.lower()) and x not in (None, ""):
                v = str(x).strip()
                break
    return v[:20]


def pick_region(r):
    """「서울특별시 강남구」처럼 시도·시군구. 시도명·시군구명 열이 없으면 주소 앞 두 낱말."""
    s, g = _first(r, COL_SIDO), _first(r, COL_SGG)
    if s:
        return (s + " " + g).strip()
    a = _first(r, COL_ADDR).split()
    return " ".join(a[:2])[:20]


def ymd(v):
    """'2026-10-01' · '20261001' · '2026.10.1' → '2026-10-01' (모르면 '')."""
    m = re.match(r"^\s*(\d{4})\D?(\d{1,2})\D?(\d{1,2})", str(v or ""))
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return "%04d-%02d-%02d" % (y, mo, d) if 1 <= mo <= 12 and 1 <= d <= 31 else ""


# ---------------------------------------------------------------- 행 → 층
def parse_layer(layer, shape, rows, made):
    """순수 함수. → (목록, 통계). 보안등은 parse_light."""
    st = {"in": len(rows), "out_bbox": 0, "bad": 0, "dup": 0}
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict):
            st["bad"] += 1
            continue
        p = row_ll(r)
        name = pick_name(layer, r)
        if layer == "mobility":
            # 콜택시 센터는 좌표가 없어도 전화번호·지역으로 쓸모 있음 → 좌표 null 로 남김
            if not name:
                st["bad"] += 1
                continue
            item = [round(p[0], 6), round(p[1], 6)] if p else [None, None]
        else:
            if p is None:
                if _num(_first(r, COL_LAT)) is None:
                    st["bad"] += 1
                else:
                    st["out_bbox"] += 1
                continue
            if not name:
                st["bad"] += 1
                continue
            item = [round(p[0], 6), round(p[1], 6)]
        for f in shape:
            if f == "name":
                item.append(name)
            elif f == "phone":
                item.append(pick_phone(r))
            elif f == "region":
                item.append(pick_region(r))
            elif f == "type":
                item.append(re.sub(r"\s+", " ", _first(r, COL_TYPE.get(layer, ())))[:20])
            elif f == "dates":
                a, b = ymd(_first(r, COL_START)), ymd(_first(r, COL_END))
                b = b or a
                if b and b < made:             # 이미 끝난 축제·행사는 뺌
                    st["old"] = st.get("old", 0) + 1
                    item = None
                    break
                item += [a, b]
        if item is None:
            continue
        k = (item[0], item[1], name)
        if k in seen:
            st["dup"] += 1
            continue
        seen.add(k)
        out.append(item)
    out.sort(key=lambda it: (it[0] is None, it[0] or 0, it[1] or 0, it[2:]))
    st["rows"] = len(out)
    return out, st


def parse_light(rows, grid_m=LIGHT_GRID_M):
    """보안등: [위도, 경도] 소수 5자리, grid_m 격자 칸마다 하나(같은 칸의 처음 것). → (목록, 통계)."""
    st = {"in": len(rows), "out_bbox": 0, "bad": 0, "thin": 0}
    dlat = grid_m / 111320.0
    cells = {}
    for r in rows:
        if not isinstance(r, dict):
            st["bad"] += 1
            continue
        p = row_ll(r)
        if p is None:
            st["bad" if _num(_first(r, COL_LAT)) is None else "out_bbox"] += 1
            continue
        cy = int(math.floor(p[0] / dlat))
        dlng = grid_m / (111320.0 * math.cos(math.radians((cy + 0.5) * dlat)))
        k = (cy, int(math.floor(p[1] / dlng)))
        if k in cells:
            st["thin"] += 1
            continue
        cells[k] = [round(p[0], 5), round(p[1], 5)]
    out = sorted(cells.values())
    st["rows"] = len(out)
    return out, st


# ---------------------------------------------------------------- 받기
class Fetcher:
    """offline(dict) 이면 그것만: 열쇠 '<층>:<쪽>' → 응답({"_http":401} 이나 글자도 됨, 없으면 None).
    실제로는 캐시 → 호출(출처별 한도·전체 시간 한도). 키 값은 기록·캐시 이름에 넣지 않음."""

    def __init__(self, offline=None, cache_dir=None, max_calls=MAX_CALLS, light_calls=LIGHT_CALLS, key=None,
                 time_cap=TIME_CAP):
        self.offline = offline
        self.cache_dir = cache_dir
        self.max_calls = max_calls
        self.light_calls = light_calls
        self.key = key
        self.deadline = time.monotonic() + time_cap
        self.calls = {}
        self.cut = set()          # 한도(호출·시간) 때문에 덜 받은 층

    def timed_out(self):
        return time.monotonic() > self.deadline

    def limit(self, layer):
        return self.light_calls if layer == "light" else self.max_calls

    def get(self, layer, endpoint, page):
        if self.offline is not None:
            if self.calls.get(layer, 0) >= self.limit(layer):
                self.cut.add(layer)
                return None
            self.calls[layer] = self.calls.get(layer, 0) + 1
            resp = self.offline.get("%s:%d" % (layer, page))
            status = resp.get("_http", 200) if isinstance(resp, dict) else 200
            if is_auth_error(status, resp):
                raise AuthError("HTTP %s %s" % (status, endpoint))
            return resp if isinstance(resp, dict) and "_http" not in resp else None
        path = None
        if self.cache_dir:
            ck = "std:%s:%d" % (endpoint, page)
            path = os.path.join(self.cache_dir, "poi-" + hashlib.sha1(ck.encode()).hexdigest() + ".json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        if self.timed_out():
            print("poi: 시간 한도 %d분 → %s 멈춤" % (TIME_CAP // 60, layer), flush=True)
            self.cut.add(layer)
            return None
        if self.calls.get(layer, 0) >= self.limit(layer):
            print("poi: %s 호출 한도 %d" % (layer, self.limit(layer)), flush=True)
            self.cut.add(layer)
            return None
        url = API + endpoint + "?" + urllib.parse.urlencode(
            {"serviceKey": self.key, "pageNo": page, "numOfRows": PER_PAGE, "type": "json"})
        data = None
        for _attempt in range(2):
            self.calls[layer] = self.calls.get(layer, 0) + 1
            status, text = 0, ""
            try:
                with urllib.request.urlopen(url, timeout=40) as r:
                    status, text = r.status, r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:   # 키가 든 URL은 남기지 않음
                status = e.code
                try:
                    text = e.read().decode("utf-8", "replace")
                except Exception:  # noqa: BLE001
                    text = ""
            except Exception as e:  # noqa: BLE001
                print("poi: 연결 오류 %s (%s)" % (type(e).__name__, layer), flush=True)
                time.sleep(1)
                continue
            try:
                body = json.loads(text)
            except ValueError:
                body = text
            if is_auth_error(status, body):
                raise AuthError("HTTP %s %s" % (status, endpoint))
            if status == 200 and isinstance(body, dict):
                data = body
                break
            print("poi: %s 쪽 %d → HTTP %s %s" % (layer, page, status, "JSON 아님" if isinstance(body, str) else ""),
                  flush=True)
            if status in (400, 404, 405, 500) or isinstance(body, str):
                break
            time.sleep(1)
        if data is not None and path and result_code(data) in ("", "00", "0"):
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        return data


def result_code(resp):
    c = _find(resp, ("resultCode",)) if isinstance(resp, dict) else None
    return "" if c is None else str(c).strip()


def fetch_all(f, layer, endpoint, max_pages=5000):
    """totalCount 까지 1000행씩 → (행들, 처음 결과 코드, 총 개수)."""
    rows, page, code, total = [], 1, "", 0
    while page <= max_pages:
        resp = f.get(layer, endpoint, page)
        if resp is None:
            if page > 1 and (total == 0 or len(rows) < total):
                f.cut.add(layer)          # 중간 쪽이 빠짐(한도·오류) — 받은 만큼만
            break
        c = result_code(resp)
        code = code or (c if c not in ("00", "0") else "")
        got = find_items(resp)
        rows += got
        try:
            total = int(_find(resp, ("totalCount", "total_count")) or 0)
        except (TypeError, ValueError):
            total = 0
        if not got or page * PER_PAGE >= total:
            break
        page += 1
    return rows, code, total


def cols_of(rows, n=50):
    """앞 n행 열 이름 합(값 없음) — 첫 실행 뒤 COL_* 맞추기용."""
    ks = set()
    for r in rows[:n]:
        if isinstance(r, dict):
            ks.update(r.keys())
    return sorted(ks)


# ---------------------------------------------------------------- 만들기
def write_light_tiles(pdir, pts, attr, made):
    """보안등을 z13 조각 poi/light/{x}/{y}.json 으로. → 조각 수."""
    tiles = {}
    for lat, lng in pts:
        tiles.setdefault(tile_of(lat, lng, LIGHT_Z), []).append([lat, lng])
    for (x, y), p in tiles.items():
        d = os.path.join(pdir, "light", str(x))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "%d.json" % y), "w", encoding="utf-8") as fh:
            json.dump({"v": 1, "z": LIGHT_Z, "x": x, "y": y, "made": made, "attr": attr, "p": p}, fh,
                      ensure_ascii=False, separators=(",", ":"))
    return len(tiles)


def build(out_dir, f, made=None, use_key=True, light_max_bytes=LIGHT_MAX_BYTES):
    """→ meta(dict). 자료가 하나라도 있으면 poi/kr_std.json 을 씀. 출처 하나가 실패해도 나머지는 계속."""
    made = made or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    layers = {k: [] for k in LAYERS}
    log = {}
    for layer, ds, ep, shape in SOURCES:
        if not use_key:
            log[layer] = {"skip": "DATA_GO_KR_KEY 없음", "ds": ds}
            continue
        if f.timed_out():
            log[layer] = {"skip": "시간 한도", "ds": ds}
            continue
        try:
            rows, code, total = fetch_all(f, layer, ep)
        except AuthError as e:
            print("poi: %s 활용신청 필요 (%s, %s) → 건너뜀" % (ds, layer, e), flush=True)
            log[layer] = {"skip": ds + " 활용신청 필요", "ds": ds}
            continue
        except Exception as e:  # noqa: BLE001  출처 하나의 실패는 나머지를 막지 않음
            print("poi: %s 오류 %s → 건너뜀" % (layer, type(e).__name__), flush=True)
            log[layer] = {"skip": "오류 " + type(e).__name__, "ds": ds}
            continue
        if layer == "light":
            items, st = parse_light(rows)
        else:
            items, st = parse_layer(layer, shape, rows, made)
        layers[layer] = items
        st.update({"ds": ds, "calls": f.calls.get(layer, 0), "total": total})
        if code:
            st["code"] = code
        if layer in f.cut:
            st["partial"] = True
        if rows:
            st["cols"] = cols_of(rows)
            print("poi: %s 첫 행 열 이름 %s" % (layer, json.dumps(st["cols"], ensure_ascii=False)), flush=True)
        log[layer] = st
        print("poi: %s → %d개 (받은 행 %d / 총 %d%s)" % (layer, len(items), st["in"], total,
                                                     ", 덜 받음" if st.get("partial") else ""), flush=True)

    counts = {k: len(v) for k, v in layers.items()}
    doc = {"v": 1, "made": made, "attr": ATTR, "layers": layers}
    pdir = os.path.join(out_dir, "poi")
    os.makedirs(pdir, exist_ok=True)
    meta = {"v": 1, "made": made, "attr": ATTR, "counts": counts, "log": log}
    light_bytes = len(json.dumps(layers["light"], separators=(",", ":")))
    if layers["light"] and light_bytes > light_max_bytes:
        n = write_light_tiles(pdir, layers["light"], ATTR, made)
        layers.pop("light")
        doc["light_tiles"] = {"z": LIGHT_Z, "url": "light/{x}/{y}.json", "n": counts["light"], "tiles": n}
        meta["light_tiles"] = n
        print("poi: 보안등 %d개(%.1f MB) → z13 조각 %d개" % (counts["light"], light_bytes / 1e6, n), flush=True)
    meta["written"] = sum(counts.values()) > 0
    if meta["written"]:
        with open(os.path.join(pdir, "kr_std.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
        meta["bytes"] = os.path.getsize(os.path.join(pdir, "kr_std.json"))
    else:
        print("poi: 모은 자료 없음 → poi/kr_std.json 안 씀(meta.json 만)", flush=True)
    need = sorted({v["ds"] for v in log.values() if v.get("skip", "").endswith("활용신청 필요")})
    if need:
        meta["need_apply"] = need
        print("poi: 활용신청 필요 %s" % " ".join(need), flush=True)
    with open(os.path.join(pdir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", help="raw.json('<층>:<쪽>' → 응답) — 시험용")
    ap.add_argument("--cache", help="받은 응답 저장 폴더")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS, help="출처 하나당 호출 한도(보안등 빼고)")
    ap.add_argument("--light-calls", type=int, default=LIGHT_CALLS, help="보안등 호출 한도")
    ap.add_argument("--made", help="만든 날(시험용, 기본 오늘 UTC)")
    a = ap.parse_args()
    offline = None
    if a.offline:
        with open(a.offline, encoding="utf-8") as fh:
            offline = json.load(fh)
    key = os.environ.get("DATA_GO_KR_KEY")
    if offline is None and not key:
        print("poi: DATA_GO_KR_KEY 없음 → 건너뜀", flush=True)
        return 0
    meta = build(a.out, Fetcher(offline, a.cache, a.max_calls, a.light_calls, key), a.made)
    print("poi:", json.dumps({"counts": meta["counts"], "bytes": meta.get("bytes", 0)}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
