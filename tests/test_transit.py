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
META = bt.build(FIX, bt.Fetcher(offline=RAW), made="2026-12-07", exit_service="TEST_EXIT")
ROUTES, TILE = tr.dir_loader(NET)
HOL = tr.load_holidays(NET)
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
    assert RBY["B100100001"]["first"] == "04:30" and RBY["B100100001"]["last"] == "24:30"  # 원본 00:30 → 다음날
    assert bt.norm_first_last("23:30", "04:00") == ("23:30", "28:00")
    assert bt.norm_first_last("05:30", "24:00") == ("05:30", "24:00") and bt.hhmm("2430") == "24:30"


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


DAYTYPE_CASES = [  # (날짜, 시각, 운행일, day, t0초)
    ("2026-12-11", "08:00", "2026-12-11", "wk", 28800),
    ("2026-12-12", "00:10", "2026-12-11", "wk", 87000),
    ("2026-12-12", "03:59", "2026-12-11", "wk", 100740),
    ("2026-12-12", "04:00", "2026-12-12", "sa", 14400),
    ("2026-12-14", "00:30", "2026-12-13", "su", 88200),
    ("2026-12-25", "12:00", "2026-12-25", "su", 43200),
    ("2026-12-26", "00:10", "2026-12-25", "su", 87000),
    ("2026-02-16", "09:00", "2026-02-16", "su", 32400),
    ("2026-06-03", "09:00", "2026-06-03", "su", 32400),
    ("2026-05-01", "09:00", "2026-05-01", "su", 32400),
    ("2026-06-06", "09:00", "2026-06-06", "su", 32400),
    ("2026-06-08", "09:00", "2026-06-08", "wk", 32400),
    ("2027-02-09", "09:00", "2027-02-09", "su", 32400),
    ("2027-01-01", "00:30", "2026-12-31", "wk", 88200),
    ("2028-03-04", "09:00", "2028-03-04", "sa", 32400),
]


@check("공휴일: data/holidays_kr.json → transit/holidays.json 복사, 2026·2027, 설·추석 3일·대체·선거일·노동절·제헌절")
def _():
    assert HOL["years"] == [2026, 2027] and META["holidays_years"] == [2026, 2027]
    d = HOL["days"]
    for k in ("2026-02-16", "2026-02-17", "2026-02-18", "2026-09-24", "2026-09-25", "2026-09-26", "2026-03-02",
              "2026-06-03", "2026-05-01", "2026-07-17", "2027-02-09", "2027-05-03", "2027-12-27"):
        assert k in d, k
    assert "2026-06-08" not in d  # 현충일(토)은 대체공휴일 없음


@check("운행일·요일 종류: 00:00–03:59는 앞날 24:00+, 공휴일 → su")
def _():
    for date, tm, sd, day, t0 in DAYTYPE_CASES:
        assert tr.service_day(date, tm, HOL) == (sd, day, t0), (date, tm)


@check("출구 자료: 필드 여러 이름(LAT/LOT·NODE_WKT·번호 글자), 좌표 없음·모르는 역 뺌")
def _():
    rows = bt.parse_exit_rows([{"SBWY_STN_NM": "강남역", "NODE_WKT": "POINT(127.0276 37.4979)"},
                               {"STN_NM": "역삼", "EXIT_NO": "3번 출입구", "YCRD": "37.5", "XCRD": "127.03", "ELVTR_YN": "Y"},
                               {"STN_NM": "x", "LAT": "0", "LOT": "0"}], "exit")
    assert [(r["st"], r["no"], r["flags"]) for r in rows] == [("강남", "", 0), ("역삼", "3", 1)]
    assert rows[0]["lat"] == 37.4979 and rows[0]["lon"] == 127.0276
    assert META["log"]["exit_rows"] == 5 and META["log"]["elev_rows"] == 2


@check("출구 붙이기: 같은 역 두 호선 모두, 번호 순, 엘리베이터 40 m 안 출구에 표시, 역 안 엘리베이터는 버림")
def _():
    st = all_stops()
    ex9, ex3 = st["M0902"]["ex"], st["M0302"]["ex"]
    assert ex9 == ex3 and [e[0] for e in ex9] == ["1", "2", "4", "5"]
    assert {e[0]: e[3] for e in ex9} == {"1": 0, "2": 2, "4": 1, "5": 0}
    assert "ex" not in st["M0901"] and "ex" not in st["S101001"]
    assert META["exits"] == 8 and META["stations_with_exits"] == 2


@check("출구 고르기: 엘리베이터는 +150 m까지 고름, 넘으면 가장 가까운 출구")
def _():
    ex = [["1", 37570000, 127000000, 0], ["2", 37570000, 127001000, 1]]  # 2번은 동쪽 약 88 m
    m, e = tr.pick_exit(ex, 37.57, 126.9995)        # 1번 57 m · 2번 172 m → 2번(엘리베이터, +115)
    assert e[0] == "2" and m == 172
    m, e = tr.pick_exit(ex, 37.57, 126.9990)        # 1번 115 m · 2번 229 m … +114 → 2번
    assert e[0] == "2"
    m, e = tr.pick_exit(ex, 37.57, 126.9975)        # 1번 286 m · 2번 401 m … +115 → 2번
    m2, e2 = tr.pick_exit([["1", 37570000, 127000000, 0], ["2", 37570000, 127002000, 1]], 37.57, 126.9990)
    assert e2[0] == "1"                              # 2번 +229 m → 1번
    assert tr.pick_exit([], 37.57, 127.0) is None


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
    # v1.1 (12-07 21:05) — 7번째 값 date가 있으면 day 대신 운행일·공휴일 규칙
    ("after_midnight", "토 00:10 → 금요일 운행일 24:10, 100번(막차 00:30→24:30) 평일 배차", (0, 50), (2000, 50),
     "wk", "00:10", "2026-12-12"),
    ("after_midnight_none", "토 01:00 → 25:00, 막차 지나 결과 없음", (0, 50), (2000, 50), "wk", "01:00", "2026-12-12"),
    ("holiday_daytime", "성탄절(금) 14:00 → su, 경기 300번 30분 배차", (0, 50), (3650, 150), "wk", "14:00", "2026-12-25"),
    ("holiday_after_midnight", "12-26(토) 00:10 → 성탄절 운행일 → su, 100번 10분 배차", (0, 50), (2000, 50),
     "wk", "00:10", "2026-12-26"),
    ("exit_elevator", "9호선 가운데역 내림 → 2번(가장 가까움) 대신 엘리베이터 4번(+124 m)", (-2000, 650), (960, 600),
     "wk", "08:00"),
    ("exit_nearest", "엘리베이터 4번이 +299 m → 가장 가까운 1번", (-2000, 650), (1000, 760), "wk", "08:00"),
    ("exit_access", "출발도 출구 고르기(가운데역 엘리베이터 4번으로 들어감)", (960, 600), (4000, 650), "wk", "12:00"),
]



def run(case):
    _, _, o, d, day, tm = case[:6]
    date = case[6] if len(case) > 6 else None
    (olat, olon), (dlat, dlon) = ll(*o), ll(*d)
    return tr.plan(ROUTES, TILE, olat, olon, dlat, dlon, day, tm, date=date, holidays=HOL), (olat, olon), (dlat, dlon)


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


@check("경로: 자정 넘어 — 앞날 운행일(평일 배차), 막차 24:30 뒤엔 없음, 공휴일 운행일은 su")
def _():
    r = [l for l in RES["after_midnight"]["options"][0]["legs"] if l["leg"] == "ride"]
    assert r[0]["name"] == "100" and r[0]["wait"] == 4.0
    assert RES["after_midnight"]["options"][0]["arrive"].startswith("00:")
    assert RES["after_midnight_none"]["options"] == []
    h = [l for l in RES["holiday_after_midnight"]["options"][0]["legs"] if l["leg"] == "ride"]
    assert h[0]["wait"] == 5.0
    s = [l for l in RES["holiday_daytime"]["options"][0]["legs"] if l["leg"] == "ride"]
    assert s[-1]["wait"] == 15.0


@check("경로: 지하철 출구 — 엘리베이터 +150 m 안이면 그 출구, 아니면 가장 가까운 출구, 출발도 출구")
def _():
    def last_walk(name):
        return RES[name]["options"][0]["legs"][-1]
    assert rides(RES["exit_elevator"])[-1] == ("9호선", "M0901", "M0902")
    assert (last_walk("exit_elevator")["exit"], last_walk("exit_elevator")["exit_flags"]) == ("4", 1)
    assert last_walk("exit_nearest")["exit"] == "1" and last_walk("exit_nearest")["exit_flags"] == 0
    first = RES["exit_access"]["options"][0]["legs"][0]
    assert first["exit"] == "4" and first["to"] in ("M0902", "M0302")


@check("경로: 걸음 0.6 m/s → 더 오래, 결과는 그대로 계산됨")
def _():
    (olat, olon), (dlat, dlon) = ll(0, 50), ll(2000, 50)
    slow = tr.plan(ROUTES, TILE, olat, olon, dlat, dlon, "wk", "08:00", pace=0.6)
    assert slow["options"][0]["totalSec"] > RES["direct_bus"]["options"][0]["totalSec"]


# ---------------------------------------------------------------- v1.2 도착 시각 맞추기 (규칙 10, HS 12-08 00:59)

ARRIVE_CASES = [
    ("arrive_pareto", "09:00까지 → 100→200 환승(08:35 출발) · 마포01(08:30) 두 조합", (0, 50), (1000, 800), "2026-12-09", "09:00"),
    ("arrive_direct", "09:00까지 버스 한 번 → 08:40 출발 08:57 도착", (0, 50), (2000, 50), "2026-12-09", "09:00"),
    ("arrive_after_midnight", "토 00:20까지 → 00:00 출발(금 운행일 24:00, 막차 24:30 전)", (0, 50), (2000, 50), "2026-12-12", "00:20"),
    ("arrive_cross_midnight_holiday", "12-26 00:30까지 → 성탄절 23:50 출발(앞날, su 배차) 9호선→3호선", (-2000, 650), (1060, 3050),
     "2026-12-26", "00:30"),
    ("arrive_holiday", "성탄절 15:00까지 → 경기 300번 30분 배차", (0, 50), (3650, 150), "2026-12-25", "15:00"),
    ("arrive_walk_only", "가까움 → 걷기만, 11:55 출발", (0, 80), (0, -100), "2026-12-09", "12:00"),
    ("arrive_none", "정류장 없음 → 빈 목록", (0, 20000), (0, 0), "2026-12-09", "12:00"),
    ("arrive_first_bus", "05:00까지 → 첫차(04:30) 뒤 04:40 출발", (0, 50), (2000, 50), "2026-12-09", "05:00"),
]


def run_arrive(case):
    _, _, o, d, date, ab = case
    (olat, olon), (dlat, dlon) = ll(*o), ll(*d)
    return tr.latest_departure(ROUTES, TILE, olat, olon, dlat, dlon, date, ab, holidays=HOL), (olat, olon), (dlat, dlon)


ARES = {c[0]: run_arrive(c)[0] for c in ARRIVE_CASES}


def combos(res):
    return [tuple(l["route"] for l in x["legs"] if l["leg"] == "ride") for x in res]


@check("도착 맞추기: 모든 결과는 도착 ≤ arrive_by, 조합은 서로 다름, 최대 3개")
def _():
    for c in ARRIVE_CASES:
        res = ARES[c[0]]
        assert len(res) <= 3 and len(set(combos(res))) == len(res), c[0]
        for x in res:
            assert (x["arrive_date"], x["arrive"]) <= (c[4], c[5]), (c[0], x["arrive"])


@check("도착 맞추기: 출발이 늦은 순 · 두 조합(환승 08:35, 마포01 08:30)")
def _():
    r = ARES["arrive_pareto"]
    assert [(x["depart"], x["arrive"], x["transfers"]) for x in r] == [("08:35", "08:58", 1), ("08:30", "08:57", 0)]
    assert combos(r) == [("B100100001", "B100100002"), ("B100100003",)]
    assert [(x["depart"], x["arrive"]) for x in ARES["arrive_direct"]] == [("08:40", "08:57")]


@check("도착 맞추기: 5분 늦게 출발하면 늦음 (가장 늦은 출발이 맞음)")
def _():
    (olat, olon), (dlat, dlon) = ll(0, 50), ll(2000, 50)
    late = tr.plan(ROUTES, TILE, olat, olon, dlat, dlon, time_hm="08:45", date="2026-12-09", holidays=HOL)["options"]
    assert all(tr.secs("08:45") + o["totalSec"] > tr.secs("09:00") for o in late if o["rides"] == 1)


@check("도착 맞추기: 자정 — 앞날 출발·운행일 규칙·공휴일(su) 그대로")
def _():
    r = ARES["arrive_after_midnight"][0]
    assert (r["depart_date"], r["depart"], r["arrive"]) == ("2026-12-12", "00:00", "00:17")
    x = ARES["arrive_cross_midnight_holiday"][0]
    assert (x["depart_date"], x["depart"], x["arrive_date"], x["arrive"]) == ("2026-12-25", "23:50", "2026-12-26", "00:15")
    assert combos([x]) == [("L9호선", "L3호선")]
    h = ARES["arrive_holiday"][0]
    assert h["depart"] == "14:10" and [l["wait"] for l in h["legs"] if l["leg"] == "ride"][-1] == 15.0


@check("도착 맞추기: 걷기만 · 없음 · 첫차")
def _():
    w = ARES["arrive_walk_only"]
    assert len(w) == 1 and w[0]["rides"] == 0 and w[0]["depart"] == "11:55"
    assert ARES["arrive_none"] == []
    assert ARES["arrive_first_bus"][0]["depart"] == "04:40"


# ---------------------------------------------------------------- 내보내기

def export_vectors():
    cases = []
    for c in CASES:
        res, (olat, olon), (dlat, dlon) = run(c)
        one = {"name": c[0], "note": c[1], "origin": {"lat": olat, "lon": olon},
               "dest": {"lat": dlat, "lon": dlon}, "day": c[4], "time": c[5], "pace": 0.9}
        if len(c) > 6:
            one["date"] = c[6]
        one["expect"] = res
        cases.append(one)
    doc = {
        "v": 1,
        "v1_1": "12-07 21:05 — date(있으면 day 대신 운행일·공휴일 규칙, 공휴일은 transit_fixture/transit/holidays.json), "
                "00:00–03:59 = 앞날 운행일 24:00+, 운행 = t 또는 t−86400, 출구 고르기(exit·exit_flags). "
                "day_type_cases: service_day(date, time) → [운행일, day, t0초]",
        "day_type_cases": [{"date": a, "time": b, "service_date": c, "day": d, "t0": e} for a, b, c, d, e in DAYTYPE_CASES],
        "about": "대중교통 경로 공용 시험 벡터 — tools/transit_ref.py 결과. 세 앱은 같은 네트워크로 같은 options를 내야 함.",
        "network": "transit_fixture/transit (routes.json + 13/x/y.json, 이 파일 기준 상대 경로)",
        "compare": "options 개수·순서, 각 option의 rides·transfers·totalSec·scoreSec·arrive, legs의 leg·to·m·s·route·board·alight·stops·wait·exit·exit_flags (분 값은 rnd(초/6)/10)",
        "day": "wk 평일 · sa 토 · su 일·공휴일",
        "cases": cases,
        "v1_2": "12-08 00:59 — arrive_by_cases: latest_departure(origin, dest, date, arrive_by) 규칙 10. "
                "비교: 개수·순서, 각 항목의 depart_date·depart·arrive_date·arrive·rides·transfers·totalSec·scoreSec, ride 다리 route 차례",
        "arrive_by_cases": [
            {"name": c[0], "note": c[1], "origin": {"lat": o[0], "lon": o[1]}, "dest": {"lat": d[0], "lon": d[1]},
             "date": c[4], "arrive_by": c[5], "pace": 0.9, "expect": res}
            for c in ARRIVE_CASES for res, o, d in [run_arrive(c)]],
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
                      c["day"], c["time"], c["pace"], c.get("date"), HOL)
        assert got == c["expect"], c["name"]
    assert len(doc["arrive_by_cases"]) >= 4
    for c in doc["arrive_by_cases"]:
        got = tr.latest_departure(ROUTES, TILE, c["origin"]["lat"], c["origin"]["lon"], c["dest"]["lat"], c["dest"]["lon"],
                                  c["date"], c["arrive_by"], c["pace"], HOL)
        assert got == c["expect"], c["name"]


print()
print("%d개 시험 모두 통과" % len(PASSED))
