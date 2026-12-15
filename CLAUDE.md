# this-way-map — 핸드오프 파일

이쪽이에요(This Way)·여행 앱이 쓰는 **무료 걷는 길 지도 조각**과 공공 자료를 만들어 **서울 Supabase 저장소(thisway-map)**로 내보내는 공개 저장소(gh-pages 는 HS 확인 뒤 지움). 앱 코드는 비공개 저장소 hsleedds/this-way.

## 현재 상태
- **서울 Supabase 저장소로 옮김(12-13, HS 12-12 22:23 「가능하면 모두 국내서버로. 비용 발생해도」, 12-13 00:52 Pro):** 공개 버킷 `thisway-map`(RoundCast 프로젝트, 서울) — 주소 `https://dpuhpcgtkddsxoeinzxp.supabase.co/storage/v1/object/public/thisway-map/<층>/…`(폴더 모양은 gh-pages 와 같음, `sync.json` = 층마다 마지막 tag·시각·파일 수). 앱(갤럭시)은 12-13부터 여기서만 받음. 첫 옮기기 sync-pages(gh-pages 그대로) 완료. 끌어오기 방식: `tools/sync_pack.py`(tar.gz 조각, 1,200개·40 MB 이하, 층 meta.json 은 마지막) → `tools/sync_supabase.sh`(이 저장소 Release `sync-<run_id>-<attempt>`에 올림 → Edge Function `thisway-map-sync` 조각마다 부름, 동시에 4개 → 끝나면 sync.json → sync-* Release 모두 지움). 함수는 **GitHub Actions OIDC 토큰**(aud `thisway-map-sync`, 이 저장소 main, workflow_dispatch·schedule·push)으로 확인 — 비밀값 없음, Supabase 키는 Supabase 밖으로 안 나감. build-tiles(tiles·transit·exits·access·poi·intercity)·build-base(base) 가 만든 뒤 자동으로 옮김(permissions `id-token: write`).
- **공공데이터는 서울에서 만듦(12-13, HS 12-12 22:23):** transit·빠른 환승/하차·access·poi·intercity 는 이제 **서울 Supabase Edge Function `thisway-data-*`**(gil-arrow `supabase/functions/`, 파이썬 도구를 그대로 옮긴 JS, 같은 픽스처로 바이트 단위 같음)가 받아 버킷 `thisway-map` 에 둠 — build-tiles 에서 공공데이터 단계(대중교통·빠른 환승/하차·접근성·전국 장소·도시 사이)와 DATA_GO_KR_KEY·SEOUL_OPENAPI_KEY 사용을 뺌. build-tiles 는 OSM 만: tiles·exits·**osm/stations.json**(새 `tools/build_osm_stations.py`, 도시 사이 위치 맞추기용 기차역·버스터미널 목록) → 서울로 옮김. 형식·어디서 만드나 `docs/TRANSIT_FORMAT.md` 0장. 파이썬 도구는 규칙 기준으로 남김(시험만). gh-pages 의 옛 공공데이터 파일은 다음 build-tiles 때 빠짐(올리기가 site 전체를 새로 씀). 빠른 환승 CSV(`data/fastxfer_20261113.csv`)는 서울 함수가 고정 커밋 0bc5a15 에서 한 번 받아 비공개 버킷에 둠 — HS 확인 뒤 이 저장소에서 지워도 됨(지우면 파이썬 CSV 시험도 함께 정리).
- **관광객 장소 층 osm/pois(12-15, HS 「몽땅 다 넣고」, 아직 실제 실행 전)**: `tools/build_osm_pois.py` → `osm/pois/13/{x}/{y}.json`(ATM·편의점·환전소·관광지, 영업시간·글로벌 ATM 힌트) + `osm/pois/tour.json`(전국 관광지 이름) + meta. 보통 지도 base(z14)엔 편의점·ATM·환전소·opening_hours 가 없어서 따로. build-tiles 단계 Build OSM tourist POIs(continue-on-error), osm 층과 함께 서울로. 시험 `tests/test_osm_pois.py`(6개). 형식 TRANSIT_FORMAT.md 13장. **다음 build-tiles(매달 3일 또는 손 실행) 뒤에야 앱의 가까운 ATM·편의점·환전소·영업시간이 채워짐.**
- 도구 완성: `tools/build_tiles.py`(OSM pbf → z14 JSON 조각), `tools/route_ref.py`(기준 경로 계산기), `tests/`(시험 14개 + 공용 경로 시험 vectors.json 6문제 — 갤럭시·아이폰·웹 구현이 모두 일치).
- **대중교통 조각 v1(12-07, 아직 실제 실행 전)**: `tools/build_transit.py`(공공데이터 → `transit/routes.json` + `transit/13/{x}/{y}.json`), `tools/transit_ref.py`(배차 기반 RAPTOR 기준 계산기), `tests/test_transit.py`(시험 19개, 가짜 API 응답 `tests/transit_fixture/raw.json`) + 공용 벡터 `tests/transit_vectors.json`(11문제, 네트워크 `tests/transit_fixture/transit/`). 형식 약속 `docs/TRANSIT_CONTRACT.md`(관리자 창) · 자세히 `docs/TRANSIT_FORMAT.md`. 출처 표시 「출처: 공공데이터포털·서울 열린데이터광장(공공누리 1유형)」 필수.
- **지역: 지금은 서울만(HS 12-08 01:53 「일단 서울만으로 하자」)** — `--tago-prefix` 기본 비움(경기 31 등은 나중에). 지방·도시 간(KTX·SRT·고속·시외버스) 계획은 SPEC에 적어 두고 보류.
- **대중교통 v1.1(12-07 21:05)**: 자정 넘어(운행일 04:00~03:59, 00–03시는 앞날 24:00+, 막차<첫차면 "24:30"처럼 +24h), 공휴일(`data/holidays_kr.json` 2026·2027 → `transit/holidays.json`, 공휴일 → su), 지하철 출구 `ex`(엘리베이터 출구 +150 m까지 우선, 걷기 다리 `exit`·`exit_flags`). 시험 26개, 벡터 18문제(v1 11개 그대로) + day_type_cases 15개. 실시간 도착은 HS 서버 결정 전이라 안 함.
- 대중교통 키(HS가 신청 → 저장소 Settings → Secrets → Actions): `DATA_GO_KR_KEY`(공공데이터포털: 서울특별시_노선정보조회 서비스 + 국토교통부_(TAGO)_버스노선정보 활용신청), `SEOUL_OPENAPI_KEY`(서울 열린데이터광장 일반 인증키). 키 없으면 그 출처만 건너뛰고 걷는 길 조각은 그대로 올라감(continue-on-error).
- **대중교통 첫 실데이터(12-08)**: 서울 버스 1,264개 노선·정류장 20,372(12-09 새벽 실행, 남은 노선은 다음 실행에서 캐시로 이어 받음), 지하철 24개 노선·757역(역사마스터 ROUTE → 승객 호선 MASTER_LINE_ALIAS), 정류장 12,728, 출구 0(서비스 이름 확인 필요). 시간 한도 40분·5번 연속 실패 출처 건너뜀·진행 로그.
- **지하철 출구 목록(12-10, 가지 `exits`, 아직 실제 실행 전)**: `tools/build_exits.py`(OSM railway=subway_entrance·train_station_entrance 의 ref + 250 m 안 가장 가까운 역 name → `exits/kr.tsv`, 앱 assets/exits.tsv 와 같은 형식 `역 이름\t출구 번호\t위도\t경도`, 소수 6자리, 역→출구 번호 순), 시험 `tests/test_exits.py`(10개, 픽스처 `tests/fixture_exits.osm`). pbf는 2번 읽기(역·출구 → 역 way 노드 위치), 메모리 작음. 워크플로 Build subway exits 단계(continue-on-error).
- **지하철 빠른 환승(12-10, 가지 `fastxfer`, 아직 실제 실행 전)**: HS 「몇 번째 문에 서는 게 환승이 빠른지」 → `tools/build_fastxfer.py`(국토교통부_철도역 빠른 환승 정보 15151816 odcloud API → `transit/fastxfer.json` `{"v":1,"src","rows":[{l,s,to,x,car,door}]}`), 시험 `tests/test_fastxfer.py`(7개, 픽스처 `tests/transit_fixture/fastxfer_raw.json`). 워크플로 Build subway fast transfer 단계(continue-on-error). 형식 TRANSIT_FORMAT.md 7장. **HS 할 일: 공공데이터포털에서 같은 계정으로 15151816 OpenAPI 활용신청**(안 하면 한 줄 남기고 건너뜀).
- **지하철 빠른 하차(12-10, 아직 실제 실행 전)**: 내릴 역에서 계단·에스컬레이터·엘리베이터에 가까운 칸·문 → `tools/build_fastexit.py`(서울교통공사_빠른하차정보 15143840, `apis.data.go.kr/B553766/inout/getFstExit` — 오퍼레이션 12-12 확인, 열 이름은 미확인이라 여러 개 받고 로그에 첫 행 열 이름) → `transit/fastexit.json` `{"v":1,"src","rows":[{l,s,d,car,door,f(L/E/S),x}]}`, 시험 `tests/test_fastexit.py`(7개). 워크플로 Build subway fast exit 단계(continue-on-error). 형식 TRANSIT_FORMAT.md 8장. **HS 할 일: 공공데이터포털에서 같은 계정으로 15143840 활용신청**(안 하면 「15143840 활용신청 필요」 한 줄 남기고 건너뜀). 첫 실행 로그 보고 COL_* 맞추기.
- **12-10 17:47 실행 결과**: 출구 4,257개(exits/kr.tsv 올라감), 서울 버스 노선은 그대로 1,264개(정류장 20,372 — 이어 받기로 늘지 않음, 하루 호출 한도 확인 필요), 빠른 환승은 「HTTP 401 등록되지 않은 인증키」로 건너뜀 → **12-12 HS가 파일데이터 CSV를 받아 줌 → `data/fastxfer_20261113.csv`(UTF-8), API가 안 되면 이걸로 682행(갈아탈 방향 `xn` 포함), 활용신청 없어도 됨. 다음 판 2027-11.** 빠른 하차(15143840)는 이 실행 뒤에 추가돼 다음 실행부터.
- **걷기 접근성 자료(12-12, 아직 실제 실행 전)**: HS 「카카오·네이버·구글 없이 그 수준의 정확도」 → `tools/build_access.py` → `access/seoul.json`(층 `elev`·`lift`·`cross`·`bridge`·`under`·`heat`·`cold` 좌표 배열 + `st_fac` 역 편의시설 객체) + `access/meta.json`(개수·출처별 기록·열 이름). 서울 열린데이터 7개 서비스(SEOUL_OPENAPI_KEY, 한파쉼터 EPSG:5186 → 순수 파이썬 역변환) + 서울교통공사 facility·wksn 6개 오퍼레이션(DATA_GO_KR_KEY, 열 이름 미확인). 출처마다 따로 건너뜀, 출처당 40번·전체 20분. 시험 `tests/test_access.py`(10개, 픽스처 `tests/access_fixture/raw.json`). 워크플로 Build accessibility data(continue-on-error). 형식 TRANSIT_FORMAT.md 9장.
- **전국 표준데이터 장소 층(12-12, 아직 실제 실행 전)**: HS 「전국 ○○ 표준데이터」 → `tools/build_poi_std.py` → `poi/kr_std.json`(`layers` 14개: bridge·light·park·mobility·pubfac·tour_info·museum·heritage·festival·show·library·meal·health·bike) + `poi/meta.json`(개수·`log.*.cols`·`need_apply`). 보안등은 소수 5자리·20 m 격자 하나, 15 MB 넘으면 `poi/light/{x}/{y}.json`(z13). 엔드포인트 14개 모두 확인(`tn_pubr_public_*_api`), 열 이름은 latitude/longitude·parkNm·fcltyNm·fstvlNm 등 일부만 확인. 데이터셋마다 따로 건너뜀, 보안등 마지막, 전체 25분, 캐시로 이어 받기. 시험 `tests/test_poi_std.py`(10개). 워크플로 Build nationwide POI(continue-on-error). 형식 TRANSIT_FORMAT.md 10장.
- **보통 지도 base(12-12, HS 「A로 진행」)**: `build-base.yml` — protomaps/basemaps 고정 커밋(Tiles 4.15.2, Planetiler 0.10.2)을 Maven 빌드 → Geofabrik 한국 pbf → `kr.mbtiles` → `tools/mbtiles_to_dir.py` → `base/{z}/{x}/{y}.mvt`(날 MVT, 빈 조각 없음) + `base/meta.json` + 라틴 글리프 `base/fonts/Noto Sans Regular|Medium/{0-255…8192-8447}.pbf`(33개씩). **12-12 첫 실행 29분: z15 판 746 MB라 자동으로 maxzoom 14** → 조각 172,796개 362 MB, gh-pages 전체 535 MB·파일 200,766개. 형식 TRANSIT_FORMAT.md 11장.
- **도시 사이 역·터미널(12-12, HS 「서울역까지 지하철 → 10:30 KTX → 부산역」, 아직 실제 실행 전)**: `tools/build_intercity.py` → `intercity/stations.json`(`rail`·`exp`·`sub`: TAGO id·이름(·도시)·OSM 위치) + `intercity/meta.json`(개수·위치 찾은 수·`unmatched`·`grades`·`srt_in_grades`·`cols`·`need_apply`). TAGO 열차정보·고속버스정보·시외버스정보(DATA_GO_KR_KEY, 서비스마다 활용신청), 위치는 한국 pbf 의 기차역·버스터미널 이름 맞추기(끝말 떼기 열쇠 + 별칭표 ALIAS, 3 km 넘게 흩어진 같은 이름은 위치 없음). **시간표는 안 만듦** — 앱이 중계(gil-arrow thisway-transit `rail_times`·`bus_times`)로 그날 것을 물음. 시험 `tests/test_intercity.py`(9개, 픽스처 `tests/intercity_fixture/`). 워크플로 Build intercity stations(continue-on-error, 캐시 단계 뒤). 형식·중계 답 TRANSIT_FORMAT.md 12장.
- 2026-12-07 첫 실행 성공(5분, 메모리 4.7GB): 길 1,853,344개 중 1,764,616개, **조각 27,485개, 817MB**(압축 전) → gh-pages 올림. Pages 켜기는 HS가 설정에서(이 작업 환경은 Pages API 막힘).

## 확정 결정과 이유
- **배포처 = 서울 Supabase 저장소 thisway-map (HS 12-12 22:23 「모두 국내서버로」).** GitHub Pages(미국)는 **지우지 않음(HS 12-13 09:48 「지도자료 지우지마」)** — 지울지는 HS가 다시 말할 때만 — 그때 두 워크플로의 「Publish to gh-pages」 단계와 `tools/publish_pages.sh` 를 뺌(지금은 둘 다 올림). 해외 부분으로 남은 것: GitHub Actions 가 OSM 층을 만듦(만든 결과만 서울로).
- 공개 저장소: ODbL(가공 조각 공개) 조건 충족. 비밀 키·개인정보 없음.
- 조각 형식 **v2**(12-07 HS 「줄이는 방법을 쓰자」): `{"v":2,"z","x","y","c":[좌표 E6 차분],"s":[[i,osmId]],"w":[[kind,flags,[번호 차분]]]}`, 경계 노드만 OSM id, 나머지 id = -(10+((x<<14|y)<<20)+i), 모양 노드 1.5 m 안 제거(DP). 풀기 규칙 `decode_tile`(build_tiles.py 맨 위). 앱은 v1·v2 둘 다 읽음. 경로 규칙은 `tools/route_ref.py` 맨 위.
- 조각 주소: https://dpuhpcgtkddsxoeinzxp.supabase.co/storage/v1/object/public/thisway-map/tiles/14/{x}/{y}.json (예전 Pages 주소 hsleedds.github.io/this-way-map/… 와 같은 모양), 저작권 표시 「지도 © OpenStreetMap 기여자」 필수.
- 출구 목록 주소: https://hsleedds.github.io/this-way-map/exits/kr.tsv (앱이 한 번 받음), 같은 「지도 © OpenStreetMap 기여자 (ODbL)」 표시.
- 여행 앱 자체 관광지 DB는 여기에 섞지 않음(ODbL 공유 조건).
- 보통 지도 = Protomaps basemap 스키마 v4(OpenMapTiles 아님), 주소 https://hsleedds.github.io/this-way-map/base/{z}/{x}/{y}.mvt , 큰 .pmtiles 파일 하나 대신 폴더(저장소 파일 100 MB 한도). base/ 650 MB 넘으면 z15 빼기(사이트 1 GB 한도). 한글 글자는 기기(MapLibre localIdeographFontFamily), 표시 「© OpenStreetMap 기여자 (ODbL)」.
- gh-pages 는 두 워크플로가 나눠 씀: `tools/publish_pages.sh` — build-tiles 는 `all-but site base`(base/ 남김), build-base 는 `mine out base`(base/ 만). 깊이 1로 받아 orphan 커밋 force-with-lease, concurrency 묶음 `gh-pages-publish`.

## 실행
- 서울 저장소로 다시 옮기기만: Actions → sync-pages → Run workflow(입력 layers, gh-pages 내용 그대로) 또는 `gh workflow run sync-pages.yml -R hsleedds/this-way-map --ref main -f layers="tiles transit"`. 함수 고치기·배포는 hsleedds/this-way `supabase/functions/thisway-map-sync`(시험 `node supabase/test/map_sync.test.mjs`).
- 공공데이터 층 다시 만들기: Supabase SQL `select public.thisway_data_kick('thisway-data-transit', '{"restart":true}');`(gil-arrow `supabase/README.md`).
- 매달 3일 18:17 UTC 자동, 또는 Actions → build-tiles → Run workflow. 보통 지도는 매달 3일 21:47 UTC build-base(또는 `gh workflow run build-base.yml -R hsleedds/this-way-map --ref main`, 입력 maxzoom). 순서: 시험 → Geofabrik 한국 pbf 받기·md5 → 조각 → gh-pages 강제 push.
- Pages: Settings → Pages → gh-pages / root (첫 실행 뒤 한 번).
- 로컬 시험: `python3 tests/test_base.py` · `python3 tests/test_pipeline.py` · `python3 tests/test_transit.py` · `python3 tests/test_exits.py` · `python3 tests/test_fastxfer.py` · `python3 tests/test_fastexit.py` · `python3 tests/test_access.py` · `python3 tests/test_poi_std.py` · `python3 tests/test_intercity.py` · `python3 tests/test_osm_pois.py`(통과하면 transit_vectors.json·fixture 다시 씀)

## 다음 할 일
0000. **HS 할 일(12-13 국내 서버):** Supabase 비밀값에 `SEOUL_OPENAPI_KEY` 넣기(https://supabase.com/dashboard/project/dpuhpcgtkddsxoeinzxp/functions/secrets) — 없으면 지하철·서울 열린데이터 층이 안 만들어짐. 이 저장소 GitHub 비밀값 DATA_GO_KR_KEY·SEOUL_OPENAPI_KEY 는 이제 안 씀(지워도 됨). TAGO 열차·고속·시외 서비스 「폐기됨」 → 새 서비스 찾기.
000. **HS 할 일(12-12 도시 사이): 공공데이터포털에서 같은 계정(DATA_GO_KR_KEY)으로 국토교통부_(TAGO)_열차정보 · 고속버스정보 · 시외버스정보 3개 활용신청.** 다음 build-tiles(매달 3일 자동) 뒤 `intercity/meta.json` 으로 ① `cols` 열 이름 확인(COL_* 맞추기) ② `unmatched` 보고 ALIAS 늘리기 ③ `grades`·`srt_in_grades` 로 SRT 가 TAGO 에 있는지 확인(없으면 SRT 역 수서·동탄·지제는 시간표 없음 → 앱은 코레일 열차만).
00. **HS 할 일: 공공데이터포털에서 같은 계정(DATA_GO_KR_KEY)으로 표준데이터 Open API 14개 활용신청(자동 승인)** — `https://www.data.go.kr/data/<번호>/openapi.do` → 활용신청: 15025444 육교 · 15017320 보안등 · 15012890 도시공원 · 15028207 교통약자이동지원센터 · 15013117 공공시설개방 · 15013112 관광안내소 · 15017323 박물관미술관 · 15021147 향토유산 · 15013104 문화축제 · 15013106 공연행사 · 15013109 도서관 · 15013107 무료급식소 · 15021137 건강증진센터 · 15017319 자전거대여소. 안 된 것은 meta `need_apply`에 남음. 첫 실행 뒤 `log.*.cols`로 COL_NAME 등 맞추기.
0. **HS 할 일: 공공데이터포털에서 같은 계정으로 15143841(서울교통공사_편의시설위치정보)·15143843(서울교통공사_교통약자이용정보) 활용신청** — 안 하면 「15143841/15143843 활용신청 필요」 한 줄 남기고 `st_fac`만 빠짐. 첫 실행 뒤 meta `log.*.cols`로 서울교통공사 COL_*·서울 쉼터 열 이름(R_AREA_NM·XCRD/YCRD 등) 맞추고, 앱(세 앱)에 access 층 쓰기.
1. v2 실제 실행(12-07): 조각 27,485개 **173MB**(v1 817MB의 21%), 7분, 메모리 5.7GB. 세 앱 v1·v2 모두 읽음.
2. POI(눈에 띄는 건물, `p` 배열), 쉼터·벤치·화장실 추가(이쪽이에요 SPEC ★★★★★++).
3. 출구 자료 서비스 이름 확인: 엘리베이터 기본 `tbTraficElvtr`(미확인), 출입구는 이름 모름 → 기본 안 받음. 열린데이터광장 Open API 탭에서 이름 확인 → `build_transit.py` `SEOUL_EXIT_SERVICE`/`SEOUL_ELEV_SERVICE`. 첫 실행 meta `log.exit_rows`·`elev_rows`·`exits`로 확인. 공휴일은 해마다 12월에 다음 해 추가.
4. 대중교통: 키 넣고 첫 실행 → meta.json 크기·호출 수·오류 확인, 지하철 노선 순서(외부코드 어림) 눈으로 확인, 지하철 실제 시간표로 배차 바꾸기, 출구(엘리베이터) `ex` 붙이기, 부산 등 지역 넓히기.

## 주의
- **서울 저장소 비용(Pro):** 저장 약 0.55 GB(포함 100 GB 안), **내보내기(egress)** 포함 250 GB/월 넘으면 GB당 요금 — 앱 사용자가 늘면 대시보드 Usage 확인. 조각 캐시 7일·목록 1시간(cache-control). 함수 요청마다 CPU 2초·메모리 256 MB 한도 → 조각 묶음은 1,200개·40 MB 이하로(546 WORKER_RESOURCE_LIMIT 가 가끔 나오나 다시 부르면 됨).
- 옮기기는 덮어쓰기(upsert)만 — 새 판에서 없어진 파일은 저장소에 남음(지울 땐 HS 확인).
- Pages 사이트 권장 한도 약 1GB(12-12 지금 535 MB — base 362 MB + 걷는 길 등). build-tiles 의 올리기 단계를 옛 방식(새로 init 해 force push)으로 되돌리면 base/ 가 지워짐. 넘으면 나라별 저장소 또는 Cloudflare R2.
- 대중교통 규칙(운행일·공휴일·출구)을 바꾸면 세 앱과 transit_vectors.json 함께.
- 조각 규칙을 바꾸면 세 앱(this-way android/ios/web)과 vectors.json을 함께 바꿀 것. 대중교통 형식은 관리자 창 약속(TRANSIT_CONTRACT.md)이 먼저.
- 대중교통 API 개발계정 하루 한도 주의(서울 버스 약 1,000건 → 노선 약 600개 겨우). 키 값은 비밀값으로만, 로그·캐시 파일 이름에 넣지 않음.

## 연동
- 이쪽이에요(hsleedds/this-way), 여행 앱(메모 허브 받은편지/travel.md 12-06 22:18 글).

## 아이폰 대응
- 해당 없음(데이터 저장소). 아이폰 앱도 같은 조각을 씀.

마지막 갱신: 2026-12-15 (관광객 장소 층 osm/pois) · 그 전: 2026-12-13 (공공데이터는 서울 thisway-data-* · osm/stations.json · 서울 Supabase 저장소 thisway-map 으로 옮김) · 그 전: 2026-12-12 (도시 사이 역·터미널 intercity/stations.json 추가) · 그 전: 보통 지도 base/ protomaps v4, maxzoom 14
