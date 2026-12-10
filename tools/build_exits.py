#!/usr/bin/env python3
"""이쪽이에요 / This Way — 지하철 출구 목록(exits/kr.tsv) 만들기.

입력: OpenStreetMap .osm.pbf (pyosmium 필요) 또는 .osm XML (표준 라이브러리만, 시험용)
출력: <out>/exits/kr.tsv — 앱 assets/exits.tsv 와 같은 형식
  # 주석 줄(출처·저작권·개수·형식)
  역 이름<TAB>출구 번호<TAB>위도<TAB>경도      (위도·경도 소수 6자리)
  정렬: 역 이름 → 출구 번호(숫자 먼저, 같은 숫자면 뒤 글자: 1, 1-1, 2, 3A, 10 …)

규칙:
  - 출구: railway=subway_entrance 또는 railway=train_station_entrance 노드 중 ref(출구 번호)가 있는 것.
    ref 는 앞뒤 공백만 떼고 그대로(「1-1」「3A」 그대로). 비면 건너뜀.
  - 역: railway=station 또는 public_transport=station 이고
        (station=subway 또는 subway=yes 또는 railway=station) 이며 name 이 있는 노드·way(중심점).
  - 출구마다 250 m 안 가장 가까운 역의 name. subway_entrance 는 지하철 표시
    (station=subway·subway=yes) 역을 먼저 찾고, 없으면 다른 역. 250 m 안에 역이 없으면 건너뜀.
  - 이름: 끝의 「역」을 떼고 다시 붙임 → 「강남」「강남역」 모두 「강남역」.
  - 같은 역+출구 번호는 처음 것만.

사용:
  python3 tools/build_exits.py south-korea-latest.osm.pbf --out site --source "Geofabrik ... (downloaded 2026-12-03)"
  python3 tools/build_exits.py tests/fixture_exits.osm --out /tmp/e
"""
import argparse
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

RADIUS_M = 250.0
R = 6371008.8
ENTRANCE = ("subway_entrance", "train_station_entrance")
LICENSE = "지도 © OpenStreetMap 기여자 (ODbL)"
GRID = 0.005  # 도 단위 격자(약 550 m × 440 m) — 250 m 찾기는 주변 3×3 칸이면 충분

# ---------------------------------------------------------------- 태그 판정


def is_station(tags):
    """역이면 (지하철 표시 여부) 아니면 None."""
    rw = tags.get("railway")
    if rw != "station" and tags.get("public_transport") != "station":
        return None
    subway = tags.get("station") == "subway" or tags.get("subway") == "yes"
    if not (subway or rw == "station"):
        return None
    if not (tags.get("name") or "").strip():
        return None
    return subway


def entrance_ref(tags):
    """출구면 (ref, subway_entrance 인지) 아니면 None."""
    rw = tags.get("railway")
    if rw not in ENTRANCE:
        return None
    ref = (tags.get("ref") or "").strip()
    if not ref:
        return None
    return ref, rw == "subway_entrance"


def station_name(name):
    n = name.strip()
    while n.endswith("역"):
        n = n[:-1].rstrip()
    return n + "역" if n else ""


def dist_m(la1, lo1, la2, lo2):
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))


def ref_key(ref):
    m = re.match(r"\s*(\d+)(.*)$", ref)
    if m:
        return (0, int(m.group(1)), m.group(2))
    return (1, 0, ref)


# ---------------------------------------------------------------- 모으기 (pbf·XML 공용)


class Collector:
    def __init__(self):
        self.stations = []       # (lat, lon, name, subway)
        self.entrances = []      # (lat, lon, ref, subway_entrance) — 읽은 순서
        self.way_stations = []   # (name, subway, [node ids]) — 중심점은 노드 위치를 받은 뒤
        self.need = set()        # way 역의 노드 id
        self.loc = {}            # id -> (lat, lon)  (need 에 든 것만)

    def node(self, nid, lat, lon, tags):
        if not tags:
            return
        e = entrance_ref(tags)
        if e:
            self.entrances.append((lat, lon, e[0], e[1]))
        s = is_station(tags)
        if s is not None:
            self.stations.append((lat, lon, tags["name"], s))

    def way(self, tags, refs):
        s = is_station(tags)
        if s is not None and refs:
            self.way_stations.append((tags["name"], s, list(refs)))
            self.need.update(refs)

    def finish_ways(self):
        for name, subway, refs in self.way_stations:
            pts = [self.loc[r] for r in dict.fromkeys(refs) if r in self.loc]
            if not pts:
                continue
            lat = sum(p[0] for p in pts) / len(pts)
            lon = sum(p[1] for p in pts) / len(pts)
            self.stations.append((lat, lon, name, subway))
        self.way_stations = []


def read_osm_xml(path):
    c = Collector()
    allloc = {}
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == "node":
            nid = int(el.get("id"))
            lat, lon = float(el.get("lat")), float(el.get("lon"))
            allloc[nid] = (lat, lon)
            c.node(nid, lat, lon, {t.get("k"): t.get("v") for t in el.findall("tag")})
            el.clear()
        elif el.tag == "way":
            c.way({t.get("k"): t.get("v") for t in el.findall("tag")},
                  [int(nd.get("ref")) for nd in el.findall("nd")])
            el.clear()
    c.loc = {k: v for k, v in allloc.items() if k in c.need}
    c.finish_ways()
    return c


def read_pbf(path):
    """2번 읽기: 1) 역·출구 노드, 역 way 의 노드 id  2) 그 노드 위치만. 메모리는 역·출구 수만큼."""
    import osmium  # pip install osmium

    c = Collector()

    class Pass1(osmium.SimpleHandler):
        def node(self, n):
            if "railway" in n.tags or "public_transport" in n.tags:
                if n.location.valid():
                    c.node(n.id, n.location.lat, n.location.lon, {t.k: t.v for t in n.tags})

        def way(self, w):
            if "railway" in w.tags or "public_transport" in w.tags:
                c.way({t.k: t.v for t in w.tags}, [nr.ref for nr in w.nodes])

    Pass1().apply_file(path)

    if c.need:
        class Pass2(osmium.SimpleHandler):
            def node(self, n):
                if n.id in c.need and n.location.valid():
                    c.loc[n.id] = (n.location.lat, n.location.lon)

        Pass2().apply_file(path)
    c.finish_ways()
    return c


# ---------------------------------------------------------------- 짝 짓기·쓰기


def _grid(stations):
    g = {}
    for s in stations:
        g.setdefault((int(math.floor(s[0] / GRID)), int(math.floor(s[1] / GRID))), []).append(s)
    return g


def _nearest(g, lat, lon, want_subway):
    gy, gx = int(math.floor(lat / GRID)), int(math.floor(lon / GRID))
    best = None
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            for s in g.get((gy + dy, gx + dx), ()):
                if want_subway and not s[3]:
                    continue
                d = dist_m(lat, lon, s[0], s[1])
                if d <= RADIUS_M and (best is None or d < best[0]):
                    best = (d, s)
    return best[1] if best else None


def match(c):
    """[(역 이름, 출구 번호, lat, lon)] 정렬·중복 제거, 통계."""
    g = _grid(c.stations)
    rows, seen = [], set()
    stats = {"stations": len(c.stations), "entrances": len(c.entrances), "no_station": 0, "dup": 0}
    for lat, lon, ref, subway_ent in c.entrances:
        s = (_nearest(g, lat, lon, True) if subway_ent else None) or _nearest(g, lat, lon, False)
        if s is None:
            stats["no_station"] += 1
            continue
        name = station_name(s[2])
        if not name:
            stats["no_station"] += 1
            continue
        key = (name, ref)
        if key in seen:
            stats["dup"] += 1
            continue
        seen.add(key)
        rows.append((name, ref, lat, lon))
    rows.sort(key=lambda r: (r[0], ref_key(r[1])))
    stats["rows"] = len(rows)
    return rows, stats


def format_tsv(rows, source):
    out = [
        "# 이쪽이에요 지하철 출구 목록 — OpenStreetMap railway=subway_entrance(ref=출구 번호)와 250 m 안 가장 가까운 역 이름.",
        "# 출처: %s" % source,
        "# %s" % LICENSE,
        "# 출구 %d개" % len(rows),
        "# 형식: 역 이름<TAB>출구 번호<TAB>위도<TAB>경도",
    ]
    for name, ref, lat, lon in rows:
        out.append("%s\t%s\t%.6f\t%.6f" % (name, ref.replace("\t", " "), lat, lon))
    return "\n".join(out) + "\n"


def build(path, out_dir, source=None):
    c = read_pbf(path) if path.endswith(".pbf") else read_osm_xml(path)
    rows, stats = match(c)
    d = os.path.join(out_dir, "exits")
    os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, "kr.tsv")
    with open(fn, "w", encoding="utf-8", newline="\n") as f:
        f.write(format_tsv(rows, source or os.path.basename(path)))
    stats["bytes"] = os.path.getsize(fn)
    return rows, stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", help=".osm.pbf (pyosmium) 또는 .osm XML")
    ap.add_argument("--out", required=True, help="출력 폴더 (그 아래 exits/kr.tsv 생성)")
    ap.add_argument("--source", help="주석의 출처 글 (기본: 파일 이름)")
    a = ap.parse_args(argv)
    rows, st = build(a.input, a.out, a.source)
    print("stations %d, entrances %d, rows %d, no station within %dm %d, duplicates %d, bytes %d" % (
        st["stations"], st["entrances"], st["rows"], RADIUS_M, st["no_station"], st["dup"], st["bytes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
