#!/usr/bin/env python3
"""이쪽이에요 / This Way — 도시 사이(기차·고속버스·시외버스) 역·터미널 목록 intercity/stations.json 만들기.

HS 12-12 14:48 「진행」: 「서울역까지 지하철 → 10:30 KTX(부산 13:12) → 부산역」. 시간표는 날짜마다 달라서
여기서 미리 만들지 않음 — 앱이 중계(thisway-transit op rail_times·bus_times)로 그날 것을 물음. 여기는 역·터미널 id·이름·위치만.

출처 (공공데이터포털, DATA_GO_KR_KEY — 서비스마다 활용신청 필요, 안 된 것은 한 줄 남기고 건너뜀):
  - 국토교통부_(TAGO)_열차정보       https://apis.data.go.kr/1613000/TrainInfoService
      getCtyCodeList → citycode·cityname, getCtyAcctoTrainSttnList(cityCode) → nodeid·nodename,
      getVhcleKndList → vehiclekndid·vehiclekndnm (등급 이름: KTX·SRT 가 있는지 기록 `grades`)
  - 국토교통부_(TAGO)_고속버스정보     https://apis.data.go.kr/1613000/ExpBusInfoService
      getExpBusTrminlList → terminalId·terminalNm
  - 국토교통부_(TAGO)_시외버스정보     https://apis.data.go.kr/1613000/SuburbsBusInfoService
      getSuberbsBusTrminlList → terminalId·terminalNm
  열 이름은 공식 명세 기준이지만 소문자·낙타 표기가 섞일 수 있어 여러 이름을 받고, 오퍼레이션마다 첫 행 열 이름을 meta `cols` 에 남김.

위치 (OpenStreetMap, build-tiles 가 받은 한국 pbf):
  - 기차역: railway=station|halt, 또는 public_transport=station + train=yes. 지하철·경전철만인 역(station=subway|light_rail|monorail,
    subway=yes 이고 train≠yes)은 뺌.
  - 터미널: amenity=bus_station, 또는 public_transport=station + bus=yes 이고 이름에 「터미널」.
  - 이름 맞추기: 빈칸·괄호 뺀 이름 → 끝말(역·터미널·버스·고속·시외·종합·공용·복합·정류장·정류소)을 하나씩 떼며 열쇠 여러 개
    (「동서울종합터미널」 → 동서울종합터미널·동서울종합·동서울). TAGO 이름의 가장 자세한 열쇠부터 찾고, 같은 열쇠가 여럿이면 떼어 낸 횟수가
    가장 적은 것들 → 그것들이 3 km 안에 모여 있으면 가운데, 아니면 「여럿」으로 위치 없이 둠. 별칭표 ALIAS 먼저.
  - 못 찾은 것은 위치 없이 남기고 개수·이름(앞 60개)을 meta 에 씀.

출력:
  <out>/intercity/stations.json
    {"v":1,"made":"YYYY-MM-DD","attr":"…","rail":[{"id","n","c","lat","lon"}],"exp":[{"id","n","lat","lon"}],"sub":[…]}
    (위치 없으면 lat·lon 없음, 위도·경도 소수 5자리, id 순)
  <out>/intercity/meta.json — 개수·맞춘 수·못 맞춘 이름·등급 이름·열 이름·호출 수·건너뛴 출처

사용:
  python3 tools/build_intercity.py /tmp/osm/kr.osm.pbf --out site --cache /tmp/transit_raw     # 실제(Actions)
  python3 tools/build_intercity.py tests/intercity_fixture/fixture.osm --out /tmp/ic --offline tests/intercity_fixture/raw.json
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
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_fastexit import AuthError, _find, find_items, is_auth_error  # noqa: E402

BASE = "https://apis.data.go.kr/1613000/"
SVC_RAIL, SVC_EXP, SVC_SUB = "TrainInfoService", "ExpBusInfoService", "SuburbsBusInfoService"
APPLY = {SVC_RAIL: "국토교통부_(TAGO)_열차정보", SVC_EXP: "국토교통부_(TAGO)_고속버스정보", SVC_SUB: "국토교통부_(TAGO)_시외버스정보"}
PER_PAGE = 1000
MAX_CALLS = 80
MAX_PAGES = 10
GROUP_M = 3000.0
R = 6371008.8
ATTR = "출처: 국토교통부 TAGO 열차·고속버스·시외버스 정보(공공데이터포털, 공공누리 1유형) · 위치 © OpenStreetMap 기여자 (ODbL)"

COL_CITY_ID = ("citycode", "cityCode", "CITYCODE", "cityId")
COL_CITY_NM = ("cityname", "cityName", "CITYNAME", "cityNm")
COL_NODE_ID = ("nodeid", "nodeId", "NODEID", "sttnId")
COL_NODE_NM = ("nodename", "nodeName", "nodeNm", "NODENAME", "sttnNm")
COL_TERM_ID = ("terminalId", "terminalid", "TERMINALID", "trmnlId", "terminalID")
COL_TERM_NM = ("terminalNm", "terminalnm", "terminalName", "TERMINALNM", "trmnlNm")
COL_TERM_CITY = ("cityName", "cityname", "cityNm", "ctyNm")
COL_GRADE_NM = ("vehiclekndnm", "vehicleKndNm", "VEHICLEKNDNM", "traingradename", "trainGradeName")

# TAGO 이름 → OSM 이름 (이름이 아주 다른 것만; 첫 실행 meta `unmatched` 보고 늘림)
ALIAS = {
    "서울경부": "서울고속버스터미널",
    "서울경부선": "서울고속버스터미널",
    "센트럴시티(서울)": "센트럴시티터미널",
    "센트럴시티": "센트럴시티터미널",
    "서울호남": "센트럴시티터미널",
    "광주(유·스퀘어)": "광주종합버스터미널",
    "광주(유스퀘어)": "광주종합버스터미널",
}

SUFFIXES = ("역", "터미널", "버스", "고속", "시외", "종합", "공용", "복합", "정류장", "정류소", "시외버스", "고속버스")


# ---------------------------------------------------------------- 이름


def base_name(name):
    """빈칸·괄호 안 뺌: 「센트럴시티(서울)」 → 「센트럴시티」, 「동서울 종합터미널」 → 「동서울종합터미널」."""
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", str(name or ""))
    return re.sub(r"[\s·.\-_]", "", s)


def name_keys(name):
    """[(열쇠, 떼어 낸 횟수)] 가장 자세한 것부터. 열쇠는 2글자 이상."""
    s = base_name(name)
    out, n = [], 0
    seen = set()
    while len(s) >= 2:
        if s not in seen:
            out.append((s, n))
            seen.add(s)
        cut = next((x for x in sorted(SUFFIXES, key=len, reverse=True) if s.endswith(x) and len(s) - len(x) >= 2), None)
        if not cut:
            break
        s = s[: -len(cut)]
        n += 1
    return out


def dist_m(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(h)))


# ---------------------------------------------------------------- OSM 읽기


def osm_kind(tags):
    """'rail' · 'bus' · None."""
    rw = tags.get("railway")
    pt = tags.get("public_transport")
    name = tags.get("name") or tags.get("name:ko") or ""
    if not name.strip():
        return None
    if rw in ("station", "halt") or (pt == "station" and tags.get("train") == "yes"):
        metro = tags.get("station") in ("subway", "light_rail", "monorail") or tags.get("subway") == "yes" \
            or tags.get("light_rail") == "yes"
        if metro and tags.get("train") != "yes":
            return None
        if rw in ("station", "halt") or tags.get("train") == "yes":
            return "rail"
    if tags.get("amenity") == "bus_station":
        return "bus"
    if pt == "station" and tags.get("bus") == "yes" and "터미널" in name:
        return "bus"
    return None


def osm_names(tags):
    out = []
    for k in ("name", "name:ko", "official_name", "alt_name", "old_name", "short_name"):
        for v in str(tags.get(k) or "").split(";"):
            v = v.strip()
            if v and v not in out:
                out.append(v)
    return out


class Osm:
    def __init__(self):
        self.places = []          # (kind, lat, lon, [names])
        self.ways = []            # (kind, [names], [node ids])
        self.need = set()
        self.loc = {}

    def node(self, lat, lon, tags):
        k = osm_kind(tags)
        if k:
            self.places.append((k, lat, lon, osm_names(tags)))

    def way(self, tags, refs):
        k = osm_kind(tags)
        if k and refs:
            self.ways.append((k, osm_names(tags), list(refs)))
            self.need.update(refs)

    def finish(self):
        for k, names, refs in self.ways:
            pts = [self.loc[r] for r in dict.fromkeys(refs) if r in self.loc]
            if pts:
                self.places.append((k, sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts), names))
        self.ways = []
        return self

    def index(self):
        """{kind: {열쇠: [(떼어 낸 횟수, lat, lon, 원래 이름)]}}"""
        idx = {"rail": {}, "bus": {}}
        for k, lat, lon, names in self.places:
            for nm in names:
                for key, lvl in name_keys(nm):
                    idx[k].setdefault(key, []).append((lvl, lat, lon, nm))
        return idx


def read_osm_xml(path):
    o = Osm()
    allloc = {}
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == "node":
            nid, lat, lon = int(el.get("id")), float(el.get("lat")), float(el.get("lon"))
            allloc[nid] = (lat, lon)
            o.node(lat, lon, {t.get("k"): t.get("v") for t in el.findall("tag")})
            el.clear()
        elif el.tag == "way":
            o.way({t.get("k"): t.get("v") for t in el.findall("tag")}, [int(n.get("ref")) for n in el.findall("nd")])
            el.clear()
    o.loc = {k: v for k, v in allloc.items() if k in o.need}
    return o.finish()


def read_pbf(path):
    import osmium  # pip install osmium

    o = Osm()
    keys = ("railway", "public_transport", "amenity")

    class P1(osmium.SimpleHandler):
        def node(self, n):
            if any(k in n.tags for k in keys) and n.location.valid():
                o.node(n.location.lat, n.location.lon, {t.k: t.v for t in n.tags})

        def way(self, w):
            if any(k in w.tags for k in keys):
                o.way({t.k: t.v for t in w.tags}, [nr.ref for nr in w.nodes])

    P1().apply_file(path)
    if o.need:
        class P2(osmium.SimpleHandler):
            def node(self, n):
                if n.id in o.need and n.location.valid():
                    o.loc[n.id] = (n.location.lat, n.location.lon)

        P2().apply_file(path)
    return o.finish()


# ---------------------------------------------------------------- 짝 짓기


def locate(name, idx_kind):
    """TAGO 이름 → ((lat, lon), 방법) 또는 (None, 'none'|'many')."""
    tries = []
    if name in ALIAS:
        tries.append(ALIAS[name])
    tries.append(name)
    many = False
    for t in tries:
        for key, _lvl in name_keys(t):
            cands = idx_kind.get(key)
            if not cands:
                continue
            best = min(c[0] for c in cands)
            top = [c for c in cands if c[0] == best]
            pts = [(c[1], c[2]) for c in top]
            if all(dist_m(pts[0], p) <= GROUP_M for p in pts) and \
                    all(dist_m(a, b) <= GROUP_M for a in pts for b in pts):
                lat = sum(p[0] for p in pts) / len(pts)
                lon = sum(p[1] for p in pts) / len(pts)
                return (lat, lon), ("alias" if t != name else ("exact" if key == base_name(name) else "short"))
            many = True
            break   # 가장 자세한 열쇠에서 여럿 → 더 짧은 열쇠로 내려가면 더 헷갈림
    return None, ("many" if many else "none")


def attach(rows, idx_kind, stats, kind):
    unmatched = stats.setdefault("unmatched", {}).setdefault(kind, [])
    for r in rows:
        pos, how = locate(r["n"], idx_kind)
        stats.setdefault("how", {}).setdefault(kind, {}).setdefault(how, 0)
        stats["how"][kind][how] += 1
        if pos:
            r["lat"], r["lon"] = round(pos[0], 5), round(pos[1], 5)
        elif len(unmatched) < 60:
            unmatched.append(r["n"] + ("(여럿)" if how == "many" else ""))
    return rows


# ---------------------------------------------------------------- 받기


def _first(row, names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return str(v).strip()
    return ""


class Fetcher:
    """offline(dict: '<서비스>/<op>?<정렬된 쿼리>' → 응답)이면 그것만. 키 값은 기록·캐시 이름에 넣지 않음."""

    def __init__(self, offline=None, cache_dir=None, max_calls=MAX_CALLS, key=None):
        self.offline = offline
        self.cache_dir = cache_dir
        self.max_calls = max_calls
        self.key = key
        self.calls = 0

    @staticmethod
    def k(svc, op, params):
        return "%s/%s?%s" % (svc, op, urllib.parse.urlencode(sorted(params.items())))

    def get(self, svc, op, params):
        k = self.k(svc, op, params)
        if self.offline is not None:
            resp = self.offline.get(k)
            status = resp.get("_http", 200) if isinstance(resp, dict) else 200
            if is_auth_error(status, resp):
                raise AuthError("HTTP %s %s" % (status, op))
            return resp if isinstance(resp, dict) and "_http" not in resp else None
        path = None
        if self.cache_dir:
            path = os.path.join(self.cache_dir, "intercity-" + hashlib.sha1(k.encode()).hexdigest() + ".json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        if self.calls >= self.max_calls:
            print("intercity: 호출 한도 %d" % self.max_calls, flush=True)
            return None
        q = dict(params)
        q.update({"serviceKey": self.key, "_type": "json"})
        url = BASE + svc + "/" + op + "?" + urllib.parse.urlencode(q)
        data = None
        for _ in range(2):
            self.calls += 1
            try:
                with urllib.request.urlopen(url, timeout=25) as r:
                    status, text = r.status, r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:   # 키가 든 주소는 남기지 않음
                status = e.code
                try:
                    text = e.read().decode("utf-8", "replace")
                except Exception:  # noqa: BLE001
                    text = ""
            except Exception as e:  # noqa: BLE001
                print("intercity: 연결 오류 %s (%s/%s)" % (type(e).__name__, svc, op), flush=True)
                time.sleep(1)
                continue
            try:
                body = json.loads(text)
            except ValueError:
                body = text
            if is_auth_error(status, body):
                raise AuthError("HTTP %s %s/%s" % (status, svc, op))
            if status == 200 and isinstance(body, dict):
                data = body
                break
            print("intercity: %s/%s → HTTP %s%s" % (svc, op, status, " JSON 아님" if isinstance(body, str) else ""), flush=True)
            if status in (400, 404, 405, 500) or isinstance(body, str):
                break
            time.sleep(1)
        if data is not None and path:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        return data


def fetch_list(f, svc, op, params, cols, log_name):
    """쪽 넘기며 전부. 첫 행 열 이름은 cols[log_name] 에."""
    items, page = [], 1
    while page <= MAX_PAGES:
        p = dict(params)
        p.update({"pageNo": page, "numOfRows": PER_PAGE})
        resp = f.get(svc, op, p)
        got = find_items(resp)
        if got and log_name not in cols:
            cols[log_name] = sorted(got[0].keys())
            print("intercity: %s 첫 행 열 이름 %s" % (log_name, json.dumps(cols[log_name], ensure_ascii=False)), flush=True)
        items += got
        try:
            total = int(_find(resp, ("totalCount",)) or 0)
        except (TypeError, ValueError):
            total = 0
        if not got or page * PER_PAGE >= total:
            break
        page += 1
    return items


def collect_rail(f, cols, log):
    cities = []
    for it in fetch_list(f, SVC_RAIL, "getCtyCodeList", {}, cols, "rail_cities"):
        cid, cnm = _first(it, COL_CITY_ID), _first(it, COL_CITY_NM)
        if cid:
            cities.append((cid, cnm))
    rows, seen = [], set()
    for cid, cnm in cities:
        for it in fetch_list(f, SVC_RAIL, "getCtyAcctoTrainSttnList", {"cityCode": cid}, cols, "rail_stations"):
            sid, snm = _first(it, COL_NODE_ID), _first(it, COL_NODE_NM)
            if sid and snm and sid not in seen:
                seen.add(sid)
                rows.append({"id": sid, "n": snm, "c": cnm})
    grades = []
    for it in fetch_list(f, SVC_RAIL, "getVhcleKndList", {}, cols, "rail_grades"):
        g = _first(it, COL_GRADE_NM)
        if g and g not in grades:
            grades.append(g)
    log["rail_cities"] = len(cities)
    log["grades"] = grades
    log["srt_in_grades"] = any("SRT" in g.upper() for g in grades)
    print("intercity: 열차 등급 이름 %s (SRT %s)" % (json.dumps(grades, ensure_ascii=False),
                                                 "있음" if log["srt_in_grades"] else "없음"), flush=True)
    return sorted(rows, key=lambda r: r["id"])


def collect_terms(f, svc, op, cols, log_name):
    rows, seen = [], set()
    for it in fetch_list(f, svc, op, {}, cols, log_name):
        tid, tnm = _first(it, COL_TERM_ID), _first(it, COL_TERM_NM)
        if tid and tnm and tid not in seen:
            seen.add(tid)
            r = {"id": tid, "n": tnm}
            c = _first(it, COL_TERM_CITY)
            if c:
                r["c"] = c
            rows.append(r)
    return sorted(rows, key=lambda r: r["id"])


def build(osm_path, out_dir, fetcher, made=None):
    o = read_pbf(osm_path) if osm_path.endswith(".pbf") else read_osm_xml(osm_path)
    idx = o.index()
    cols, log, skipped = {}, {}, []
    out = {"v": 1, "made": made or datetime.date.today().isoformat(), "attr": ATTR, "rail": [], "exp": [], "sub": []}
    jobs = (("rail", SVC_RAIL, lambda: collect_rail(fetcher, cols, log)),
            ("exp", SVC_EXP, lambda: collect_terms(fetcher, SVC_EXP, "getExpBusTrminlList", cols, "exp_terminals")),
            ("sub", SVC_SUB, lambda: collect_terms(fetcher, SVC_SUB, "getSuberbsBusTrminlList", cols, "sub_terminals")))
    for kind, svc, job in jobs:
        try:
            out[kind] = job()
        except AuthError as e:
            print("intercity: %s 인증 오류·활용신청 안 됨(%s 활용신청 필요) → 건너뜀 (%s)" % (kind, APPLY[svc], e), flush=True)
            skipped.append(APPLY[svc])
            continue
        if not out[kind]:
            print("intercity: %s 받은 행 없음" % kind, flush=True)
    stats = {}
    attach(out["rail"], idx["rail"], stats, "rail")
    attach(out["exp"], idx["bus"], stats, "exp")
    attach(out["sub"], idx["bus"], stats, "sub")
    if not any(out[k] for k in ("rail", "exp", "sub")):
        print("intercity: 받은 역·터미널이 없음 → 파일 안 씀", flush=True)
        return None
    d = os.path.join(out_dir, "intercity")
    os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, "stations.json")
    with open(fn, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    counts = {k: len(out[k]) for k in ("rail", "exp", "sub")}
    located = {k: sum(1 for r in out[k] if "lat" in r) for k in ("rail", "exp", "sub")}
    meta = {"v": 1, "made": out["made"], "counts": counts, "located": located,
            "unlocated": {k: counts[k] - located[k] for k in counts}, "how": stats.get("how", {}),
            "unmatched": stats.get("unmatched", {}), "osm": {"rail": sum(1 for p in o.places if p[0] == "rail"),
                                                             "bus": sum(1 for p in o.places if p[0] == "bus")},
            "cols": cols, "calls": fetcher.calls, "need_apply": skipped, "bytes": os.path.getsize(fn)}
    meta.update(log)
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("osm", help=".osm.pbf (pyosmium) 또는 .osm XML")
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", help="raw.json('<서비스>/<op>?<쿼리>' → 응답) — 시험용")
    ap.add_argument("--cache", help="받은 응답 저장 폴더")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS)
    ap.add_argument("--made", help="만든 날(기본 오늘)")
    a = ap.parse_args(argv)
    offline = None
    if a.offline:
        with open(a.offline, encoding="utf-8") as fh:
            offline = json.load(fh)
    key = os.environ.get("DATA_GO_KR_KEY")
    if offline is None and not key:
        print("intercity: DATA_GO_KR_KEY 없음 → 건너뜀", flush=True)
        return 0
    meta = build(a.osm, a.out, Fetcher(offline, a.cache, a.max_calls, key), a.made)
    if meta:
        print("intercity:", json.dumps({k: meta[k] for k in ("counts", "located", "calls", "need_apply")}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
