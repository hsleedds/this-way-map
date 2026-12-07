#!/usr/bin/env python3
"""대중교통 도구 시험 (pytest 없이): python3 tests/test_transit.py

1) tests/transit_fixture/raw.json(실제 API 응답 모양의 작은 가짜 자료)으로 build_transit 실행
   → tests/transit_fixture/transit/ (routes.json + 13/x/y.json) 다시 씀
2) 파싱 함수 시험 3) transit_ref 경로 시험
4) 모두 통과하면 tests/transit_vectors.json(세 앱 공용 시험 벡터) 다시 씀.
"""
import json
import math
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_transit as bt  # noqa: E402
import transit_ref as tr  # noqa: E402

FIX = os.path.join(HERE, "transit_fixture")
NET = os.path.join(FIX, "transit")
LAT0, LON0 = 37.5700, 126.9770
K = tr.R * math.pi / 180
PASSED = []


def ll(x, y):
    """원점에서 동쪽 x m, 북쪽 y m (raw.json 만든 식과 같음)."""
    return round(LAT0 + y / K, 7), round(LON0 + x / (K * math.cos(math.radians(LAT0))), 7)


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


RAW = json.load(open(os.path.join(FIX, "raw.json"), encoding="utf-8"))
shutil.rmtree(NET, ignore_errors=True)
META = bt.build(FIX, bt.Fetcher(offline=RAW), made="2026-12-07")
ROUTES, TILE = tr.dir_loader(NET)
RBY = {r["id"]: r for r in ROUTES["routes"]}


def all_stops():
    out = {}
    for x in os.listdir(os.path.join(NET, "13")):
        for fn in os.listdir(os.path.join(NET, "13", x)):
            t = json.load(open(os.path.join(NET, "13", x, fn), encoding="utf-8"))
            for s in t["stops"]:
                out[s["id"]] = s
    return out


def all_xfer():
    out = []
    for x in os.listdir(os.path.join(NET, "13")):
        for fn in os.listdir(os.path.join(NET, "13", x)):
            out += json.load(open(os.path.join(NET, "13", x, fn), encoding="utf-8"))["xfer"]
    return out


# ---------------------------------------------------------------- 파싱

@check("hhmm: 서울 yyyyMMddHHmmss · TAGO 숫자 · 잘못된 값")
def _():
    assert bt.hhmm("20150101043000") == "04:30"
    assert bt.hhmm(530) == "05:30" and bt.hhmm("2230") == "22:30" and bt.hhmm("") is None and bt.hhmm("9999") is None


@check("서울 노선 목록: 폐지(9) 뺌, 숫자 10개 검색 합치기")
def _():
    assert set(r["id"] for r in ROUTES["routes"] if r["id"].startswith("B")) == {"B100100001", "B100100002", "B100100003"}


@check("서울 경유 정류소: 미정차(arsId 0) 빼고, 회차지(transYn Y)에서 두 방향으로")
def _():
    r = RBY["B100100001"]
    assert len(r["dirs"]) == 2
    assert r["dirs"][0]["stops"] == ["S101001", "S101002", "S101003", "S101004", "S101005"]
    assert r["dirs"][1]["stops"][0] == "S101005" and r["dirs"][1]["stops"][-1] == "S101101"
    assert r["dirs"][0]["to"] == "동쪽끝" and all(len(d["run"]) == len(d["stops"]) - 1 for d in r["dirs"])
    assert "S109999" not in all_stops()
    assert len(RBY["B100100003"]["dirs"]) == 1  # 회차지 없는 노선 = 한 방향


@check("배차: 서울 term → 토 ×1.2·일 ×1.3, TAGO 평일·토·일 그대로, 첫차·막차")
def _():
    assert RBY["B100100001"]["hw"] == {"wk": [8, 8], "sa": [10, 10], "su": [10, 10]}
    assert RBY["TGGB201000300"]["hw"] == {"wk": [20, 20], "sa": [25, 25], "su": [30, 30]}
    assert RBY["TGGB201000300"]["first"] == "05:30" and RBY["TGGB201000300"]["last"] == "22:30"
    assert RBY["B100100001"]["first"] == "04:30" and RBY["B100100001"]["last"] == "23:00"


@check("TAGO: 경기(31)만, 하나뿐인 item(dict)도 읽음, 방향(updowncd)별")
def _():
    assert META["log"]["tago_cities"] == 1
    one = bt.tago_items({"response": {"header": {"resultCode": "00"}, "body": {"items": {"item": {"routeid": "X"}}}}})
    assert one == [{"routeid": "X"}]
    assert bt.tago_items({"response": {"header": {"resultCode": "00"}, "body": {"items": ""}}}) == []
    assert [d["to"] for d in RBY["TGGB201000300"]["dirs"]] == ["경기끝", "경기시작 건너"]


@check("지하철: 좌표 없는 역 뺌, 외부코드 순서, 양방향, 영문 이름, 같은 역 환승 240초")
def _():
    st = all_stops()
    assert "M0999" not in st and st["M0901"]["ne"] == "Seojjok" and st["M0901"]["k"] == "subway"
    assert RBY["L9호선"]["dirs"][0]["stops"] == ["M0901", "M0902", "M0903"]
    assert RBY["L9호선"]["dirs"][1]["stops"] == ["M0903", "M0902", "M0901"]
    xf = all_xfer()
    assert ["M0902", "M0302", 240] in xf and ["M0302", "M0902", 240] in xf


@check("지하철 지선: '211-1' 은 211에서, 'P549' 는 바로 아래 번호에서 갈라짐 · 순환선은 처음 역으로 닫힘")
def _():
    def s(cd, fr):
        return {"cd": cd, "fr": fr}
    p = bt.subway_paths([s("a", "210"), s("b", "211"), s("c", "212"), s("d", "211-1"), s("e", "211-2"),
                         s("f", "P211"), s("g", "P212")], circular=True)
    ids = [[x["cd"] for x in q] for q in p]
    assert ids[0] == ["a", "b", "c", "a"]
    assert ["b", "d", "e"] in ids and ["a", "f", "g"] in ids


@check("걷는 환승: 직선×1.3 ≤ 300 m, 초 = m/0.9, 양쪽 다")
def _():
    xf = {(a, b): s for a, b, s in all_xfer()}
    st = all_stops()
    a, b = st["S101005"], st["TGGB201000001"]
    m = bt.rnd(tr.haversine(a["a"] / 1e6, a["o"] / 1e6, b["a"] / 1e6, b["o"] / 1e6) * 1.3)
    assert xf[("S101005", "TGGB201000001")] == bt.rnd(m / 0.9) == xf[("TGGB201000001", "S101005")]
    assert ("S101001", "S101002") not in xf  # 500 m
    assert all(bt.rnd(s * 0.9) <= 301 for (a_, b_), s in xf.items() if s != 240)


@check("조각: z13 주소에 맞는 정류장만, 계약 필드(id n a o k r), 메타·출처 표시")
def _():
    for x in os.listdir(os.path.join(NET, "13")):
        for fn in os.listdir(os.path.join(NET, "13", x)):
            t = json.load(open(os.path.join(NET, "13", x, fn), encoding="utf-8"))
            assert t["v"] == 1 and t["z"] == 13 and t["x"] == int(x) and t["y"] == int(fn[:-5])
            for s in t["stops"]:
                assert tr.tile_of(s["a"] / 1e6, s["o"] / 1e6) == (t["x"], t["y"])
                assert set(["id", "n", "a", "o", "k", "r"]) <= set(s) and s["k"] in ("bus", "subway")
    assert META["tiles"] >= 3 and ROUTES["attr"].startswith("출처: 공공데이터포털")


@check("키 없음(온라인 모드) → 아무 출처도 안 씀, 실패 없이 None")
def _():
    saved = {k: os.environ.pop(k, None) for k in ("DATA_GO_KR_KEY", "SEOUL_OPENAPI_KEY")}
    try:
        assert bt.build("/tmp/thisway-transit-none", bt.Fetcher()) is None
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


# ---------------------------------------------------------------- 경로 시험 벡터

CASES = [
    ("same_stop", "같은 정류장 근처 → 걷기만", (0, 80), (0, -100), "wk", "08:00"),
    ("no_route", "출발 근처 정류장 없음(20 km 밖) → 결과 없음", (0, 20000), (0, 0), "wk", "08:00"),
    ("direct_bus", "버스 한 번(100번 4정거장)", (0, 50), (2000, 50), "wk", "08:00"),
    ("one_transfer_same_stop", "100번 → 중앙정류장에서 200번 (같은 정류장 환승)", (0, 50), (1000, 1550), "wk", "08:00"),
    ("pareto_two", "마을버스 한 번(느림) vs 100→200 환승(빠름) 둘 다", (0, 50), (1000, 800), "wk", "08:00"),
    ("walk_transfer_to_gyeonggi", "100번 → 걸어서 경기 300번(TAGO)", (0, 50), (3650, 150), "wk", "08:00"),
    ("subway_then_bus", "9호선 → 걸어서 200번", (-2000, 650), (1000, 1550), "wk", "08:00"),
    ("subway_station_transfer", "9호선 → 가운데역 같은 역 환승 → 3호선", (-2000, 650), (1060, 3050), "wk", "08:00"),
    ("sunday_headway", "일요일 배차(경기 300번 30분)", (0, 50), (3650, 150), "su", "14:00"),
    ("out_of_service", "새벽 2시 → 첫차 전, 결과 없음", (0, 50), (2000, 50), "wk", "02:00"),
    ("offpeak_subway", "평일 낮(지하철 7분 배차)", (-2000, 650), (1060, 3050), "wk", "12:00"),
]


def run(case):
    _, _, o, d, day, tm = case
    (olat, olon), (dlat, dlon) = ll(*o), ll(*d)
    return tr.plan(ROUTES, TILE, olat, olon, dlat, dlon, day, tm), (olat, olon), (dlat, dlon)


RES = {c[0]: run(c)[0] for c in CASES}


def rides(res, i=0):
    return [(l["name"], l["board"], l["alight"]) for l in res["options"][i]["legs"] if l["leg"] == "ride"]


@check("경로: 같은 정류장 근처 → 걷기만 1개")
def _():
    o = RES["same_stop"]["options"]
    assert len(o) == 1 and o[0]["rides"] == 0 and o[0]["legs"][0]["to"] == "dest"


@check("경로: 정류장 없음 · 첫차 전 → 빈 결과")
def _():
    assert RES["no_route"]["options"] == [] and RES["out_of_service"]["options"] == []


@check("경로: 버스 한 번 — 4정거장, 기다림 = 배차/2, 시간 합이 맞음")
def _():
    o = RES["direct_bus"]["options"][0]
    assert rides(RES["direct_bus"]) == [("100", "S101001", "S101005")] and o["transfers"] == 0
    r = [l for l in o["legs"] if l["leg"] == "ride"][0]
    assert r["stops"] == 4 and r["wait"] == 4.0 and r["dir_to"] == "동쪽끝"
    assert o["totalSec"] == sum(l["s"] for l in o["legs"]) + 240
    assert o["scoreSec"] == o["totalSec"] + 0.5 * sum(l["s"] for l in o["legs"] if l["leg"] == "walk")


@check("경로: 같은 정류장 환승 1번, 점수에 8분")
def _():
    r = RES["one_transfer_same_stop"]
    assert rides(r) == [("100", "S101001", "S101003"), ("200", "S101003", "S102005")]
    o = r["options"][0]
    assert o["transfers"] == 1 and o["scoreSec"] >= o["totalSec"] + 480


@check("경로: 파레토 — 환승 없는 느린 길과 환승 1번 빠른 길 둘 다, 점수 순")
def _():
    o = RES["pareto_two"]["options"]
    assert sorted(x["transfers"] for x in o) == [0, 1]
    slow = [x for x in o if x["transfers"] == 0][0]
    fast = [x for x in o if x["transfers"] == 1][0]
    assert fast["totalSec"] < slow["totalSec"] and o[0]["scoreSec"] <= o[1]["scoreSec"]


@check("경로: 걸어서 갈아타기(서울 100 → 경기 300), 일요일엔 기다림 15분")
def _():
    r = RES["walk_transfer_to_gyeonggi"]
    assert rides(r) == [("100", "S101001", "S101005"), ("300", "TGGB201000001", "TGGB201000004")]
    assert any(l.get("xfer") for l in r["options"][0]["legs"])
    s = [l for l in RES["sunday_headway"]["options"][0]["legs"] if l["leg"] == "ride"]
    assert s[-1]["wait"] == 15.0


@check("경로: 지하철 → 버스, 지하철 같은 역 환승(240초)")
def _():
    assert rides(RES["subway_then_bus"])[0][0] == "9호선" and rides(RES["subway_then_bus"])[-1][0] == "200"
    r = RES["subway_station_transfer"]
    assert rides(r) == [("9호선", "M0901", "M0902"), ("3호선", "M0302", "M0303")]
    assert [l["s"] for l in r["options"][0]["legs"] if l.get("xfer")] == [240]
    w = [l["wait"] for l in RES["offpeak_subway"]["options"][0]["legs"] if l["leg"] == "ride"]
    assert w == [3.5, 3.5]


@check("경로: 걸음 0.6 m/s → 더 오래, 결과는 그대로 계산됨")
def _():
    (olat, olon), (dlat, dlon) = ll(0, 50), ll(2000, 50)
    slow = tr.plan(ROUTES, TILE, olat, olon, dlat, dlon, "wk", "08:00", pace=0.6)
    assert slow["options"][0]["totalSec"] > RES["direct_bus"]["options"][0]["totalSec"]


# ---------------------------------------------------------------- 내보내기

def export_vectors():
    cases = []
    for c in CASES:
        res, (olat, olon), (dlat, dlon) = run(c)
        cases.append({"name": c[0], "note": c[1], "origin": {"lat": olat, "lon": olon},
                      "dest": {"lat": dlat, "lon": dlon}, "day": c[4], "time": c[5], "pace": 0.9,
                      "expect": res})
    doc = {
        "v": 1,
        "about": "대중교통 경로 공용 시험 벡터 — tools/transit_ref.py 결과. 세 앱은 같은 네트워크로 같은 options를 내야 함.",
        "network": "transit_fixture/transit (routes.json + 13/x/y.json, 이 파일 기준 상대 경로)",
        "compare": "options 개수·순서, 각 option의 rides·transfers·totalSec·scoreSec, legs의 leg·to·m·s·route·board·alight·stops·wait (분 값은 rnd(초/6)/10)",
        "day": "wk 평일 · sa 토 · su 일·공휴일",
        "cases": cases,
    }
    with open(os.path.join(HERE, "transit_vectors.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return doc


@check("transit_vectors.json 내보내기 · 다시 읽어 같은 결과")
def _():
    export_vectors()
    doc = json.load(open(os.path.join(HERE, "transit_vectors.json"), encoding="utf-8"))
    assert len(doc["cases"]) >= 8
    for c in doc["cases"]:
        got = tr.plan(ROUTES, TILE, c["origin"]["lat"], c["origin"]["lon"], c["dest"]["lat"], c["dest"]["lon"],
                      c["day"], c["time"], c["pace"])
        assert got == c["expect"], c["name"]


print()
print("%d개 시험 모두 통과" % len(PASSED))
