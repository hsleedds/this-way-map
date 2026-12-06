# this-way-map — 핸드오프 파일

이쪽이에요(This Way)·여행 앱이 쓰는 **무료 걷는 길 지도 조각**을 만들어 GitHub Pages로 내보내는 공개 저장소. 앱 코드는 비공개 저장소 hsleedds/this-way.

## 현재 상태
- 도구 완성: `tools/build_tiles.py`(OSM pbf → z14 JSON 조각), `tools/route_ref.py`(기준 경로 계산기), `tests/`(시험 14개 + 공용 경로 시험 vectors.json 6문제 — 갤럭시·아이폰·웹 구현이 모두 일치).
- 2026-12-07 저장소 생성·첫 push. 첫 조각 만들기 실행 → 결과(조각 수·크기)는 Actions 작업 요약.

## 확정 결정과 이유
- 공개 저장소: 무료 계정 Pages는 공개만 가능, ODbL(가공 조각 공개) 조건 충족. 비밀 키·개인정보 없음.
- 조각 형식 v1 (z14): `{"v":1,"z":14,"x","y","n":[[id,latE6,lonE6]],"w":[[kind,flags,[ids]]]}`. 규칙은 `tools/route_ref.py` 맨 위 설명.
- 조각 주소: https://hsleedds.github.io/this-way-map/tiles/14/{x}/{y}.json , 저작권 표시 「지도 © OpenStreetMap 기여자」 필수.
- 여행 앱 자체 관광지 DB는 여기에 섞지 않음(ODbL 공유 조건).

## 실행
- 매달 3일 18:17 UTC 자동, 또는 Actions → build-tiles → Run workflow. 순서: 시험 → Geofabrik 한국 pbf 받기·md5 → 조각 → gh-pages 강제 push.
- Pages: Settings → Pages → gh-pages / root (첫 실행 뒤 한 번).
- 로컬 시험: `python3 tests/test_pipeline.py`

## 다음 할 일
1. 첫 실행 결과 크기 확인 → 400MB 넘으면 형식 v2(차분 인코딩·중간 노드 줄이기) 결정.
2. POI(눈에 띄는 건물, `p` 배열), 쉼터·벤치·화장실 추가(이쪽이에요 SPEC ★★★★★++).
3. 대중교통 조각(공공데이터·GTFS) 파이프라인.

## 주의
- Pages 사이트 권장 한도 약 1GB. 넘으면 나라별 저장소 또는 Cloudflare R2.
- 조각 규칙을 바꾸면 세 앱(this-way android/ios/web)과 vectors.json을 함께 바꿀 것.

## 연동
- 이쪽이에요(hsleedds/this-way), 여행 앱(메모 허브 받은편지/travel.md 12-06 22:18 글).

## 아이폰 대응
- 해당 없음(데이터 저장소). 아이폰 앱도 같은 조각을 씀.

마지막 갱신: 2026-12-07
