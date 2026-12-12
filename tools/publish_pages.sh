#!/usr/bin/env bash
# gh-pages 에 올리기 — 두 워크플로(build-tiles · build-base)가 서로의 폴더를 지우지 않게.
#
#   publish_pages.sh mine    SRC  PATH...   # SRC/PATH... 만 바꿈, 나머지는 지금 gh-pages 그대로 (build-base: base)
#   publish_pages.sh all-but SRC  PATH...   # SRC 전체로 바꾸되 지금 gh-pages 의 PATH... 는 남김 (build-tiles: base)
#
# 지금 gh-pages 를 깊이 1로 받아 → 고친 뒤 → 이력 없는(orphan) 커밋 하나로 force-with-lease push.
# 받은 옛 끝 커밋이 로컬에 있으므로 바뀌지 않은 파일은 다시 보내지 않음. 다른 실행이 그새 올렸으면 다시 받아 3번까지.
# 필요: GH_PUSH_URL (https://x-access-token:TOKEN@github.com/OWNER/REPO.git), COMMIT_MSG
set -euo pipefail

MODE="$1"; SRC="$(cd "$2" && pwd)"; shift 2
PATHS=("$@")
: "${GH_PUSH_URL:?}" "${COMMIT_MSG:?}"
WORK="${PAGES_WORK:-/tmp/pages}"

for attempt in 1 2 3; do
  rm -rf "$WORK"
  OLD=""
  if git ls-remote --exit-code "$GH_PUSH_URL" refs/heads/gh-pages >/dev/null 2>&1; then
    git clone -q --depth 1 --single-branch --branch gh-pages "$GH_PUSH_URL" "$WORK"
    OLD="$(git -C "$WORK" rev-parse HEAD)"
  else
    git init -q -b gh-pages "$WORK"
    git -C "$WORK" remote add origin "$GH_PUSH_URL"
  fi
  cd "$WORK"
  git config user.name "github-actions[bot]"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

  if [ "$MODE" = "mine" ]; then
    for p in "${PATHS[@]}"; do
      rm -rf "./$p"
      if [ -e "$SRC/$p" ]; then mkdir -p "$(dirname "./$p")"; cp -a "$SRC/$p" "./$p"; fi
    done
  elif [ "$MODE" = "all-but" ]; then
    KEEP=$(mktemp -d)
    for p in "${PATHS[@]}"; do
      if [ -e "./$p" ]; then mkdir -p "$KEEP/$(dirname "$p")"; mv "./$p" "$KEEP/$p"; fi
    done
    find . -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
    cp -a "$SRC/." .
    for p in "${PATHS[@]}"; do
      if [ -e "$KEEP/$p" ]; then rm -rf "./$p"; mkdir -p "$(dirname "./$p")"; mv "$KEEP/$p" "./$p"; fi
    done
    rm -rf "$KEEP"
  else
    echo "모드는 mine 또는 all-but" >&2; exit 2
  fi
  touch .nojekyll

  # 이력 없는 커밋 하나 (gh-pages 가 커지지 않게)
  git checkout -q --orphan publish
  git add -A .
  git commit -q -m "$COMMIT_MSG"
  if [ -n "$OLD" ]; then
    LEASE="--force-with-lease=gh-pages:$OLD"
  else
    LEASE="--force"
  fi
  if git push -q $LEASE origin publish:gh-pages; then
    echo "gh-pages 올림 ($(git rev-parse --short HEAD), 시도 $attempt)"
    exit 0
  fi
  echo "push 실패(다른 실행이 먼저 올렸을 수 있음) — 다시 받아 재시도 $attempt" >&2
  cd /
  sleep $((attempt * 20))
done
echo "gh-pages 올리기 3번 실패" >&2
exit 1
