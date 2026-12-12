#!/usr/bin/env python3
"""전국 표준데이터 장소 층 시험 (pytest 없이): python3 tests/test_poi_std.py

tests/poi_fixture/raw.json (가짜 공공데이터포털 표준데이터 응답: 쪽 넘김, 열 이름 여러 가지, 401·미등록 키 출처,
NODATA, 지난 축제, 보안등 20 m 솎기) → poi/kr_std.json · poi/meta.json (· 보안등이 크면 poi/light/{x}/{y}.json)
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

import build_poi_std as bp  # noqa: E402

FIXTURE = os.path.join(HERE, "poi_fixture", "raw.json")
PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


RAW = json.load(open(FIXTURE, encoding="utf-8"))
OUT = tempfile.mkdtemp(prefix="thisway-poi-")
META = bp.build(OUT, bp.Fetcher(RAW), made="2026-12-12")
DOC = json.load(open(os.path.join(OUT, "poi", "kr_std.json"), encoding="utf-8"))
META_FILE = json.load(open(os.path.join(OUT, "poi", "meta.json"), encoding="utf-8"))
L = DOC["layers"]


@check("출력 모양: v·made·attr·layers 14개, 좌표 소수 6자리(보안등 5자리)·한국 범위 안, 정렬")
def _():
    assert set(DOC) == {"v", "made", "attr", "layers"}
    assert DOC["v"] == 1 and DOC["made"] == "2026-12-12"
    assert DOC["attr"] == "출처: 공공데이터포털 전국 표준데이터(공공누리 1유형·저작자표시)"
    assert tuple(L) == bp.LAYERS and len(bp.LAYERS) == 14 and bp.LAYERS[-1] == "light"
    widths = {"bridge": 3, "park": 3, "mobility": 5, "pubfac": 4, "tour_info": 4, "museum": 4, "heritage": 4,
              "festival": 5, "show": 5, "library": 4, "meal": 4, "health": 4, "bike": 3, "light": 2}
    for name, items in L.items():
        for it in items:
            assert len(it) == widths[name], (name, it)
            if it[0] is None:
                assert name == "mobility", it
                continue
            nd = 5 if name == "light" else 6
            assert bp.in_kr(it[0], it[1]) and round(it[0], nd) == it[0] and round(it[1], nd) == it[1], (name, it)
    assert META_FILE["counts"] == {"bridge": 4, "park": 0, "mobility": 2, "pubfac": 0, "tour_info": 0, "museum": 2,
                                   "heritage": 0, "festival": 2, "show": 1, "library": 1, "meal": 1, "health": 0,
                                   "bike": 1, "light": 4}, META_FILE["counts"]
    assert META_FILE["written"] is True and META_FILE["bytes"] > 0


@check("육교: 쪽 넘김(totalCount), 열 이름 여러 가지(ovrpassNm·한글·모르는 …Nm), 위경도 바뀜, 범위 밖·이름 없음·겹침 빼기")
def _():
    assert L["bridge"] == [[35.1601, 129.056, "한글열 육교"], [37.489, 126.724, "모르는열 육교"],
                           [37.4945, 127.0634, "대치역 육교"], [37.4991, 127.0571, "은마 육교"]]
    st = META["log"]["bridge"]
    assert st["calls"] == 2 and st["total"] == 1003 and st["in"] == 8, st
    assert st["out_bbox"] == 1 and st["bad"] == 2 and st["dup"] == 1, st
    assert "ovrpassNm" in st["cols"] and "partial" not in st
    assert bp.pick_name("bridge", {"institutionNm": "구청", "ctprvnNm": "서울", "xNm": "육교"}) == "육교"


@check("교통약자이동지원센터: 이름·전화·지역(시도명 또는 주소 앞 두 낱말), 좌표 없으면 null 로 남김")
def _():
    assert L["mobility"] == [[37.5172, 127.0473, "강남구 교통약자이동지원센터", "1588-4388", "서울특별시 강남구"],
                             [None, None, "부산 두리발", "1555-1114", "부산광역시"]]
    assert META["log"]["mobility"]["bad"] == 1
    assert bp.pick_phone({"centerTelno": "02-1"}) == "02-1"


@check("박물관·도서관·급식소·자전거: 종류·전화 칸")
def _():
    assert L["museum"] == [[37.523984, 126.980355, "국립중앙박물관", "박물관"], [37.5786, 126.98, "국립현대미술관 서울", "미술관"]]
    assert L["library"] == [[37.499, 127.058, "강남구립 대치도서관", "공공도서관"]]
    assert L["meal"] == [[37.498, 127.06, "대치동 경로식당", "02-000-0000"]]
    assert L["bike"] == [[35.228, 128.681, "창원 누비자 1번"]]


@check("축제·공연: 날짜 YYYY-MM-DD(여러 모양), 끝난 것 빼기, 끝 날짜 없으면 시작 날짜")
def _():
    assert L["festival"] == [[35.83, 129.21, "하루 축제", "2026-12-12", "2026-12-12"],
                             [37.57, 126.98, "겨울 빛 축제", "2026-12-01", "2027-01-31"]]
    assert META["log"]["festival"]["old"] == 1
    assert L["show"] == [[37.4786, 127.0119, "송년 음악회", "2026-12-20", "2026-12-20"]]
    assert bp.ymd("20261001") == "2026-10-01" and bp.ymd("2026.1.5") == "2026-01-05" and bp.ymd("") == ""
    assert bp.ymd("2026-13-01") == ""


@check("401 · SERVICE_KEY_IS_NOT_REGISTERED(XML 글·JSON 코드 30) → 그 출처만 「<번호> 활용신청 필요」, 나머지 계속")
def _():
    assert META["log"]["pubfac"] == {"skip": "15013117 활용신청 필요", "ds": "15013117"}
    assert META["log"]["tour_info"] == {"skip": "15013112 활용신청 필요", "ds": "15013112"}
    assert META["log"]["health"] == {"skip": "15021137 활용신청 필요", "ds": "15021137"}
    assert META_FILE["need_apply"] == ["15013112", "15013117", "15021137"]
    assert META["log"]["park"]["code"] == "03" and L["park"] == []            # NODATA 는 빈 층(활용신청 아님)
    assert META["log"]["heritage"]["in"] == 0 and "skip" not in META["log"]["heritage"]


@check("보안등: 소수 5자리, 20 m 격자 칸마다 하나(쪽 넘어도), 범위 밖·0·좌표 없음 빼기")
def _():
    assert L["light"] == [[33.4996, 126.5312], [35.1796, 129.0756], [37.49451, 127.06341], [37.49478, 127.06341]]
    st = META["log"]["light"]
    assert st["in"] == 12 and st["thin"] == 5 and st["out_bbox"] == 2 and st["bad"] == 1 and st["calls"] == 2, st
    pts, st = bp.parse_light([{"latitude": "37.5", "longitude": "127.0"}, {"latitude": "37.50005", "longitude": "127.0"},
                              {"latitude": "37.5003", "longitude": "127.0"}])
    assert len(pts) == 2 and st["thin"] == 1                                 # 5.6 m 는 솎고 33 m 는 남김


@check("보안등이 크면 z13 조각 poi/light/{x}/{y}.json 으로, kr_std.json 에는 light_tiles 만")
def _():
    out = tempfile.mkdtemp(prefix="thisway-poi-tiles-")
    meta = bp.build(out, bp.Fetcher(RAW), made="2026-12-12", light_max_bytes=10)
    doc = json.load(open(os.path.join(out, "poi", "kr_std.json"), encoding="utf-8"))
    assert "light" not in doc["layers"]
    assert doc["light_tiles"] == {"z": 13, "url": "light/{x}/{y}.json", "n": 4, "tiles": 3}, doc["light_tiles"]
    assert meta["light_tiles"] == 3 and meta["counts"]["light"] == 4
    seen = []
    for x in os.listdir(os.path.join(out, "poi", "light")):
        for fn in os.listdir(os.path.join(out, "poi", "light", x)):
            t = json.load(open(os.path.join(out, "poi", "light", x, fn), encoding="utf-8"))
            assert t["z"] == 13 and str(t["x"]) == x and fn == "%d.json" % t["y"] and t["attr"] == bp.ATTR
            for p in t["p"]:
                assert bp.tile_of(p[0], p[1], 13) == (t["x"], t["y"])
            seen += t["p"]
    assert sorted(seen) == L["light"]
    x, y = bp.tile_of(37.49451, 127.06341, 13)
    assert len(json.load(open(os.path.join(out, "poi", "light", str(x), "%d.json" % y)))["p"]) == 2
    shutil.rmtree(out, ignore_errors=True)


@check("호출 한도(덜 받음 partial) · 키 없음 · 시간 한도")
def _():
    out = tempfile.mkdtemp(prefix="thisway-poi-lim-")
    meta = bp.build(out, bp.Fetcher(RAW, max_calls=1, light_calls=1), made="2026-12-12")
    assert meta["log"]["bridge"]["partial"] is True and meta["counts"]["bridge"] == 2      # 1쪽만
    assert meta["log"]["light"]["partial"] is True and meta["log"]["light"]["in"] == 9
    assert "partial" not in meta["log"]["museum"]
    meta = bp.build(out, bp.Fetcher(RAW), made="2026-12-12", use_key=False)
    assert all(v["skip"] == "DATA_GO_KR_KEY 없음" for v in meta["log"].values()) and meta["written"] is False
    out2 = tempfile.mkdtemp(prefix="thisway-poi-time-")
    meta = bp.build(out2, bp.Fetcher(RAW, time_cap=-1), made="2026-12-12")
    assert meta["written"] is False and all(v["skip"] == "시간 한도" for v in meta["log"].values())
    assert not os.path.exists(os.path.join(out2, "poi", "kr_std.json"))
    assert os.path.exists(os.path.join(out2, "poi", "meta.json"))
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(out2, ignore_errors=True)


@check("캐시: 이름에 키 없음(sha1(std:엔드포인트:쪽)), 캐시만으로 네트워크 없이 읽힘")
def _():
    cache = tempfile.mkdtemp(prefix="thisway-poi-cache-")
    eps = {layer: ep for layer, _ds, ep, _s in bp.SOURCES}
    for k, v in RAW.items():
        if isinstance(v, dict) and "_http" not in v:
            layer, page = k.rsplit(":", 1)
            ck = "std:%s:%s" % (eps[layer], page)
            with open(os.path.join(cache, "poi-" + hashlib.sha1(ck.encode()).hexdigest() + ".json"), "w",
                      encoding="utf-8") as fh:
                json.dump(v, fh, ensure_ascii=False)
    f = bp.Fetcher(None, cache, max_calls=0, light_calls=0, key="SECRET-DATA")
    out = tempfile.mkdtemp(prefix="thisway-poi-c-")
    meta = bp.build(out, f, made="2026-12-12")
    assert meta["counts"]["bridge"] == 4 and meta["counts"]["light"] == 4
    assert meta["log"]["pubfac"]["in"] == 0 and meta["log"]["pubfac"]["partial"] is True   # 캐시 없음·한도 0 → 빈 것, 덜 받음
    blob = json.dumps(meta, ensure_ascii=False) + "".join(os.listdir(cache))
    blob += open(os.path.join(out, "poi", "kr_std.json"), encoding="utf-8").read()
    assert "SECRET" not in blob
    shutil.rmtree(cache, ignore_errors=True)
    shutil.rmtree(out, ignore_errors=True)


shutil.rmtree(OUT, ignore_errors=True)
print("\n%d개 시험 모두 통과" % len(PASSED))
