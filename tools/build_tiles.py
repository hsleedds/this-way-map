#!/usr/bin/env python3
"""이쪽이에요 / This Way — 걷는 길 지도 조각(형식 v1) 만들기.

입력: OpenStreetMap .osm.pbf (pyosmium 필요) 또는 .osm XML (표준 라이브러리만, 시험용)
출력: <out>/tiles/14/{x}/{y}.json (한 줄 JSON) + <out>/tiles/meta.json

조각 형식 v1 (SPEC ★★★★★ A):
  {"v":1,"z":14,"x":X,"y":Y,"n":[[id,latE6,lonE6],...],"w":[[kind,flags,[nodeId,...]],...]}
  - way가 조각 경계를 넘으면 걸친 모든 조각에 들어가고, 경계 밖 노드 1개를 더 넣어
    이웃 조각과 노드 id(OSM id)로 이어진다.

kind: 1 보행 전용 · 2 동네길 · 3 tertiary · 4 secondary/primary · 5 trunk · 6 계단
      · 7 횡단보도 · 8 지하도·육교 연결
flags: 1 신호등 횡단보도 · 2 터널·지하 · 4 다리·육교 · 8 엘리베이터

사용:
  python3 tools/build_tiles.py south-korea-latest.osm.pbf --out site
  python3 tools/build_tiles.py tests/fixture_seoul.osm --out /tmp/t
  python3 tools/build_tiles.py kr.osm.pbf --out site --bbox 126.9,37.5,127.1,37.6
"""
import argparse
import datetime
import json
import math
import os
import sys
import xml.etree.ElementTree as ET

Z = 14
FORMAT_VERSION = 1
ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"

# ---------------------------------------------------------------- 분류 규칙

KIND_BY_HIGHWAY = {
    "footway": 1, "pedestrian": 1, "path": 1, "living_street": 1,
    "residential": 2, "service": 2, "unclassified": 2, "track": 2, "road": 2,
    "tertiary": 3, "tertiary_link": 3,
    "secondary": 4, "secondary_link": 4, "primary": 4, "primary_link": 4,
    "trunk": 5,
    "steps": 6,
    "corridor": 8,   # 지하상가·역 지하 통로
    "elevator": 8,   # way로 그린 엘리베이터 (드묾)
}
# 걷기 허용이 태그로 확인될 때만 넣는 것
FOOT_ONLY_IF_ALLOWED = {"cycleway": 1, "bridleway": 1}
FOOT_OK = {"yes", "designated", "permissive"}
PEDESTRIAN_KINDS = {1}          # 횡단보도·지하도·육교로 바뀔 수 있는 kind
SIGNAL_CROSSING_REFS = {"pelican", "toucan", "puffin", "pegasus", "traffic_signals"}

F_SIGNAL, F_TUNNEL, F_BRIDGE, F_ELEVATOR = 1, 2, 4, 8


def _layer(tags):
    try:
        return int(float(tags.get("layer", "0").split(";")[0]))
    except ValueError:
        return 0


def classify_way(tags, node_info):
    """(kind, flags) 또는 None(제외).

    tags: dict, node_info: 이 way 노드들의 특수 태그 dict 목록
          (각각 {"crossing":bool, "signals":bool, "elevator":bool}).
    """
    hw = tags.get("highway")
    if hw is None:
        return None
    foot = tags.get("foot")
    access = tags.get("access")
    # --- 제외
    if tags.get("area") == "yes":
        return None
    if foot in ("no", "private", "use_sidepath"):
        return None
    if access in ("private", "no") and foot not in FOOT_OK:
        return None
    if tags.get("motorroad") == "yes":      # 자동차전용도로: 보행 금지
        return None
    if hw in KIND_BY_HIGHWAY:
        kind = KIND_BY_HIGHWAY[hw]
    elif hw in FOOT_ONLY_IF_ALLOWED and foot in FOOT_OK:
        kind = FOOT_ONLY_IF_ALLOWED[hw]
    else:
        # motorway(+link)·trunk_link·construction·proposed·platform 등 나머지는 모두 제외
        return None

    tunnel = tags.get("tunnel")
    bridge = tags.get("bridge")
    flags = 0
    if (tunnel not in (None, "no")) or tags.get("location") == "underground" or _layer(tags) < 0:
        flags |= F_TUNNEL
    if bridge not in (None, "no"):
        flags |= F_BRIDGE
    if hw == "elevator" or any(n["elevator"] for n in node_info):
        flags |= F_ELEVATOR

    if kind in PEDESTRIAN_KINDS:
        is_crossing = (tags.get("footway") == "crossing" or tags.get("cycleway") == "crossing"
                       or tags.get("path") == "crossing"
                       or tags.get("crossing") not in (None, "no")
                       or any(n["crossing"] for n in node_info))
        if is_crossing and not (flags & (F_TUNNEL | F_BRIDGE)):
            kind = 7
            if (tags.get("crossing") == "traffic_signals"
                    or tags.get("crossing:signals") == "yes"
                    or tags.get("crossing_ref") in SIGNAL_CROSSING_REFS
                    or any(n["signals"] for n in node_info)):
                flags |= F_SIGNAL
        elif flags & (F_TUNNEL | F_BRIDGE):
            kind = 8
    return kind, flags


def node_special(tags):
    """횡단보도·신호·엘리베이터 노드면 dict, 아니면 None."""
    hw = tags.get("highway")
    crossing = hw == "crossing" or tags.get("railway") == "crossing"
    signals = crossing and (tags.get("crossing") == "traffic_signals"
                            or tags.get("crossing:signals") == "yes"
                            or tags.get("crossing_ref") in SIGNAL_CROSSING_REFS)
    elevator = hw == "elevator"
    if crossing or elevator:
        return {"crossing": crossing, "signals": signals, "elevator": elevator}
    return None


_NO_SPECIAL = {"crossing": False, "signals": False, "elevator": False}

# ---------------------------------------------------------------- 조각 계산


def e6(v):
    return int(round(v * 1e6))


def tile_xy_f(lat_e6, lon_e6, z=Z):
    """웹 메르카토르 조각 좌표(실수)."""
    n = 1 << z
    lat = lat_e6 / 1e6
    lon = lon_e6 / 1e6
    x = (lon + 180.0) / 360.0 * n
    r = math.radians(lat)
    y = (1.0 - math.log(math.tan(r) + 1.0 / math.cos(r)) / math.pi) / 2.0 * n
    return x, y


def tile_of(lat_e6, lon_e6, z=Z):
    x, y = tile_xy_f(lat_e6, lon_e6, z)
    return int(math.floor(x)), int(math.floor(y))


def tile_bounds_e6(x, y, z=Z):
    """(south, west, north, east) in E6 (실수)."""
    n = 1 << z
    west = x / n * 360.0 - 180.0
    east = (x + 1) / n * 360.0 - 180.0
    north = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return south * 1e6, west * 1e6, north * 1e6, east * 1e6


def _seg_hits_rect(x0, y0, x1, y1, rx0, ry0, rx1, ry1):
    """선분이 닫힌 사각형과 만나는지 (Liang–Barsky)."""
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - rx0), (dx, rx1 - x0), (-dy, y0 - ry0), (dy, ry1 - y0)):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                t0 = max(t0, t)
            else:
                if t < t0:
                    return False
                t1 = min(t1, t)
    return t0 <= t1


def segment_tiles(a, b, z=Z):
    """선분 a-b(각각 (latE6, lonE6))가 지나는 z 조각들 (조각 좌표계에서 판정)."""
    ax, ay = tile_xy_f(a[0], a[1], z)
    bx, by = tile_xy_f(b[0], b[1], z)
    ta = (int(math.floor(ax)), int(math.floor(ay)))
    tb = (int(math.floor(bx)), int(math.floor(by)))
    if ta == tb:
        return [ta]
    out = []
    for tx in range(min(ta[0], tb[0]), max(ta[0], tb[0]) + 1):
        for ty in range(min(ta[1], tb[1]), max(ta[1], tb[1]) + 1):
            if (tx, ty) in (ta, tb) or _seg_hits_rect(ax, ay, bx, by, tx, ty, tx + 1, ty + 1):
                out.append((tx, ty))
    return out


class TileSet:
    """조각별 노드·way 모음."""

    def __init__(self, bbox_e6=None):
        self.tiles = {}       # (x,y) -> {"n": {id:(lat,lon)}, "w": [...]}
        self.bbox = bbox_e6   # (minlat, minlon, maxlat, maxlon) or None
        self.stats = {"ways_in": 0, "ways_kept": 0, "pieces": 0}

    def _tile(self, key):
        t = self.tiles.get(key)
        if t is None:
            t = self.tiles[key] = {"n": {}, "w": []}
        return t

    def add_way(self, kind, flags, nodes):
        """nodes: [(id, latE6, lonE6), ...] (이미 위치가 있는 노드만)."""
        # 연속 중복 노드 제거
        clean = []
        for nd in nodes:
            if not clean or clean[-1][0] != nd[0]:
                clean.append(nd)
        if len(clean) < 2:
            return
        if self.bbox is not None:
            mnla, mnlo, mxla, mxlo = self.bbox
            if not any(mnla <= la <= mxla and mnlo <= lo <= mxlo for _, la, lo in clean):
                return
        self.stats["ways_kept"] += 1
        # 선분마다 걸친 조각
        seg_tiles = [segment_tiles(clean[i][1:], clean[i + 1][1:]) for i in range(len(clean) - 1)]
        touched = {}
        for i, ts in enumerate(seg_tiles):
            for t in ts:
                touched.setdefault(t, []).append(i)
        for key, segs in touched.items():
            # 연속된 선분 묶음 → 조각 하나에 way 조각 하나 (끝 노드 = 경계 밖 노드 1개 포함)
            runs = []
            start = prev = segs[0]
            for s in segs[1:]:
                if s == prev + 1:
                    prev = s
                    continue
                runs.append((start, prev))
                start = prev = s
            runs.append((start, prev))
            tile = self._tile(key)
            for s0, s1 in runs:
                piece = clean[s0:s1 + 2]
                for nid, la, lo in piece:
                    tile["n"][nid] = (la, lo)
                tile["w"].append([kind, flags, [p[0] for p in piece]])
                self.stats["pieces"] += 1

    def write(self, out_dir, source, z=Z):
        root = os.path.join(out_dir, "tiles")
        total = 0
        for (x, y), t in sorted(self.tiles.items()):
            doc = {
                "v": FORMAT_VERSION, "z": z, "x": x, "y": y,
                "n": [[nid, la, lo] for nid, (la, lo) in sorted(t["n"].items())],
                "w": t["w"],
            }
            d = os.path.join(root, str(z), str(x))
            os.makedirs(d, exist_ok=True)
            data = json.dumps(doc, separators=(",", ":"))
            with open(os.path.join(d, "%d.json" % y), "w", encoding="utf-8") as f:
                f.write(data)
            total += len(data)
        meta = {
            "v": FORMAT_VERSION,
            "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"),
            "source": source,
            "attribution": ATTRIBUTION,
            "tileCount": len(self.tiles),
            "z": z,
            "bytes": total,
        }
        os.makedirs(root, exist_ok=True)
        with open(os.path.join(root, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
        return meta


# ---------------------------------------------------------------- 읽기: XML (시험용)


def read_osm_xml(path, tileset):
    nodes = {}      # id -> (latE6, lonE6)
    special = {}    # id -> dict
    ways = []
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == "node":
            nid = int(el.get("id"))
            nodes[nid] = (e6(float(el.get("lat"))), e6(float(el.get("lon"))))
            tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
            sp = node_special(tags) if tags else None
            if sp:
                special[nid] = sp
            el.clear()
        elif el.tag == "way":
            tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
            refs = [int(nd.get("ref")) for nd in el.findall("nd")]
            if "highway" in tags:
                ways.append((tags, refs))
            el.clear()
    for tags, refs in ways:
        _feed_way(tileset, tags, [(r, *nodes[r]) for r in refs if r in nodes], special)


def _feed_way(tileset, tags, nodes, special):
    tileset.stats["ways_in"] += 1
    info = [special.get(n[0], _NO_SPECIAL) for n in nodes]
    c = classify_way(tags, info)
    if c is None:
        return
    tileset.add_way(c[0], c[1], nodes)


# ---------------------------------------------------------------- 읽기: PBF (pyosmium)


def read_pbf(path, tileset):
    import osmium  # pip install osmium

    special = {}

    class Handler(osmium.SimpleHandler):
        def node(self, n):
            # 정렬된 pbf에서는 노드가 way보다 먼저 온다
            if "highway" in n.tags or "railway" in n.tags:
                tags = {"highway": n.tags.get("highway"), "railway": n.tags.get("railway"),
                        "crossing": n.tags.get("crossing"),
                        "crossing:signals": n.tags.get("crossing:signals"),
                        "crossing_ref": n.tags.get("crossing_ref")}
                sp = node_special(tags)
                if sp:
                    special[n.id] = sp

        def way(self, w):
            if "highway" not in w.tags:
                return
            tags = {t.k: t.v for t in w.tags}
            nodes = []
            for nr in w.nodes:
                loc = nr.location
                if loc.valid():
                    nodes.append((nr.ref, e6(loc.lat), e6(loc.lon)))
            _feed_way(tileset, tags, nodes, special)

    Handler().apply_file(path, locations=True, idx="flex_mem")


# ---------------------------------------------------------------- 실행


def build(path, out_dir, source=None, bbox=None):
    bbox_e6 = None
    if bbox:
        mnlo, mnla, mxlo, mxla = [float(v) for v in bbox.split(",")]
        bbox_e6 = (e6(mnla), e6(mnlo), e6(mxla), e6(mxlo))
    ts = TileSet(bbox_e6)
    if path.endswith(".pbf"):
        read_pbf(path, ts)
    else:
        read_osm_xml(path, ts)
    meta = ts.write(out_dir, source or os.path.basename(path))
    return ts, meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help=".osm.pbf (pyosmium) 또는 .osm XML")
    ap.add_argument("--out", required=True, help="출력 폴더 (그 아래 tiles/ 생성)")
    ap.add_argument("--source", help="meta.json의 source 글 (기본: 파일 이름)")
    ap.add_argument("--bbox", help="minlon,minlat,maxlon,maxlat — 이 안에 노드가 있는 way만 (시험용)")
    a = ap.parse_args(argv)
    ts, meta = build(a.input, a.out, a.source, a.bbox)
    print("ways read %d, kept %d, pieces %d, tiles %d, bytes %d" % (
        ts.stats["ways_in"], ts.stats["ways_kept"], ts.stats["pieces"], meta["tileCount"], meta["bytes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
