#!/usr/bin/env bash
set -euo pipefail

usage="usage: check-model.sh <model.blood> [most states per search]"
model=${1:?$usage}
engine=$(cd "$(dirname "$0")/../assets/interleave" && pwd)
version=$(sed -n 's/^ *toolchain: "\(.*\)"$/\1/p' "$engine/package.blood")
PATH="$PATH:$HOME/.blood/bin"

if ! command -v blood >/dev/null; then
  cat >&2 <<GUIDE
blood が無い。導入の手順:
  1. https://github.com/anomalyco/blood/blob/v$version/tools/install/install.sh を保存して読む
  2. sh install.sh --version $version
GUIDE
  exit 127
fi

build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
cp "$engine"/* "$build/"
cp "$model" "$build/model.blood"
cd "$build"
{ blood pkg fetch && blood build --release interleave.main -o check; } >build.log 2>&1 || { cat build.log >&2; exit 2; }
./check "${@:2}"
