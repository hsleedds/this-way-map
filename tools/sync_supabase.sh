#!/usr/bin/env bash
# 서울 Supabase 저장소(thisway-map)로 옮기기 (HS 12-12 22:23 「가능하면 모두 국내서버로」).
#
#   sync_supabase.sh SRC LAYER...      예) sync_supabase.sh site tiles transit exits access poi intercity
#
# 1) tools/sync_pack.py 로 tar.gz 조각 + manifest.json  2) 이 저장소 Release sync-<run_id>[-<attempt>] 에 올림
# 3) Edge Function thisway-map-sync 를 조각마다 부름(GitHub OIDC 토큰, 비밀값 없음) → 함수가 Release 에서 받아 저장소에 올림
# 4) {"finish":true} → sync.json  5) 예전 sync-* Release 지움
# 필요: permissions id-token: write · contents: write, GH_TOKEN, SYNC_SOURCE(선택)
set -euo pipefail

SRC="$1"; shift
LAYERS=("$@")
FN_URL="${SYNC_FN_URL:-https://dpuhpcgtkddsxoeinzxp.supabase.co/functions/v1/thisway-map-sync}"
REPO="${GITHUB_REPOSITORY:?}"
TAG="sync-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:-1}"
OUT="${SYNC_WORK:-/tmp/sync_chunks}"
: "${ACTIONS_ID_TOKEN_REQUEST_URL:?id-token: write 권한 필요}" "${ACTIONS_ID_TOKEN_REQUEST_TOKEN:?}"

rm -rf "$OUT"
python3 "$(dirname "$0")/sync_pack.py" "$SRC" --out "$OUT" --tag "$TAG" --layers "${LAYERS[@]}" --source "${SYNC_SOURCE:-}"
N=$(python3 -c "import json,sys;print(len(json.load(open(sys.argv[1]))['chunks']))" "$OUT/manifest.json")

# 이 실행의 Release (도구용, 미리보기 표시)
gh release create "$TAG" -R "$REPO" --target "$GITHUB_SHA" --prerelease --latest=false \
  --title "$TAG (Supabase 옮기기용 임시)" --notes "서울 Supabase 저장소 thisway-map 으로 옮기는 묶음. 끝나면 지움." >/dev/null
# 한 번에 너무 많이 올리지 않게 20개씩
( cd "$OUT" && ls chunk-*.tar.gz | xargs -n 20 sh -c 'tag="$0"; repo="$1"; shift; gh release upload "$tag" -R "$repo" "$@" --clobber' "$TAG" "$REPO" )
gh release upload "$TAG" -R "$REPO" "$OUT/manifest.json" --clobber
echo "Release $TAG: 조각 $N개 올림"

token() {
  curl -fsS -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
    "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=thisway-map-sync" | python3 -c "import json,sys;print(json.load(sys.stdin)['value'])"
}

call() {   # call BODY OUTFILE → HTTP 코드 출력
  local tok; tok=$(token)
  curl -sS -o "$2" -w '%{http_code}' --max-time 160 -X POST "$FN_URL" \
    -H "Authorization: Bearer $tok" -H "content-type: application/json" -d "$1" || echo 000
}

run_chunk() {   # 조각 하나: 4번까지 다시. 성공하면 $RES/ok-i 에 "파일 ms"
  local i="$1" code attempt t0
  for attempt in 1 2 3 4; do
    t0=$(date +%s)
    code=$(call "{\"tag\":\"$TAG\",\"chunk\":$i}" "$RES/resp-$i")
    if [ "$code" = "200" ]; then
      python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(d['ok'],d['ms'])" "$RES/resp-$i" > "$RES/ok-$i"
      if [ $((i % 20)) -eq 0 ]; then echo "조각 $i/$N 파일 $(cut -d' ' -f1 "$RES/ok-$i") · 함수 $(cut -d' ' -f2 "$RES/ok-$i")ms · 왕복 $(( $(date +%s) - t0 ))s"; fi
      return 0
    fi
    echo "조각 $i 시도 $attempt: HTTP $code $(head -c 200 "$RES/resp-$i" 2>/dev/null)"
    sleep $((attempt * 10))
  done
  return 0
}
export -f token call run_chunk
export TAG N FN_URL
export RES; RES=$(mktemp -d)

# 조각을 동시에 SYNC_PARALLEL(기본 4)개씩 — 함수 요청마다 CPU 2초 한도는 따로
START=$(date +%s)
seq 0 $((N - 1)) | xargs -P "${SYNC_PARALLEL:-4}" -I{} bash -c 'run_chunk {}'
ELAPSED=$(( $(date +%s) - START ))
DONE=$(ls "$RES" | grep -c '^ok-' || true)
FAILED=$((N - DONE))
FILES=$(cat "$RES"/ok-* 2>/dev/null | awk '{s+=$1} END {print s+0}')
echo "올린 파일 $FILES · 실패 조각 $FAILED · ${ELAPSED}s"

if [ "$FAILED" -gt 0 ]; then
  echo "실패한 조각이 있어 sync.json 을 바꾸지 않음 (Release $TAG 는 남겨 둠 — 다시 실행)" >&2
  exit 1
fi
code=$(call "{\"tag\":\"$TAG\",\"finish\":true}" "$RES/finish")
echo "sync.json: HTTP $code $(cat "$RES/finish")"
[ "$code" = "200" ] || exit 1

# 예전 sync-* Release 지우기 (이번 것만 남김 → 끝나면 이번 것도 지움)
for old in $(gh release list -R "$REPO" --limit 100 --json tagName --jq '.[].tagName' | grep -E '^sync-[0-9]+(-[0-9]+)?$' || true); do
  gh release delete "$old" -R "$REPO" --yes --cleanup-tag >/dev/null 2>&1 || true
done
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  {
    echo "## 서울 Supabase 저장소(thisway-map)"
    echo ""
    echo "층 ${LAYERS[*]} · 조각 $N개 · 파일 $FILES개 · ${ELAPSED}초"
    echo "주소: https://dpuhpcgtkddsxoeinzxp.supabase.co/storage/v1/object/public/thisway-map/"
  } >> "$GITHUB_STEP_SUMMARY"
fi
