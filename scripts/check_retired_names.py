from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_READER_FACING = ("README.md", "CLAUDE.md", "GLOSSARY.md", "plugins/*/skills/**", "plugins/*/evals/outcomes.md")


def retired_names(name_status_log: str, live: set[str]) -> set[str]:
    names = set()
    for line in name_status_log.splitlines():
        fields = line.split("\t")
        if fields[0][:1] in {"D", "R"} and len(fields) > 1:
            parts = fields[1].split("/")
            if len(parts) > 1 and parts[0] == "plugins":
                names.add(parts[1])
    return names - live


def mention_errors(retired: set[str], files: dict[str, str]) -> list[str]:
    errors = []
    for name in sorted(retired):
        pattern = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(name)}(?![A-Za-z0-9_-])")
        for path, text in sorted(files.items()):
            if pattern.search(text):
                errors.append(f"{path}: mentions retired plugin '{name}'")
    return errors


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, text=True, capture_output=True).stdout


def main() -> int:
    live = {path.name for path in Path("plugins").iterdir() if path.is_dir()}
    log = _git("log", "--name-status", "--format=", "--diff-filter=DR", "--", "plugins/*/.claude-plugin/plugin.json")
    paths = _git("ls-files", "--", *_READER_FACING).splitlines()
    files = {path: Path(path).read_text(encoding="utf-8") for path in paths if path.endswith(".md")}
    errors = mention_errors(retired_names(log, live), files)
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print("OK: no reader-facing text names a retired plugin")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
