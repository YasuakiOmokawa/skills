from __future__ import annotations

import re
import sys
from pathlib import Path

_MACHINE_PATH_RE = re.compile(r"(?<![A-Za-z0-9_.])(?:~/|\$HOME\b|\$\{HOME\}|/Users/|/home/|/private/|/var/folders/|/tmp/)")
_GIT_INIT_RE = re.compile(r"\bgit\s+init\b[^\n]*")
_NPM_INSTALL_RE = re.compile(r"[^\n]*\bnpm\s+(?:install|i|ci)\b[^\n]*")
_GRADER_TYPE_RE = re.compile(r"^type:\s*(\S+)", re.MULTILINE)
_SKILL_NOT_FIRED_RE = re.compile(r"^tool:\s*Skill\s*$.*^max:\s*0\s*$", re.MULTILINE | re.DOTALL)
_SCAFFOLD_RE = re.compile(r"^\s*scaffold_script:\s*(\S+)", re.MULTILINE)
_SUITES_WITHOUT_SKILL_NOT_FIRED_CASE = {"qa-ui"}


def git_init_errors(text: str) -> list[str]:
    errors = []
    for match in _GIT_INIT_RE.finditer(text):
        command = match.group(0)
        if "--template=" not in command:
            errors.append(f"'{command.strip()}' needs --template=")
        if "--bare" not in command and "--separate-git-dir" not in command:
            errors.append(f"'{command.strip()}' needs --separate-git-dir")
    return errors


def machine_path_errors(text: str) -> list[str]:
    return [f"machine-dependent path '{match.group(0)}'" for match in _MACHINE_PATH_RE.finditer(text)]


def npm_install_errors(text: str) -> list[str]:
    errors = []
    for match in _NPM_INSTALL_RE.finditer(text):
        line = match.group(0).strip()
        if "--include=dev" not in line:
            errors.append(f"'{line}' needs --include=dev")
        if "NODE_OPTIONS=--use-system-ca" not in line:
            errors.append(f"'{line}' needs NODE_OPTIONS=--use-system-ca")
    return errors


def grader_types(case_dir: Path) -> list[str]:
    return [
        match.group(1)
        for grader in sorted((case_dir / "graders").glob("*.md"))
        for match in [_GRADER_TYPE_RE.search(grader.read_text(encoding="utf-8"))]
        if match
    ]


def is_negative_case(case_dir: Path) -> bool:
    return any(
        _SKILL_NOT_FIRED_RE.search(grader.read_text(encoding="utf-8"))
        for grader in (case_dir / "graders").glob("*.md")
    )


def case_errors(case_dir: Path) -> list[str]:
    errors = []
    prompt = (case_dir / "prompt.md").read_text(encoding="utf-8")
    errors += [f"prompt.md: {message}" for message in machine_path_errors(prompt) + git_init_errors(prompt)]
    case_yaml = case_dir / "case.yaml"
    if case_yaml.is_file():
        for match in _SCAFFOLD_RE.finditer(case_yaml.read_text(encoding="utf-8")):
            script = case_dir / match.group(1)
            text = script.read_text(encoding="utf-8")
            errors += [f"{script.name}: {message}" for message in git_init_errors(text) + npm_install_errors(text)]
    types = grader_types(case_dir)
    if types and all(kind == "tool_used" for kind in types):
        errors.append("every grader is tool_used; add a grader that observes the outcome")
    return errors


def case_directories(suite: Path) -> list[Path]:
    return sorted(path.parent for path in suite.glob("*/prompt.md"))


def suite_errors(suite: Path, needs_negative_case: bool) -> list[str]:
    cases = case_directories(suite)
    errors = [f"{case.name}: {message}" for case in cases for message in case_errors(case)]
    if needs_negative_case and cases and not any(is_negative_case(case) for case in cases):
        errors.append("no negative case: add a case with a tool_used Skill grader that has max: 0")
    return errors


def repository_errors(root: Path) -> list[str]:
    errors = []
    for suite in sorted(root.glob("plugins/*/evals")):
        needs_negative_case = suite.parent.name not in _SUITES_WITHOUT_SKILL_NOT_FIRED_CASE
        errors += [f"{suite.relative_to(root)}/{message}" for message in suite_errors(suite, needs_negative_case)]
    for suite in sorted(root.glob("evals-chain")):
        errors += [f"{suite.relative_to(root)}/{message}" for message in suite_errors(suite, False)]
    return errors


def main() -> int:
    errors = repository_errors(Path.cwd())
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print("OK: eval cases follow the sandbox rules")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
