#!/usr/bin/env python3
"""이쪽이에요 / This Way — 지하철 빠른 하차(내릴 역에서 계단·에스컬레이터·엘리베이터에 가까운 칸·문) 목록 만들기 (표준 라이브러리만).

출처: 공공데이터포털 「서울교통공사_빠른하차정보」(15143840) OpenAPI
  기본 주소 https://apis.data.go.kr/B553766/inout — **오퍼레이션 이름 미확인**(이 작업 환경에선 공공데이터포털에 닿지 않음).
  OPS 순서대로 시도하고, 행이 나온 첫 오퍼레이션을 씀(기록 `op`). ?serviceKey=&pageNo=&numOfRows=1000&dataType=JSON&_type=json
  응답 모양도 미확인 → 받은 JSON에서 처음 나오는 「사전들의 목록」을 행으로 봄
    (response.body.items.item · body.items · data · row …, 행이 하나면 사전 하나도 받음), totalCount는 어디에 있든 찾음.
  행 열 이름도 미확인 → 여러 이름을 받음(COL_*). 첫 행의 열 이름(값 없음)을 기록 `cols`에 남겨 나중에 맞춤.
  행 모양 두 가지를 받음:
    ① 시설 종류 열(계단/에스컬레이터/엘리베이터) + 칸·문 열(「4-2」 한 칸, 또는 칸·문 따로)
    ② 시설별 열(「계단」:"4-2", 「엘리베이터」:"7-1"…) — 칸이 여럿이면(「4-2, 5-3」) 각각 한 행
  키: DATA_GO_KR_KEY (이 데이터셋 활용신청이 따로 필요). 없거나 인증·미신청 오류면 한 줄 남기고 건너뜀.

출력: <out>/transit/fastexit.json
  {"v":1,"src":"서울교통공사_빠른하차정보(공공데이터포털)",
   "rows":[{"l":"3호선","s":"압구정","d":"오금","car":4,"door":2,"f":"L","x":"3"}, …]}
  l = build_fastxfer.fx_line(routes.json 지하철 이름 규칙), s = norm_station(괄호·끝 「역」 뺌),
  d = 방면(끝 「방면/방향/행」 뺀 역 이름, 또는 받은 그대로 「상행/하행/내선/외선」, 없으면 ""),
  f = L 엘리베이터 · E 에스컬레이터 · S 계단, x = 출구 번호(「3번 출구」→"3", 「3-1」 그대로, 없으면 "").
  행은 (l, s, d, f, car, door, x) 정렬, 같은 행은 하나만.

사용:
  python3 tools/build_fastexit.py --out site --cache /tmp/transit_raw            # 실제(Actions)
  python3 tools/build_fastexit.py --out /tmp/t --offline tests/transit_fixture/fastexit_raw.json
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_fastxfer import fx_line, lead_int  # noqa: E402
from build_transit import norm_station  # noqa: E402

SRC = "서울교통공사_빠른하차정보(공공데이터포털)"
API = "https://apis.data.go.kr/B553766/inout"
OPS = ("/getFstExit", "/getFastExit", "/getFstExitInfo", "/getFastExitInfo", "/getQckgffInfo", "")
PER_PAGE = 1000
MAX_CALLS = 20

COL_LINE = ("호선", "호선명", "노선", "노선명", "lineNm", "lnNm", "LINE_NM", "LINE_NUM", "routNm", "line")
COL_STN = ("역명", "역이름", "지하철역명", "stnNm", "stinNm", "statnNm", "STN_NM", "STATION_NM", "stationNm")
COL_DIR = ("방면", "진행방향", "방향", "상하행", "상하행구분", "upbdnbSe", "updnLine", "drcNm", "direction", "drtn", "UPDN")
COL_CARDOOR = ("빠른하차", "빠른하차위치", "칸문", "칸-문", "차량문번호", "qckgffVhclDoorNo", "qckgffDoorNo",
               "fstExitDoor", "carDoor", "vhclDoorNo", "doorNo")
COL_CAR = ("칸", "칸번호", "차량번호", "차량순서", "carNo", "vhclNo", "CAR_NO")
COL_DOOR = ("문", "문번호", "출입문", "출입문번호", "door", "DOOR_NO")
COL_FAC = ("시설", "시설명", "시설종류", "시설구분", "편의시설", "승강시설", "fcltNm", "fcltSe", "plfmCmgFac", "facility", "FCLT_NM")
COL_EXIT = ("출구", "출구번호", "출입구", "출입구번호", "exitNo", "EXIT_NO", "exit")

FAC_WORDS = (("L", ("엘리베이터", "엘레베이터", "승강기", "elevator", "lift", "ev")),
             ("E", ("에스컬레이터", "에스카레이터", "escalator", "es")),
             ("S", ("계단", "stair", "stairs")))
UPDOWN = ("상행", "하행", "내선", "외선", "상선", "하선")


class AuthError(Exception):
    pass


def _first(row, names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def fac_code(v):
    """'엘리베이터' · 'EV' · '에스컬레이터' · '계단' → L/E/S (모르면 '')."""
    s = str(v or "").strip().lower().replace(" ", "")
    if not s:
        return ""
    for code, words in FAC_WORDS:
        for w in words:
            if (len(w) <= 2 and s == w) or (len(w) > 2 and w in s):
                return code
    return ""


def norm_dir(v):
    """'오금 방면' · '오금행' · '오금역 방향' → '오금', '상행' 그대로, 없으면 ''."""
    s = str(v or "").strip()
    if not s:
        return ""
    for w in UPDOWN:
        if s.startswith(w):
            return w
    s = re.sub(r"\s*(방면|방향)$", "", s)
    s = re.sub(r"(?<=.)행$", "", s)
    return norm_station(s)


def norm_exit(v):
    """'3번 출구' · '3' · '3-1' · 3 → '3' · '3-1' (없으면 '')."""
    m = re.search(r"\d+(?:-\d+)?", str(v if v is not None else ""))
    return m.group(0).lstrip("0") or "0" if m else ""


def car_doors(v):
    """'4-2' · '4-2, 5-3' · '4번째 칸 2번 문' → [(4,2), (5,3)]."""
    out = []
    for a, b in re.findall(r"(\d+)\s*(?:-|번째\s*칸\s*|칸\s*|_|\.)\s*(\d+)", str(v or "")):
        out.append((int(a), int(b)))
    return out


def ok_cd(car, door):
    return car is not None and door is not None and 1 <= car <= 20 and 1 <= door <= 10


def parse_rows(items):
    """API 행들 → (rows, 통계). 순수 함수."""
    out, seen = set(), set()
    st = {"in": 0, "bad": 0, "dup": 0, "fac_unknown": []}
    for r in items or []:
        st["in"] += 1
        if not isinstance(r, dict):
            st["bad"] += 1
            continue
        l = fx_line(_first(r, COL_LINE))
        s = norm_station(_first(r, COL_STN))
        d = norm_dir(_first(r, COL_DIR))
        x = norm_exit(_first(r, COL_EXIT))
        found = []   # (f, car, door)
        fac_raw = _first(r, COL_FAC)
        if fac_raw:
            f = fac_code(fac_raw)
            if not f and fac_raw not in st["fac_unknown"] and len(st["fac_unknown"]) < 5:
                st["fac_unknown"].append(fac_raw[:20])
            cds = car_doors(_first(r, COL_CARDOOR))
            if not cds:
                cds = [(lead_int(_first(r, COL_CAR)), lead_int(_first(r, COL_DOOR)))]
            found = [(f, c, dr) for c, dr in cds]
        else:   # ② 시설별 열
            for k, v in r.items():
                f = fac_code(k)
                if f and k not in COL_FAC:
                    found += [(f, c, dr) for c, dr in car_doors(v)]
        good = [(f, c, dr) for f, c, dr in found if f and ok_cd(c, dr)]
        if not (l and s) or not good:
            st["bad"] += 1
            continue
        for f, c, dr in good:
            k = (l, s, d, f, c, dr, x)
            if k in seen:
                st["dup"] += 1
                continue
            seen.add(k)
            out.add(k)
    rows = [{"l": l, "s": s, "d": d, "car": c, "door": dr, "f": f, "x": x}
            for l, s, d, f, c, dr, x in sorted(out)]
    st["rows"] = len(rows)
    if not st["fac_unknown"]:
        del st["fac_unknown"]
    return rows, st


AUTH_WORDS = ("SERVICE_KEY_IS_NOT_REGISTERED", "SERVICE_ACCESS_DENIED", "SERVICE_KEY_IS_NULL",
              "UNREGISTERED_IP", "DEADLINE_HAS_EXPIRED", "Unauthorized", "등록되지 않은", "인증", "활용신청")
AUTH_CODES = ("20", "30", "31", "32", "33")


def is_auth_error(status, body):
    """공공데이터포털 인증·미신청 오류: HTTP 401/403, 본문(XML·글) 「SERVICE_KEY_IS_NOT_REGISTERED…」, 결과 코드 20·30~33."""
    if status in (401, 403):
        return True
    if isinstance(body, str):
        return any(w in body for w in AUTH_WORDS)
    if isinstance(body, dict):
        code = _find(body, ("resultCode", "returnReasonCode", "code"))
        if code is not None and str(code).strip() in AUTH_CODES:
            return True
        msg = str(_find(body, ("resultMsg", "returnAuthMsg", "errMsg", "msg", "message")) or "")
        return any(w in msg for w in AUTH_WORDS)
    return False


def _find(obj, names, depth=0):
    """사전 안 어디든 첫 names 값."""
    if depth > 6:
        return None
    if isinstance(obj, dict):
        for n in names:
            if n in obj and not isinstance(obj[n], (dict, list)):
                return obj[n]
        for v in obj.values():
            r = _find(v, names, depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj[:3]:
            r = _find(v, names, depth + 1)
            if r is not None:
                return r
    return None


def find_items(obj, depth=0):
    """응답 안의 첫 「사전들의 목록」(item이 사전 하나면 [그것])."""
    if depth > 6 or obj is None:
        return []
    if isinstance(obj, list):
        if obj and all(isinstance(v, dict) for v in obj):
            return obj
        return []
    if isinstance(obj, dict):
        for k in ("item", "items", "data", "row", "rows", "list"):
            v = obj.get(k)
            if isinstance(v, list) and v and all(isinstance(e, dict) for e in v):
                return v
            if k == "item" and isinstance(v, dict):
                return [v]
        for v in obj.values():
            if isinstance(v, (dict, list)):
                r = find_items(v, depth + 1)
                if r:
                    return r
    return []


class Pager:
    """오퍼레이션별 쪽 받기. offline(dict: '<op>?pageNo=N&numOfRows=1000' → 응답, {"_http":404}나 글자도 됨)이면 그것만.
    키 값은 기록·캐시 이름에 넣지 않음. 반환: 응답(dict) 또는 None(없음·404)."""

    def __init__(self, offline=None, cache_dir=None, max_calls=MAX_CALLS, key=None):
        self.offline = offline
        self.cache_dir = cache_dir
        self.max_calls = max_calls
        self.key = key
        self.calls = 0

    def get(self, op, page):
        k = "%s?pageNo=%d&numOfRows=%d" % (op, page, PER_PAGE)
        if self.offline is not None:
            resp = self.offline.get(k)
            status = resp.get("_http", 200) if isinstance(resp, dict) else 200
            if is_auth_error(status, resp):
                raise AuthError("HTTP %s" % status)
            return resp if isinstance(resp, dict) and "_http" not in resp else None
        path = None
        if self.cache_dir:
            path = os.path.join(self.cache_dir, "fastexit-" + hashlib.sha1(k.encode()).hexdigest() + ".json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        if self.calls >= self.max_calls:
            print("fastexit: 호출 한도 %d" % self.max_calls, flush=True)
            return None
        q = urllib.parse.urlencode({"serviceKey": self.key, "pageNo": page, "numOfRows": PER_PAGE,
                                    "dataType": "JSON", "_type": "json"})
        url = API + op + "?" + q
        data = None
        for attempt in range(2):
            self.calls += 1
            status, body = 0, None
            try:
                with urllib.request.urlopen(url, timeout=20) as r:
                    status, text = r.status, r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:   # 키가 든 URL은 남기지 않음
                status = e.code
                try:
                    text = e.read().decode("utf-8", "replace")
                except Exception:  # noqa: BLE001
                    text = ""
            except Exception as e:  # noqa: BLE001
                print("fastexit: 연결 오류 %s (%s)" % (type(e).__name__, op or "/"), flush=True)
                time.sleep(1)
                continue
            try:
                body = json.loads(text)
            except ValueError:
                body = text
            if is_auth_error(status, body):
                raise AuthError("HTTP %s %s" % (status, op or "/"))
            if status == 200 and isinstance(body, dict):
                data = body
                break
            print("fastexit: %s → HTTP %s %s" % (op or "/", status,
                                                 "JSON 아님" if isinstance(body, str) else ""), flush=True)
            if status in (404, 400, 405, 500) or isinstance(body, str):
                break
            time.sleep(1)
        if data is not None and path:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        return data


def fetch_all(pager, ops=OPS):
    """오퍼레이션을 차례로 시도, 행이 나온 첫 것만 끝까지. → (items, 쓴 op)."""
    for op in ops:
        items, page = [], 1
        while True:
            resp = pager.get(op, page)
            got = find_items(resp)
            items += got
            try:
                total = int(_find(resp, ("totalCount", "total_count", "list_total_count")) or 0)
            except (TypeError, ValueError):
                total = 0
            if not got or page * PER_PAGE >= total or page >= 50:
                break
            page += 1
        print("fastexit: 오퍼레이션 %s → %d행" % (op or "(기본 주소)", len(items)), flush=True)
        if items:
            return items, op
    return [], None


def build(out_dir, pager):
    try:
        items, used = fetch_all(pager)
    except AuthError as e:
        print("fastexit: 인증 오류·활용신청 안 됨(15143840 활용신청 필요) → 건너뜀 (%s)" % e, flush=True)
        return None
    if not items:
        print("fastexit: 받은 행 없음(오퍼레이션 이름 확인 필요) → 건너뜀", flush=True)
        return None
    cols = sorted(items[0].keys())
    print("fastexit: 첫 행 열 이름 %s" % json.dumps(cols, ensure_ascii=False), flush=True)
    rows, st = parse_rows(items)
    if not rows:
        print("fastexit: 읽을 수 있는 행 없음 → 건너뜀 %s" % json.dumps(st, ensure_ascii=False), flush=True)
        return None
    tdir = os.path.join(out_dir, "transit")
    os.makedirs(tdir, exist_ok=True)
    with open(os.path.join(tdir, "fastexit.json"), "w", encoding="utf-8") as f:
        json.dump({"v": 1, "src": SRC, "rows": rows}, f, ensure_ascii=False, separators=(",", ":"))
    st.update({"op": used, "calls": pager.calls, "cols": cols, "lines": sorted({r["l"] for r in rows})})
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", help="fastexit_raw.json('<op>?pageNo=N&numOfRows=1000' → 응답) — 시험용")
    ap.add_argument("--cache", help="받은 응답 저장 폴더")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS)
    a = ap.parse_args()
    offline = None
    if a.offline:
        with open(a.offline, encoding="utf-8") as f:
            offline = json.load(f)
    key = os.environ.get("DATA_GO_KR_KEY")
    if offline is None and not key:
        print("fastexit: DATA_GO_KR_KEY 없음 → 건너뜀", flush=True)
        return 0
    st = build(a.out, Pager(offline, a.cache, a.max_calls, key))
    if st:
        print("fastexit:", json.dumps(st, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
