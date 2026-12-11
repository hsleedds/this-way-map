#!/usr/bin/env python3
"""지하철 빠른 하차 목록 시험 (pytest 없이): python3 tests/test_fastexit.py

tests/transit_fixture/fastexit_raw.json (가짜 공공데이터포털 응답: /getFstExit 2쪽) → transit/fastexit.json
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_fastexit as bx  # noqa: E402

FIXTURE = os.path.join(HERE, "transit_fixture", "fastexit_raw.json")
PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


RAW = json.load(open(FIXTURE, encoding="utf-8"))
OUT = tempfile.mkdtemp(prefix="thisway-fastexit-")
STATS = bx.build(OUT, bx.Pager(RAW))
DOC = json.load(open(os.path.join(OUT, "transit", "fastexit.json"), encoding="utf-8"))
ROWS = DOC["rows"]
KEYS = [(r["l"], r["s"], r["d"], r["f"], r["car"], r["door"], r["x"]) for r in ROWS]


@check("시설·방면·출구·칸문 읽기")
def _():
    assert bx.fac_code("엘리베이터") == "L" and bx.fac_code("EV") == "L" and bx.fac_code("승강기") == "L"
    assert bx.fac_code("에스컬레이터") == "E" and bx.fac_code("ES") == "E"
    assert bx.fac_code("계단") == "S" and bx.fac_code("Stairs") == "S"
    assert bx.fac_code("무빙워크") == "" and bx.fac_code("") == "" and bx.fac_code("lineNm") == ""
    assert bx.norm_dir("오금 방면") == "오금" and bx.norm_dir("장암행") == "장암"
    assert bx.norm_dir("서울역 방향") == "서울" and bx.norm_dir("상행") == "상행" and bx.norm_dir("") == ""
    assert bx.norm_exit("3번 출구") == "3" and bx.norm_exit(11) == "11" and bx.norm_exit("3-1") == "3-1"
    assert bx.norm_exit("") == "" and bx.norm_exit(None) == ""
    assert bx.car_doors("4-2") == [(4, 2)] and bx.car_doors("2-1, 8-4") == [(2, 1), (8, 4)]
    assert bx.car_doors("4번째 칸 2번 문") == [(4, 2)] and bx.car_doors("가-나") == []


@check("출력 모양: v·src·rows, 행 열쇠 7개와 형")
def _():
    assert DOC == {"v": 1, "src": "서울교통공사_빠른하차정보(공공데이터포털)", "rows": ROWS}
    for r in ROWS:
        assert set(r) == {"l", "s", "d", "car", "door", "f", "x"}, r
        assert all(isinstance(r[k], str) for k in ("l", "s", "d", "f", "x")) and r["l"] and r["s"], r
        assert r["f"] in ("L", "E", "S"), r
        assert isinstance(r["car"], int) and isinstance(r["door"], int), r
    assert {"l": "3호선", "s": "압구정", "d": "오금", "car": 4, "door": 2, "f": "L", "x": "3"} in ROWS


@check("정렬 (l, s, d, f, car, door, x) · 같은 행은 하나만")
def _():
    assert KEYS == sorted(KEYS) and len(set(KEYS)) == len(KEYS)
    assert KEYS.count(("3호선", "압구정", "오금", "L", 4, 2, "3")) == 1   # 「03호선 압구정역 오금방면」 겹침
    assert STATS["dup"] == 1, STATS


@check("한 칸에 칸문 여럿 · 시설별 열 모양 · 칸/문 따로")
def _():
    assert ("3호선", "압구정", "오금", "S", 2, 1, "") in KEYS and ("3호선", "압구정", "오금", "S", 8, 4, "") in KEYS
    assert ("6호선", "합정", "봉화산", "S", 3, 2, "7") in KEYS and ("6호선", "합정", "봉화산", "E", 6, 1, "7") in KEYS
    assert not any(k[1] == "합정" and k[3] == "L" for k in KEYS)              # 빈 엘리베이터 열
    assert ("1호선", "서울", "하행", "L", 9, 4, "") in KEYS
    assert ("7호선", "건대입구", "장암", "L", 1, 1, "") in KEYS
    assert ("2호선", "강남", "내선", "E", 7, 3, "11") in KEYS


@check("읽을 수 없는 행 건너뜀 (모르는 시설·칸문 글자·노선 없음·칸 범위)")
def _():
    assert not any(k[1] in ("사당", "교대", "왕십리") for k in KEYS)
    assert STATS["bad"] == 4 and STATS["fac_unknown"] == ["무빙워크"], STATS
    rows, st = bx.parse_rows([None, "x", {}, {"lineNm": "2호선"}])
    assert rows == [] and st["bad"] == 4


@check("오퍼레이션 /getFstExit · 여러 쪽 · 첫 행 열 이름 기록")
def _():
    assert bx.OPS == ("/getFstExit",)
    assert STATS["op"] == "/getFstExit" and STATS["rows"] == len(ROWS) == 8, STATS
    assert STATS["cols"] == ["exitNo", "lineNm", "plfmCmgFac", "qckgffVhclDoorNo", "stnNm", "upbdnbSe"]
    assert any(k[1] == "합정" for k in KEYS)                                 # 2쪽
    assert bx.find_items({"response": {"body": {"items": {"item": {"a": 1}}}}}) == [{"a": 1}]
    assert bx.find_items({"data": [{"a": 1}], "totalCount": 1}) == [{"a": 1}]
    assert bx.find_items({"response": {"body": {"items": ""}}}) == []


@check("인증 오류·미신청 → 파일 안 쓰고 None (실패 아님)")
def _():
    assert bx.is_auth_error(401, None) and bx.is_auth_error(403, {})
    assert bx.is_auth_error(200, "<OpenAPI_ServiceResponse><cmmMsgHeader><returnAuthMsg>"
                                 "SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>")
    assert bx.is_auth_error(200, {"response": {"header": {"resultCode": "30", "resultMsg": "SERVICE KEY IS NOT REGISTERED"}}})
    assert not bx.is_auth_error(200, RAW["/getFstExit?pageNo=1&numOfRows=1000"])
    assert not bx.is_auth_error(404, {"_http": 404})
    bad = {k: {"response": {"header": {"resultCode": "30", "resultMsg": "SERVICE_KEY_IS_NOT_REGISTERED_ERROR"}}} for k in RAW}
    out = tempfile.mkdtemp(prefix="thisway-fastexit-auth-")
    assert bx.build(out, bx.Pager(bad)) is None
    assert not os.path.exists(os.path.join(out, "transit", "fastexit.json"))
    assert bx.build(out, bx.Pager({})) is None            # 응답 없음(모든 오퍼레이션)
    shutil.rmtree(out, ignore_errors=True)


shutil.rmtree(OUT, ignore_errors=True)
print("\n%d개 시험 모두 통과" % len(PASSED))
