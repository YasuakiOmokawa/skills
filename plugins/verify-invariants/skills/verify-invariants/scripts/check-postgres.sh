#!/usr/bin/env bash
set -euo pipefail

image=${1:-postgres:16.8-alpine3.21}
workers=${2:-8}
assets=$(cd "$(dirname "$0")/../assets" && pwd)
PATH="$PATH:$HOME/.blood/bin"
container=verify-invariants-pg-$$
build=$(mktemp -d)

cleanup() {
  docker rm -f "$container" >/dev/null 2>&1 || true
  rm -rf "$build"
}
trap cleanup EXIT

database() { docker exec -i "$container" psql -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }

docker run -d --rm --name "$container" -e POSTGRES_PASSWORD=disposable --tmpfs /var/lib/postgresql/data:size=4g "$image" \
  -c autovacuum=off -c fsync=off -c synchronous_commit=off -c max_wal_size=256MB >/dev/null
cp "$assets"/interleave/* "$assets"/postgres/* "$build/"
(cd "$build" && { blood pkg fetch && blood build --release conform.main -o conform; } >build.log 2>&1) || { cat "$build/build.log" >&2; exit 2; }
"$build/conform" >"$build/schedules"
for _ in $(seq 100); do docker exec "$container" psql -U postgres -h 127.0.0.1 -c 'select 1' >/dev/null 2>&1 && break; sleep 0.3; done

database -c "create database schedules"
{ cat "$build/replay.sql"; echo "copy schedule from stdin;"; cat "$build/schedules"; echo '\.'; } | database -d schedules
for worker in $(seq "$workers"); do database -c "create database replay_$worker template schedules"; done
for worker in $(seq "$workers"); do
  database -d "replay_$worker" -c "call replay($worker - 1, $workers)" >"$build/replayed_$worker" 2>&1 &
done
wait

cat "$build"/replayed_* | sed -n -e 's/^WARNING: *//p' -e '/^ERROR/,+3p' | head -40
cat "$build"/replayed_* | awk '$1 == "INFO:" { schedules += $2; differences += $5 } END { print schedules + 0 " schedules replayed, " differences + 0 " differences"; exit !(schedules > 0 && differences == 0) }'
