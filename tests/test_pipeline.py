#!/usr/bin/env python3
"""지도 조각 도구 시험 (pytest 없이): python3 tests/test_pipeline.py

시험이 모두 통과하면 tests/vectors.json(공통 시험 벡터)을 다시 씀.
Kotlin·Swift·JS 경로 계산은 이 벡터로 같은 결과를 확인한다.
"""
import json
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_tiles as bt  # noqa: E402
import route_ref as rr  # noqa: E402

FIXTURE = os.path.join(HERE, "fixture_seoul.osm")
LAT0, LON0 = 37.5700, 126.9770
K = rr.R * math.pi / 180


def ll(x, y):
    """원점에서 동쪽 x m, 북쪽 y m (픽스처와 같은 식)."""
    return LAT0 + y / K, LON0 + x / (K * math.cos(math.radians(LAT0)))


PASSED = []


def check(name):
    def deco(fn):
        fn()
        PASSED.append(name)
        print("ok  ", name)
        return fn
    return deco


# ---------------------------------------------------------------- 조각 만들기

OUT = tempfile.mkdtemp(prefix="thisway-tiles-")
TS, META = bt.build(FIXTURE, OUT)
TILE_DIR = os.path.join(OUT, "tiles")


def load_raw(x, y):
    """디스크의 조각 그대로 (형식 v2)."""
    with open(os.path.join(TILE_DIR, "14", str(x), "%d.json" % y), encoding="utf-8") as f:
        return json.load(f)


def v1_view(x, y):
    """줄이기 전 원래 모양(v1, OSM id 그대로) — 분류·경계 규칙 시험용."""
    t = TS.tiles[(x, y)]
    return {"v": 1, "z": 14, "x": x, "y": y,
            "n": [[nid, la, lo] for nid, (la, lo) in sorted(t["n"].items())], "w": t["w"]}


WEST, EAST = v1_view(13970, 6344), v1_view(13971, 6344)
TILES = [WEST, EAST]                                   # 규칙 시험(v1 모양)
RAW = [load_raw(13970, 6344), load_raw(13971, 6344)]   # 앱이 받는 실제 조각(v2)


def all_ways():
    return [w for t in TILES for w in t["w"]]


def way_with(ids):
    """ids를 연속으로 포함하는 way 조각들."""
    out = []
    for k, f, nodes in all_ways():
        s = ",%s," % ",".join(map(str, nodes))
        if ",%s," % ",".join(map(str, ids)) in s:
            out.append((k, f, nodes))
    return out


@check("meta.json · 조각 2개 · 형식 v2(작게) · 풀면 v1 규칙 그대로")
def _():
    assert META["tileCount"] == 2, META
    assert META["z"] == 14 and META["v"] == 2
    for raw in RAW:
        assert set(raw) == {"v", "z", "x", "y", "c", "s", "w"}, raw.keys()
        d = bt.decode_tile(raw)
        ids = {n[0] for n in d["n"]}
        for k, f, nodes in d["w"]:
            assert 1 <= k <= 8 and 0 <= f <= 15 and len(nodes) >= 2
            assert set(nodes) <= ids
        # 조각 경계 노드는 OSM id 그대로 (이웃 조각과 이음)
        assert {nid for _i, nid in raw["s"]} == {1003, 1004, 2002, 2003}, raw["s"]
        # 줄인 뒤에도 원래 좌표 위의 점만 남음
        orig = {nid: (la, lo) for nid, la, lo in v1_view(raw["x"], raw["y"])["n"]}
        coords = set(orig.values())
        for nid, la, lo in d["n"]:
            assert (la, lo) in coords
    assert META["attribution"] == "© OpenStreetMap contributors (ODbL)"
    assert sorted(os.listdir(os.path.join(TILE_DIR, "14"))) == ["13970", "13971"]
    for t in TILES:
        assert t["v"] == 1 and t["z"] == 14
        for n in t["n"]:
            assert len(n) == 3 and all(isinstance(v, int) for v in n)
        ids = {n[0] for n in t["n"]}
        for k, f, nodes in t["w"]:
            assert 1 <= k <= 8 and 0 <= f <= 15 and len(nodes) >= 2
            assert set(nodes) <= ids, "way가 조각에 없는 노드를 가리킴"
    raw = open(os.path.join(TILE_DIR, "14", "13970", "6344.json"), encoding="utf-8").read()
    assert "\n" not in raw and ", " not in raw and ": " not in raw, "한 줄 JSON 아님"


@check("제외: motorway·trunk_link·construction·area·foot=no·private·motorroad")
def _():
    present = {n[0] for t in TILES for n in t["n"]}
    for nid in (4001, 4301, 4401, 4501, 4502, 4503, 4601, 4602):
        assert nid not in present, nid
    assert not way_with([1001, 4001]), "motorway"
    assert not way_with([1005, 4201]), "access=private"
    assert not way_with([3001, 4701]), "motorroad=yes"
    assert way_with([1001, 4101]), "access=private + foot=yes 는 남아야 함"


@check("kind·flags 대응")
def _():
    exp = {
        (1001, 1002): (4, 0),       # primary
        (1001, 2001): (1, 0),       # footway
        (2002, 2101): (1, 0),       # footway=sidewalk
        (2101, 1003): (7, 1),       # 신호 횡단보도
        (1005, 3001): (2, 0),       # residential
        (3001, 3002): (6, 0),       # steps
        (4101, 5002): (3, 0),       # tertiary
        (4201, 4701): (5, 0),       # trunk
        (5001, 5002): (8, 2),       # 지하도
        (5101, 5102): (8, 12),      # 육교 + 엘리베이터
    }
    for ids, kf in exp.items():
        ws = way_with(list(ids))
        assert ws, ids
        assert {(k, f) for k, f, _ in ws} == {kf}, (ids, ws)


@check("classify_way 단위 규칙")
def _():
    no = [dict(bt._NO_SPECIAL)]
    cw = bt.classify_way
    assert cw({"highway": "cycleway"}, no) is None
    assert cw({"highway": "cycleway", "foot": "designated"}, no) == (1, 0)
    assert cw({"highway": "path", "access": "no", "foot": "designated"}, no) == (1, 0)
    assert cw({"highway": "residential", "access": "no"}, no) is None
    assert cw({"highway": "residential", "foot": "use_sidepath"}, no) is None
    assert cw({"highway": "motorway_link"}, no) is None
    assert cw({"highway": "proposed"}, no) is None
    assert cw({"highway": "footway", "footway": "crossing"}, no) == (7, 0)
    assert cw({"highway": "footway", "crossing": "no"}, no) == (1, 0)
    sig = [{"crossing": True, "signals": True, "elevator": False}]
    assert cw({"highway": "footway"}, sig) == (7, 1), "횡단보도 노드를 포함한 footway"
    assert cw({"highway": "residential"}, sig) == (2, 0), "차도는 횡단보도 노드가 있어도 kind 그대로"
    assert cw({"highway": "steps", "tunnel": "yes"}, no) == (6, 2)
    assert cw({"highway": "corridor", "level": "-1"}, no) == (8, 0)
    assert cw({"highway": "footway", "bridge": "yes"}, no) == (8, 4)
    assert cw({"highway": "primary", "bridge": "yes"}, no) == (4, 4)


@check("조각 경계: 경계 밖 노드 1개 중복, 좌표 같음")
def _():
    west_ids = {n[0]: n for n in WEST["n"]}
    east_ids = {n[0]: n for n in EAST["n"]}
    shared = set(west_ids) & set(east_ids)
    assert shared == {1003, 1004, 2002, 2003}, shared
    for nid in shared:
        assert west_ids[nid] == east_ids[nid]
    # 서쪽 조각의 primary 조각은 1004(경계 밖)에서 끝나고, 동쪽은 1003(경계 밖)에서 시작
    assert [4, 0, [1001, 1002, 1003, 1004]] in WEST["w"]
    assert [4, 0, [1003, 1004, 1005]] in EAST["w"]
    # 경계 밖 노드는 진짜로 경계 밖에 있음
    _s, west_edge_lon, _n, east_edge_lon = bt.tile_bounds_e6(13970, 6344)
    assert west_ids[1004][2] > east_edge_lon > west_ids[1003][2]
    # 경계를 넘는 선분이 없는 way(3001-3002 등)는 동쪽에만
    assert 3001 not in west_ids


@check("segment_tiles: 대각선으로 모서리를 지나는 긴 선분")
def _():
    # 조각 4개의 꼭짓점 근처를 지나는 선분 → 지나는 조각만
    s, w, n, e = bt.tile_bounds_e6(13970, 6344)
    a = (int(n) + 500, int(w) + 500)      # 북쪽 조각
    b = (int(s) - 500, int(e) + 2000)     # 남동 쪽 조각
    ts = set(bt.segment_tiles(a, b))
    assert (13970, 6343) in ts and (13971, 6345) in ts and (13970, 6344) in ts, ts


@check("pbf 읽기 코드(가짜 pyosmium으로 같은 픽스처) = XML 결과")
def _():
    # 실제 pyosmium 없이 read_pbf의 호출 방식(SimpleHandler·tags·nodes·location)을 흉내 내어 확인
    import types
    import xml.etree.ElementTree as ET
    root = ET.parse(FIXTURE).getroot()

    class Tag:
        def __init__(self, k, v):
            self.k, self.v = k, v

    class Tags:
        def __init__(self, d):
            self.d = d

        def __contains__(self, k):
            return k in self.d

        def get(self, k, default=None):
            return self.d.get(k, default)

        def __iter__(self):
            return iter([Tag(k, v) for k, v in self.d.items()])

    class Loc:
        def __init__(self, lat, lon):
            self.lat, self.lon = lat, lon

        def valid(self):
            return True

    def tags_of(el):
        return Tags({t.get("k"): t.get("v") for t in el.findall("tag")})

    pos = {int(n.get("id")): (float(n.get("lat")), float(n.get("lon"))) for n in root.findall("node")}

    class SimpleHandler:
        def apply_file(self, path, locations=False, idx=None):
            assert locations and idx == "flex_mem"
            for n in root.findall("node"):
                self.node(types.SimpleNamespace(id=int(n.get("id")), tags=tags_of(n)))
            for w in root.findall("way"):
                refs = [int(nd.get("ref")) for nd in w.findall("nd")]
                nodes = [types.SimpleNamespace(ref=r, location=Loc(*pos[r])) for r in refs]
                self.way(types.SimpleNamespace(id=int(w.get("id")), tags=tags_of(w), nodes=nodes))

    saved = sys.modules.get("osmium")
    sys.modules["osmium"] = types.SimpleNamespace(SimpleHandler=SimpleHandler)
    try:
        ts = bt.TileSet()
        bt.read_pbf("fake.osm.pbf", ts)
    finally:
        if saved is None:
            del sys.modules["osmium"]
        else:
            sys.modules["osmium"] = saved
    assert {k: (v["n"], v["w"]) for k, v in ts.tiles.items()} == \
        {k: (v["n"], v["w"]) for k, v in TS.tiles.items()}


def R(start_xy, end_xy):
    return rr.route(TILES, ll(*start_xy), ll(*end_xy))


@check("경로: primary보다 footway 우선 + 꺾는 점")
def _():
    r = R((-20, 0), (420, 0))
    assert r["path"] == [1001, 2001, 2002, 2003, 1005, -2], r["path"]   # -2: 동네길 위 20 m
    assert abs(r["cost"] - (560 + 20 * 1.1)) < 2, r["cost"]
    prim = sum(rr.haversine(*rr.Graph(TILES).pos[a], *rr.Graph(TILES).pos[b])
               for a, b in [(1001, 1002), (1002, 1003), (1003, 1004), (1004, 1005)]) * 1.6
    assert prim + 20 * 1.1 > r["cost"]
    turns = [(t["i"], t["type"], t["deg"]) for t in r["turns"]]
    assert [(i, ty) for i, ty, _ in turns] == [(1, "turn"), (3, "turn"), (4, "turn")], turns
    assert [d > 0 for _, _, d in turns] == [True, True, False], turns   # 오른쪽, 오른쪽, 왼쪽
    assert all(60 < abs(d) < 75 for _, _, d in turns), turns          # 약 67°


@check("경로: 신호 횡단보도 (고정 20 m 한 번만) + crossing 표시")
def _():
    r = R((200, 130), (200, -100))
    assert r["path"] == [2002, 2101, 1003, 2102, 2103], r["path"]
    assert abs(r["cost"] - (r["length"] + 20)) < 0.01, (r["cost"], r["length"])
    assert r["kinds"] == [1, 7, 7, 1]
    assert [(t["i"], t["type"]) for t in r["turns"]] == [(1, "crossing")], r["turns"]


@check("경로: 계단보다 조금 긴 경사로 + 다른 길 없는 계단은 steps 표시")
def _():
    r = R((590, 5), (600, -260))
    assert r["path"] == [-1, 3001, 3003, 3002, 3004, 3005, 3006], r["path"]
    assert 3001 in r["path"] and r["kinds"][1] == 1, "경사로"
    types = [(r["path"][t["i"]], t["type"]) for t in r["turns"]]
    assert (3004, "steps") in types, types
    assert types[0] == (3001, "turn") and (3003, "turn") in types, types
    assert abs(r["snap"]["start_m"] - 5) < 0.1


@check("경로: 같은 간선 위 출발·도착")
def _():
    r = R((120, 3), (180, -3))
    assert r["path"] == [-1, -2], r["path"]
    assert abs(r["cost"] - r["length"] * 1.6) < 1e-6 and abs(r["length"] - 60) < 0.5


@check("붙이기: motorway 위 점은 걷는 길에 붙고, 150 m 밖은 실패")
def _():
    g = rr.Graph(TILES)
    sn = g.snap(*ll(300, -50))
    assert sn is not None and 4001 not in sn[0], sn
    assert 39 < sn[2] < 41, sn            # 육교 남쪽 끝(300,-10)까지 40 m
    assert rr.route(TILES, ll(300, -400), ll(0, 0)) is None
    assert rr.route(TILES, ll(0, 0), ll(2000, 0)) is None
    assert rr.route([], ll(0, 0), ll(10, 0)) is None


@check("route_ref CLI · tiles_for 1조각 여유")
def _():
    keys = rr.tiles_for(*ll(0, 0), *ll(400, 0))
    assert len(keys) == 4 * 3 and (13969, 6343) in keys and (13972, 6345) in keys
    r = rr.route(rr.load_tiles_from_dir(TILE_DIR, keys), ll(-20, 0), ll(420, 0))
    r1 = rr.route(TILES, ll(-20, 0), ll(420, 0))
    assert r1["path"] == [1001, 2001, 2002, 2003, 1005, -2]
    # v2(줄인 조각)도 같은 길: 교차점·경계 노드는 그대로, 길이 차이는 1 m 안
    assert r["path"] == rr.route(RAW, ll(-20, 0), ll(420, 0))["path"]
    assert abs(r["length"] - r1["length"]) < 1.0, (r["length"], r1["length"])


# ---------------------------------------------------------------- 공통 시험 벡터

CASES = [
    ("footway_over_primary", (-20, 0), (420, 0)),
    ("signal_crossing", (200, 130), (200, -100)),
    ("ramp_over_steps", (590, 5), (600, -260)),
    ("same_edge", (120, 3), (180, -3)),
    ("isolated_footbridge_no_path", (300, -50), (0, 0)),  # 육교에 붙지만 연결 안 됨 → null
    ("too_far_from_way", (300, -400), (0, 0)),
]


def export_vectors():
    cases = []
    for name, s, e in CASES:
        start, end = ll(*s), ll(*e)
        start = [round(start[0], 7), round(start[1], 7)]
        end = [round(end[0], 7), round(end[1], 7)]
        r = rr.route(RAW, tuple(start), tuple(end))
        c = {"name": name, "start": start, "end": end}
        if r is None:
            c["expect"] = None
        else:
            c["expect"] = {
                "path": r["path"], "kinds": r["kinds"],
                "cost": round(r["cost"], 3), "length": round(r["length"], 3),
                "polyline": r["polyline"],
                "turns": [{"i": t["i"], "type": t["type"], "deg": t["deg"]} for t in r["turns"]],
            }
        cases.append(c)
    doc = {
        "about": "이쪽이에요 경로 계산 공통 시험 벡터 (tools/route_ref.py가 만듦). "
                 "tiles를 그대로 넣고 start→end 경로를 계산해 path·kinds·turns는 똑같이, "
                 "cost·length는 ±0.05 m 안으로 맞아야 함. expect=null 이면 경로 없음(직선 화살표). "
                 "가상 노드: 출발 -1, 도착 -2. 좌표 [lat, lon] 도. "
                 "tiles는 형식 v2 — 먼저 decode_tile 규칙(build_tiles.py)대로 풀어야 함(조각 안 노드 id는 음수).",
        "rules": {"factor": rr.FACTOR, "crossingFixedM": rr.CROSSING_FIXED, "snapMaxM": rr.SNAP_MAX_M,
                  "snapEndM": rr.SNAP_END_M, "turnDeg": rr.TURN_DEG, "earthRadiusM": rr.R},
        "tiles": RAW,
        "cases": cases,
    }
    with open(os.path.join(HERE, "vectors.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return doc


@check("vectors.json 내보내기 · 다시 읽어 같은 결과")
def _():
    doc = export_vectors()
    doc = json.load(open(os.path.join(HERE, "vectors.json"), encoding="utf-8"))
    for c in doc["cases"]:
        r = rr.route(doc["tiles"], tuple(c["start"]), tuple(c["end"]))
        if c["expect"] is None:
            assert r is None, c["name"]
            continue
        assert r["path"] == c["expect"]["path"], c["name"]
        assert abs(r["cost"] - c["expect"]["cost"]) < 0.05, c["name"]


shutil.rmtree(OUT, ignore_errors=True)
print("\n%d개 시험 모두 통과" % len(PASSED))
