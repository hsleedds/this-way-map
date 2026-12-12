#!/usr/bin/env python3
"""이쪽이에요 / This Way — 오픈스트리트맵 기차역·버스터미널 목록 osm/stations.json (OSM 자료만).

HS 12-12 22:23 「가능하면 모두 국내서버로」: 공공데이터(TAGO 역·터미널 목록)는 서울 Supabase 함수 thisway-data-intercity 가
받고, 위치 맞추기에 쓰는 이 OSM 목록만 여기(GitHub, build-tiles)서 한국 pbf 로 만든다. 서울 함수가 버킷 thisway-map 의
osm/stations.json 을 읽어 build_intercity.py 와 같은 규칙(osm_kind·osm_names·name_keys·locate)으로 짝을 짓는다.

출력 <out>/osm/stations.json
  {"v":1,"made":"YYYY-MM-DD","attr":"© OpenStreetMap 기여자 (ODbL)","places":[["rail"|"bus", 위도, 경도, [이름…]], …]}
  위도·경도 소수 7자리(약 1 cm), 순서는 pbf 읽은 차례(노드 → 길 가운데).

사용:
  python3 tools/build_osm_stations.py /tmp/osm/kr.osm.pbf --out site
  python3 tools/build_osm_stations.py tests/intercity_fixture/fixture.osm --out /tmp/o --digits 0   # 시험(반올림 없음)
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_intercity import read_osm_xml, read_pbf  # noqa: E402

ATTR = "© OpenStreetMap 기여자 (ODbL)"


def places_of(osm_path, digits=7):
    o = read_pbf(osm_path) if osm_path.endswith(".pbf") else read_osm_xml(osm_path)
    out = []
    for k, lat, lon, names in o.places:
        if digits:
            lat, lon = round(lat, digits), round(lon, digits)
        out.append([k, lat, lon, list(names)])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("osm", help=".osm.pbf (pyosmium) 또는 .osm XML")
    ap.add_argument("--out", required=True)
    ap.add_argument("--made")
    ap.add_argument("--digits", type=int, default=7, help="소수 자리(0 = 반올림 안 함, 시험용)")
    a = ap.parse_args(argv)
    places = places_of(a.osm, a.digits)
    d = os.path.join(a.out, "osm")
    os.makedirs(d, exist_ok=True)
    doc = {"v": 1, "made": a.made or datetime.date.today().isoformat(), "attr": ATTR, "places": places}
    with open(os.path.join(d, "stations.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
    print("osm stations: rail %d · bus %d" % (sum(1 for p in places if p[0] == "rail"), sum(1 for p in places if p[0] == "bus")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
