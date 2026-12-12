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

call() {   # call BODY → 응답을 /tmp/sync_resp.json, HTTP 코드 출력
  local tok; tok=$(token)
  curl -sS -o /tmp/sync_resp.json -w '%{http_code}' --max-time 160 -X POST "$FN_URL" \
    -H "Authorization: Bearer $tok" -H "content-type: application/json" -d "$1" || echo 000
}

START=$(date +%s); FAILED=0; FILES=0
for ((i = 0; i < N; i++)); do
  ok=0
  for attempt in 1 2 3 4; do
    t0=$(date +%s)
    code=$(call "{\"tag\":\"$TAG\",\"chunk\":$i}")
    if [ "$code" = "200" ]; then ok=1; break; fi
    echo "조각 $i 시도 $attempt: HTTP $code $(head -c 200 /tmp/sync_resp.json 2>/dev/null)"
    sleep $((attempt * 10))
  done
  if [ "$ok" = 1 ]; then
    f=$(python3 -c "import json;d=json.load(open('/tmp/sync_resp.json'));print(d['ok'],d['ms'])")
    FILES=$((FILES + ${f% *}))
    if [ $((i % 10)) -eq 0 ] || [ $i -eq $((N - 1)) ]; then echo "조각 $((i + 1))/$N 파일 ${f% *} · 함수 ${f#* }ms · 왕복 $(( $(date +%s) - t0 ))s"; fi
  else
    FAILED=$((FAILED + 1))
  fi
done
ELAPSED=$(( $(date +%s) - START ))
echo "올린 파일 $FILES · 실패 조각 $FAILED · ${ELAPSED}s"

if [ "$FAILED" -gt 0 ]; then
  echo "실패한 조각이 있어 sync.json 을 바꾸지 않음 (Release $TAG 는 남겨 둠 — 다시 실행)" >&2
  exit 1
fi
code=$(call "{\"tag\":\"$TAG\",\"finish\":true}")
echo "sync.json: HTTP $code $(cat /tmp/sync_resp.json)"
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
