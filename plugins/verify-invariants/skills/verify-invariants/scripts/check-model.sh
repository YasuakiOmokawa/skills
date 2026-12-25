#!/usr/bin/env bash
set -euo pipefail

model=${1:?usage: check-model.sh <model directory>}
version=$(sed -n 's/^ *toolchain: "\(.*\)"$/\1/p' "$model/package.blood")

if ! command -v blood >/dev/null; then
  cat >&2 <<GUIDE
blood が PATH に無い。導入の手順:
  1. https://github.com/anomalyco/blood/blob/v$version/tools/install/install.sh を保存して読む
  2. sh install.sh --version $version
  3. export PATH="\$HOME/.blood/bin:\$PATH"
GUIDE
  exit 127
fi

cd "$model"
blood check
blood test --release
blood run --release
