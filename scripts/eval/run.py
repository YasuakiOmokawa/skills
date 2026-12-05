from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

_SCAFFOLD_RE = re.compile(r"^\s*scaffold_script:", re.MULTILINE)


def needs_scaffold(suite_root: Path) -> bool:
    return any(_SCAFFOLD_RE.search(path.read_text(encoding="utf-8")) for path in suite_root.glob("**/case.yaml"))


def commands(plugin_dir: Path, cases: list[str], passthrough: list[str], scaffold: bool) -> list[list[str]]:
    base = ["claude", "plugin", "eval", ".", "--judge-model", "sonnet", "--allow-tools", "Write,Edit,Bash"]
    if scaffold:
        base += ["--scaffold", "--trust-plugin"]
    if not cases:
        return [base + passthrough]
    runs = []
    for case in cases:
        extra = list(passthrough)
        if "--json" in extra:
            index = extra.index("--json") + 1
            extra[index] = re.sub(r"(\.json)?$", f"-{case}.json", extra[index], count=1)
        runs.append(base + ["--case", case] + extra)
    return runs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="claude plugin eval を repo の既定の引数で走らせる。--case は 1 つずつ別の実行にする",
    )
    parser.add_argument("plugin_dir", type=Path)
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--print", action="store_true", dest="print_only")
    argv = sys.argv[1:] if argv is None else argv
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    passthrough = argv[split + 1:]
    runs = commands(args.plugin_dir, args.case, passthrough, needs_scaffold(args.plugin_dir))
    for run in runs:
        print(" ".join(run), file=sys.stderr)
        if not args.print_only:
            completed = subprocess.run(run, cwd=args.plugin_dir)
            if completed.returncode:
                return completed.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
