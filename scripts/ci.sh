#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
base="${1:-origin/main}"
python3 -m unittest scripts/test_*.py
python3 scripts/validate_skills.py
python3 -m scripts.lint_evals
python3 -m scripts.check_retired_names
python3 scripts/check_version_bump.py "$base"
python3 -m scripts.eval_coverage check "$base"
python3 -m scripts.check_pr_title "$base" "${PR_TITLE:-$(git log -1 --format=%s)}"
