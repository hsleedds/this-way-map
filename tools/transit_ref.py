#!/usr/bin/env python3
"""이쪽이에요 / This Way — 대중교통 기준 경로 계산기 (배차 기반 RAPTOR, 표준 라이브러리만).

갤럭시(Kotlin)·아이폰(Swift)·웹(JS)은 이 파일과 **같은 결과**를 내야 한다 → tests/transit_vectors.json.
형식: docs/TRANSIT_CONTRACT.md · docs/TRANSIT_FORMAT.md.

규칙
 0. 수: 반올림 rnd(x) = floor(x + 0.5). 거리 = 하버사인(R = 6371008.8 m), 좌표 = 조각 a,o / 1e6.
    걷는 m = rnd(직선 × 1.3), 걷는 초 = rnd(m / 걸음), 걸음 기본 0.9 m/s.
    xfer 초(조각, 0.9 m/s 기준)는 걸음이 다르면 rnd(초 × 0.9 / 걸음).
 1. 조각: 출발·도착을 담는 z13 사각형 + 사방 1조각. 없는 조각은 빈 조각. 이 조각들의 정류장만 「쓸 수 있는 정류장」
    (타기·내리기·갈아타기·걷기). 노선은 routes.json 전부. 쓸 수 없는 정류장은 지나가기만(정거장 수에는 셈).
 2. 시간(v1.1): 「운행일」 = 04:00부터 다음날 03:59까지. 입력 시각 hh:mm이 00:00–03:59면 앞날의 운행일
    → t0 = 초 + 86400 (예: 00:10 → 24:10 = 87000초). 04:00–23:59면 t0 = 초 그대로.
    날짜(date "YYYY-MM-DD")를 주면 운행일 날짜 = date(00:00–03:59면 date − 1일), day = day_type(운행일 날짜).
    날짜 없이 day만 주면 day를 운행일의 요일 종류로 그대로 씀(00:10에 day=wk = 「평일 운행일의 24:10」).
    day_type(날짜) = 공휴일 목록(holidays.json days)에 있으면 su, 아니면 일요일 su · 토요일 sa · 그 밖 wk.
    (목록에 없는 해는 주말만 봄 — 해마다 다음 해를 추가.)
    출퇴근 = 07:00 ≤ t mod 86400 < 09:00 또는 17:00 ≤ t mod 86400 < 19:00.
    배차 hw = hw[day][0 출퇴근 | 1 그 밖] (null·0이면 그날 안 다님). 기다림 = hw × 30초.
    운행: dir의 i번째 정류장에서 탈 수 있는 때 = t 또는 t − 86400 가운데 하나라도
    first + off_i ≤ 그 값 ≤ last + off_i (off_i = run[0..i) 합, 시각 "HH:MM"의 HH는 24 이상 가능,
    그래도 last < first면 last + 24시간). first/last 없으면 늘 운행. 아무 노선도 못 타면 결과는 걷기만 또는 빈 목록.
 3. 점수(초) = 걸린 시간 + 걷는 초 × 0.5 + 환승 × 480. RAPTOR 이름표 = (점수, 시각) 사전순 작은 것.
 4. 0회: 쓸 수 있는 정류장마다 출발 걷기 m ≤ 600 → 이름표[0]. 걷기 m은 정류장 좌표에서 재되,
    정류장에 출구 ex가 있으면(지하철) 「출구 고르기」로 고른 출구 좌표에서 잰다(아래 8).
    k회(1~3): 이름표[k−1]이 있는 정류장을 지나는 (노선, dir)을 노선 id·dir 순으로, 그 정류장 가운데
    가장 앞 위치부터 끝까지 훑음. 위치 j마다 (1) 타고 있으면 도착 이름표 후보(점수·시각 + run 합) →
    탄이름표[k] 개선, (2) 이름표[k−1]이 있고 운행 중이면 새로 타기 후보 = 이름표 + 기다림 (+480, k ≥ 2);
    지금 타고 있는 것보다 점수가 작으면(같으면 그대로) j에서 다시 탐.
    그다음 이름표[k] = 탄이름표[k] 복사, 탄이름표[k] 정류장(id 순)마다 xfer(쓸 수 있는 정류장으로만)
    → 이름표[k] 개선(걷는 초로 셈). xfer에서 다시 xfer 없음. 같은 정류장은 위치마다 따로 봄.
 5. 도착: k마다 탄이름표[k] 정류장에서 도착 걷기 m ≤ 600 → (점수, 시각, 정류장 id) 가장 작은 것 하나.
    도착 걷기도 ex가 있으면 고른 출구에서 잰다(아래 8).
    걷기만: 직선 ×1.3 ≤ 1200 m이면 0회 후보.
 6. 고르기: 후보를 탄 횟수 순으로 보며, 앞서 남긴 것(더 적게 탄 것)들보다 시각이 **더 빨라야** 남김
    (시간·환승 파레토). 남은 것을 (점수, 탄 횟수) 순으로 최대 3개.
 7. 결과: options[{legs, totalMin, transfers, score, ...}] — 분은 rnd(초/6)/10 (0.1분).
    legs: {"leg":"walk", to, m, min} · {"leg":"ride", route, name, type, board, alight, stops, wait, min, dir_to}
    to = 정류장 id 또는 "dest". 환승 걷기도 walk(m = rnd(초 × 걸음), xfer:true).
    출구를 쓴 걷기(출발 걷기 = 다음 정류장의 출구, 도착 걷기 = 내린 정류장의 출구)에는
    "exit": 출구 번호(문자열), "exit_flags": 비트(1 엘리베이터, 2 에스컬레이터)를 붙인다.
 8. 출구 고르기(v1.1, 어르신): ex = [[번호, a, o, flags]]. 출구마다 d = rnd(직선(출구, 목표점) × 1.3).
    best = 가장 작은 d. 엘리베이터 출구(flags & 1) 가운데 d ≤ best + 150 이고 d ≤ 600 인 것이 있으면
    그중 (d, ex 안 순서) 가장 작은 것, 없으면 전체에서 (d, ex 안 순서) 가장 작은 것. 걷기 m = 그 d.
    목표점 = 출발 걷기면 출발지, 도착 걷기면 목적지. 환승 걷기(xfer)는 출구를 안 씀.
 9. 실시간 도착은 v1.1에도 없음(서버 결정 전). 넣을 자리: ride 다리의 board(S/T 뒤 값)·정류장 no로 조회.
10. 도착 시각 맞추기(v1.2, HS 12-08 00:59) latest_departure(…, date, arrive_by): 기준 = date 00:00,
    A = secs(arrive_by). 출발 D = A − 180분 + 5분 × i (i = 0…36, 마지막 = A). D의 날짜 = date + floor(D/86400)일,
    시각 = D mod 86400 → plan(그 날짜, 그 시각)(운행일·공휴일·자정 규칙 2 그대로). 각 option의 도착 = D + totalSec.
    도착 ≤ A인 것만. 노선 조합(ride 다리 route id 차례, 걷기만 = 빈 조합)마다 (출발 늦은 것, 환승 적은 것,
    totalSec 작은 것, scoreSec 작은 것) 가장 좋은 하나 → 같은 순서(같으면 조합 route id 사전순)로 최대 3개. 없으면 빈 목록.
    결과 = option + depart_date·depart("HH:MM")·arrive_date·arrive("HH:MM", 실제 날짜의 시각).
    기다림이 배차/2 어림이라 화면에 「여유 있게 5~10분 일찍」 한 줄.

사용:
  python3 tools/transit_ref.py --net tests/transit_fixture/transit --from 37.57,126.977 --to 37.58,126.99 --day wk --time 08:00
  python3 tools/transit_ref.py --net tests/transit_fixture/transit --from ... --to ... --date 2026-12-26 --time 00:10
"""
import argparse
import datetime
import json
import math
import os
import sys

R = 6371008.8
Z = 13
WALK_FACTOR = 1.3
PACE = 0.9
ACCESS_MAX_M = 600
WALK_ONLY_MAX_M = 1200
TRANSFER_PEN_S = 480
WALK_EXTRA = 0.5
MAX_RIDES = 3
MAX_OPTIONS = 3
DAYS = ("wk", "sa", "su")
SERVICE_DAY_START = 4 * 3600   # 운행일 시작 04:00
ELEV_EXTRA_M = 150             # 엘리베이터 출구면 이만큼 더 걸어도 고름
ARRIVE_WINDOW_MIN = 180        # v1.2 도착 시각 맞추기: arrive_by 180분 전부터
ARRIVE_STEP_MIN = 5            # 5분 간격


def rnd(x):
    return int(math.floor(x + 0.5))


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(h)))


def tile_of(lat, lon, z=Z):
    n = 1 << z
    x = (lon + 180.0) / 360.0 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return int(math.floor(x)), int(math.floor(y))


def secs(hm):
    h, m = hm.split(":")
    return int(h) * 3600 + int(m) * 60


def mins(s):
    return rnd(s / 6.0) / 10.0


def day_type(date, holidays=None):
    """'YYYY-MM-DD' → wk/sa/su. holidays = holidays.json 문서(또는 days dict)."""
    days = {}
    if holidays:
        days = holidays.get("days", holidays)
    if date in days:
        return "su"
    wd = datetime.date.fromisoformat(date).weekday()
    return "su" if wd == 6 else "sa" if wd == 5 else "wk"


def service_day(date, time_hm, holidays=None):
    """(날짜, 시각) → (운행일 날짜, day, t0초). 00:00–03:59는 앞날 운행일의 24:00+."""
    t = secs(time_hm)
    if t < SERVICE_DAY_START:
        t += 86400
        if date:
            date = (datetime.date.fromisoformat(date) - datetime.timedelta(days=1)).isoformat()
    return date, (day_type(date, holidays) if date else None), t


def pick_exit(ex, lat, lon):
    """규칙 8 → (m, 출구) 또는 None(ex 없음)."""
    if not ex:
        return None
    ds = [(rnd(haversine(e[1] / 1e6, e[2] / 1e6, lat, lon) * WALK_FACTOR), i, e) for i, e in enumerate(ex)]
    best = min(d[0] for d in ds)
    el = [d for d in ds if (d[2][3] & 1) and d[0] <= best + ELEV_EXTRA_M and d[0] <= ACCESS_MAX_M]
    d = min(el or ds, key=lambda d: (d[0], d[1]))
    return d[0], d[2]


def dir_loader(net_dir):
    """폴더(transit/) → (routes 문서, 조각 읽기 함수)."""
    with open(os.path.join(net_dir, "routes.json"), encoding="utf-8") as f:
        routes = json.load(f)

    def tile(x, y):
        p = os.path.join(net_dir, str(Z), str(x), "%d.json" % y)
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return routes, tile


def load_holidays(net_dir):
    p = os.path.join(net_dir, "holidays.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


class Label:
    __slots__ = ("score", "t", "walk_s", "prev", "kind", "info")

    def __init__(self, score, t, walk_s, prev, kind, info):
        self.score, self.t, self.walk_s, self.prev, self.kind, self.info = score, t, walk_s, prev, kind, info

    def key(self):
        return (self.score, self.t)


def plan(routes_doc, get_tile, o_lat, o_lon, d_lat, d_lon, day="wk", time_hm="08:00", pace=PACE,
         date=None, holidays=None):
    """date("YYYY-MM-DD")가 있으면 day는 무시하고 운행일·공휴일 규칙(2)으로 정함."""
    _, dday, t0 = service_day(date, time_hm, holidays)
    day = dday or day
    if day not in DAYS:
        raise ValueError("day는 wk/sa/su")

    # 1. 조각
    x0, y0 = tile_of(o_lat, o_lon)
    x1, y1 = tile_of(d_lat, d_lon)
    stops, xfer = {}, {}
    for x in range(min(x0, x1) - 1, max(x0, x1) + 2):
        for y in range(min(y0, y1) - 1, max(y0, y1) + 2):
            t = get_tile(x, y)
            if not t:
                continue
            for s in t.get("stops", []):
                stops[s["id"]] = s
            for a, b, sec in t.get("xfer", []):
                xfer.setdefault(a, []).append((b, sec))
    routes = {r["id"]: r for r in routes_doc.get("routes", [])}

    def walk_m(lat1, lon1, lat2, lon2):
        return rnd(haversine(lat1, lon1, lat2, lon2) * WALK_FACTOR)

    def ll(sid):
        s = stops[sid]
        return s["a"] / 1e6, s["o"] / 1e6

    def hw_at(r, t):
        h = (r.get("hw") or {}).get(day)
        if not h:
            return None
        tm = t % 86400
        peak = 25200 <= tm < 32400 or 61200 <= tm < 68400
        v = h[0] if peak else h[1]
        return v if v and v > 0 else None

    def running(r, off, t):
        if not r.get("first") or not r.get("last"):
            return True
        f, l = secs(r["first"]), secs(r["last"])
        if l < f:
            l += 86400
        return f + off <= t <= l + off or f + off <= t - 86400 <= l + off

    def better(new, old):
        return old is None or new.key() < old.key()

    # 4. 0회
    labels = [{}]
    def stop_walk(sid, lat, lon):
        """정류장(또는 고른 출구) ↔ (lat, lon) 걷는 m, 출구."""
        pe = pick_exit(stops[sid].get("ex"), lat, lon)
        if pe:
            return pe
        la, lo = ll(sid)
        return walk_m(lat, lon, la, lo), None

    for sid in sorted(stops):
        m, ex = stop_walk(sid, o_lat, o_lon)
        if m <= ACCESS_MAX_M:
            ws = rnd(m / pace)
            labels[0][sid] = Label(ws + WALK_EXTRA * ws, t0 + ws, ws, None, "access", {"m": m, "s": ws, "ex": ex})
    rides = [None]
    # 노선 위치 찾기: 정류장 → [(노선 id, dir, 위치)]
    where = {}
    for rid in sorted(routes):
        for di, d in enumerate(routes[rid]["dirs"]):
            for j, sid in enumerate(d["stops"]):
                if sid in stops:
                    where.setdefault(sid, []).append((rid, di, j))

    for k in range(1, MAX_RIDES + 1):
        prev = labels[k - 1]
        start = {}
        for sid in prev:
            for rid, di, j in where.get(sid, ()):
                if (rid, di) not in start or j < start[(rid, di)]:
                    start[(rid, di)] = j
        ride = {}
        for (rid, di) in sorted(start):
            r = routes[rid]
            d = r["dirs"][di]
            seq, run = d["stops"], d["run"]
            cur = None  # (보드 Label, 보드 위치 j0)
            offs = [0]
            for v in run:
                offs.append(offs[-1] + v)
            for j in range(start[(rid, di)], len(seq)):
                sid = seq[j]
                usable = sid in stops
                if cur is not None and usable:
                    b, j0 = cur
                    dt = offs[j] - offs[j0]
                    cand = Label(b.score + dt, b.t + dt, b.walk_s, b, "ride",
                                 {"route": rid, "dir": di, "j0": j0, "j": j, "ride_s": dt})
                    if better(cand, ride.get(sid)):
                        ride[sid] = cand
                if usable and sid in prev:
                    L = prev[sid]
                    h = hw_at(r, L.t)
                    if h is not None and running(r, offs[j], L.t):
                        w = h * 30
                        pen = TRANSFER_PEN_S if k >= 2 else 0
                        nb = Label(L.score + w + pen, L.t + w, L.walk_s, L, "board",
                                   {"route": rid, "dir": di, "j": j, "wait_s": w, "hw": h})
                        if cur is None:
                            cur = (nb, j)
                        else:
                            b, j0 = cur
                            if nb.score < b.score + (offs[j] - offs[j0]):
                                cur = (nb, j)
        lab = dict(ride)
        for sid in sorted(ride):
            L = ride[sid]
            for to, sec in xfer.get(sid, ()):
                if to not in stops:
                    continue
                ws = sec if pace == PACE else rnd(sec * PACE / pace)
                cand = Label(L.score + ws + WALK_EXTRA * ws, L.t + ws, L.walk_s + ws, L, "xfer",
                             {"to": to, "s": ws, "m": rnd(ws * pace)})
                if better(cand, lab.get(to)):
                    lab[to] = cand
        labels.append(lab)
        rides.append(ride)

    # 5. 도착
    cands = []
    wm = walk_m(o_lat, o_lon, d_lat, d_lon)
    if wm <= WALK_ONLY_MAX_M:
        ws = rnd(wm / pace)
        cands.append((0, ws + WALK_EXTRA * ws, t0 + ws, [{"leg": "walk", "to": "dest", "m": wm, "min": mins(ws), "s": ws}]))
    for k in range(1, MAX_RIDES + 1):
        best = None
        for sid in sorted(rides[k]):
            L = rides[k][sid]
            m, ex = stop_walk(sid, d_lat, d_lon)
            if m > ACCESS_MAX_M:
                continue
            ws = rnd(m / pace)
            key = (L.score + ws + WALK_EXTRA * ws, L.t + ws, sid)
            if best is None or key < best[0]:
                best = (key, L, m, ws, ex)
        if best:
            (score, t, _), L, m, ws, ex = best
            last = {"leg": "walk", "to": "dest", "m": m, "min": mins(ws), "s": ws}
            if ex:
                last["exit"], last["exit_flags"] = ex[0], ex[3]
            legs = legs_of(L, routes, stops) + [last]
            cands.append((k, score, t, legs))

    # 6. 고르기
    kept, fastest = [], None
    for k, score, t, legs in sorted(cands, key=lambda c: c[0]):
        if fastest is None or t < fastest:
            kept.append((k, score, t, legs))
            fastest = t
    kept.sort(key=lambda c: (c[1], c[0]))
    options = []
    for k, score, t, legs in kept[:MAX_OPTIONS]:
        total = t - t0
        walk_total = sum(l["s"] for l in legs if l["leg"] == "walk")
        options.append({"legs": legs, "rides": k, "transfers": max(0, k - 1),
                        "totalMin": mins(total), "totalSec": total, "score": mins(score), "scoreSec": score,
                        "walkM": sum(l["m"] for l in legs if l["leg"] == "walk"), "walkMin": mins(walk_total),
                        "arrive": "%02d:%02d" % ((t // 3600) % 24, (t % 3600) // 60)})
    return {"options": options}


def _hm(sec):
    return "%02d:%02d" % ((sec // 3600) % 24, (sec % 3600) // 60)


def latest_departure(routes_doc, get_tile, o_lat, o_lon, d_lat, d_lon, date, arrive_by, pace=PACE, holidays=None):
    """규칙 10: arrive_by("HH:MM", date 날짜)까지 도착하는 가장 늦은 출발 — 노선 조합별 최대 3개."""
    base = datetime.date.fromisoformat(date)
    a = secs(arrive_by)
    best = {}
    for i in range(ARRIVE_WINDOW_MIN // ARRIVE_STEP_MIN + 1):
        dep = a - ARRIVE_WINDOW_MIN * 60 + ARRIVE_STEP_MIN * 60 * i
        day_off, tod = divmod(dep, 86400)
        d_date = (base + datetime.timedelta(days=day_off)).isoformat()
        res = plan(routes_doc, get_tile, o_lat, o_lon, d_lat, d_lon, "wk", _hm(tod), pace, d_date, holidays)
        for op in res["options"]:
            arr = dep + op["totalSec"]
            if arr > a:
                continue
            combo = tuple(l["route"] for l in op["legs"] if l["leg"] == "ride")
            key = (-dep, op["transfers"], op["totalSec"], op["scoreSec"])
            if combo not in best or key < best[combo][0]:
                ad, at = divmod(arr, 86400)
                item = dict(op)
                item.update({"depart_date": d_date, "depart": _hm(tod),
                             "arrive_date": (base + datetime.timedelta(days=ad)).isoformat(), "arrive": _hm(at)})
                best[combo] = (key, combo, item)
    out = sorted(best.values(), key=lambda b: (b[0], b[1]))
    return [b[2] for b in out[:MAX_OPTIONS]]


def legs_of(L, routes, stops):
    chain = []
    while L is not None:
        chain.append(L)
        L = L.prev
    chain.reverse()
    legs, i = [], 0
    while i < len(chain):
        c = chain[i]
        if c.kind == "access":
            nxt = chain[i + 1]
            w = {"leg": "walk", "to": routes[nxt.info["route"]]["dirs"][nxt.info["dir"]]["stops"][nxt.info["j"]],
                 "m": c.info["m"], "min": mins(c.info["s"]), "s": c.info["s"]}
            if c.info.get("ex"):
                w["exit"], w["exit_flags"] = c.info["ex"][0], c.info["ex"][3]
            legs.append(w)
        elif c.kind == "board":
            a = chain[i + 1]
            r = routes[c.info["route"]]
            d = r["dirs"][c.info["dir"]]
            legs.append({"leg": "ride", "route": r["id"], "name": r["name"], "type": r["type"],
                         "board": d["stops"][a.info["j0"]], "alight": d["stops"][a.info["j"]],
                         "board_n": stops[d["stops"][a.info["j0"]]]["n"], "alight_n": stops[d["stops"][a.info["j"]]]["n"],
                         "stops": a.info["j"] - a.info["j0"], "wait": c.info["wait_s"] / 60.0, "hw": c.info["hw"],
                         "min": mins(a.info["ride_s"]), "s": a.info["ride_s"], "dir_to": d["to"]})
            i += 1
        elif c.kind == "xfer":
            legs.append({"leg": "walk", "to": c.info["to"], "m": c.info["m"], "min": mins(c.info["s"]),
                         "s": c.info["s"], "xfer": True})
        i += 1
    return legs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--net", required=True, help="transit 폴더 (routes.json, 13/x/y.json)")
    ap.add_argument("--from", dest="o", required=True)
    ap.add_argument("--to", dest="d", required=True)
    ap.add_argument("--day", default="wk")
    ap.add_argument("--date", help="YYYY-MM-DD (주면 day 대신 운행일·공휴일 규칙)")
    ap.add_argument("--time", default="08:00")
    ap.add_argument("--pace", type=float, default=PACE)
    ap.add_argument("--arrive-by", help="HH:MM (date 필요) → 규칙 10 가장 늦은 출발")
    a = ap.parse_args()
    routes, tile = dir_loader(a.net)
    o = [float(v) for v in a.o.split(",")]
    d = [float(v) for v in a.d.split(",")]
    if a.arrive_by:
        res = latest_departure(routes, tile, o[0], o[1], d[0], d[1], a.date, a.arrive_by, a.pace, load_holidays(a.net))
    else:
        res = plan(routes, tile, o[0], o[1], d[0], d[1], a.day, a.time, a.pace, a.date, load_holidays(a.net))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
