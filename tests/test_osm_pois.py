#!/usr/bin/env python3
"""관광객 장소 층 도구 시험 (pytest 없이): python3 tests/test_osm_pois.py"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_osm_pois as bp  # noqa: E402

PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


OUT = tempfile.mkdtemp(prefix="thisway-pois-")
bp.main([os.path.join(HERE, "fixture_pois.osm"), "--out", OUT, "--made", "2026-12-15"])
BASE = os.path.join(OUT, "osm", "pois")


def load(*p):
    with open(os.path.join(BASE, *p), encoding="utf-8") as fh:
        return json.load(fh)


@check("classify")
def _():
    assert bp.classify({"amenity": "atm"}) == ("atm", 0)
    assert bp.classify({"amenity": "atm", "brand": "KEB Global ATM"}) == ("atm", 1)
    assert bp.classify({"amenity": "bank", "atm": "yes"}) == ("atm", 2)
    assert bp.classify({"amenity": "bank"}) is None
    assert bp.classify({"shop": "convenience"}) == ("conv", 0)
    assert bp.classify({"amenity": "bureau_de_change"}) == ("fx", 0)
    assert bp.classify({"tourism": "attraction"}) is None   # 이름 없는 관광지는 뺌
    assert bp.classify({"historic": "palace", "name": "덕수궁"}) == ("sight", 0)


@check("tile_of")
def _():
    assert bp.tile_of(37.5636, 126.9850) == (6985, 3172)


@check("near tile rows")
def _():
    x, y = bp.tile_of(37.56, 126.98)
    rows = load("13", str(x), "%d.json" % y)["p"]
    kinds = sorted(r[0] for r in rows)
    assert kinds.count("atm") == 3, kinds
    assert kinds.count("conv") == 1, kinds        # 같은 자리 같은 이름 CU 두 개 → 하나
    assert kinds.count("fx") == 1
    assert kinds.count("sight") == 1              # 이름 없는 attraction 빠짐
    glob = [r for r in rows if r[0] == "atm" and r[6] & 1]
    assert len(glob) == 1 and glob[0][1] == 37560000
    bank = [r for r in rows if r[0] == "atm" and r[6] & 2][0]
    assert bank[3] == "신한은행" and bank[5] == "Mo-Fr 09:00-16:00"
    cu = [r for r in rows if r[0] == "conv"][0]
    assert cu[4] == "CU" and cu[5] == "24/7"


@check("way and relation centres")
def _():
    x, y = bp.tile_of(37.5796, 126.9770)
    rows = load("13", str(x), "%d.json" % y)["p"]
    conv = [r for r in rows if r[0] == "conv"][0]
    assert conv[1] == 37579600 and conv[2] == 126977000, conv   # 닫힌 way 는 첫 노드를 한 번만 셈
    pal = [r for r in rows if r[0] == "sight"][0]
    assert pal[3] == "경복궁" and pal[5].startswith("Mo,We-Su")


@check("tour index")
def _():
    t = load("tour.json")["p"]
    names = [r[3] for r in t]
    assert names == sorted(names) and set(names) == {"경복궁", "부산성", "화폐박물관"}
    g = [r for r in t if r[3] == "경복궁"][0]
    assert g[4] == "Gyeongbokgung Palace" and g[6] == "景福宫" and g[9] == "attraction"
    m = [r for r in t if r[3] == "화폐박물관"][0]
    assert m[5] == "貨幣博物館" and m[8] == "Tu-Su 10:00-17:00; Mo off; PH off" and m[9] == "museum"


@check("meta")
def _():
    m = load("meta.json")
    assert m["counts"] == {"atm": 3, "conv": 2, "fx": 1, "sight": 3, "atm_global": 1}, m
    assert m["tour"] == 3 and m["z"] == 13


print("passed %d" % len(PASSED))
