#!/usr/bin/env python3
"""이쪽이에요 / This Way — 지하철 빠른 환승(몇 번째 칸·몇 번 문) 목록 만들기 (표준 라이브러리만).

출처: 공공데이터포털 「국토교통부_철도역 빠른 환승 정보」(15151816, 이용허락범위 제한 없음, 연 1회 갱신)
  OpenAPI(odcloud): https://api.odcloud.kr/api/15151816/v1/uddi:<id>?page=&perPage=&serviceKey=
    uddi:b8bda9da-3261-4363-a404-e12aa91a7b7f  (_20261113판, 먼저 시도)
    uddi:e9c2bb71-05e8-4767-8397-9df787ee70f6  (_20250923판, 앞 판이 안 되면)
  응답: {"page","perPage","totalCount","currentCount","matchCount","data":[{…}]}
  행 열(두 판이 조금 다름 — 여러 이름을 받음):
    철도운영기관명 · 노선명 · 역명 · 종착역명 · 환승철도운영기관(명) · 환승선(명) · 환승이후역명 · 환승기점역명 · 차량순서 · 차량출입문번호
  키: DATA_GO_KR_KEY (공공데이터포털 일반 인증키 — 이 데이터셋 OpenAPI 활용신청이 따로 필요). 없거나 인증·미신청 오류면 한 줄 남기고 건너뜀.

출력: <out>/transit/fastxfer.json
  {"v":1,"src":"…","rows":[{"l":"2호선","s":"강남","to":"성수","x":"신분당선","car":3,"door":2}, …]}
  "xn"(있으면) = 갈아탄 뒤 첫 역 — 갈아탈 노선 방향마다 칸·문이 다를 때 고름.
  API가 안 되면(키 없음·활용신청 안 됨) 저장소 data/fastxfer_20261113.csv(파일데이터 판, HS 12-12)를 씀.
  l·x = build_transit.py 지하철 노선 이름과 같은 규칙(norm_line + MASTER_LINE_ALIAS), s·to = norm_station(괄호·끝 「역」 뺌).
  읽을 수 없는 행은 건너뜀, (l, s, to, x) 같으면 처음 것만.

사용:
  python3 tools/build_fastxfer.py --out site --cache /tmp/transit_raw            # 실제(Actions)
  python3 tools/build_fastxfer.py --out /tmp/t --offline tests/transit_fixture/fastxfer_raw.json
"""
import argparse
import csv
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
from build_transit import MASTER_LINE_ALIAS, norm_line, norm_station  # noqa: E402

SRC = "국토교통부_철도역 빠른 환승 정보 (공공누리/이용허락범위 제한 없음)"
API = "https://api.odcloud.kr/api/15151816/v1/"
UDDIS = ("uddi:b8bda9da-3261-4363-a404-e12aa91a7b7f",   # _20261113
         "uddi:e9c2bb71-05e8-4767-8397-9df787ee70f6")   # _20250923
PER_PAGE = 1000
MAX_CALLS = 10          # 전체 약 1,050행 → 보통 2번

COL_OPR = ("철도운영기관명", "철도운영기관", "운영기관")
COL_LINE = ("노선명", "노선", "호선", "LN_NM")
COL_STN = ("역명", "환승역", "환승역명", "STIN_NM")
COL_TO = ("종착역명", "종착역", "진행방향", "방향", "TMN_PRPR_STIN_CD")
COL_X = ("환승선명", "환승선", "환승노선", "환승노선명", "환승호선", "CHTN_LN_CD")
COL_XN = ("환승이후역명", "환승후역명")
COL_XOPR = ("환승철도운영기관명", "환승철도운영기관")
COL_CAR = ("차량순서", "칸", "칸번호", "차량번호", "CAR_ORDR")
COL_DOOR = ("차량출입문번호", "출입문번호", "문", "문번호", "출입문", "CAR_ETRC_NO")

# 서울·수도권이 아닌 운영기관 — 「1호선」 같은 이름이 서울 노선과 겹치므로 뺌(지금 서울만, HS 12-08)
NON_CAPITAL = ("부산", "대구", "광주", "대전", "김해")


class AuthError(Exception):
    pass


def _first(row, names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return str(v).strip()
    return ""


def lead_int(v):
    """'3' · 3 · '3.0' · '3번째' · '03' → 3 (모르면 None)."""
    m = re.match(r"\s*0*(\d+)", str(v if v is not None else ""))
    return int(m.group(1)) if m else None


def fx_line(name, operator=""):
    """노선 이름 → routes.json 지하철 이름. '2' · '02호선' · '서울 2호선' · '수도권 2호선' → '2호선',
    '분당선' → '수인분당선', '경의중앙선' → '경의선', 인천교통공사 '1호선' → '인천선'. 모르면 그대로(빈 것은 '')."""
    s = str(name or "").strip()
    if not s:
        return ""
    for pre in ("수도권 ", "서울 ", "서울지하철 ", "서울 지하철 ", "도시철도 ", "지하철 "):
        if s.startswith(pre):
            s = s[len(pre):].strip()
    s = s.replace(" ", "")
    s = CSV_LINE.get(s, s)
    if s.isdigit():
        s += "호선"
    s = norm_line(s)
    if "인천" in str(operator or "") and re.fullmatch(r"[12]호선", s):
        s = "인천" + s
    return MASTER_LINE_ALIAS.get(s, s)


# 파일데이터 CSV(20261113판)의 짧은 노선 이름 → routes.json 이름
CSV_LINE = {"경강": "경강선", "경춘": "경춘선", "경의중앙": "경의선", "수인분당": "수인분당선",
            "우이신설": "우이신설경전철", "용인에버라인": "용인경전철", "동해": "동해선", "자기부상": "인천공항자기부상"}


def capital(operator):
    op = str(operator or "")
    return not any(k in op for k in NON_CAPITAL)


def parse_rows(items):
    """odcloud data 행들 → (rows, 통계). 순수 함수."""
    out, seen = [], set()
    st = {"in": 0, "bad": 0, "dup": 0, "other_region": 0}
    for r in items or []:
        st["in"] += 1
        if not isinstance(r, dict):
            st["bad"] += 1
            continue
        opr = _first(r, COL_OPR)
        if not capital(opr) or not capital(_first(r, COL_XOPR)):
            st["other_region"] += 1
            continue
        l = fx_line(_first(r, COL_LINE), opr)
        x = fx_line(_first(r, COL_X), _first(r, COL_XOPR))
        s = norm_station(_first(r, COL_STN))
        to = norm_station(_first(r, COL_TO))
        car, door = lead_int(_first(r, COL_CAR)), lead_int(_first(r, COL_DOOR))
        if not (l and x and s and to) or l == x or car is None or door is None \
                or not 1 <= car <= 20 or not 1 <= door <= 10:
            st["bad"] += 1
            continue
        xn = norm_station(_first(r, COL_XN))
        k = (l, s, to, x, xn)
        if k in seen:
            st["dup"] += 1
            continue
        seen.add(k)
        row = {"l": l, "s": s, "to": to, "x": x, "car": car, "door": door}
        if xn:
            row["xn"] = xn   # 갈아탄 뒤 첫 역(갈아탈 노선의 방향) — 같은 (l,s,to,x)라도 방향마다 칸이 다름
        out.append(row)
    st["rows"] = len(out)
    return out, st


def is_auth_error(status, body):
    """odcloud 인증·미신청 오류: HTTP 401/403, 또는 {"code": -4/-401…, "msg": "등록되지 않은 인증키…"}."""
    if status in (401, 403):
        return True
    if isinstance(body, dict) and "data" not in body and body.get("code") is not None:
        msg = str(body.get("msg") or body.get("message") or "")
        return to_neg(body.get("code")) or any(w in msg for w in ("인증", "등록되지", "활용신청", "SERVICE_KEY", "serviceKey"))
    return False


def to_neg(v):
    try:
        return int(v) < 0
    except (TypeError, ValueError):
        return False


class Pager:
    """odcloud 쪽 받기. offline(dict: '<uddi>?page=N' → 응답)이 있으면 그것만. 키 값은 기록·캐시 이름에 넣지 않음."""

    def __init__(self, offline=None, cache_dir=None, max_calls=MAX_CALLS, key=None):
        self.offline = offline
        self.cache_dir = cache_dir
        self.max_calls = max_calls
        self.key = key
        self.calls = 0

    def get(self, uddi, page):
        k = "%s?page=%d&perPage=%d" % (uddi, page, PER_PAGE)
        if self.offline is not None:
            resp = self.offline.get(k)
            if is_auth_error(0, resp):
                raise AuthError(str((resp or {}).get("msg", ""))[:60])
            return resp
        path = None
        if self.cache_dir:
            path = os.path.join(self.cache_dir, "fastxfer-" + hashlib.sha1(k.encode()).hexdigest() + ".json")
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        if self.calls >= self.max_calls:
            print("fastxfer: 호출 한도 %d" % self.max_calls, flush=True)
            return None
        url = API + uddi + "?" + urllib.parse.urlencode({"page": page, "perPage": PER_PAGE, "serviceKey": self.key})
        data = None
        for attempt in range(2):
            self.calls += 1
            status, body = 0, None
            try:
                with urllib.request.urlopen(url, timeout=20) as r:
                    status, body = r.status, json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:   # 키가 든 URL은 남기지 않음
                status = e.code
                try:
                    body = json.loads(e.read().decode("utf-8"))
                except Exception:  # noqa: BLE001
                    body = None
            except Exception as e:  # noqa: BLE001
                print("fastxfer: 연결 오류 %s" % type(e).__name__, flush=True)
            if is_auth_error(status, body):
                raise AuthError("HTTP %s %s" % (status, str((body or {}).get("msg", ""))[:60]))
            if status == 200 and isinstance(body, dict):
                data = body
                break
            if status == 404:
                break
            time.sleep(1)
        if data is not None and path:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        return data


def fetch_all(pager, uddis=UDDIS):
    """앞 판부터 시도, 행이 나오면 그 판만 끝까지. → (items, 쓴 uddi)."""
    for u in uddis:
        items, page = [], 1
        while True:
            resp = pager.get(u, page)
            got = (resp or {}).get("data") or []
            items += got
            total = int((resp or {}).get("totalCount") or 0)
            if not got or page * PER_PAGE >= total:
                break
            page += 1
        if items:
            return items, u
    return [], None


CSV_DEFAULT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fastxfer_20261113.csv")


def read_csv(path):
    """공공데이터포털 파일데이터 CSV(UTF-8 또는 CP949) → dict 행들. 숫자 열은 문자열 그대로(lead_int가 읽음)."""
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("CSV 글자 코드")
    return list(csv.DictReader(text.splitlines()))


def build(out_dir, pager, csv_path=None):
    """API(최신)를 먼저, 키가 없거나 인증 오류·빈 응답이면 저장소 안 CSV(파일데이터 판)로."""
    items, used = [], None
    if pager is not None:
        try:
            items, used = fetch_all(pager)
        except AuthError as e:
            print("fastxfer: 인증 오류·활용신청 안 됨(15151816 OpenAPI) (%s)" % e, flush=True)
    if not items and csv_path and os.path.exists(csv_path):
        items, used = read_csv(csv_path), "csv:" + os.path.basename(csv_path)
        print("fastxfer: 저장소 CSV 사용 %s (%d행)" % (used, len(items)), flush=True)
    if not items:
        print("fastxfer: 받은 행 없음 → 건너뜀", flush=True)
        return None
    rows, st = parse_rows(items)
    if not rows:
        print("fastxfer: 읽을 수 있는 행 없음 → 건너뜀 %s" % json.dumps(st, ensure_ascii=False), flush=True)
        return None
    tdir = os.path.join(out_dir, "transit")
    os.makedirs(tdir, exist_ok=True)
    with open(os.path.join(tdir, "fastxfer.json"), "w", encoding="utf-8") as f:
        json.dump({"v": 1, "src": SRC, "rows": rows}, f, ensure_ascii=False, separators=(",", ":"))
    st.update({"uddi": used, "calls": pager.calls if pager else 0, "lines": sorted({r["l"] for r in rows} | {r["x"] for r in rows})})
    # 진단: 받은 첫 행의 열 이름(값 없음)
    st["cols"] = sorted(items[0].keys()) if isinstance(items[0], dict) else []
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", help="fastxfer_raw.json('<uddi>?page=N&perPage=1000' → 응답) — 시험용")
    ap.add_argument("--cache", help="받은 응답 저장 폴더")
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS)
    ap.add_argument("--csv", default=CSV_DEFAULT, help="API가 안 될 때 쓸 파일데이터 CSV (빈 값이면 안 씀)")
    a = ap.parse_args()
    offline = None
    if a.offline:
        with open(a.offline, encoding="utf-8") as f:
            offline = json.load(f)
    key = os.environ.get("DATA_GO_KR_KEY")
    pager = Pager(offline, a.cache, a.max_calls, key) if (offline is not None or key) else None
    if pager is None:
        print("fastxfer: DATA_GO_KR_KEY 없음 → CSV만", flush=True)
    st = build(a.out, pager, a.csv or None)
    if st:
        print("fastxfer:", json.dumps(st, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
