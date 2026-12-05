from __future__ import annotations

import json
import re
import subprocess
import sys


def title_errors(title: str, base_version: str, head_version: str) -> list[str]:
    if base_version == head_version:
        return []
    if re.fullmatch(rf"chore: .+ \(v{re.escape(head_version)}\)", title):
        return []
    return [f"title '{title}' must be 'chore: <変更概要> (v{head_version})' because marketplace.json moves to {head_version}"]


def _version_at(ref: str) -> str:
    text = subprocess.run(
        ["git", "show", f"{ref}:.claude-plugin/marketplace.json"], check=True, text=True, capture_output=True
    ).stdout
    return json.loads(text)["version"]


def main() -> int:
    base_ref, title = sys.argv[1], sys.argv[2]
    merge_base = subprocess.run(
        ["git", "merge-base", base_ref, "HEAD"], check=True, text=True, capture_output=True
    ).stdout.strip()
    with open(".claude-plugin/marketplace.json", encoding="utf-8") as handle:
        head_version = json.load(handle)["version"]
    errors = title_errors(title, _version_at(merge_base), head_version)
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print("OK: title matches the version bump")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
