#!/usr/bin/env python3
"""이쪽이에요 / This Way — 기준 경로 계산기 (순수 Python, 표준 라이브러리만).

Android(Kotlin)·iOS(Swift)·웹(JS) 경로 계산은 이 파일과 **같은 결과**를 내야 한다.
공통 시험 벡터: tests/vectors.json.

규칙 (SPEC ★★★★★ A):
 1. 조각 모으기: 출발·도착을 담는 z14 조각 사각형 + 사방 1조각 여유. 없는 조각(404)은 빈 조각.
 2. 합치기: 노드는 id로 합침. way 조각의 이웃 노드 쌍마다 양방향 간선(보행자는 일방통행 무시).
    같은 노드 쌍이 여러 번 나오면(조각 경계 중복 등) 계수가 가장 작은 것 하나만(같으면 kind 작은 것).
    간선 길이 = 하버사인(R = 6371008.8 m), 좌표는 조각의 정수 E6 값 / 1e6.
 3. 붙이기(snap): 모든 간선(키 (작은 id, 큰 id) 오름차순)에 대해, 질의점 기준 국소 평면
    (x = Δlon·cos(lat0)·R·π/180, y = Δlat·R·π/180)에서 선분에 수선의 발 t∈[0,1].
    거리가 가장 짧은 간선(같으면 먼저 나온 것). 150 m 넘으면 실패(→ 직선 화살표).
    붙은 점 P = a + t(b−a) (위경도 선형). a에서 P까지 0.5 m 미만이면 a, b까지 0.5 m 미만이면 b를 그대로 씀.
    아니면 가상 노드(출발 −1, 도착 −2)를 만들고 a·b와 잇는 간선 2개(원래 kind, 길이는 하버사인).
    출발·도착이 같은 간선에 붙으면 −1과 −2를 바로 잇는 간선도 추가.
 4. A*: 상태 = (노드, 직전 간선이 횡단보도였나). 간선 비용 = 길이 × 계수[kind]
    + (kind 7이고 직전 간선이 kind 7이 아니면 20 m — 횡단보도 한 번 건널 때 한 번).
    계수: 1→1.0, 2→1.1, 3→1.3, 4→1.6, 5→5.0, 6→2.5, 7→1.0, 8→1.2.
    휴리스틱 = 도착점까지 하버사인 거리(계수 최솟값 1.0이라 허용 가능).
    우선순위 (f, 넣은 순서). 도착 노드에 처음 꺼내질 때 끝.
 5. 꺾는 점: 경로선의 안쪽 점 i마다 들어오는 방위(i−1→i)와 나가는 방위(i→i+1)의 차이
    d ∈ (−180, 180] (+ = 오른쪽). 1 m 미만 선분은 건너뛰고 앞뒤 선분으로 잼. |d| ≥ 30° → "turn".
    나가는 간선이 kind 6/7/8이고 들어온 간선 kind와 다르면(또는 i = 0) 그 점은
    "steps"/"crossing"/"passage" (방향 차이도 함께 적음). 같은 점이면 특수 종류가 우선.

사용:
  python3 tools/route_ref.py --tiles site/tiles --from 37.5700,126.9770 --to 37.5690,126.9820
"""
import argparse
import heapq
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_tiles import tile_of, decode_tile  # noqa: E402

R = 6371008.8
FACTOR = {1: 1.0, 2: 1.1, 3: 1.3, 4: 1.6, 5: 5.0, 6: 2.5, 7: 1.0, 8: 1.2}
CROSSING_FIXED = 20.0
SNAP_MAX_M = 150.0
SNAP_END_M = 0.5
TURN_DEG = 30.0
SPECIAL_TYPE = {6: "steps", 7: "crossing", 8: "passage"}
START_ID, END_ID = -1, -2


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(h)))


def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


# ---------------------------------------------------------------- 조각 → 그래프


def tiles_for(lat1, lon1, lat2, lon2, margin=1):
    x1, y1 = tile_of(round(lat1 * 1e6), round(lon1 * 1e6))
    x2, y2 = tile_of(round(lat2 * 1e6), round(lon2 * 1e6))
    return [(x, y) for x in range(min(x1, x2) - margin, max(x1, x2) + margin + 1)
            for y in range(min(y1, y2) - margin, max(y1, y2) + margin + 1)]


def load_tiles_from_dir(tiles_dir, keys, z=14):
    out = []
    for x, y in keys:
        p = os.path.join(tiles_dir, str(z), str(x), "%d.json" % y)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                out.append(json.load(f))
    return out


class Graph:
    def __init__(self, tiles):
        self.pos = {}    # id -> (lat, lon) degrees
        edges = {}       # (a,b) a<b -> kind
        tiles = [decode_tile(t) for t in tiles]   # v2는 v1 모양으로 풀어서 (규칙은 같음)
        for t in tiles:
            for nid, la, lo in t["n"]:
                self.pos[nid] = (la / 1e6, lo / 1e6)
            for kind, _flags, ids in t["w"]:
                for a, b in zip(ids, ids[1:]):
                    if a == b:
                        continue
                    k = (a, b) if a < b else (b, a)
                    old = edges.get(k)
                    if old is None or (FACTOR[kind], kind) < (FACTOR[old], old):
                        edges[k] = kind
        self.edges = dict(sorted(edges.items()))
        self.adj = {}
        for (a, b), kind in self.edges.items():
            d = haversine(*self.pos[a], *self.pos[b])
            self._link(a, b, d, kind)

    def _link(self, a, b, d, kind):
        self.adj.setdefault(a, []).append((b, d, kind))
        self.adj.setdefault(b, []).append((a, d, kind))

    def snap(self, lat, lon):
        """(edge_key, t, dist_m, (plat, plon)) 또는 None."""
        kx = math.cos(math.radians(lat)) * R * math.pi / 180.0
        ky = R * math.pi / 180.0
        best = None
        for (a, b) in self.edges:
            la, lo = self.pos[a]
            lb, lob = self.pos[b]
            ax, ay = (lo - lon) * kx, (la - lat) * ky
            bx, by = (lob - lon) * kx, (lb - lat) * ky
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            t = 0.0 if l2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / l2))
            px, py = ax + t * dx, ay + t * dy
            dist = math.hypot(px, py)
            if best is None or dist < best[2]:
                best = ((a, b), t, dist, (la + t * (lb - la), lo + t * (lob - lo)))
        if best is None or best[2] > SNAP_MAX_M:
            return None
        return best

    def attach(self, snapped, vid):
        """붙은 점을 그래프 노드로. 노드 id 반환."""
        (a, b), _t, _d, (plat, plon) = snapped
        da = haversine(*self.pos[a], plat, plon)
        db = haversine(plat, plon, *self.pos[b])
        if da < SNAP_END_M:
            return a
        if db < SNAP_END_M:
            return b
        kind = self.edges[(a, b)]
        self.pos[vid] = (plat, plon)
        self._link(vid, a, da, kind)
        self._link(vid, b, db, kind)
        return vid


# ---------------------------------------------------------------- 경로


def astar(g, src, dst):
    glat, glon = g.pos[dst]

    def h(n):
        return haversine(*g.pos[n], glat, glon)

    seq = 0
    start = (src, False)
    best = {start: 0.0}
    prev = {start: None}
    heap = [(h(src), seq, 0.0, start)]
    done = set()
    while heap:
        _f, _s, cost, st = heapq.heappop(heap)
        if st in done:
            continue
        done.add(st)
        node, in7 = st
        if node == dst:
            path, kinds = [], []
            cur = st
            while cur is not None:
                path.append(cur[0])
                p = prev[cur]
                if p is not None:
                    kinds.append(p[1])
                    cur = p[0]
                else:
                    cur = None
            path.reverse()
            kinds.reverse()
            return path, kinds, cost
        for nb, d, kind in g.adj.get(node, ()):
            c = cost + d * FACTOR[kind] + (CROSSING_FIXED if kind == 7 and not in7 else 0.0)
            ns = (nb, kind == 7)
            if ns in done:
                continue
            if c < best.get(ns, math.inf):
                best[ns] = c
                prev[ns] = (st, kind)
                seq += 1
                heapq.heappush(heap, (c + h(nb), seq, c, ns))
    return None


def turn_points(pts, kinds):
    """pts: [(lat,lon)], kinds: 간선 kind (len = len(pts)-1)."""
    out = []
    n = len(pts)
    for i in range(n - 1):
        # 들어오는 방위: i 이전 1 m 이상 선분
        din = None
        j = i
        while j > 0:
            if haversine(*pts[j - 1], *pts[i]) >= 1.0:
                din = bearing(*pts[j - 1], *pts[i])
                break
            j -= 1
        dout = None
        k = i + 1
        while k < n:
            if haversine(*pts[i], *pts[k]) >= 1.0:
                dout = bearing(*pts[i], *pts[k])
                break
            k += 1
        delta = 0.0
        if din is not None and dout is not None:
            delta = (dout - din + 540.0) % 360.0 - 180.0
            if delta == -180.0:
                delta = 180.0
        kin = kinds[i - 1] if i > 0 else None
        kout = kinds[i]
        typ = None
        if kout in SPECIAL_TYPE and kout != kin:
            typ = SPECIAL_TYPE[kout]
        elif i > 0 and abs(delta) >= TURN_DEG:
            typ = "turn"
        if typ:
            out.append({"i": i, "latE6": int(round(pts[i][0] * 1e6)), "lonE6": int(round(pts[i][1] * 1e6)),
                        "deg": int(round(delta)), "type": typ})
    return out


def route(tiles, start, end):
    """tiles: 조각 dict 목록, start/end: (lat, lon). 결과 dict 또는 None(→ 직선 화살표)."""
    g = Graph(tiles)
    s = g.snap(*start)
    e = g.snap(*end)
    if s is None or e is None:
        return None
    src = g.attach(s, START_ID)
    dst = g.attach(e, END_ID)
    if s[0] == e[0] and src == START_ID and dst == END_ID:
        d = haversine(*g.pos[START_ID], *g.pos[END_ID])
        g._link(START_ID, END_ID, d, g.edges[s[0]])
    if src == dst:
        path, kinds, cost = [src], [], 0.0
    else:
        r = astar(g, src, dst)
        if r is None:
            return None
        path, kinds, cost = r
    pts = [g.pos[n] for n in path]
    length = sum(haversine(*pts[i], *pts[i + 1]) for i in range(len(pts) - 1))
    return {
        "path": path,
        "kinds": kinds,
        "polyline": [[int(round(la * 1e6)), int(round(lo * 1e6))] for la, lo in pts],
        "cost": cost,
        "length": length,
        "turns": turn_points(pts, kinds),
        "snap": {"start_m": s[2], "end_m": e[2]},
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tiles", required=True, help="tiles 폴더 (그 아래 14/x/y.json)")
    ap.add_argument("--from", dest="src", required=True, help="lat,lon")
    ap.add_argument("--to", dest="dst", required=True, help="lat,lon")
    a = ap.parse_args(argv)
    s = tuple(float(v) for v in a.src.split(","))
    e = tuple(float(v) for v in a.dst.split(","))
    tiles = load_tiles_from_dir(a.tiles, tiles_for(*s, *e))
    r = route(tiles, s, e)
    if r is None:
        print(json.dumps({"ok": False}))
        return 1
    r["ok"] = True
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
