#!/usr/bin/env python3
"""이쪽이에요 / This Way — 관광객 장소 층 osm/pois (OSM 자료만, HS 12-15 12:09 「몽땅 다 넣고」).

왜 따로 만드나: 보통 지도(protomaps v4 base/)는 z14 까지라 편의점·ATM·환전소(그 층의 min_zoom 15~16)가 거의 빠지고,
opening_hours·brand·operator 같은 태그도 담지 않는다. 앱의 「가까운 ATM·편의점·환전소」와 「영업시간」은 이 층을 쓴다.

출력 <out>/osm/pois/
  13/{x}/{y}.json  가까운 곳 찾기용 조각(z13, 서울 약 4.9 × 3.9 km)
     {"v":1,"z":13,"x":..,"y":..,"attr":"…","p":[[kind, 위도E6, 경도E6, 이름, 영어 이름, 영업시간, flags], …]}
     kind: "atm"(amenity=atm, 또는 amenity=bank + atm=yes) · "conv"(shop=convenience) · "fx"(amenity=bureau_de_change)
           · "sight"(tourism=attraction|museum|gallery, historic=castle|palace|monument|memorial 중 이름 있는 것)
     flags: 1 = 글로벌(외국 카드) ATM 힌트(name·brand·operator·network·atm:network·description 등에 global·글로벌·foreign·외국·international)
            2 = 은행 안 ATM(amenity=bank + atm=yes)
  tour.json        전국 관광지 찾기용(이름 있는 sight 만)
     {"v":1,"made":..,"attr":..,"p":[[kind, 위도E6, 경도E6, 이름, en, ja, zh-Hans, zh-Hant, 영업시간, 종류(tourism/historic 값)], …]}
  meta.json        개수
빈 칸은 "" (영업시간 없음 = ""). 이름 없는 ATM·편의점·환전소도 넣음(이름 "").
위치: 노드는 그대로, way 는 노드 평균, multipolygon relation 은 outer way 노드 평균.

사용:
  python3 tools/build_osm_pois.py /tmp/osm/kr.osm.pbf --out site
  python3 tools/build_osm_pois.py tests/fixture_pois.osm --out /tmp/p
"""
import argparse
import datetime
import json
import math
import os
import sys
import xml.etree.ElementTree as ET

Z = 13
ATTR = "© OpenStreetMap 기여자 (ODbL)"
SIGHT_TOURISM = ("attraction", "museum", "gallery")
SIGHT_HISTORIC = ("castle", "palace", "monument", "memorial")
GLOBAL_WORDS = ("global", "글로벌", "foreign", "외국", "international", "해외")
GLOBAL_KEYS = ("name", "name:en", "name:ko", "brand", "brand:en", "operator", "operator:en", "network",
               "atm:network", "atm:operator", "description", "description:en", "note")


def classify(tags):
    """(kind, flags) 또는 None."""
    am = tags.get("amenity")
    if am == "atm" or (am == "bank" and tags.get("atm") == "yes"):
        flags = 2 if am == "bank" else 0
        if is_global(tags):
            flags |= 1
        return "atm", flags
    if tags.get("shop") == "convenience":
        return "conv", 0
    if am == "bureau_de_change":
        return "fx", 0
    name = (tags.get("name") or "").strip()
    if name and (tags.get("tourism") in SIGHT_TOURISM or tags.get("historic") in SIGHT_HISTORIC):
        return "sight", 0
    return None


def is_global(tags):
    for k in GLOBAL_KEYS:
        v = (tags.get(k) or "").lower()
        if v and any(w in v for w in GLOBAL_WORDS):
            return True
    return False


def sight_type(tags):
    t = tags.get("tourism")
    return t if t in SIGHT_TOURISM else (tags.get("historic") or "")


def tile_of(lat, lon, z=Z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    la = math.radians(lat)
    y = int((1.0 - math.log(math.tan(la) + 1.0 / math.cos(la)) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


class Collector:
    def __init__(self):
        self.items = []          # (kind, flags, lat, lon, tags)
        self.ways = []           # (kind, flags, tags, [node ids])
        self.rels = []           # (kind, flags, tags, [way ids])
        self.need_ways = set()   # relation outer way ids
        self.way_nodes = {}      # way id -> [node ids] (need_ways 만)
        self.need = set()        # 위치가 필요한 노드 id
        self.loc = {}

    def node(self, lat, lon, tags):
        c = classify(tags)
        if c:
            self.items.append((c[0], c[1], lat, lon, tags))

    def way(self, wid, tags, refs):
        if wid in self.need_ways:
            self.way_nodes[wid] = list(refs)
            self.need.update(refs)
        c = classify(tags) if tags else None
        if c and refs:
            self.ways.append((c[0], c[1], tags, list(refs)))
            self.need.update(refs)

    def relation(self, tags, members):
        if tags.get("type") not in ("multipolygon", None):
            return
        c = classify(tags)
        if not c:
            return
        outer = [ref for typ, ref, role in members if typ == "w" and role in ("outer", "")]
        if outer:
            self.rels.append((c[0], c[1], tags, outer))
            self.need_ways.update(outer)

    def finish(self):
        def centre(ids):
            pts = [self.loc[i] for i in dict.fromkeys(ids) if i in self.loc]
            if not pts:
                return None
            return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        for kind, flags, tags, refs in self.ways:
            c = centre(refs)
            if c:
                self.items.append((kind, flags, c[0], c[1], tags))
        for kind, flags, tags, wids in self.rels:
            ids = [n for w in wids for n in self.way_nodes.get(w, ())]
            c = centre(ids)
            if c:
                self.items.append((kind, flags, c[0], c[1], tags))
        self.ways, self.rels = [], []


def read_osm_xml(path):
    c = Collector()
    nodes, ways, rels = [], [], []
    for _, el in ET.iterparse(path, events=("end",)):
        tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
        if el.tag == "node":
            nodes.append((int(el.get("id")), float(el.get("lat")), float(el.get("lon")), tags))
        elif el.tag == "way":
            ways.append((int(el.get("id")), tags, [int(nd.get("ref")) for nd in el.findall("nd")]))
        elif el.tag == "relation":
            rels.append((tags, [(m.get("type")[0], int(m.get("ref")), m.get("role") or "") for m in el.findall("member")]))
        if el.tag in ("node", "way", "relation"):
            el.clear()
    for t, m in rels:
        c.relation(t, m)
    for wid, t, refs in ways:
        c.way(wid, t, refs)
    for nid, lat, lon, t in nodes:
        if t:
            c.node(lat, lon, t)
        if nid in c.need:
            c.loc[nid] = (lat, lon)
    c.finish()
    return c


def read_pbf(path):
    """3번 읽기: 1) relation(관광지 multipolygon 의 outer way id)  2) way(장소 way·outer way 의 노드 id) + 장소 노드  3) 노드 위치."""
    import osmium  # pip install osmium

    c = Collector()

    class P1(osmium.SimpleHandler):
        def relation(self, r):
            if "tourism" in r.tags or "historic" in r.tags or "amenity" in r.tags or "shop" in r.tags:
                c.relation({t.k: t.v for t in r.tags}, [(m.type, m.ref, m.role) for m in r.members])

    class P2(osmium.SimpleHandler):
        def node(self, n):
            if n.tags and n.location.valid() and ("amenity" in n.tags or "shop" in n.tags or "tourism" in n.tags or "historic" in n.tags):
                c.node(n.location.lat, n.location.lon, {t.k: t.v for t in n.tags})

        def way(self, w):
            interesting = "amenity" in w.tags or "shop" in w.tags or "tourism" in w.tags or "historic" in w.tags
            if interesting or w.id in c.need_ways:
                c.way(w.id, {t.k: t.v for t in w.tags} if interesting else {}, [nr.ref for nr in w.nodes])

    class P3(osmium.SimpleHandler):
        def node(self, n):
            if n.id in c.need and n.location.valid():
                c.loc[n.id] = (n.location.lat, n.location.lon)

    P1().apply_file(path)
    P2().apply_file(path)
    if c.need:
        P3().apply_file(path)
    c.finish()
    return c


def e6(v):
    return int(math.floor(v * 1e6 + 0.5))


def build(c, out, made):
    tiles = {}
    tour = []
    seen = set()
    counts = {"atm": 0, "conv": 0, "fx": 0, "sight": 0, "atm_global": 0}
    for kind, flags, lat, lon, t in c.items:
        key = (kind, e6(lat) // 20, e6(lon) // 20, t.get("name", ""))   # 같은 것 두 번(노드+건물) 막기: 약 2 m 안 같은 이름
        if key in seen:
            continue
        seen.add(key)
        name = (t.get("name") or "").strip()
        en = (t.get("name:en") or "").strip()
        hours = (t.get("opening_hours") or "").strip()
        tiles.setdefault(tile_of(lat, lon), []).append([kind, e6(lat), e6(lon), name, en, hours, flags])
        counts[kind] += 1
        if kind == "atm" and flags & 1:
            counts["atm_global"] += 1
        if kind == "sight":
            tour.append([kind, e6(lat), e6(lon), name, en, (t.get("name:ja") or "").strip(),
                         (t.get("name:zh-Hans") or t.get("name:zh") or "").strip(),
                         (t.get("name:zh-Hant") or "").strip(), hours, sight_type(t)])
    base = os.path.join(out, "osm", "pois")
    for (x, y), rows in tiles.items():
        d = os.path.join(base, str(Z), str(x))
        os.makedirs(d, exist_ok=True)
        rows.sort(key=lambda r: (r[0], r[1], r[2], r[3]))
        with open(os.path.join(d, "%d.json" % y), "w", encoding="utf-8") as fh:
            json.dump({"v": 1, "z": Z, "x": x, "y": y, "attr": ATTR, "p": rows}, fh, ensure_ascii=False, separators=(",", ":"))
    os.makedirs(base, exist_ok=True)
    tour.sort(key=lambda r: (r[3], r[1], r[2]))
    with open(os.path.join(base, "tour.json"), "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "made": made, "attr": ATTR, "p": tour}, fh, ensure_ascii=False, separators=(",", ":"))
    meta = {"v": 1, "made": made, "attr": ATTR, "z": Z, "tiles": len(tiles), "counts": counts, "tour": len(tour)}
    with open(os.path.join(base, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, separators=(",", ":"))
    return meta


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("osm", help=".osm.pbf (pyosmium) 또는 .osm XML")
    ap.add_argument("--out", required=True)
    ap.add_argument("--made")
    a = ap.parse_args(argv)
    c = read_pbf(a.osm) if a.osm.endswith(".pbf") else read_osm_xml(a.osm)
    meta = build(c, a.out, a.made or datetime.date.today().isoformat())
    print("osm pois:", json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
