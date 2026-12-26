#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 3 ]; then
  echo "usage: check-property.sh <shape.json> <number of inputs> <command that answers each input... | inputs>" >&2
  exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
engine=$here/../assets/property
source "$here/blood.sh"

compile property.main
status=0
"$build/check" "$1" "$build/said" "${@:2}" || status=$?
[ "$status" -eq 0 ] || [ ! -s "$build/said" ] || { echo "--- the command's stderr, last 20 lines" >&2; tail -20 "$build/said" >&2; }
exit "$status"
