#!/usr/bin/env python3
"""도시 사이 역·터미널 목록 시험 (pytest 없이): python3 tests/test_intercity.py

tests/intercity_fixture/fixture.osm (손 그림) + raw.json (가짜 TAGO 응답, 시외버스는 401 = 활용신청 안 됨)
→ intercity/stations.json · intercity/meta.json
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_intercity as bi  # noqa: E402

FX = os.path.join(HERE, "intercity_fixture")
PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


RAW = json.load(open(os.path.join(FX, "raw.json"), encoding="utf-8"))
OUT = tempfile.mkdtemp(prefix="thisway-intercity-")
META = bi.build(os.path.join(FX, "fixture.osm"), OUT, bi.Fetcher(RAW), made="2026-12-12")
DOC = json.load(open(os.path.join(OUT, "intercity", "stations.json"), encoding="utf-8"))
BY = {k: {r["id"]: r for r in DOC[k]} for k in ("rail", "exp", "sub")}


@check("이름 열쇠: 끝말을 하나씩 뗌, 괄호·빈칸 뺌")
def _():
    assert [k for k, _ in bi.name_keys("동서울종합터미널")] == ["동서울종합터미널", "동서울종합", "동서울"]
    assert [k for k, _ in bi.name_keys("서울역")] == ["서울역", "서울"]
    assert [k for k, _ in bi.name_keys("서울")] == ["서울"]
    assert [k for k, _ in bi.name_keys("대전복합터미널")] == ["대전복합터미널", "대전복합", "대전"]
    assert bi.base_name("센트럴시티(서울)") == "센트럴시티" and bi.base_name("동서울 종합터미널") == "동서울종합터미널"
    assert [k for k, _ in bi.name_keys("역")] == []


@check("OSM 종류: 지하철만인 역 빼기, 터미널")
def _():
    assert bi.osm_kind({"railway": "station", "name": "부산역"}) == "rail"
    assert bi.osm_kind({"railway": "station", "station": "subway", "name": "서울역"}) is None
    assert bi.osm_kind({"railway": "station", "station": "subway", "train": "yes", "name": "서울역"}) == "rail"
    assert bi.osm_kind({"railway": "station", "subway": "yes", "name": "강남"}) is None
    assert bi.osm_kind({"public_transport": "station", "train": "yes", "name": "수서역"}) == "rail"
    assert bi.osm_kind({"amenity": "bus_station", "name": "동서울종합터미널"}) == "bus"
    assert bi.osm_kind({"public_transport": "station", "bus": "yes", "name": "대전역 버스정류장"}) is None
    assert bi.osm_kind({"amenity": "bus_station"}) is None


@check("출력 모양: v·made·attr·rail·exp·sub, id 순, 소수 5자리")
def _():
    assert set(DOC) == {"v", "made", "attr", "rail", "exp", "sub"} and DOC["v"] == 1 and DOC["made"] == "2026-12-12"
    assert "TAGO" in DOC["attr"] and "OpenStreetMap" in DOC["attr"]
    for k in ("rail", "exp", "sub"):
        ids = [r["id"] for r in DOC[k]]
        assert ids == sorted(ids) and len(ids) == len(set(ids)), ids
        for r in DOC[k]:
            assert set(r) <= {"id", "n", "c", "lat", "lon"}, r
            assert ("lat" in r) == ("lon" in r)
            if "lat" in r:
                assert round(r["lat"], 5) == r["lat"]


@check("기차역: 서울(지하철 역은 빼고)·부산·동대구(way 가운데)·수서, 도시 이름, 같은 id 한 번")
def _():
    rail = BY["rail"]
    assert set(rail) == {"NAT010000", "NAT010032", "NATH30000", "NAT014445", "NAT013271", "NAT999999"}
    assert rail["NAT010000"]["c"] == "서울특별시" and rail["NAT010000"]["n"] == "서울"
    assert (rail["NAT010000"]["lat"], rail["NAT010000"]["lon"]) == (37.5547, 126.9706)
    assert (rail["NAT014445"]["lat"], rail["NAT014445"]["lon"]) == (35.1151, 129.0422)
    assert abs(rail["NAT013271"]["lat"] - 35.88) < 1e-4 and abs(rail["NAT013271"]["lon"] - 128.629) < 1e-4
    assert rail["NATH30000"]["lat"] == 37.4873
    assert "lat" not in rail["NAT010032"]          # 용산: OSM 에 없음
    assert "lat" not in rail["NAT999999"]          # 중앙: 두 곳이 멀리 떨어짐 → 여럿


@check("고속버스: 별칭(서울경부·센트럴시티)·짧은 이름(동서울·부산·대전복합), 2쪽 받기")
def _():
    exp = BY["exp"]
    assert set(exp) == {"NAEK010", "NAEK020", "NAEK032", "NAEK300", "NAEK700", "NAEK999"}
    assert abs(exp["NAEK010"]["lat"] - 37.50567) < 1e-4    # 서울고속버스터미널 way 가운데
    assert exp["NAEK020"]["lat"] == 37.5047                # 센트럴시티터미널
    assert exp["NAEK032"]["lat"] == 37.5345
    assert exp["NAEK700"]["lat"] == 35.2843
    assert exp["NAEK300"]["lat"] == 36.3507                # 대전복합 → 대전복합터미널 (대전역 버스정류장은 터미널 아님)
    assert "lat" not in exp["NAEK999"]


@check("시외버스 401 → 건너뜀·need_apply, 나머지는 그대로")
def _():
    assert DOC["sub"] == []
    assert META["need_apply"] == ["국토교통부_(TAGO)_시외버스정보"]


@check("meta: 개수·위치 찾은 수·못 찾은 이름·등급 이름·SRT·열 이름·방법")
def _():
    m = json.load(open(os.path.join(OUT, "intercity", "meta.json"), encoding="utf-8"))
    assert m["counts"] == {"rail": 6, "exp": 6, "sub": 0}
    assert m["located"] == {"rail": 4, "exp": 5, "sub": 0}
    assert m["unlocated"] == {"rail": 2, "exp": 1, "sub": 0}
    assert m["unmatched"]["rail"] == ["용산", "중앙(여럿)"] and m["unmatched"]["exp"] == ["없는터미널"]
    assert m["grades"] == ["KTX", "새마을호", "무궁화호", "SRT"] and m["srt_in_grades"] is True
    assert m["rail_cities"] == 3
    assert m["cols"]["rail_stations"] == ["nodeid", "nodename"] and m["cols"]["exp_terminals"] == ["terminalId", "terminalNm"]
    assert m["how"]["exp"]["alias"] == 2 and m["how"]["rail"]["many"] == 1
    assert m["calls"] == 0 and m["osm"] == {"rail": 6, "bus": 5}


@check("키 없음 → 건너뜀(0 종료, 파일 없음)")
def _():
    out = tempfile.mkdtemp(prefix="thisway-intercity-nokey-")
    env = {k: v for k, v in os.environ.items() if k != "DATA_GO_KR_KEY"}
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_intercity.py"), os.path.join(FX, "fixture.osm"), "--out", out],
                       env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "DATA_GO_KR_KEY 없음" in r.stdout, r.stdout + r.stderr
    assert not os.path.exists(os.path.join(out, "intercity"))


@check("모두 인증 오류 → 파일 안 씀")
def _():
    out = tempfile.mkdtemp(prefix="thisway-intercity-auth-")
    raw = {k: {"_http": 401} for k in RAW}
    assert bi.build(os.path.join(FX, "fixture.osm"), out, bi.Fetcher(raw)) is None
    assert not os.path.exists(os.path.join(out, "intercity", "stations.json"))


print("\n%d개 통과" % len(PASSED))
