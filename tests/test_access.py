#!/usr/bin/env python3
"""서울 걷기 접근성 자료 시험 (pytest 없이): python3 tests/test_access.py

tests/access_fixture/raw.json (가짜 서울 열린데이터·서울교통공사 응답: 쪽 넘김, INFO-200, 401 출처, EPSG:5186 좌표)
→ access/seoul.json · access/meta.json
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_access as ba  # noqa: E402

FIXTURE = os.path.join(HERE, "access_fixture", "raw.json")
PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


RAW = json.load(open(FIXTURE, encoding="utf-8"))
OUT = tempfile.mkdtemp(prefix="thisway-access-")
META = ba.build(OUT, ba.Fetcher(RAW), made="2026-12-12")
DOC = json.load(open(os.path.join(OUT, "access", "seoul.json"), encoding="utf-8"))
META_FILE = json.load(open(os.path.join(OUT, "access", "meta.json"), encoding="utf-8"))
LAYERS = ("elev", "lift", "cross", "bridge", "under", "heat", "cold")


@check("EPSG:5186 ↔ 위경도 (순수 파이썬 횡메르카토르)")
def _():
    assert ba.tm_forward(38.0, 127.0) == (200000.0, 600000.0)
    x, y = ba.tm_forward(37.5663, 126.9779)                       # 서울시청
    assert 197500 < x < 198600 and 551300 < y < 552400, (x, y)
    x, y = ba.tm_forward(37.0, 127.0)                             # 원점 경선 위 1° 남쪽 ≈ 자오선 호 길이 약 110.95 km
    assert x == 200000.0 and 488900 < y < 489200, y
    for la, lo in ((37.40, 126.75), (37.72, 127.20), (37.5663, 126.9779), (33.5, 126.5), (38.5, 128.5)):
        a, b = ba.tm_inverse(*ba.tm_forward(la, lo))
        assert abs(a - la) < 1e-8 and abs(b - lo) < 1e-8, (la, lo, a, b)
    la, lo = ba.tm_inverse(198047.53, 551862.83)
    assert abs(la - 37.5663) < 1e-6 and abs(lo - 126.9779) < 1e-6
    # 행 좌표: LAT/LON 먼저, XCRD/YCRD 는 5186, 북·동 순서로 와도, 이미 경위도여도
    assert ba.row_5186({"XCRD": "198047.53", "YCRD": "551862.83"}) == (37.5663, 126.9779)
    assert ba.row_5186({"XCRD": "551862.83", "YCRD": "198047.53"}) == (37.5663, 126.9779)
    assert ba.row_5186({"LAT": "37.6", "LON": "127.05", "XCRD": "0"}) == (37.6, 127.05)
    assert ba.row_5186({"XCRD": "126.9779", "YCRD": "37.5663"}) == (37.5663, 126.9779)
    assert ba.row_5186({"XCRD": "", "YCRD": ""}) is None and ba.row_5186({"XCRD": "1", "YCRD": "2"}) is None


@check("WKT·시각·있음/없음 읽기")
def _():
    assert ba.wkt_points("POINT(127.027926 37.497952)") == [(37.497952, 127.027926)]
    assert ba.wkt_points("POINT (37.497952 127.027926)") == [(37.497952, 127.027926)]   # 뒤집힌 순서
    assert ba.row_line({"LNKG_WKT": "LINESTRING(127 37.5, 127.1 37.55, 127.2 37.6)"}) == (37.5, 127.0, 37.6, 127.2)
    assert ba.row_line({"LNKG_WKT": "MULTILINESTRING((127 37.5, 127.1 37.6))"}) == (37.5, 127.0, 37.6, 127.1)
    assert ba.row_line({"NODE_WKT": "POINT(127 37.5)"}) is None
    assert ba.row_line({"LNKG_WKT": "LINESTRING(127 37.5, 127 37.5)"}) is None              # 길이 0
    assert ba.hhmm("0900") == "09:00" and ba.hhmm("9:00") == "09:00" and ba.hhmm("21:00:00") == "21:00"
    assert ba.hhmm(930) == "09:30" and ba.hhmm("") == "" and ba.hhmm("오전") == "" and ba.hhmm("2575") == ""
    assert ba.yn("Y") == 1 and ba.yn("N") == 0 and ba.yn("2") == 1 and ba.yn("0") == 0 and ba.yn("") == 0
    assert ba.gate("게이트 내부") == "in" and ba.gate("외부") == "out" and ba.gate("IN") == "in" and ba.gate("") == ""
    assert ba.in_seoul(37.5663, 126.9779) and not ba.in_seoul(37.45, 126.70)


@check("출력 모양: v·made·attr + 층 8개, 좌표 소수 6자리·서울 범위 안")
def _():
    assert set(DOC) == {"v", "made", "attr"} | set(LAYERS) | {"st_fac"}
    assert DOC["v"] == 1 and DOC["made"] == "2026-12-12"
    assert DOC["attr"] == "출처: 서울 열린데이터광장·서울교통공사(공공데이터포털), 공공누리 1유형"
    for name in LAYERS:
        assert DOC[name] == sorted(DOC[name]), name
        for it in DOC[name]:
            nc = 4 if name in ("cross", "bridge", "under") else 2
            for i in range(0, nc, 2):
                assert ba.in_seoul(it[i], it[i + 1]), (name, it)
            for v in it[:nc]:
                assert isinstance(v, float) and round(v, 6) == v, (name, it)


@check("엘리베이터·리프트: 쪽 넘김, 범위 밖·POINT 아닌 행·겹침 빼기, 역 이름 정리")
def _():
    assert DOC["elev"] == [[37.497952, 127.027926, "강남"], [37.513272, 127.100206, "잠실"],
                           [37.554679, 126.970651, "서울"]]
    st = META["log"]["tbTraficElvtr"]
    assert st["calls"] == 2 and st["in"] == 6 and st["out_bbox"] == 1 and st["bad"] == 1 and st["dup"] == 1, st
    assert DOC["lift"] == [[37.481072, 126.952713, "서울대입구"]]


@check("횡단보도·육교·지하보도: LINESTRING 처음·끝만, 거꾸로 같은 선은 하나, INFO-200 은 빈 것")
def _():
    assert DOC["cross"] == [[37.4981, 127.0276, 37.4982, 127.0278], [37.566, 126.978, 37.5662, 126.9782]]
    st = META["log"]["tbTraficCrsng"]
    assert st["bad"] == 2 and st["dup"] == 1 and st["out_bbox"] == 1, st          # 노드·길이 0 / 거꾸로 / 범위 밖
    assert DOC["bridge"] == [] and META["log"]["tbTraficBrdge"]["code"] == "INFO-200"
    assert DOC["under"] == [[37.565, 126.977, 37.566, 126.978, "시청", 1, 0],
                            [37.57, 127.001, 37.571, 127.002, "동대문", 0, 1]]


@check("무더위·한파 쉼터: 이름·운영 시각, 한파는 EPSG:5186 → 위경도")
def _():
    assert DOC["heat"] == [[37.4935, 127.0601, "대치1동 주민센터", "09:00-18:00"],
                           [37.5, 127.04, "역삼 경로당", "09:00-21:00"]]
    assert META["log"]["TbGtnHwcwP"]["bad"] == 1
    assert DOC["cold"] == [[37.517236, 127.047325, "강남구청 한파쉼터", "10:00-17:00"],
                           [37.572967, 126.979356, "종로 한파쉼터(북동 순서)", ""],
                           [37.6, 127.05, "위경도 있음", ""]]


@check("역 편의시설 st_fac: 열 이름 여러 개, 층·게이트·상태, 60자, 쪽 넘김")
def _():
    fac = DOC["st_fac"]
    for it in fac:
        assert set(it) == {"t", "l", "s", "x", "d", "g", "op"}, it
        assert it["t"] in ("elev", "esc", "wc", "nurse", "wlift") and it["g"] in ("in", "out", "")
        assert len(it["d"]) <= 60 and it["s"]
    assert {"t": "elev", "l": "2호선", "s": "강남", "x": "1", "d": "1번 출구 방면 대합실 (B1→1F)",
            "g": "out", "op": "정상운행"} in fac
    assert {"t": "elev", "l": "2호선", "s": "강남", "x": "", "d": "대합실-승강장 (내선) (지하2)",
            "g": "in", "op": "보수중"} in fac                                    # 「02호선」「강남역」 정리
    assert any(it["s"] == "압구정" and it["t"] == "elev" and len(it["d"]) == 60 for it in fac)   # 2쪽
    assert {"t": "nurse", "l": "3호선", "s": "압구정", "x": "", "d": "고객안내센터 옆", "g": "in", "op": ""} in fac
    assert [it["t"] for it in fac if it["s"] == "강남"].count("wc") == 1                  # 역 이름 없는 행 뺌
    assert META["log"]["/facility/getFcElvtr"]["calls"] == 2
    assert META["log"]["/facility/getFcElvtr"]["cols"] == ["bgngFlr", "dtlPstn", "endFlr", "gateInoutSe", "grndUdgdSe",
                                                           "lineNm", "oprtngSitu", "stnFlr", "stnNm", "vcntEntrcNo"]


@check("401 출처 → 그 데이터셋만 건너뜀(15143843), 나머지는 그대로")
def _():
    assert META["log"]["/wksn/getWksnElvtr"] == {"skip": "15143843 활용신청 필요"}
    assert META["log"]["/wksn/getWksnWhcllift"] == {"skip": "15143843 활용신청 필요"}   # 같은 데이터셋은 부르지도 않음
    assert not any(it["t"] == "wlift" for it in DOC["st_fac"])
    assert ba.is_auth_error(200, "SERVICE_KEY_IS_NOT_REGISTERED_ERROR")
    assert META_FILE["counts"] == {"elev": 3, "lift": 1, "cross": 2, "bridge": 0, "under": 2, "heat": 2,
                                   "cold": 3, "st_fac": 6}, META_FILE["counts"]
    assert META_FILE["written"] is True and META_FILE["bytes"] > 0


@check("서울 인증키 오류(INFO-100) → 서울 출처 모두 건너뛰고 서울교통공사는 계속 · 키 없음 · 시간 한도")
def _():
    raw = dict(RAW)
    raw["seoul:tbTraficElvtr:1"] = {"RESULT": {"CODE": "INFO-100", "MESSAGE": "인증키가 유효하지 않습니다."}}
    out = tempfile.mkdtemp(prefix="thisway-access-auth-")
    meta = ba.build(out, ba.Fetcher(raw), made="2026-12-12")
    assert meta["log"]["tbTraficElvtr"] == {"skip": "인증키 오류"}
    assert all(meta["log"][svc] == {"skip": "인증키 오류"} for _n, svc in ba.SEOUL_SOURCES)
    assert meta["counts"]["st_fac"] == 6 and meta["counts"]["cross"] == 0
    # 서울교통공사 키 없음 → 서울만
    meta = ba.build(out, ba.Fetcher(RAW), made="2026-12-12", use_metro=False)
    assert meta["counts"]["st_fac"] == 0 and meta["counts"]["elev"] == 3
    assert meta["log"]["/facility/getFcRstrm"] == {"skip": "DATA_GO_KR_KEY 없음"}
    # 시간 한도 지남 → 아무것도 안 받고 seoul.json 안 씀(meta 만)
    out2 = tempfile.mkdtemp(prefix="thisway-access-time-")
    meta = ba.build(out2, ba.Fetcher(RAW, time_cap=-1), made="2026-12-12")
    assert meta["written"] is False and all(v == {"skip": "시간 한도"} for v in meta["log"].values())
    assert not os.path.exists(os.path.join(out2, "access", "seoul.json"))
    assert os.path.exists(os.path.join(out2, "access", "meta.json"))
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(out2, ignore_errors=True)


@check("캐시: 이름에 키 없음(sha1(출처:서비스:쪽)), 캐시만으로 네트워크 없이 읽힘")
def _():
    cache = tempfile.mkdtemp(prefix="thisway-access-cache-")
    for k, v in RAW.items():
        if isinstance(v, dict) and "_http" not in v:
            with open(os.path.join(cache, "access-" + hashlib.sha1(k.encode()).hexdigest() + ".json"), "w",
                      encoding="utf-8") as fh:
                json.dump(v, fh, ensure_ascii=False)
    f = ba.Fetcher(None, cache, max_calls=0, seoul_key="SECRET-SEOUL", data_key="SECRET-DATA")
    out = tempfile.mkdtemp(prefix="thisway-access-c-")
    meta = ba.build(out, f, made="2026-12-12")
    assert meta["counts"]["elev"] == 3 and meta["counts"]["cold"] == 3
    assert meta["log"]["/wksn/getWksnElvtr"]["in"] == 0                     # 캐시 없음·호출 한도 0 → 빈 것
    blob = json.dumps(meta, ensure_ascii=False) + "".join(os.listdir(cache))
    blob += open(os.path.join(out, "access", "seoul.json"), encoding="utf-8").read()
    assert "SECRET" not in blob
    shutil.rmtree(cache, ignore_errors=True)
    shutil.rmtree(out, ignore_errors=True)


shutil.rmtree(OUT, ignore_errors=True)
print("\n%d개 시험 모두 통과" % len(PASSED))
