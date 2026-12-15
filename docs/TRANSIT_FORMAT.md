# 대중교통 조각 v1.1 — 자세한 형식 (기준: docs/TRANSIT_CONTRACT.md)

이 문서는 약속(TRANSIT_CONTRACT.md)을 그대로 따르고 자세한 규칙만 더한다. 기준 코드: `tools/build_transit.py`(만들기) · `tools/transit_ref.py`(경로 계산) · 시험 벡터 `tests/transit_vectors.json`.

## 0. 어디서 만드나 (12-13, HS 12-12 22:23 「가능하면 모두 국내서버로」)
| 층 | 만드는 곳 | 기준 코드 |
|---|---|---|
| `transit/routes.json` · `transit/13/…` · `transit/holidays.json` · `transit/meta.json` | 서울 Supabase Edge Function `thisway-data-transit` | 이 저장소 `tools/build_transit.py` 를 옮긴 gil-arrow `supabase/functions/_shared/data_transit.mjs` |
| `transit/fastxfer.json` | `thisway-data-fastxfer` | `build_fastxfer.py` → `data_fastx.mjs` |
| `transit/fastexit.json` | `thisway-data-fastexit` | `build_fastexit.py` → `data_fastx.mjs` |
| `access/seoul.json` · `access/meta.json` | `thisway-data-access` | `build_access.py` → `data_access.mjs` |
| `poi/kr_std.json` · `poi/meta.json` · `poi/light/…` | `thisway-data-poi` | `build_poi_std.py` → `data_poi.mjs` |
| `intercity/stations.json` · `intercity/meta.json` | `thisway-data-intercity`(TAGO 목록) + 이 저장소 build-tiles 의 `osm/stations.json`(OSM 위치, `tools/build_osm_stations.py`) | `build_intercity.py` → `data_intercity.mjs` |
| `tiles/` · `exits/` · `base/` · `osm/` (OSM 자료) | 이 저장소 GitHub Actions(build-tiles·build-base) → 서울 저장소로 옮김 | |

- 공공데이터포털·서울 열린데이터광장 자료는 **GitHub 을 거치지 않음**: 서울 함수가 받고(캐시는 비공개 버킷 `thisway-data-state`), 결과를 공개 버킷 `thisway-map` 의 **같은 경로**에 둠 → 주소 `https://dpuhpcgtkddsxoeinzxp.supabase.co/storage/v1/object/public/thisway-map/<경로>`. 아래 장의 형식은 그대로(옮긴 JS 가 같은 픽스처로 파이썬과 바이트 단위로 같은 파일을 만듦 — gil-arrow `supabase/test/data_builders.test.mjs`).
- 키: Supabase Edge Function 비밀값 `DATA_GO_KR_KEY` · `SEOUL_OPENAPI_KEY`(이 저장소의 GitHub 비밀값은 더 안 씀). 일정: pg_cron 매일 서울 01~06시 10분마다, 하루 한도·시간 한도면 다음 tick·다음 밤에 이어 받음(자세히 gil-arrow `supabase/README.md`).
- 파이썬 도구(`tools/build_transit.py` 등)는 **형식·규칙의 기준**으로 남김(시험만 돌림, 실제 호출은 안 함). 규칙을 바꾸면 파이썬·JS 를 같이 바꾸고 gil-arrow `supabase/test/fixtures/data/make_expected.py` 로 정답을 다시 만듦.

## 1. 파일과 주소
| 파일 | 내용 | 크기 목표(서울+경기) |
|---|---|---|
| `transit/routes.json` | 노선 전부(방향별 정류장 id 순서·구간 초·배차·첫차/막차) | 원본 ≤ 4 MB, gzip ≤ 1 MB |
| `transit/13/{x}/{y}.json` | z13 정류장 조각(정류장·지나는 노선·환승) | 합계 ≤ 6 MB, 조각 하나 ≤ 150 KB |
| `transit/meta.json` | 만든 날·출처·개수·크기·받기 기록(`exits`, `holidays_years` 포함) | 작음 |
| `transit/fastxfer.json` (12-10) | 지하철 빠른 환승(몇 번째 칸·몇 번 문) — 7장 | 작음(약 1천 행) |
| `transit/fastexit.json` (12-10) | 지하철 빠른 하차(내릴 역 계단·에스컬레이터·엘리베이터에 가까운 칸·문) — 8장 | 작음 |
| `access/seoul.json` (12-12) | 서울 걷기 접근성(엘리베이터·리프트·횡단보도·육교·지하보도·쉼터·역 편의시설) — 9장, 기록 `access/meta.json` | 약 1~2 MB(횡단보도가 대부분) |
| `transit/holidays.json` (v1.1) | 공휴일 목록 `{"v":1,"years":[2026,2027],"days":{"YYYY-MM-DD":"이름"}}` — 원본 `data/holidays_kr.json` | 작음 |

- 주소: `https://dpuhpcgtkddsxoeinzxp.supabase.co/storage/v1/object/public/thisway-map/transit/...` (예전 gh-pages 와 같은 경로, 0장). 404·400 = 자료 없음.
- 모든 화면에 「출처: 공공데이터포털·서울 열린데이터광장(공공누리 1유형)」 표시(routes.json `attr`).
- 달마다 다시 만듦(서울 1일부터, 0장). 앱은 `made`가 바뀌면 받은 조각을 버리고 다시 받음.

## 2. id 규칙 (문자열)
| 머리 | 뜻 | 출처 값 |
|---|---|---|
| `S` + 정류소ID | 서울 버스 정류장 | ws.bus.go.kr `station`(노드 ID). 정류장 번호(`arsId`)는 `no` |
| `T` + nodeid | TAGO 버스 정류장(경기 등) | TAGO `nodeid`, `no` = `nodeno` |
| `M` + 역코드 | 지하철역(호선별로 다름) | 서울 `STATION_CD` |
| `B` + busRouteId | 서울 버스 노선 | |
| `T` + routeid | TAGO 버스 노선 | |
| `L` + 호선 | 지하철 호선(예 `L2호선`) | |

실시간 도착(1단계)을 붙일 때 `S`/`T` 뒤 값과 `no`를 그대로 API에 씀.

## 3. routes.json
약속 그대로: `{"v":1,"made","attr","routes":[{id,name,type,color,dirs:[{to,stops,run}],hw:{wk,sa,su},first,last}]}`
- `dirs`: 버스는 회차지 기준 [가는 길, 오는 길](회차지는 양쪽에 들어감, 회차지 없으면 한 방향). TAGO는 `updowncd` 0·1. 지하철은 호선마다 [본선 정방향, 역방향] + 지선마다 [정, 역]. 순환선(2호선)은 처음 역으로 닫힘.
- `run[i]`(초) 어림값 v1: 버스 `max(30, rnd(직선×1.3/4.5 + 15))`, 지하철 `max(60, rnd(직선/10 + 25))`.
- `hw`(분) `[출퇴근, 그 밖]`: 서울 버스는 `term` 하나 → 둘 다 같음, 토 = rnd(×1.2)·일 = rnd(×1.3) 어림. TAGO는 평일·토·일 값(없으면 같은 어림). 지하철 v1 = 표(2호선 [3,6]/[5,7]/[6,8], 그 밖 [4,7]/[6,8]/[7,9]) — 시간표 자료를 붙이면 바꿈. `null`이나 0 = 그날 안 다님.
- `first`/`last` "HH:MM"(첫 정류장 출발 기준). v1.1: 만들 때 막차가 첫차보다 이르면 **+24시간으로 적음**
  (원본 00:30 → `"24:30"`, 심야 23:30~04:00 → `"23:30"`/`"28:00"`). 그래서 HH는 24~29일 수 있음. 앱은 HH×3600+MM×60.

## 4. 정류장 조각 `transit/13/{x}/{y}.json`
약속 그대로: `{"v":1,"z":13,"x","y","stops":[{id,n,ne?,a,o,k,r,no?}],"xfer":[[from,to,초]]}`
- 정류장은 좌표가 든 조각에만. `r` = 지나는 노선 id(정렬). `ne`·`no`는 있을 때만.
- `xfer`는 from 정류장의 조각에 둠(양방향 따로 적음):
  - 걷기: 직선×1.3을 rnd한 m ≤ 300 → 초 = rnd(m/0.9). 정류장마다 가까운 8곳까지.
  - 지하철 같은 역: 둘 다 subway, 역 이름(괄호·끝 「역」 뺀 것) 같고 직선 600 m 안 → 240초.
- **출구 `ex`(v1.1, 지하철 정류장만, 있을 때만)**: `"ex":[["1",37575396,126988346,0],["4",…,…,1]]`
  = [출구 번호(문자열, 예 "2-1"), 위도×1e6, 경도×1e6, flags]. flags 비트: 1 엘리베이터, 2 에스컬레이터.
  번호 순(앞 숫자, 뒤 숫자). 같은 역 다른 호선 정류장(예 M0902·M0302)은 같은 출구 목록을 가짐.
  - 출구 ↔ 역: 역 코드(M+코드)가 맞거나, 역 이름(norm_station) 같고 직선 400 m 안인 지하철 정류장 모두.
  - 엘리베이터 위치 → 같은 역 출구 중 직선 40 m 안 가장 가까운 출구에 비트 1. 출구 번호가 적힌 엘리베이터는 그 번호 출구에.
    둘 다 아니면 버림(역 안 승강장↔대합실 엘리베이터일 수 있음).
  - `ex`가 없는 역은 역 좌표로 걷기(v1과 같음).

## 5. 경로 계산 (transit_ref.py 맨 위 규칙이 정답)
- 조각: 출발·도착 z13 사각형 + 사방 1조각. 그 안 정류장만 타기·내리기·환승·걷기 가능.
- **운행일(v1.1)**: 04:00 ~ 다음날 03:59. 입력 00:00–03:59 → 앞날 운행일의 24:00+(t0 = 초 + 86400, 00:10 → 87000).
  `date`를 주면 운행일 날짜 = date(00–03시면 하루 전), `day = day_type(운행일 날짜)`;
  `day_type` = holidays.json에 있으면 `su` → 일요일 `su` → 토요일 `sa` → 그 밖 `wk`. date 없이 day만 주면 그 day를 그대로 씀.
- 배차 기반 RAPTOR, 탄 횟수 1~3(환승 최대 2). 기다림 = 배차×30초, 출퇴근 07–09·17–19(t mod 86400).
- 운행: i번째 정류장에서 `first+off_i ≤ t ≤ last+off_i` **또는** `first+off_i ≤ t−86400 ≤ last+off_i`(새벽 03시대 첫차 노선용).
  아무것도 못 타면 걷기만(1200 m 안) 또는 빈 목록.
- **출구 고르기(v1.1)**: 출발 걷기(출발지 ↔ 탈 역)·도착 걷기(내린 역 ↔ 목적지)에서 역에 `ex`가 있으면 역 좌표 대신 출구 좌표.
  출구마다 d = rnd(직선×1.3), best = 최소 d. 엘리베이터(flags&1) 출구 중 d ≤ best+150 이고 d ≤ 600 인 것이 있으면 그중
  (d, 목록 순서) 최소, 없으면 전체 (d, 목록 순서) 최소. 걷는 m = 그 d. 환승 걷기(xfer)는 출구 안 씀.
- 걷기: 직선×1.3, 0.9 m/s(WalkPace로 바꿀 수 있음; xfer 초도 같은 비율로), 출발·도착 각 600 m, 걷기만은 1200 m까지 후보.
- 점수(초) = 걸린 시간 + 걷는 초×0.5 + 환승×480. 탄 횟수별 가장 좋은 것 → 적게 탄 것보다 **빨라야** 남김 → 점수 순 최대 3개.
- 결과 `options[]`: `legs`, `rides`, `transfers`, `totalMin`/`totalSec`, `score`/`scoreSec`, `walkM`, `walkMin`, `arrive`.
  - walk: `{"leg":"walk","to":정류장 id|"dest","m","min","s"}`(환승 걷기는 `"xfer":true`).
    출구를 쓴 걷기엔 `"exit":"4","exit_flags":1` 추가(출발 걷기 = 탈 역 출구, 도착 걷기 = 내린 역 출구).
  - ride: `{"leg":"ride","route","name","type","board","alight","board_n","alight_n","stops","wait"(분),"hw","min","s","dir_to"}`
- 분 = rnd(초/6)/10. 세 앱은 `tests/transit_vectors.json`의 초 값(`s`, `totalSec`, `scoreSec`)까지 같아야 함.
  v1.1 벡터: 케이스에 `date`가 있으면 그것으로(공휴일 = `transit_fixture/transit/holidays.json`), `day_type_cases`
  (date·time → service_date·day·t0)도 맞출 것.
- **도착 시각 맞추기(v1.2, HS 12-08 00:59)** `latest_departure(o, d, date, arrive_by)`: A = arrive_by 초(date 00:00 기준),
  출발 D = A−180분 … A를 5분 간격(37번)으로 plan(date + ⌊D/86400⌋일, D mod 86400) — 운행일·공휴일·자정 규칙 그대로.
  도착 D+totalSec ≤ A 인 option만, 노선 조합(ride route id 차례, 걷기만 = 빈 조합)마다 (출발 늦은 것 → 환승 적은 것 →
  totalSec → scoreSec) 최선 하나, 같은 순서(같으면 조합 사전순)로 최대 3개, 없으면 `[]`.
  항목 = option + `depart_date`·`depart`·`arrive_date`·`arrive`(실제 날짜의 HH:MM). 기다림이 배차/2 어림이라
  화면에 「여유 있게 5~10분 일찍」. 벡터 `arrive_by_cases`(8개).
- 실시간 도착: v1.1에도 없음(HS 서버 결정 전). 자리만 — ride 다리 `board`(S/T 뒤 값)·정류장 `no`로 나중에 조회,
  결과 키 `rt`는 예약(지금 안 씀). 앱은 모르는 키를 무시.

## 6. 출처 (키는 Supabase 비밀값으로만, 0장)
| 자료 | 주소·동작 | 키 |
|---|---|---|
| 서울 버스 노선·경유 정류소 | 공공데이터포털 「서울특별시_노선정보조회 서비스」 `ws.bus.go.kr/api/rest/busRouteInfo/getBusRouteList?strSrch=0…9`, `getStaionByRoute?busRouteId=` (`resultType=json`) | DATA_GO_KR_KEY |
| 경기 등 버스 | 공공데이터포털 「국토교통부_(TAGO)_버스노선정보」 `apis.data.go.kr/1613000/BusRouteInfoInqireService/getCtyCodeList · getRouteNoList · getRouteInfoIem · getRouteAcctoThrghSttnList` (`_type=json`, 도시코드 31xxx) | DATA_GO_KR_KEY |
| 지하철역 좌표 | 서울 열린데이터광장 「서울시 역사마스터 정보」 `subwayStationMaster` | SEOUL_OPENAPI_KEY |
| 지하철 외부코드·영문 이름 | 서울 열린데이터광장 「서울시 지하철역 정보 검색(역명)」 `SearchInfoBySubwayNameService` | SEOUL_OPENAPI_KEY |
| 지하철역 엘리베이터 위치(v1.1) | 서울 열린데이터광장 「서울시 지하철역 엘리베이터 위치정보」(공공데이터포털 15098158에도 등록). 서비스 이름 기본 `tbTraficElvtr` — **이 작업 환경에선 API에 닿지 않아 확인 못 함**, 첫 실행 meta `log.elev_rows`로 확인 | SEOUL_OPENAPI_KEY |
| 지하철 출입구 번호·좌표(v1.1) | 서울 열린데이터광장 지하철 출입구 위치 자료 — **서비스 이름 미확인이라 기본은 안 받음**(`SEOUL_EXIT_SERVICE = ""`). 열린데이터광장 데이터셋 「Open API」 탭의 서비스 이름을 `--exit-service`(또는 환경 변수 `SEOUL_EXIT_SERVICE`, 비밀 아님)로 주면 받음 | SEOUL_OPENAPI_KEY |
| 공휴일(v1.1) | `data/holidays_kr.json` — 관공서의 공휴일에 관한 규정(2026-04-28 개정: 노동절·제헌절, 대체공휴일 적용)·우주항공청 2027 월력요항·2026-06-03 지방선거. 해마다 다음 해를 추가 | 없음 |

- 출구·엘리베이터 응답 필드는 여러 이름을 받음(`parse_exit_rows`): 역 `SBWY_STN_NM|STATION_NM|STN_NM|BLDN_NM`, 코드 `SBWY_STN_CD|STATION_CD|STN_CD`,
  좌표 `NODE_WKT "POINT(경도 위도)"|LAT/LOT|YCRD/XCRD|LAT/LNG`, 번호 `EXIT_NO|ENTRC_NO|EXIT_NM|ENTRC_NM`(글자 속 숫자 「3번 출입구」→"3"),
  출구 행의 `ELVTR_YN`/`ESCLTR_YN`(Y면 비트). 1000행씩 `list_total_count`까지.

- 키가 없으면 그 출처를 건너뜀. 노선이 하나도 없으면 transit 폴더를 안 씀(걷는 길 조각은 그대로).
- 호출 수(대략): 서울 버스 10 + 노선 수(약 600) · TAGO 경기 1 + 도시 31 + 노선×2(수천) · 서울 열린데이터 2 + 출구·엘리베이터 각 1~3. `--max-calls 9000`, 응답은 Actions 캐시(같은 달 재실행 때 이어서).

## 7. 지하철 빠른 환승 `transit/fastxfer.json` (12-10, HS 「몇 번째 문에 서는 게 환승이 빠른지」)
```json
{"v":1,"src":"국토교통부_철도역 빠른 환승 정보 (공공누리/이용허락범위 제한 없음)",
 "rows":[{"l":"2호선","s":"강남","to":"성수","x":"신분당선","car":3,"door":2}]}
```
- 뜻: `l` 노선에서 `to` 방면으로 타고 가다 `s` 역에서 `x` 노선으로 갈아탈 때, `car`번째 칸 `door`번 문에서 내리면 환승 계단이 가깝다.
- `l`·`x` = routes.json 지하철 `name`과 같은 규칙(`norm_line` + `MASTER_LINE_ALIAS`: 「02호선」·「2」→「2호선」, 분당선→수인분당선, 경의중앙선→경의선, 공항철도1호선→공항철도, 인천교통공사 1호선→인천선). `s`·`to` = `norm_station`(괄호·끝 「역」 뺌, 「서울역」→「서울」).
- `xn`(있으면, 12-12) = 갈아탄 뒤 첫 역(갈아탈 노선 방향). 같은 (l, s, to, x)라도 방향마다 칸·문이 다름(예: 김포공항 공항철도→5호선 개화산 쪽 3-4, 송정 쪽 6-4). 앱은 다음 다리의 둘째 역·방향 이름과 맞춰 고르고, 못 고르면 말하지 않음. 옛 앱은 `xn`을 몰라도 됨(그때는 한 가지로 정해질 때만 말함).
- (l, s, to, x, xn)이 같은 행은 처음 것만. 칸·문이 숫자가 아니거나(앞 숫자만 읽음, 칸 1~20·문 1~10), 이름이 비거나, l = x면 뺌. 부산·대구·광주·대전·김해 운영기관 행은 뺌(지금 서울만, 이름이 서울 노선과 겹침).
- 앱 쓰는 법: ride 다리(지하철) 다음에 다른 지하철 ride가 오면 키 (앞 다리 `name`, 내릴 역 이름(norm_station), 앞 다리 `dir_to`(norm_station), 다음 다리 `name`)로 찾음 → 「3번째 칸 2번 문 쪽에 타세요」. 없으면 말하지 않음. 파일이 없으면(404) 그 안내만 빠짐.
- API 활용신청이 안 됐거나 키가 없으면 저장소 `data/fastxfer_20261113.csv`(파일데이터 판, UTF-8로 바꿔 넣음, HS 12-12)를 씀. 이 CSV의 짧은 노선 이름(경강·경춘·경의중앙·수인분당·우이신설·용인에버라인)은 `CSV_LINE`으로 바꿈. 다음 판(2027-11 예정)이 나오면 파일만 바꿔 넣기.
- 출처: 공공데이터포털 「국토교통부_철도역 빠른 환승 정보」(15151816, 연 1회 갱신, 이용허락범위 제한 없음).
  OpenAPI `https://api.odcloud.kr/api/15151816/v1/uddi:b8bda9da-3261-4363-a404-e12aa91a7b7f`(_20261113판, 먼저) →
  안 되면 `uddi:e9c2bb71-05e8-4767-8397-9df787ee70f6`(_20250923판). `?page=N&perPage=1000&serviceKey=` (JSON 기본).
  응답 `{"page","perPage","totalCount","currentCount","matchCount","data":[…]}`. 행 열: 철도운영기관명 · 노선명 · 역명 · 종착역명 ·
  환승철도운영기관(명) · 환승선(명) · 환승이후역명 · 환승기점역명 · 차량순서 · 차량출입문번호 (두 판이 괄호 부분만 다름, 둘 다 받음).
  키 `DATA_GO_KR_KEY` — **이 데이터셋 OpenAPI 활용신청이 따로 필요**. 키가 없거나 인증·미신청 오류(HTTP 401/403, `code` 음수·「등록되지 않은 인증키」)면 한 줄 남기고 건너뜀.
  호출 한도 10번(보통 2번), 응답은 transit 캐시 폴더에 `fastxfer-<sha1>.json`.
- 만들기 `tools/build_fastxfer.py`, 시험 `tests/test_fastxfer.py`(픽스처 `tests/transit_fixture/fastxfer_raw.json`).
- 주의: 환승이후역명·환승기점역명(갈아탄 노선의 방향)은 v1에 넣지 않음 → 갈아탄 노선 방향에 따라 칸이 다르면 처음 행만 남음. 실제 자료를 보고 필요하면 v2에 `xto`를 더함(관리자 창 약속 먼저).

## 8. 지하철 빠른 하차 `transit/fastexit.json` (12-10)
```json
{"v":1,"src":"서울교통공사_빠른하차정보(공공데이터포털)",
 "rows":[{"l":"3호선","s":"압구정","d":"오금","car":4,"door":2,"f":"L","x":"3"}]}
```
- 뜻: `l` 노선을 `d` 방면으로 타고 가다 `s` 역에서 내릴 때, `car`번째 칸 `door`번 문으로 내리면 `f` 시설이 가깝다(`x` = 그 시설로 이어지는 출구 번호, 모르면 "").
- `f`: `L` 엘리베이터(승강기·EV) · `E` 에스컬레이터(ES) · `S` 계단. 다른 시설(무빙워크 등)은 뺌(기록 `fac_unknown`에 앞 5개).
- `l` = 7장과 같은 `fx_line` 규칙(routes.json 지하철 `name`). `s` = `norm_station`(괄호·끝 「역」 뺌).
  `d` = 받은 방면에서 끝 「방면/방향/행」·「역」을 뺀 역 이름, 또는 받은 그대로 「상행/하행/내선/외선/상선/하선」, 없으면 "".
  `x` = 글자 속 첫 「숫자(-숫자)」(「3번 출구」→"3", 「3-1」 그대로).
- 칸·문: 「4-2」 한 칸(여럿이면 「2-1, 8-4」 → 행 둘), 「4번째 칸 2번 문」, 또는 칸·문 열 따로(앞 숫자). 칸 1~20·문 1~10만.
  행 모양 두 가지: ① 시설 종류 열 + 칸문 열 ② 시설별 열(「계단」:"3-2", 「엘리베이터」:"7-1" …).
- 정렬 (l, s, d, f, car, door, x), 같은 행은 하나만. 노선·역 이름이 비거나 읽을 칸문이 없으면 뺌.
- 앱 쓰는 법: 마지막(또는 갈아타기 전) 지하철 ride 다리의 (`name`, 내릴 역, `dir_to`)로 찾음. `d`가 역 이름이면 `dir_to`와, 상행/하행·내선/외선이면 노선 방향으로 맞춤.
  어르신 기본은 `L` 우선 → 없으면 `E` → `S`. 「4번째 칸 2번 문으로 내리시면 엘리베이터가 가깝습니다」. 없으면 말하지 않음, 파일이 없으면(404) 그 안내만 빠짐.
  같은 역에서 다른 노선으로 갈아타면 7장(빠른 환승)이 먼저.
- 출처: 공공데이터포털 「서울교통공사_빠른하차정보」(15143840). 주소 `https://apis.data.go.kr/B553766/inout/getFstExit`
  (12-12 오퍼레이션 확인, `OPS = ("/getFstExit",)`). **응답 열 이름은 아직 미확인.** `?serviceKey=&pageNo=N&numOfRows=1000&dataType=JSON&_type=json`.
  응답 안 첫 「사전들의 목록」(response.body.items.item · data · row …)을 행으로, `totalCount`까지 쪽 넘김.
  열 이름은 여러 개를 받음(`build_fastexit.py` `COL_*`: 호선/lineNm · 역명/stnNm · 방면/진행방향/upbdnbSe · 빠른하차/qckgffVhclDoorNo · 칸/문 · 시설/plfmCmgFac/fcltNm · 출구/exitNo).
  **첫 실행 로그의 「첫 행 열 이름」을 보고 COL_* 를 맞출 것.**
  키 `DATA_GO_KR_KEY` — **이 데이터셋 활용신청이 따로 필요**. 인증·미신청 오류(HTTP 401/403, `SERVICE_KEY_IS_NOT_REGISTERED…`, 결과 코드 20·30~33)면 「15143840 활용신청 필요」 한 줄 남기고 건너뜀.
  호출 한도 20번, 응답은 transit 캐시 폴더에 `fastexit-<sha1>.json`(키 값은 이름·기록에 안 넣음).
- 만들기 `tools/build_fastexit.py`, 시험 `tests/test_fastexit.py`(7개, 픽스처 `tests/transit_fixture/fastexit_raw.json`).

## 9. 접근성 자료 `access/seoul.json` (12-12, HS 「카카오·네이버·구글 없이 그 수준의 정확도 — 필요한 공공 데이터를 다 모으자」)
```json
{"v":1,"made":"2026-12-12","attr":"출처: 서울 열린데이터광장·서울교통공사(공공데이터포털), 공공누리 1유형",
 "elev":[[37.497952,127.027926,"강남"]],
 "lift":[[37.481072,126.952713,"서울대입구"]],
 "cross":[[37.4981,127.0276,37.4982,127.0278]],
 "bridge":[[위도1,경도1,위도2,경도2]],
 "under":[[37.565,126.977,37.566,126.978,"시청",1,0]],
 "heat":[[37.4935,127.0601,"대치1동 주민센터","09:00-18:00"]],
 "cold":[[37.517236,127.047325,"강남구청 한파쉼터","10:00-17:00"]],
 "st_fac":[{"t":"elev","l":"2호선","s":"강남","x":"1","d":"1번 출구 방면 대합실 (B1→1F)","g":"out","op":"정상운행"}]}
```
| 층 | 뜻 | 출처(서비스) |
|---|---|---|
| `elev` | 지하철역 엘리베이터(지상 출입 지점) `[위도, 경도, 역]` | 서울 열린데이터 `tbTraficElvtr` (NODE_WKT POINT, SBWY_STN_NM) |
| `lift` | 출입구 리프트 `[위도, 경도, 역]` | `tbTraficEntrcLft` |
| `cross` | 횡단보도 선 `[위도1, 경도1, 위도2, 경도2]`(처음·끝 점) | `tbTraficCrsng` (LNKG_WKT LINESTRING만, 노드 행은 뺌) |
| `bridge` | 육교 선, `cross`와 같은 모양 | `tbTraficBrdge` |
| `under` | 역과 이어진 지하보도 `[위도1, 경도1, 위도2, 경도2, 역, 리프트 0/1, 엘리베이터 0/1]` | `tbTraficUndpass` (LIFT, ELVT: Y/양수 → 1) |
| `heat` | 무더위쉼터 `[위도, 경도, 이름(≤40자), "HH:MM-HH:MM" 또는 ""]` | `TbGtnHwcwP` (LAT, LON, R_AREA_NM, OPR_START_TIME, OPR_END_TIME) |
| `cold` | 한파쉼터, `heat`와 같은 모양 | `TbGtnCwP` (XCRD/YCRD = EPSG:5186 → 위경도, LAT/LON 있으면 그것 먼저) |
| `st_fac` | 역 안 편의시설(좌표 없음) | 서울교통공사(공공데이터포털) 아래 표 |

- 좌표는 소수 6자리, 서울 범위(위도 37.40–37.72, 경도 126.75–127.20) 밖 행은 뺌(선은 두 끝이 모두 안이어야). 층마다 정렬, 같은 좌표(선은 방향 무시)는 하나만.
- EPSG:5186(Korea 2000 / Central Belt 2010: GRS80, 원점 38°N 127°E, 축척 1, 동 200,000 · 북 600,000) 역변환은 `build_access.py` `tm_inverse`(순수 파이썬, Snyder 식, 왕복 오차 1e-8° 미만).
  X/Y가 북·동 순서로 와도(값이 큰 쪽을 북으로) 받고, 이미 경위도면 그대로.
- `st_fac` 항목: `t` 종류(`elev` 엘리베이터 · `esc` 에스컬레이터 · `wc` 화장실 · `nurse` 수유실 · `wlift` 휠체어리프트), `l` 노선(`fx_line`, 7장과 같음),
  `s` 역(`norm_station`), `x` 가까운 출입구 번호(없으면 ""), `d` 자세한 위치(≤60자, 층 정보 「B1→1F」·「지하2」를 괄호로 붙임),
  `g` 개찰구 안 `in` / 밖 `out` / 모름 "", `op` 운행 상태(받은 그대로 ≤12자, 「보수중」이면 앱은 안내에서 뺌). (t, l, s, x, d, g) 같으면 하나만.

| `st_fac` 출처 | 주소 `https://apis.data.go.kr/B553766` + | 데이터셋 |
|---|---|---|
| 엘리베이터 · 에스컬레이터 · 화장실 · 수유실 | `/facility/getFcElvtr` · `/getFcEsctr` · `/getFcRstrm` · `/getFcNrsrm` | 15143841 서울교통공사_편의시설위치정보 |
| 엘리베이터 · 휠체어리프트 | `/wksn/getWksnElvtr` · `/getWksnWhcllift` | 15143843 서울교통공사_교통약자이용정보 |

- 요청 `?serviceKey=<DATA_GO_KR_KEY 디코딩 키>&dataType=JSON&numOfRows=1000&pageNo=N`, `totalCount`까지 쪽 넘김.
  **열 이름 미확인** — `COL_*`(lineNm · stnNm · vcntEntrcNo · dtlPstn · bgngFlr/endFlr/stnFlr/grndUdgdSe · gateInoutSe · oprtngSitu 등)를 여러 개 받음.
  **첫 실행 meta `log.<오퍼레이션>.cols`(앞 50행 열 이름)를 보고 맞출 것.**
- 인증·미신청(HTTP 401/403, `SERVICE_KEY_IS_NOT_REGISTERED…`)이면 「15143841/15143843 활용신청 필요」 한 줄 남기고 **그 데이터셋 나머지 오퍼레이션도** 건너뜀.
  서울 열린데이터 `INFO-100`(인증키 오류)이면 서울 출처를 모두 건너뜀, `INFO-200`(자료 없음)은 빈 층(기록 `code`).
- 출처마다 따로(하나가 실패해도 나머지 계속), 출처 하나당 호출 40번(`--max-calls`), 전체 20분. 응답은 transit 캐시 폴더에 `access-<sha1(출처:서비스:쪽)>.json`(키 값은 이름·기록에 안 넣음).
- `access/meta.json`: `{"v":1,"made","attr","counts":{층: 개수},"log":{서비스·오퍼레이션: {in, rows, bad, dup, out_bbox, calls, cols, code} 또는 {skip: 이유}},"written","bytes"}` — 늘 씀. 모은 것이 없으면 seoul.json 은 안 씀(404).
- 앱 쓰는 법(제안): 걷는 길 경로에서 길 건너기는 `cross`/`bridge`/`under` 가까운 곳으로, 어르신 기본은 계단 없는 길(`elev`·`lift`·`under` 리프트/엘리베이터 1) 우선,
  더위·추위 경보 때 가까운 `heat`/`cold` 쉼터 안내(운영 시각 안일 때만), 역 안에서는 `st_fac`(`g`로 개찰구 안팎 구분).
- 화면 표시: 「출처: 서울 열린데이터광장·서울교통공사(공공데이터포털), 공공누리 1유형」 (파일 `attr`).
- 만들기 `tools/build_access.py`, 시험 `tests/test_access.py`(10개, 픽스처 `tests/access_fixture/raw.json` — 열쇠 `seoul:<서비스>:<쪽>` · `metro:<오퍼레이션>:<쪽>`).

## 10. 전국 장소 층 `poi/kr_std.json` (12-12, HS 「전국 ○○ 표준데이터」 — 어르신 걷기·밤길·여행 검색)
```json
{"v":1,"made":"2026-12-12","attr":"출처: 공공데이터포털 전국 표준데이터(공공누리 1유형·저작자표시)",
 "layers":{
  "bridge":[[37.4945,127.0634,"대치역 육교"]],
  "park":[[위도,경도,"공원 이름"]],
  "mobility":[[37.5172,127.0473,"강남구 교통약자이동지원센터","1588-4388","서울특별시 강남구"],[null,null,"부산 두리발","1555-1114","부산광역시"]],
  "pubfac":[[위도,경도,"시설 이름","개방시설 유형"]],
  "tour_info":[[위도,경도,"관광안내소 이름","전화"]],
  "museum":[[37.523984,126.980355,"국립중앙박물관","박물관"]],
  "heritage":[[위도,경도,"향토유산 이름","구분"]],
  "festival":[[37.57,126.98,"겨울 빛 축제","2026-12-01","2027-01-31"]],
  "show":[[37.4786,127.0119,"송년 음악회","2026-12-20","2026-12-20"]],
  "library":[[37.499,127.058,"강남구립 대치도서관","공공도서관"]],
  "meal":[[37.498,127.06,"대치동 경로식당","02-000-0000"]],
  "health":[[위도,경도,"건강증진센터 이름","전화"]],
  "bike":[[35.228,128.681,"창원 누비자 1번"]],
  "light":[[37.49451,127.06341]]}}
```
| 층 | 칸(위도·경도 뒤) | 데이터셋(활용신청 링크 `https://www.data.go.kr/data/<번호>/openapi.do`) | 엔드포인트 `https://api.data.go.kr/openapi/` + |
|---|---|---|---|
| `bridge` 육교 | 이름 | 15025444 전국육교정보표준데이터 | `tn_pubr_public_overpass_api` |
| `park` 도시공원 | 이름 | 15012890 전국도시공원정보표준데이터 | `tn_pubr_public_cty_park_info_api` |
| `mobility` 교통약자이동지원센터 | 이름, 전화(예약), 지역(시도 시군구) | 15028207 | `tn_pubr_public_tfcwker_mvmn_cnter_api` |
| `pubfac` 공공시설개방 | 이름, 유형 | 15013117 | `tn_pubr_public_pblfclt_opn_info_api` |
| `tour_info` 관광안내소 | 이름, 전화 | 15013112 | `tn_pubr_public_trsmic_api` |
| `museum` 박물관미술관 | 이름, 박물관/미술관 | 15017323 | `tn_pubr_public_museum_artgr_info_api` |
| `heritage` 향토유산(구 향토문화유적) | 이름, 구분 | 15021147 전국향토유산표준데이터 | `tn_pubr_public_nvpc_cltur_relics_api` |
| `festival` 문화축제 | 이름, 시작, 끝(YYYY-MM-DD) | 15013104 | `tn_pubr_public_cltur_fstvl_api` |
| `show` 공연행사 | 이름, 시작, 끝 | 15013106 | `tn_pubr_public_pblprfr_event_info_api` |
| `library` 도서관 | 이름, 도서관 유형 | 15013109 | `tn_pubr_public_lbrry_api` |
| `meal` 무료급식소 | 이름, 전화 | 15013107 | `tn_pubr_public_free_mlsv_api` |
| `health` 건강증진센터 | 이름, 전화 | 15021137 | `tn_pubr_public_hp_cnter_api` |
| `bike` 자전거대여소 | 이름 | 15017319 | `tn_pubr_public_bcycl_lend_api` |
| `light` 보안등 | (없음) | 15017320 전국보안등정보표준데이터 | `tn_pubr_public_scrty_lmp_api` |

- 요청 `?serviceKey=<DATA_GO_KR_KEY 디코딩 키>&pageNo=N&numOfRows=1000&type=json`, `totalCount`까지 쪽 넘김. 응답 열은 camelCase.
  확인된 열: `latitude`·`longitude`(모두), `parkNm`, `fcltyNm`·`fcltyType`(박물관), `fstvlNm`·`fstvlStartDate`, `installationCo`(보안등).
  나머지 이름 열은 **미확인** → `COL_NAME` 여러 개 + 못 찾으면 기관·지역이 아닌 첫 `…Nm`. **첫 실행 meta `log.<층>.cols`(앞 50행 열 이름)로 맞출 것.**
- 좌표 소수 6자리, 한국 범위(위도 33.0–38.7, 경도 124.5–132.0) 밖·0·빈 값은 뺌, 위도·경도가 바뀌어 오면 바로잡음. 이름 ≤40자.
  층마다 (위도, 경도, 이름) 같으면 하나만, 위도 순 정렬. `mobility`만 좌표가 없어도 남김(`null`, 전화·지역 안내용, 목록 맨 뒤).
- `festival`·`show`: 끝 날짜(없으면 시작 날짜)가 `made` 보다 앞이면 뺌(기록 `old`).
- `light` 보안등: `[위도, 경도]` 소수 **5자리**, 20 m 격자(위도 20/111,320°, 경도는 그 줄의 cos 보정) 칸마다 처음 하나만(기록 `thin`).
  JSON 이 15 MB 를 넘으면 `layers.light` 대신 `"light_tiles":{"z":13,"url":"light/{x}/{y}.json","n":개수,"tiles":조각 수}` 이고
  `poi/light/{x}/{y}.json` = `{"v":1,"z":13,"x","y","made","attr","p":[[위도,경도],…]}`(z13 XYZ, 대중교통 조각과 같은 `tile_of`). 없는 조각은 404 = 보안등 없음.
- 받기 순서는 표 순서, 보안등은 늘 마지막(남은 시간만큼). 출처 하나당 호출 60번(`--max-calls`), 보안등 2,500번(`--light-calls`), 전체 25분.
  한도에 걸려 덜 받으면 기록 `partial: true` — 응답은 transit 캐시 폴더에 `poi-<sha1(std:<엔드포인트>:<쪽>)>.json`(키 값은 이름·기록에 안 넣음)이라 다음 실행이 이어 받음.
- 인증·미신청(HTTP 401/403, `SERVICE_KEY_IS_NOT_REGISTERED…`, 결과 코드 20·30~33)이면 「<번호> 활용신청 필요」 한 줄 남기고 **그 출처만** 건너뜀. 결과 코드 `03`(자료 없음)은 빈 층(기록 `code`).
- `poi/meta.json`: `{"v":1,"made","attr","counts":{층: 개수},"log":{층: {ds, in, rows, bad, dup, out_bbox, thin, old, calls, total, cols, code, partial} 또는 {skip, ds}},"need_apply":[번호…],"light_tiles","written","bytes"}` — 늘 씀. 모은 것이 없으면 kr_std.json 은 안 씀(404).
- 앱 쓰는 법(제안): 밤(일몰 뒤)에는 경로 후보 중 `light` 가 촘촘한 길(예: 길 50 m 마다 보안등 개수)을 우선, 길 건너기는 `bridge`(어르신에겐 계단 → 횡단보도 우선, 육교는 안내만),
  쉬어 가기 `park`, 교통약자 콜택시 `mobility`(지역으로 찾아 전화), 여행·검색 `tour_info`·`museum`·`heritage`·`festival`·`show`·`library`, 복지 `meal`·`health`, `bike`.
- 화면 표시: 「출처: 공공데이터포털 전국 표준데이터(공공누리 1유형·저작자표시)」 (파일 `attr`). 데이터셋마다 이용허락이 공공누리 1유형(출처표시) 또는 저작자표시 — 둘 다 출처만 밝히면 됨.
- 만들기 `tools/build_poi_std.py`, 시험 `tests/test_poi_std.py`(10개, 픽스처 `tests/poi_fixture/raw.json` — 열쇠 `<층>:<쪽>`).

## 11. 보통 지도 `base/` (12-12, HS 「A로 진행」 — 카카오·네이버·구글·외부 조각 서버 없이 읽기 쉬운 보통 지도)
- 주소: `https://hsleedds.github.io/this-way-map/base/{z}/{x}/{y}.mvt` (XYZ, 날 MVT protobuf — gzip 아님, Pages 가 전송 때 알아서 압축). 빈 조각은 파일 없음(404 = 그 자리 자료 없음).
- 스키마: **Protomaps basemap v4** — 층 `earth`·`water`·`landuse`·`landcover`·`roads`·`buildings`·`places`·`pois`·`transit`·`boundaries`. 만들기: protomaps/basemaps `tiles/` Planetiler 프로필(고정 커밋 `PM_COMMIT`, 워크플로 `build-base.yml`), 입력은 걷는 길 조각과 같은 Geofabrik south-korea-latest.osm.pbf(+ 바다·육지 다각형·Natural Earth·daylight landcover).
- 줌: 목표 0~15, `base/` 가 650 MB 를 넘으면 자동으로 z15 를 빼고 14 까지. **12-12 첫 실행: z15 판 746 MB → maxzoom 14**(조각 172,796개, 362 MB). 앱은 `meta.maxzoom` 을 소스 maxzoom 으로 쓰고 그 위는 확대(overzoom).
- `base/meta.json`: `{"v":1,"schema":"protomaps-v4","minzoom":0,"maxzoom":15,"made":"YYYY-MM-DD","bounds":[w,s,e,n],"tiles":N,"bytes":B,"attr":"© OpenStreetMap 기여자 (ODbL)"}` — 앱은 `made` 가 바뀌면 받아 둔 조각을 버림.
- 글리프(라틴·그리스·키릴만): `base/fonts/{fontstack}/{start}-{end}.pbf`, fontstack = `Noto Sans Regular` · `Noto Sans Medium`(protomaps/basemaps-assets), 범위 `0-255` … `8192-8447`. 한글은 MapLibre `localIdeographFontFamily` 로 기기에서 그림(CJK 범위 안 올림). 스타일 `glyphs`: `https://hsleedds.github.io/this-way-map/base/fonts/{fontstack}/{range}.pbf`.
- 화면 표시: 「© OpenStreetMap 기여자 (ODbL)」 (meta `attr`).
- 만들기 `tools/mbtiles_to_dir.py`(.mbtiles → 폴더, TMS y 뒤집기·gzip 풀기·빈 조각 건너뛰기), 시험 `tests/test_base.py`. gh-pages 올리기 `tools/publish_pages.sh mine out base`(다른 폴더는 그대로).

## 12. 도시 사이 역·터미널 `intercity/stations.json` (12-12, HS 「서울역까지 지하철 → 10:30 KTX(부산 13:12) → 부산역」)
- 주소: 서울 저장소 `thisway-map/intercity/stations.json` (기록 `intercity/meta.json`). 서울 함수 `thisway-data-intercity` 가 TAGO 목록을 받고, 위치는 build-tiles 가 만든 `osm/stations.json`(`[["rail"|"bus", 위도, 경도, [이름…]]…]`, OSM 만)으로 같은 규칙으로 맞춤.
- **12-13: TAGO 열차정보·고속버스정보·시외버스정보 서비스가 「해당 오픈API 서비스가 없거나 폐기됨」(HTTP 400, 코드 12)** — 새 서비스 이름을 찾기 전까지 목록이 비어 파일을 안 씀(시간표 중계 rail_times·bus_times 도 같은 서비스).
- **시간표는 여기 없음**(날짜마다 다름) — 앱이 그날 것을 중계(gil-arrow `thisway-transit`, op `rail_times`·`bus_times`)로 묻고, 중계는 같은 (op, 출발 id, 도착 id, 날짜)를 30분 나눠 씀. 여기는 id·이름·위치만.
- 모양: `{"v":1,"made":"YYYY-MM-DD","attr":"출처: 국토교통부 TAGO …(공공누리 1유형) · 위치 © OpenStreetMap 기여자 (ODbL)","rail":[…],"exp":[…],"sub":[…]}`
  - `rail` 기차역: `{"id":"NAT010000","n":"서울","c":"서울특별시","lat":37.5547,"lon":126.9706}` — id = TAGO `nodeid`(열차 시간표 `depPlaceId`·`arrPlaceId` 에 그대로), `c` = TAGO 도시 이름.
  - `exp` 고속버스 터미널·`sub` 시외버스 터미널: `{"id":"NAEK032","n":"동서울","lat":…,"lon":…}` (+ 받으면 `c`) — id = TAGO `terminalId`.
  - 위치를 못 찾으면 `lat`·`lon` 없음(앱은 그 역을 「가까운 역」 고르기에서 뺌). 위도·경도 소수 5자리, id 순.
- 출처: 국토교통부_(TAGO)_열차정보(getCtyCodeList → getCtyAcctoTrainSttnList, 등급 getVhcleKndList) · 고속버스정보(getExpBusTrminlList) · 시외버스정보(getSuberbsBusTrminlList), 모두 `DATA_GO_KR_KEY` + **서비스마다 활용신청**. 안 된 서비스는 meta `need_apply` 에 남기고 그 목록만 비움.
- 위치 맞추기(OSM 한국 pbf): 기차역 = railway=station|halt 또는 public_transport=station+train=yes(지하철·경전철만인 역 뺌), 터미널 = amenity=bus_station 또는 public_transport=station+bus=yes+이름에 「터미널」. 이름 열쇠는 빈칸·괄호를 빼고 끝말(역·터미널·버스·고속·시외·종합·공용·복합·정류장·정류소)을 하나씩 뗀 것들(「동서울종합터미널」→동서울종합터미널·동서울종합·동서울). TAGO 이름의 가장 자세한 열쇠부터, 여럿이면 덜 뗀 것들끼리 3 km 안에 모여 있을 때만 가운데, 아니면 「여럿」(위치 없음). 이름이 아주 다른 것은 `ALIAS`(서울경부→서울고속버스터미널, 센트럴시티(서울)→센트럴시티터미널 …).
- `meta.json`: `counts`·`located`·`unlocated`·`how`(exact/short/alias/none/many)·`unmatched`(앞 60개)·`grades`(열차 등급 이름)·`srt_in_grades`·`cols`(오퍼레이션별 첫 행 열 이름)·`calls`·`need_apply`. **첫 실행 뒤 할 일:** `cols` 로 열 이름 확인, `unmatched` 로 ALIAS 늘리기, `grades`·`srt_in_grades` 로 SRT 가 TAGO 에 있는지 확인.
- 중계 답(앱 ↔ 중계 약속, gil-arrow `supabase/functions/_shared/intercity_rt.mjs` 가 기준):
  - 요청 `{"op":"rail_times","dep":"NAT010000","arr":"NAT014445","date":"20261212"}` · `{"op":"bus_times","kind":"exp"|"sub","dep":…,"arr":…,"date":…}` — id·날짜만(사람·위치 없음). 날짜는 서울 오늘부터 31일 안.
  - 답 `{"ok":true,"ttl":1800,"trips":[{"dep":"1030","arr":"1312","ad":0,"g":"KTX","no":"101","fare":59800}],"src":"…"}` — `dep`·`arr` = 시각 HHMM(서울), `ad` = 도착이 다음 날이면 1, `g` = 등급(KTX·SRT·ITX-새마을·무궁화호·우등·일반 …), `no` = 열차 번호(버스는 ""), `fare` = 어른 요금(원, 모르면 0). 출발 순, 최대 150개. 꺼져 있으면 `{"ok":true,"off":true,"trips":[]}`.
- 화면 표시: 「출처: 국토교통부 TAGO(공공데이터포털) · © OpenStreetMap 기여자」 작게.

## 13. 관광객 장소 층 `osm/pois/` (12-15, HS 「몽땅 다 넣고」 — 가까운 ATM·편의점·환전소, 관광지 영업시간)
- 만드는 곳: `tools/build_osm_pois.py`(build-tiles, 한국 pbf, OSM 만) → 서울 버킷 `osm/pois/…`(osm 층과 함께 옮김). 시험 `tests/test_osm_pois.py`(픽스처 `tests/fixture_pois.osm`).
- 왜: 보통 지도 `base/`(protomaps v4)는 z14 까지라 편의점·ATM·환전소(그 층 min_zoom 15~16)가 거의 없고, opening_hours·brand·operator 태그를 담지 않음.
- `osm/pois/13/{x}/{y}.json` = `{"v":1,"z":13,"x","y","attr","p":[[kind, 위도E6, 경도E6, 이름, 영어 이름, 영업시간, flags]]}`
  - kind `atm`(amenity=atm · amenity=bank+atm=yes) · `conv`(shop=convenience) · `fx`(amenity=bureau_de_change) · `sight`(이름 있는 tourism=attraction|museum|gallery · historic=castle|palace|monument|memorial)
  - flags 1 = 글로벌 ATM 힌트(name·brand·operator·network·atm:network·description 등에 global·글로벌·foreign·외국·international·해외), 2 = 은행 안 ATM
  - 영업시간 = OSM opening_hours 그대로(없으면 ""). 같은 종류·같은 이름이 약 2 m 안이면 하나만.
- `osm/pois/tour.json` = 전국 이름 있는 sight `[kind, 위도E6, 경도E6, 이름, en, ja, zh-Hans, zh-Hant, 영업시간, 종류]` — 앱이 관광지 이름 찾기에 씀(30일 보관).
- `osm/pois/meta.json` = 개수(`counts`·`tour`·`tiles`). 저작권 표시 「지도 © OpenStreetMap 기여자 (ODbL)」.
