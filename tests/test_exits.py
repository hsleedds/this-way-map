#!/usr/bin/env python3
"""지하철 출구 목록 도구 시험 (pytest 없이): python3 tests/test_exits.py

tests/fixture_exits.osm (손 그림, 원점 37.5700,126.9770) → exits/kr.tsv
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_exits as be  # noqa: E402

FIXTURE = os.path.join(HERE, "fixture_exits.osm")
PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


OUT = tempfile.mkdtemp(prefix="thisway-exits-")
ROWS, STATS = be.build(FIXTURE, OUT, "시험 픽스처")
TEXT = open(os.path.join(OUT, "exits", "kr.tsv"), encoding="utf-8").read()
LINES = TEXT.split("\n")
DATA = [l.split("\t") for l in LINES if l and not l.startswith("#")]


@check("주석 줄이 먼저 · 출처·저작권·개수")
def _():
    head = []
    for l in LINES:
        if not l.startswith("#"):
            break
        head.append(l)
    assert len(head) >= 4, head
    assert all(l.startswith("#") for l in head)
    assert "# 출처: 시험 픽스처" in head
    assert "# 지도 © OpenStreetMap 기여자 (ODbL)" in head
    assert "# 출구 %d개" % len(DATA) in head
    assert "# 형식: 역 이름<TAB>출구 번호<TAB>위도<TAB>경도" in head
    assert TEXT.endswith("\n") and "\r" not in TEXT


@check("행 형식: 4칸 · 위도·경도 소수 6자리")
def _():
    for r in DATA:
        assert len(r) == 4, r
        for v in r[2:]:
            assert len(v.split(".")[1]) == 6, r
            float(v)


@check("정렬: 역 이름 → 출구 번호(숫자 순, 1·1-1·2·3A·9·10)")
def _():
    got = [(r[0], r[1]) for r in DATA]
    assert got == [
        ("광화문역", "1"), ("광화문역", "1-1"), ("광화문역", "2"), ("광화문역", "3A"),
        ("광화문역", "9"), ("광화문역", "10"),
        ("서울역", "1"),
        ("시청역", "4"),
    ], got


@check("역 이름: 끝 「역」 떼고 다시 붙임")
def _():
    assert be.station_name("광화문") == "광화문역"
    assert be.station_name("서울역") == "서울역"
    assert be.station_name(" 강남역 ") == "강남역"
    assert be.station_name("역") == ""


@check("ref 공백 떼기 · 빈 ref·ref 없음 건너뜀")
def _():
    assert ("광화문역", "1") in [(r[0], r[1]) for r in DATA]   # " 1 " → "1"
    assert be.entrance_ref({"railway": "subway_entrance", "ref": "  "}) is None
    assert be.entrance_ref({"railway": "subway_entrance"}) is None
    assert be.entrance_ref({"railway": "train_station_entrance", "ref": "3"}) == ("3", False)
    assert be.entrance_ref({"entrance": "yes", "ref": "3"}) is None


@check("같은 역+출구 번호는 처음 것만 (광화문 2 → id 101 좌표)")
def _():
    twos = [r for r in DATA if r[0] == "광화문역" and r[1] == "2"]
    assert len(twos) == 1
    assert twos[0][2:] == ["37.570270", "126.977454"], twos
    assert STATS["dup"] == 1


@check("역 고르기: 지하철 출구는 지하철 역 먼저 · 기차 출구는 가까운 역")
def _():
    # 출구 9: 서울역(지하철 표시 없음) 50 m, 광화문(지하철) 150 m → 광화문역
    assert ("광화문역", "9") in [(r[0], r[1]) for r in DATA]
    assert ("서울역", "9") not in [(r[0], r[1]) for r in DATA]
    # train_station_entrance 1 → 서울역 20 m
    assert ("서울역", "1") in [(r[0], r[1]) for r in DATA]


@check("역 판정: 이름 없음·지하철 아닌 public_transport=station 제외 · way 중심점")
def _():
    assert be.is_station({"railway": "station", "station": "subway"}) is None
    assert be.is_station({"public_transport": "station", "name": "버스환승센터"}) is None
    assert be.is_station({"public_transport": "station", "subway": "yes", "name": "시청역"}) is True
    assert be.is_station({"railway": "station", "name": "서울역"}) is False
    names = {r[0] for r in DATA}
    assert "버스환승센터역" not in names
    assert ("시청역", "4") in [(r[0], r[1]) for r in DATA]   # way 역(중심 600,0)에서 40 m
    assert STATS["stations"] == 3, STATS


@check("250 m 안에 역이 없으면 건너뜀")
def _():
    assert ("광화문역", "5") not in [(r[0], r[1]) for r in DATA]
    assert not any(r[1] == "7" for r in DATA)          # 근처엔 이름 없는 역뿐
    assert STATS["no_station"] == 2, STATS
    assert STATS["entrances"] == 11, STATS


@check("앱 파서 규칙으로 다시 읽기 (# 줄·빈 줄 무시, 탭 4칸)")
def _():
    rows = [l.split("\t") for l in TEXT.splitlines() if l.strip() and not l.strip().startswith("#")]
    assert len(rows) == STATS["rows"] == 8
    assert all(len(r) == 4 for r in rows)


shutil.rmtree(OUT, ignore_errors=True)
print("\n%d개 시험 모두 통과" % len(PASSED))
