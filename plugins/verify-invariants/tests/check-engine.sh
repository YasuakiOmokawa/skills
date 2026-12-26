#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
check=$here/../skills/verify-invariants/scripts/check-model.sh
results=$(mktemp -d)
trap 'rm -rf "$results"' EXIT

judge() {
  local expected=$1 needed=$2 model=$3 name status=0
  name=$(basename "$model" .blood)
  bash "$check" "$model" >"$results/$name.out" 2>&1 || status=$?
  case "$expected $status" in
    "verified 0" | "refused 1" | "refused 101") grep -q "$needed" "$results/$name.out" && echo "ok $name" && return ;;
  esac
  echo "NG $name: expected $expected with '$needed', exit $status"
  tail -20 "$results/$name.out"
}

for model in "$here"/engine/verified/*.blood; do judge verified "breaks with" "$model" >"$results/$(basename "$model").verdict" & done
for model in "$here"/engine/verified-with-2-halfway/*.blood; do judge verified "breaks with 2 halfway" "$model" >"$results/$(basename "$model").verdict" & done
for model in "$here"/engine/refused/*.blood; do judge refused "" "$model" >"$results/$(basename "$model").verdict" & done
wait

cat "$results"/*.verdict
! grep -q '^NG' "$results"/*.verdict
