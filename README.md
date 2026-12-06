# this-way-map — 「이쪽이에요 / This Way」 걷는 길 지도 조각

어르신 길잡이 앱 「이쪽이에요」가 **폰 안에서 직접 길 따라 경로를 계산**할 수 있게, 오픈스트리트맵(OSM)의 걷는 길만 뽑아 작은 조각(JSON)으로 나눠 GitHub Pages로 무료 배포하는 저장소예요. 서버·API 비용은 0원이에요.

- 조각 주소: `https://hsleedds.github.io/this-way-map/tiles/14/{x}/{y}.json` (없으면 404 = 길 없는 빈 조각)
- 정보: `https://hsleedds.github.io/this-way-map/tiles/meta.json`
- 갱신: GitHub Actions가 매달 3일(한국 4일 새벽) Geofabrik `south-korea-latest.osm.pbf`를 받아 다시 만들어요. **Actions** 탭 → **build-tiles** → **Run workflow**로 바로 돌릴 수도 있어요.

## 저작권 표시 (꼭 지킬 것 — ODbL)
지도 데이터는 **© OpenStreetMap 기여자**, ODbL(Open Database License) 조건이에요.
- 앱 안에 반드시 「지도 © OpenStreetMap 기여자」를 보여 줘야 해요(설정·정보 화면 + 길 따라 안내 화면 아래 작게). 영어 화면은 "Map data © OpenStreetMap contributors".
- 이 조각들은 OSM에서 파생된 데이터베이스라 **ODbL로 공개**해야 해요. 공개 저장소 + 공개 Pages면 조건을 지키는 거예요. 저장소를 비공개로 바꾸지 마세요.
- 자세한 조건: https://www.openstreetmap.org/copyright

## HS가 할 일 (처음 한 번)
1. **공개 저장소 만들기** → https://github.com/new
   - Owner `hsleedds`, 이름 `this-way-map`, **Public**, 나머지는 비워 두고 만들기.
2. 이 `mapdata/` 폴더 안의 파일을 그 저장소 `main`에 올리기(작업 창이 해 드려요).
3. **Actions 첫 실행** → https://github.com/hsleedds/this-way-map/actions/workflows/build-tiles.yml → **Run workflow**. 30분~1시간쯤 걸려요. 끝나면 `gh-pages` 가지가 생겨요.
4. **Pages 켜기** → https://github.com/hsleedds/this-way-map/settings/pages
   - Source: **Deploy from a branch** → Branch: **gh-pages**, 폴더 **/ (root)** → Save.
   - 몇 분 뒤 https://hsleedds.github.io/this-way-map/tiles/meta.json 이 열리면 완료.
5. (확인) Actions 권한: https://github.com/hsleedds/this-way-map/settings/actions → Workflow permissions **Read and write** (워크플로 파일에 `contents: write`가 있어 보통 그대로 돼요).

## 조각 형식 v1
```
{"v":1,"z":14,"x":X,"y":Y,"n":[[id,latE6,lonE6],…],"w":[[kind,flags,[nodeId,…]],…]}
```
- z14 XYZ(웹 메르카토르) 조각. 좌표는 위도·경도 × 1,000,000 정수. 노드 id는 OSM id.
- way가 조각 경계를 넘으면 걸친 모든 조각에 들어가고, **경계 밖 노드 1개를 더** 넣어서 이웃 조각과 노드 id로 이어져요.
- kind: 1 보행 전용(footway·pedestrian·path·living_street, 걷기 허용 cycleway) · 2 동네길(residential·service·unclassified·track·road) · 3 tertiary · 4 secondary·primary(+link) · 5 trunk · 6 계단 · 7 횡단보도 · 8 지하도·육교 연결(터널/다리인 보행길, corridor)
- flags: 1 신호등 횡단보도 · 2 터널·지하 · 4 다리·육교 · 8 엘리베이터
- 빼는 것: motorway(+link), trunk_link, construction·proposed 등 목록에 없는 highway, `area=yes`, `access=private/no`(단 `foot=yes/designated/permissive`면 넣음), `foot=no/private/use_sidepath`, `motorroad=yes`(자동차전용도로)

## 앱이 조각을 받는 법
1. 목적지를 정하면 출발~도착을 담는 z14 조각 사각형 + 사방 1조각(최대 200개, 직선 20 km 넘으면 받지 않음).
   - 조각 번호: `x = floor((lon+180)/360 × 2^14)`, `y = floor((1 − ln(tan φ + sec φ)/π)/2 × 2^14)`
2. `GET https://hsleedds.github.io/this-way-map/tiles/14/{x}/{y}.json` — 404면 빈 조각. Pages가 gzip으로 보내 줘요(`Accept-Encoding: gzip`).
3. 폰에 저장(최대 100 MB, 오래 안 쓴 것부터 지움). `meta.json`의 `built`가 바뀌면 다음 와이파이 때 새로 받기.
4. 경로 계산은 `tools/route_ref.py`와 **똑같은 규칙**으로(파일 맨 위 설명). 세 앱(Kotlin·Swift·JS)은 `tests/vectors.json`으로 같은 결과인지 시험해요.

## 도구
```
pip install osmium                      # pbf 읽기 (XML은 없어도 됨)
python3 tools/build_tiles.py south-korea-latest.osm.pbf --out site
python3 tools/build_tiles.py kr.osm.pbf --out site --bbox 126.9,37.5,127.1,37.6   # 일부만
python3 tools/route_ref.py --tiles site/tiles --from 37.5700,126.9770 --to 37.5690,126.9820
python3 tests/test_pipeline.py          # 시험 + tests/vectors.json 다시 쓰기
```

## 예상 크기 (어림, 첫 실행 뒤 Actions 요약의 실제 숫자로 고칠 것)
- 조각 하나는 서울 위도에서 약 1.9 km × 1.9 km(약 3.9 km²). 남한 땅 약 10만 km² → 길이 있는 조각 **약 2만~2.6만 개**.
- 걷는 길 노드 약 1,000만~1,500만 개(추정). 노드 한 개가 `n`에 약 33바이트 + `w` 참조 약 12바이트 → 전체 **약 400~700 MB(압축 전)**, gzip 전송은 그 1/4쯤.
- 도심 조각 하나는 압축 전 0.5~1.5 MB, 시골은 몇 KB.
- 주의: GitHub Pages 사이트 권장 한도는 1 GB예요. 넘으면 형식 v2(노드 id·좌표 차분 인코딩, 모양만 잡는 중간 노드 줄이기)로 줄여야 해요.
