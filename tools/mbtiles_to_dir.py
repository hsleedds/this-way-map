#!/usr/bin/env python3
"""보통 지도(base) — Planetiler(protomaps basemap) .mbtiles → base/{z}/{x}/{y}.mvt 폴더 + base/meta.json

- mbtiles 의 tile_row 는 TMS(아래에서 위로) → y = 2^z - 1 - tile_row 로 뒤집음.
- tile_data 가 gzip(1f 8b)이면 풀어서 날 MVT protobuf 로 씀(Pages 는 .mvt 에 Content-Encoding 을 안 붙임).
- 빈 조각(길이 0)은 쓰지 않음.
- --maxzoom 보다 큰 줌은 건너뜀(z15 를 빼고 z14 까지만 올릴 때).

meta.json: {"v":1,"schema":"protomaps-v4","minzoom","maxzoom","made","bounds":[w,s,e,n],"tiles","bytes","attr"}
"""
import argparse
import datetime
import gzip
import json
import os
import sqlite3
import sys

ATTR = "© OpenStreetMap 기여자 (ODbL)"


def read_meta(db):
    try:
        return {k: v for k, v in db.execute("SELECT name, value FROM metadata")}
    except sqlite3.Error:
        return {}


def extract(mbtiles, out, maxzoom=None, made=None, schema="protomaps-v4"):
    """mbtiles → out/{z}/{x}/{y}.mvt, out/meta.json. 돌려줌: meta dict."""
    db = sqlite3.connect(f"file:{mbtiles}?mode=ro", uri=True)
    md = read_meta(db)
    os.makedirs(out, exist_ok=True)
    count = 0
    total = 0
    zmin, zmax = None, None
    made_dirs = set()
    q = "SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles"
    args = ()
    if maxzoom is not None:
        q += " WHERE zoom_level <= ?"
        args = (int(maxzoom),)
    for z, x, row, data in db.execute(q, args):
        if data is None:
            continue
        data = bytes(data)
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        if not data:
            continue
        y = (1 << z) - 1 - row
        d = os.path.join(out, str(z), str(x))
        if d not in made_dirs:
            os.makedirs(d, exist_ok=True)
            made_dirs.add(d)
        with open(os.path.join(d, f"{y}.mvt"), "wb") as f:
            f.write(data)
        count += 1
        total += len(data)
        zmin = z if zmin is None else min(zmin, z)
        zmax = z if zmax is None else max(zmax, z)
    db.close()

    bounds = None
    if md.get("bounds"):
        try:
            bounds = [round(float(v), 6) for v in md["bounds"].split(",")]
        except ValueError:
            bounds = None
    meta = {
        "v": 1,
        "schema": schema,
        "minzoom": zmin if zmin is not None else 0,
        "maxzoom": zmax if zmax is not None else (int(maxzoom) if maxzoom is not None else 0),
        "made": made or datetime.date.today().isoformat(),
        "bounds": bounds,
        "tiles": count,
        "bytes": total,
        "attr": ATTR,
    }
    with open(os.path.join(out, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    return meta


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mbtiles")
    ap.add_argument("--out", required=True, help="base 폴더 (예: site/base)")
    ap.add_argument("--maxzoom", type=int, default=None)
    ap.add_argument("--made", default=None, help="YYYY-MM-DD (기본 오늘)")
    a = ap.parse_args()
    meta = extract(a.mbtiles, a.out, a.maxzoom, a.made)
    print(json.dumps(meta, ensure_ascii=False))
    if meta["tiles"] == 0:
        print("조각이 하나도 없음", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
