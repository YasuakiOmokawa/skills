#!/usr/bin/env bash
set -euo pipefail

usage="usage: check-model.sh <model.blood> [most states per search]"
model=${1:?$usage}
here=$(cd "$(dirname "$0")" && pwd)
engine=$here/../assets/interleave
source "$here/blood.sh"

cp "$model" "$build/model.blood"
compile interleave.main
cd "$build"
./check "${@:2}"
