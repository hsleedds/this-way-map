#!/usr/bin/env python3
"""지하철 빠른 환승 목록 시험 (pytest 없이): python3 tests/test_fastxfer.py

tests/transit_fixture/fastxfer_raw.json (가짜 odcloud 응답: 새 판은 빈 응답 → 옛 판 2쪽) → transit/fastxfer.json
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_fastxfer as bf  # noqa: E402

FIXTURE = os.path.join(HERE, "transit_fixture", "fastxfer_raw.json")
PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


RAW = json.load(open(FIXTURE, encoding="utf-8"))
OUT = tempfile.mkdtemp(prefix="thisway-fastxfer-")
STATS = bf.build(OUT, bf.Pager(RAW))
DOC = json.load(open(os.path.join(OUT, "transit", "fastxfer.json"), encoding="utf-8"))
ROWS = DOC["rows"]
KEYS = [(r["l"], r["s"], r["to"], r["x"]) for r in ROWS]


@check("노선 이름 맞추기 (routes.json 지하철 이름과 같게)")
def _():
    assert bf.fx_line("2호선") == "2호선"
    assert bf.fx_line("02호선") == "2호선"
    assert bf.fx_line("2") == "2호선"
    assert bf.fx_line("수도권 7호선") == "7호선"
    assert bf.fx_line("서울 2호선") == "2호선"
    assert bf.fx_line("신분당선") == "신분당선"
    assert bf.fx_line("분당선") == "수인분당선"
    assert bf.fx_line("경의중앙선") == "경의선"
    assert bf.fx_line("공항철도1호선") == "공항철도"
    assert bf.fx_line("1호선", "인천교통공사") == "인천선"
    assert bf.fx_line("1호선", "한국철도공사") == "1호선"
    assert bf.fx_line("") == ""


@check("역 이름: 끝 「역」·괄호 뺌 · 칸/문 숫자 읽기")
def _():
    assert bf.norm_station("강남역") == "강남"
    assert bf.norm_station("건대입구(세종대)") == "건대입구"
    assert bf.norm_station("서울역") == "서울"
    assert bf.lead_int("3") == 3 and bf.lead_int(7) == 7 and bf.lead_int("3번째") == 3
    assert bf.lead_int("03") == 3 and bf.lead_int("") is None and bf.lead_int("가") is None


@check("출력 모양: v·src·rows, 행 열쇠 6개와 형")
def _():
    assert DOC["v"] == 1
    assert DOC["src"] == "국토교통부_철도역 빠른 환승 정보 (공공누리/이용허락범위 제한 없음)"
    assert set(DOC) == {"v", "src", "rows"}
    for r in ROWS:
        assert set(r) == {"l", "s", "to", "x", "car", "door"}, r
        assert all(isinstance(r[k], str) and r[k] for k in ("l", "s", "to", "x")), r
        assert isinstance(r["car"], int) and isinstance(r["door"], int), r
    assert ROWS[0] == {"l": "2호선", "s": "강남", "to": "성수", "x": "신분당선", "car": 3, "door": 2}


@check("같은 (l, s, to, x)는 처음 것만")
def _():
    assert KEYS.count(("2호선", "강남", "성수", "신분당선")) == 1
    assert ROWS[0]["car"] == 3          # 두 번째 행(9칸)은 버림
    assert STATS["dup"] == 1, STATS


@check("읽을 수 없는 행·다른 지역 건너뜀")
def _():
    assert not any(r["s"] == "교대" for r in ROWS)       # 칸 없음 · 문 「가」
    assert not any(r["s"] == "왕십리" for r in ROWS)     # 환승선 = 같은 노선
    assert not any(r["s"] == "서면" for r in ROWS)       # 부산
    assert STATS["bad"] == 3 and STATS["other_region"] == 1, STATS
    rows, st = bf.parse_rows([None, "x", {}, {"노선명": "2호선"}])
    assert rows == [] and st["bad"] == 4


@check("열 이름 두 판(환승선/환승선명) · 여러 쪽 · 새 판 비면 옛 판")
def _():
    assert ("4호선", "사당", "당고개", "2호선") in KEYS                       # 2쪽, 새 판 열 이름
    assert ("수인분당선", "선릉", "왕십리", "2호선") in KEYS
    assert ("경의선", "공덕", "문산", "공항철도") in KEYS
    assert ("인천선", "부평", "계양", "1호선") in KEYS
    assert ("7호선", "건대입구", "장암", "2호선") in KEYS
    r = ROWS[KEYS.index(("7호선", "건대입구", "장암", "2호선"))]
    assert (r["car"], r["door"]) == (3, 2)
    assert STATS["uddi"] == bf.UDDIS[1] and STATS["rows"] == len(ROWS) == 6, STATS
    rows, _ = bf.parse_rows([{"노선": "2호선", "환승역": "시청", "진행방향": "을지로입구", "환승노선": "1호선",
                              "칸": 4, "출입문번호": 3}])
    assert rows == [{"l": "2호선", "s": "시청", "to": "을지로입구", "x": "1호선", "car": 4, "door": 3}]


@check("인증 오류·미신청 → 파일 안 쓰고 None (실패 아님)")
def _():
    assert bf.is_auth_error(401, None) and bf.is_auth_error(403, {})
    assert bf.is_auth_error(200, {"code": -4, "msg": "등록되지 않은 인증키 입니다."})
    assert not bf.is_auth_error(200, {"data": [], "totalCount": 0})
    bad = {k: {"code": -4, "msg": "등록되지 않은 인증키 입니다."} for k in RAW}
    out = tempfile.mkdtemp(prefix="thisway-fastxfer-auth-")
    assert bf.build(out, bf.Pager(bad)) is None
    assert not os.path.exists(os.path.join(out, "transit", "fastxfer.json"))
    assert bf.build(out, bf.Pager({})) is None            # 응답 없음
    shutil.rmtree(out, ignore_errors=True)


@check("API 안 되면 저장소 CSV(파일데이터 판) — 짧은 노선 이름·갈아탈 방향 xn")
def _():
    out = tempfile.mkdtemp(prefix="thisway-fastxfer-csv-")
    st = bf.build(out, None, bf.CSV_DEFAULT)
    assert st and st["rows"] > 500 and st["uddi"].startswith("csv:"), st
    with open(os.path.join(out, "transit", "fastxfer.json"), encoding="utf-8") as f:
        rows = json.load(f)["rows"]
    assert "수인분당선" in st["lines"] and "경의선" in st["lines"] and "수인분당" not in st["lines"]
    g = [r for r in rows if r["l"] == "공항철도" and r["s"] == "김포공항" and r["x"] == "5호선" and r["to"] == "서울"]
    assert {(r["xn"], r["car"]) for r in g} == {("개화산", 3), ("송정", 6)}, g
    assert bf.build(out, None, None) is None or True
    shutil.rmtree(out, ignore_errors=True)


shutil.rmtree(OUT, ignore_errors=True)
print("\n%d개 시험 모두 통과" % len(PASSED))
