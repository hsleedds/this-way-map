#!/usr/bin/env python3
"""보통 지도(base) 꺼내기 시험: mbtiles → base/{z}/{x}/{y}.mvt (y 뒤집기 · gzip 풀기 · 빈 조각 건너뛰기 · maxzoom)."""
import gzip
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from mbtiles_to_dir import extract  # noqa: E402


def make_fixture(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
    db.execute("CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)")
    db.executemany("INSERT INTO metadata VALUES (?,?)", [
        ("bounds", "124.5,33.0,131.9,38.7"), ("format", "pbf")])
    rows = [
        (0, 0, 0, gzip.compress(b"\x1a\x02z0")),          # gzip → 풀림
        (14, 13970, (1 << 14) - 1 - 6344, b"\x1a\x03raw"),  # 날 MVT, TMS row → y=6344
        (14, 13971, (1 << 14) - 1 - 6344, b""),             # 빈 조각 → 안 씀
        (14, 13972, (1 << 14) - 1 - 6344, gzip.compress(b"")),  # gzip 안이 빈 조각 → 안 씀
        (15, 27940, (1 << 15) - 1 - 12688, b"\x1a\x03z15"),
    ]
    db.executemany("INSERT INTO tiles VALUES (?,?,?,?)", rows)
    db.commit()
    db.close()


def main():
    with tempfile.TemporaryDirectory() as td:
        mb = os.path.join(td, "t.mbtiles")
        make_fixture(mb)

        out = os.path.join(td, "base")
        meta = extract(mb, out, made="2026-12-12")
        def rd(p):
            with open(os.path.join(out, p), "rb") as f:
                return f.read()
        assert rd("0/0/0.mvt") == b"\x1a\x02z0", "gzip 풀기"
        assert rd("14/13970/6344.mvt") == b"\x1a\x03raw", "y 뒤집기"
        assert not os.path.exists(os.path.join(out, "14/13971")), "빈 조각"
        assert not os.path.exists(os.path.join(out, "14/13972")), "gzip 빈 조각"
        assert rd("15/27940/12688.mvt") == b"\x1a\x03z15"
        assert meta["tiles"] == 3 and meta["bytes"] == 4 + 5 + 5, meta
        assert meta["minzoom"] == 0 and meta["maxzoom"] == 15, meta
        assert meta["bounds"] == [124.5, 33.0, 131.9, 38.7], meta
        assert meta["schema"] == "protomaps-v4" and meta["v"] == 1 and meta["made"] == "2026-12-12"
        with open(os.path.join(out, "meta.json"), encoding="utf-8") as f:
            assert json.load(f) == meta
        assert "OpenStreetMap" in meta["attr"]

        out14 = os.path.join(td, "base14")
        m14 = extract(mb, out14, maxzoom=14)
        assert m14["maxzoom"] == 14 and m14["tiles"] == 2, m14
        assert not os.path.exists(os.path.join(out14, "15")), "z15 빼기"
    print("test_base: OK")


if __name__ == "__main__":
    main()
