import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path

REPORT_PLACEHOLDER = "{report}"
AC_ID = re.compile(r"AC-\d{3}")
PLAN_SECTIONS = ("Requirements", "Ground Review", "Acceptance Criteria", "MECE Review")
PLAN_HEADING = re.compile(r"^## Acceptance Criteria[ \t]*$", re.M)
REQUIREMENT_LINE = re.compile(r"^- (R-\d+):", re.M)
REQUIREMENT_ID = re.compile(r"R-\d+")
CRITERION_LINE = re.compile(r"^- (?:\[[ xX]\] )?(AC-\d{3}):[ \t]*(?:\[(規則|非影響)\])?(.*)$", re.M)
ROW_WITHOUT_CRITERION = re.compile(r"[\s`*]*(?:未検証|範囲外|不足情報|文書[:：])")
DOCUMENT_ROW = re.compile(r"[\s`*]*文書[:：](.*)")
ROW_DESTINATIONS = "`未検証:`、`範囲外:`、`不足情報:`、`文書:`"
REQUIREMENT_ROW = re.compile(r"^\|[ \t]*(R-\d+)[ \t]*\|(.*)\|[ \t]*$", re.M)
GATE_LINE = re.compile(r"^- Gate:[ \t]*(.*)$", re.M)
GATE_READY = re.compile(r"ready(?:\s*[(（].*)?")
AC_IDS_LINE = re.compile(r"^- AC IDs:[ \t]*(.*)$", re.M)
SOURCE_NOTE = "(出典:"
KINDS = {"規則": "rule", "非影響": "non-impact"}
DEPENDENCY_DIRS = ("node_modules", ".venv", "vendor/bundle")
DEPENDENCY_MANIFEST = re.compile(r"(?:package\.json|package-lock\.json|npm-shrinkwrap\.json|bun\.lockb?|yarn\.lock|pnpm-lock\.yaml|Gemfile(?:\.lock)?|pyproject\.toml|uv\.lock|poetry\.lock|Pipfile(?:\.lock)?|requirements[\w.-]*\.txt|go\.(?:mod|sum)|Cargo\.(?:toml|lock)|composer\.(?:json|lock))")
DOCUMENT_FILE = re.compile(r".+\.(?:md|markdown|rst|adoc)")
FILE_BESIDE_THE_PRODUCT = re.compile(r"(?<![\w.-])(?:[\w./@+-]*\.(?:md|markdown|rst|adoc)|CHANGELOG|README|GLOSSARY|ADR-?\d+|\.github/[\w./@+-]*|dependabot\.ya?ml|bunfig\.toml|(?:docker-)?compose(?:\.[\w-]+)*\.ya?ml|(?:[\w./@+-]*/)?" + DEPENDENCY_MANIFEST.pattern + r")(?![\w-])", re.ASCII)
SPIKE_RECORD = "define-done-spike-paths"
FAILED_TESTS_SHOWN = 20
RUN_STATES = {"pass", "fail"}
CHECK_RECORD = "define-done-checks"
PLAN_BASELINE = "Define-Done-Plan-Outside"
PLAN_BASELINE_LINE = re.compile(rf"^{PLAN_BASELINE}: ([0-9a-f]{{64}})$", re.M)
REJECTED_DECISIONS = "検査が拒んだ決定"
CHECK_COMMAND_REQUIREMENT = re.compile(r"`[^`]+`\s*(?:が|も)\s*(?:すべて|全部)?\s*(?:通る|成功する)[。.]?")
NON_GOAL_REQUIREMENT = re.compile(r"(?:まだ|今回は|(?:この|本) ?(?:issue|PR|計画) ?では)\s*(?:作ら|実装し|扱わ|含め|入れ)ない")
REQUIREMENT_TEXT = re.compile(r"^- (R-\d+):[ \t]*(.*)$", re.M)
QUOTE_OPENING = "(「"
RESIDUAL_RISKS = "残ったリスク"
RISK_DESTINATIONS = ("`AC-NNN`", "`実装のテスト:`", "`既存のテスト:`", "`規約`", "`未検証:`")
RISK_DESTINATION = re.compile(r"AC-\d{3}|(?:実装のテスト|既存のテスト|未検証)[:：]|規約")
IMPLEMENTATION_TEST_ROW = re.compile(r"実装のテスト[:：]")
EXISTING_TEST_ROW = re.compile(r"既存のテスト[:：](.*)")
PATH_TOKEN = re.compile(r"[\w@.+\-/]+")
NOTHING_NOTED = re.compile(r"-?\s*(?:無い|無し|なし|ない|該当なし|該当無し)(?:[\s。.、(（].*)?")
TABLE_RULE = re.compile(r"^\|[\s:|-]+\|$")
IMPORT_LINE = re.compile(r"\s*(?:import\b|from\s+\S+\s+import\b|require(?:_relative)?\b|(?:const|let|var)\s[^=]*=\s*require\()")
NO_NEWLINE = "\\ No newline at end of file"
INPUT_GIVEN_EVERY_TIME = ("plan", "spike", "worktree", "deviations")
INHERITED_COMMANDS = ("test_command", "guard_command", "check_command")


def git(repo, *args):
    completed = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} failed")
    return completed.stdout


def git_bytes(repo, *args, stdin=None):
    completed = subprocess.run(["git", "-C", str(repo), *args], input=stdin, capture_output=True)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace").strip() or f"git {' '.join(args)} failed")
    return completed.stdout


def diff_names(repo, *args):
    return [path for path in git(repo, "diff", "--name-only", "--no-renames", "-z", *args).split("\0") if path]


def outside_the_repo(paths):
    return [path for path in paths if Path(path).is_absolute() or ".." in Path(path).parts]


def run_tests(cwd, command):
    report = Path(cwd) / f".define-done-report-{os.getpid()}"
    try:
        completed = subprocess.run(command.replace(REPORT_PLACEHOLDER, report.name), shell=True, cwd=cwd, capture_output=True, text=True, timeout=1800)
        entries = parse_report(report.read_text(encoding="utf-8")) if report.exists() else []
    finally:
        report.unlink(missing_ok=True)
    return completed.returncode, completed.stdout + completed.stderr, entries


def parse_report(text):
    return parse_rspec_json(text) if text.lstrip().startswith("{") else parse_junit(text)


def parse_rspec_json(text):
    try:
        examples = json.loads(text).get("examples") or []
    except json.JSONDecodeError:
        return []
    states = {"passed": "pass", "failed": "fail"}
    return [
        {"files": [example.get("file_path", "")], "names": [example.get("full_description", ""), example.get("description", "")], "state": states.get(example.get("status"), "skipped")}
        for example in examples
    ]


def parse_junit(text):
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return []
    entries = []
    for case in root.iter("testcase"):
        if case.find("skipped") is not None:
            state = "skipped"
        elif case.find("failure") is not None or case.find("error") is not None or case.get("failure"):
            state = "fail"
        else:
            state = "pass"
        classname = case.get("classname", "")
        entries.append({
            "files": [case.get("file", ""), classname, classname.replace(".", "/")],
            "names": [case.get("name", ""), f"{classname} {case.get('name', '')}"],
            "state": state,
        })
    return entries


def same_file(candidate, path):
    candidate = candidate.replace("\\", "/").removeprefix("./")
    if not candidate:
        return False
    stem = posixpath.splitext(path)[0]
    return any(candidate == target or candidate.endswith("/" + target) or target.endswith("/" + candidate) for target in (path, stem))


def in_files(entry, paths):
    return any(same_file(candidate, path) for candidate in entry["files"] for path in paths)


def at_path(entry, paths):
    reported = [candidate.replace("\\", "/").removeprefix("./") for candidate in entry["files"]]
    return any(candidate == path or candidate.endswith("/" + path) for candidate in reported for path in paths)


def matches(entry, test):
    return in_files(entry, [test["file"]]) and any(name == test["name"] or name.endswith(test["name"]) for name in entry["names"] if name)


def states_by_ac(entries, mapping):
    states = {}
    for test in mapping:
        found = [entry["state"] for entry in entries if matches(entry, test)]
        states.setdefault(test["ac"], []).extend(found or ["missing"])
    return states


def outcome(states):
    if not states or "missing" in states or "skipped" in states:
        return "missing"
    if all(state == "fail" for state in states):
        return "fail"
    if all(state == "pass" for state in states):
        return "pass"
    return "mixed"


def changed_files(repo, files):
    entries = git(repo, "status", "--porcelain", "-z", "--untracked-files=all", "--", *files).split("\0")
    dirty = {entry[3:] for entry in entries if len(entry) > 3}
    return [path for path in files if path in dirty]


SET_ASIDE_MESSAGE = "define-done check: 受け入れテストの外の変更"


def outside_paths(repo, files):
    tracked = git(repo, "diff", "--name-only", "--no-renames", "-z", "HEAD").split("\0")
    untracked = git(repo, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    given = set(files)
    return sorted({path for path in tracked + untracked if path and path not in given})


def snapshot(repo, paths):
    state = {}
    for path in paths:
        full = Path(repo) / path
        state[path] = git(repo, "hash-object", "--", path).strip() if full.is_file() else None
    return state


def stash_shas(repo):
    return git(repo, "stash", "list", "--format=%H").split()


class SetAside:
    def __init__(self, repo, paths):
        self.repo, self.paths = repo, paths
        self.before = snapshot(repo, paths)
        self.sha = None
        self.applied = True
        self.staged_deletions = []
        self.intended = []
        self.index_entries = b""

    def stash(self):
        if not self.paths:
            return
        existing = stash_shas(self.repo)
        self.intended = diff_names(self.repo, "--diff-filter=A")
        if self.intended:
            git(self.repo, "--literal-pathspecs", "reset", "-q", "--", *self.intended)
        deleted = set(diff_names(self.repo, "--cached", "--diff-filter=D", "HEAD"))
        self.staged_deletions = [path for path in self.paths if path in deleted]
        if self.staged_deletions:
            git(self.repo, "reset", "-q", "--", *self.staged_deletions)
        pending = self.status()
        if not pending.strip():
            return
        self.index_entries = git_bytes(self.repo, "ls-files", "--stage", "-z", "--", *self.paths)
        try:
            git(self.repo, "stash", "push", "-q", "--include-untracked", "-m", SET_ASIDE_MESSAGE, "--", *self.paths)
        finally:
            shas = stash_shas(self.repo)
            if shas and shas[0] not in existing:
                self.sha, self.applied = shas[0], self.status() == pending
        if self.sha is None:
            raise RuntimeError("受け入れテストの外の変更を退避できなかった")

    def status(self):
        return git(self.repo, "status", "--porcelain", "--untracked-files=all", "--", *self.paths)

    def apply(self):
        if self.sha and not self.applied:
            git(self.repo, "stash", "apply", "-q", self.sha)
            git(self.repo, "reset", "-q", "--", *self.paths)
            git_bytes(self.repo, "update-index", "-z", "--index-info", stdin=self.index_entries)
            self.applied = True

    def restore(self):
        tree_is_back = False
        try:
            if self.sha:
                self.apply()
                if snapshot(self.repo, self.paths) != self.before:
                    raise RuntimeError("戻した変更が退避の前と一致しない")
            tree_is_back = True
            if self.staged_deletions:
                git(self.repo, "rm", "-q", "--cached", "--ignore-unmatch", "--", *self.staged_deletions)
                self.staged_deletions = []
            present = [path for path in self.intended if (Path(self.repo) / path).exists()]
            if present:
                git(self.repo, "--literal-pathspecs", "add", "-N", "-f", "--", *present)
            self.intended = []
            if self.sha:
                index = stash_shas(self.repo).index(self.sha)
                git(self.repo, "stash", "drop", "-q", f"stash@{{{index}}}")
        except (RuntimeError, ValueError) as exc:
            left = [
                *([f"退避は stash に残してある: `git stash apply {self.sha}` で戻す"] if self.sha and not tree_is_back else []),
                *([f"stage していた削除 ({', '.join(self.staged_deletions)}) を `git rm --cached` で stage し直す"] if self.staged_deletions else []),
                *([f"intent-to-add だった {', '.join(self.intended)} を `git add -N -f` で戻す"] if self.intended else []),
                *([f"作業ツリーは戻してあるので、退避の stash ({self.sha}) は消してよい"] if self.sha and tree_is_back else []),
            ]
            return [f"set-aside: 受け入れテストの外の変更を戻せなかった ({exc})。{'。'.join(left)}"]
        return []


def run_check(repo, command):
    completed = subprocess.run(command, shell=True, cwd=repo, capture_output=True, text=True, timeout=1800)
    if completed.returncode == 0:
        print("check: pass")
        return []
    print((completed.stdout + completed.stderr)[-4000:])
    return [f"check: check_command が exit {completed.returncode} で落ちた (lint、型、dead code の違反を直す)"]


def patch_paths(numstat):
    return {line.split("\t", 2)[2] for line in numstat.splitlines() if line.count("\t") >= 2}


def dependency_manifests(paths):
    return sorted(path for path in paths if DEPENDENCY_MANIFEST.fullmatch(posixpath.basename(path)))


def manifest_only_findings(repo, patch, manifests, candidates, test_command, new_files, mapping, kinds, implementation_tests):
    if not manifests or not candidates:
        return []
    included = [f"--include={path}" for path in manifests]
    git(repo, "apply", *included, patch)
    try:
        trial = kind_states(repo, test_command, new_files, mapping, kinds, implementation_tests)
    finally:
        git(repo, "apply", "-R", *included, patch)
    return [f"kind: {ac} は規則の基準だが、依存の宣言と lock の変更 ({', '.join(manifests)}) だけで通る (宣言の値を読むテストは振る舞いを観測しない。入れた依存で変わる振る舞いを観測するテストに直すか、要求の表で `範囲外: 規約` にする)" for ac in sorted(candidates) if trial["outcomes"].get(ac) == "pass"]


def document_findings(repo, paths, proved, test_command, new_files, mapping, kinds, implementation_tests):
    documents = sorted(path for path in paths if DOCUMENT_FILE.fullmatch(posixpath.basename(path)))
    candidates = sorted(ac for ac, state in proved.items() if state == "pass")
    if not documents or not candidates:
        return []
    held = SetAside(repo, documents)
    try:
        held.stash()
        trial = kind_states(repo, test_command, new_files, mapping, kinds, implementation_tests)
    except BaseException:
        for error in held.restore():
            print(error)
        raise
    errors = held.restore()
    return errors + [
        f"document: {ac} は、文書の変更 ({', '.join(documents)}) を戻すと通らなくなる ({trial['outcomes'].get(ac)})。文書を読むテストは振る舞いを観測しない。文書を読むテストを消して製品を動かして観測するテストだけを残し、文書を書く要求は要求の表で `文書: <path>` にする"
        for ac in candidates
        if trial["outcomes"].get(ac) != "pass"
    ]


def spike_findings(repo, spike, files):
    patch = Path(spike)
    if not patch.is_file():
        return [f"spike: 試作の実装の patch {spike} が無い"]
    if Path(repo).resolve() in patch.resolve().parents:
        return [f"spike: 試作の実装の patch {spike} は repo の外に置く"]
    numstat = subprocess.run(["git", "-C", str(repo), "apply", "--numstat", str(patch.resolve())], capture_output=True, text=True)
    if numstat.returncode != 0:
        return [f"spike: 試作の実装の patch を読めない ({numstat.stderr.strip()})"]
    touched = patch_paths(numstat.stdout)
    given = sorted(touched & set(files))
    if given:
        return [f"spike: 試作の実装の patch が、渡したファイル {', '.join(given)} を変えている"]
    if not touched:
        return ["spike: 試作の実装の patch が何も変えない"]
    return []


def plan_sections(text):
    found = {}
    for chunk in re.split(r"^(?=## )", text, flags=re.M):
        title, _, body = chunk.partition("\n")
        if title.startswith("## "):
            found.setdefault(title[3:].strip(), []).append(body)
    return found


def outside_digest(text):
    kept = [chunk.rstrip() for chunk in re.split(r"^(?=## )", text, flags=re.M) if chunk.partition("\n")[0][3:].strip() not in PLAN_SECTIONS or not chunk.startswith("## ")]
    return hashlib.sha256("\n".join(kept).encode("utf-8")).hexdigest()


def baseline_findings(plan, spike):
    preamble = Path(spike).read_text(encoding="utf-8", errors="replace").split("diff --git", 1)[0]
    recorded = PLAN_BASELINE_LINE.search(preamble)
    if recorded is None or recorded.group(1) == outside_digest(plan.read_text(encoding="utf-8")):
        return []
    return [f"plan: 計画の 4 節の外が `spike-open` の後に変わっている。計画の本文は元に戻し、検査が拒んだ決定は `## MECE Review` の `### {REJECTED_DECISIONS}` に書く (計画の本文を直すのは呼び出し側。直した後の計画で確かめるなら `spike-open` からやり直す)"]


def table_rows(text):
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and not TABLE_RULE.match(line):
            rows.append((line, [cell.strip() for cell in line.strip("|").split("|")]))
    return rows


def subsections(body):
    return [(chunk.partition("\n")[0].strip(), chunk.partition("\n")[2]) for chunk in re.split(r"^### ", body, flags=re.M)[1:]]


def noted_lines(body, titled):
    return [line for title, text in subsections(body) if titled(title) for line in text.splitlines() if line.strip() and not NOTHING_NOTED.fullmatch(line.strip())]


def final_answer(plan, checked):
    sections = plan_sections(plan.read_text(encoding="utf-8"))
    review = sections["MECE Review"][0]
    ground = sections.get("Ground Review", [""])[0]
    rows = table_rows(review)
    rejected = next((text for title, text in subsections(review) if title == REJECTED_DECISIONS), "")
    kinds = [kind for _, kind, _ in CRITERION_LINE.findall(sections["Acceptance Criteria"][0])]
    unverified = [
        *noted_lines(ground, lambda title: title.startswith("未検証")),
        *[line for line in review.splitlines() if line.startswith("- 未検証")],
        *[line for line in noted_lines(review, lambda title: "未検証" in title) if not line.startswith("|")],
        *[line for line, cells in rows if len(cells) > 1 and not REQUIREMENT_ID.fullmatch(cells[0]) and cells[1].startswith("未検証")],
    ]
    patch = checked.get("spike", "")
    groups = [
        ("書き直した既存のテスト", [f"{target}: {reason}" for target, reason in checked.get("rewrites", {}).items()]),
        ("新しく作ったディレクトリ", [f"{target}: {reason}" for target, reason in checked.get("new_dirs", {}).items()]),
        ("実装の後に確かめた基準 (実装の前に落ちることは確かめていない)", checked.get("implemented", [])),
        ("基準の無い要求", [line for line, cells in rows if len(cells) > 1 and REQUIREMENT_ID.fullmatch(cells[0]) and ROW_WITHOUT_CRITERION.match(cells[1])]),
        ("実装が足すテスト", [line for line, cells in rows if len(cells) > 1 and cells[1].startswith("実装のテスト")]),
        ("実装のテストの対応 (作業ツリーの実装で通った)", [f"{test['risk']}: {test['file']}「{test['name']}」" for test in checked.get("impl_tests", [])]),
        ("未決の判断", noted_lines(ground, lambda title: title.startswith("未決"))),
        ("未検証", list(dict.fromkeys(unverified))),
        (REJECTED_DECISIONS, [line for line, _ in table_rows(rejected)[1:]]),
    ]
    lines = [
        *(["check: 直近の check が落ちた。下の理由を直して流し直す (落ちたまま終えるなら、最終回答に理由を書く)", *checked["failed"]] if checked.get("failed") else []),
        "要求:",
        *[line for line in sections["Requirements"][0].splitlines() if REQUIREMENT_LINE.match(line)],
        f"Gate: {GATE_LINE.findall(review)[0].strip()}",
        f"AC: 規則 {kinds.count('規則')} 件、非影響 {kinds.count('非影響')} 件",
        f"テストを確かめた AC: {', '.join(checked['acs'])}" if checked.get("acs") else ("テストを確かめた AC: 無い (AC が 0 件)" if "acs" in checked else "テストを確かめた AC: 無い (`check` が通っていない)"),
        *([f"ファイル: {', '.join(checked['files'])}"] if checked.get("files") else []),
        *([f"試作の patch: {patch}"] if patch and Path(patch).is_file() else []),
        *([("実装: 作業ツリーの実装で、テストを対応させた基準がすべて通った" if checked.get("acs") else "実装: 作業ツリーの実装で、渡した check_command と guard_command が通った")] if checked.get("worktree") else []),
    ]
    for title, found in groups:
        if found:
            lines += [f"{title}:", *found]
    return lines


def named_plan(repo, named):
    path = Path(named).expanduser()
    return path if path.is_absolute() else Path(repo) / path


def plan_inside(repo, named):
    if not named:
        return []
    try:
        return [named_plan(repo, named).resolve().relative_to(Path(repo).resolve()).as_posix()]
    except ValueError:
        return []


def locate_plan(repo, named, files):
    if named:
        return named_plan(repo, named), []
    candidates = [path for path in files if path.endswith(".md") and PLAN_HEADING.search((Path(repo) / path).read_text(encoding="utf-8"))]
    if len(candidates) == 1:
        return Path(repo) / candidates[0], []
    if candidates:
        return None, [f"plan: 計画の候補が複数ある ({', '.join(candidates)})。`plan` に計画の path を渡す"]
    return None, ["plan: 計画が渡したファイルに無い (`plan` に計画の path を渡す)"]


def plan_findings(plan, tested=None, gate_required=True):
    try:
        sections = plan_sections(plan.read_text(encoding="utf-8"))
    except OSError:
        return [f"plan: 計画 {plan} を読めない"], {}
    counts = {title: len(sections.get(title, [])) for title in PLAN_SECTIONS}
    if any(count != 1 for count in counts.values()):
        return [f"plan: 計画に `## {title}` の節が {count} 個ある (それぞれ 1 つにする)" for title, count in counts.items() if count != 1], {}
    requirements = sorted(set(REQUIREMENT_LINE.findall(sections["Requirements"][0])), key=lambda name: int(name[2:]))
    criteria = {}
    for ac, kind, rest in CRITERION_LINE.findall(sections["Acceptance Criteria"][0]):
        body, noted, sources = rest.rpartition(SOURCE_NOTE)
        criteria[ac] = {"kind": kind, "sources": set(REQUIREMENT_ID.findall(sources)) if noted else None, "body": body if noted else rest}
    review = sections["MECE Review"][0]
    errors = []
    gates = GATE_LINE.findall(review)
    if len(gates) != 1:
        errors.append(f"plan: `## MECE Review` に `- Gate:` の行が {len(gates)} 個ある")
    elif gate_required and not GATE_READY.fullmatch(gates[0].strip()):
        errors.append(f"plan: Gate が ready でない計画には受け入れテストを書かない (`- Gate: {gates[0].strip()}`)")
    listed_ids = AC_IDS_LINE.findall(review)
    if len(listed_ids) != 1:
        errors.append(f"plan: `## MECE Review` に `- AC IDs:` の行が {len(listed_ids)} 個ある")
    elif set(AC_ID.findall(listed_ids[0])) != set(criteria):
        differing = sorted(set(AC_ID.findall(listed_ids[0])) ^ set(criteria))
        errors.append(f"plan: `- AC IDs:` の行と `## Acceptance Criteria` の基準が {', '.join(differing)} で食い違う (AC-ID を 1 つずつ並べる)")
    if not requirements:
        errors.append("plan: `## Requirements` に `- R-n:` の行が無い")
    for requirement, line in REQUIREMENT_TEXT.findall(sections["Requirements"][0]):
        stated = line.split(QUOTE_OPENING, 1)[0].strip()
        if CHECK_COMMAND_REQUIREMENT.fullmatch(stated):
            errors.append(f"plan: {requirement} は検査コマンドが通ることだけを述べている。要求にせず `check_command` に渡す (`## Requirements` と要求の表から行を外す)")
        elif NON_GOAL_REQUIREMENT.search(stated):
            errors.append(f"plan: {requirement} は今回は作らないものを述べている。要求にせず、計画の範囲外の宣言と突き合わせる (`## Requirements` と要求の表から行を外す)")
    kinds = {}
    for ac in sorted(criteria if tested is None else tested):
        entry = criteria.get(ac)
        if entry is None:
            errors.append(f"plan: テストを対応させた {ac} が計画の `## Acceptance Criteria` に無い")
            continue
        if entry["kind"] in KINDS:
            kinds[ac] = KINDS[entry["kind"]]
        else:
            errors.append(f"plan: {ac} の行に種類の印 (`[規則]` か `[非影響]`) が無い")
        if entry["sources"] is None:
            errors.append(f"plan: {ac} の行に `(出典: ...)` が無い")
    for ac, entry in sorted(criteria.items()):
        unknown = sorted((entry["sources"] or set()) - set(requirements))
        if unknown:
            errors.append(f"plan: {ac} の出典 {', '.join(unknown)} が `## Requirements` に無い")
        named = sorted(set(FILE_BESIDE_THE_PRODUCT.findall(entry["body"])))
        if named:
            errors.append(f"plan: {ac} の本文が、文書、依存の宣言、開発の設定のファイル ({', '.join(named)}) を名指ししている。ファイルの中身は製品の振る舞いでない。製品を動かして観測できる結果に書き直すか、基準を消して要求の表を `文書: <path>` (文書を書く要求)、`範囲外: 規約として enforce-conventions で担保する` (宣言と設定)、`未検証: <理由>` のどれかにする")
    rows = {}
    for requirement, cell in REQUIREMENT_ROW.findall(review):
        rows[requirement] = f"{rows.get(requirement, '')} {cell}"
    for requirement in requirements:
        cell = rows.get(requirement)
        if cell is None:
            errors.append(f"plan: {requirement} が `## MECE Review` の要求の表に無い")
            continue
        if DOCUMENT_ROW.match(cell) and not written_paths(cell):
            errors.append(f"plan: 要求の表の {requirement} の `文書:` の行に path が無い (`文書: <repo からの相対 path>` と書く)")
        if ROW_WITHOUT_CRITERION.match(cell):
            continue
        named = AC_ID.findall(cell)
        if not AC_ID.match(cell.lstrip(" \t`*")):
            errors.append(f"plan: 要求の表の {requirement} の行が、対応する AC でも {ROW_DESTINATIONS} でも始まらない")
        elif not any(requirement in (criteria.get(ac, {}).get("sources") or ()) for ac in named):
            errors.append(f"plan: 要求の表は {requirement} を {', '.join(named)} に対応させているが、そのどれも出典に {requirement} を挙げていない (出典に足すか、行を {ROW_DESTINATIONS} のどれかにする)")
    for title, text in subsections(review):
        if RESIDUAL_RISKS not in title:
            continue
        for _, cells in table_rows(text)[1:]:
            if len(cells) < 2:
                continue
            destination = cells[1].lstrip("`* ")
            unknown = sorted(set(AC_ID.findall(destination)) - set(criteria)) if AC_ID.match(destination) else []
            if not RISK_DESTINATION.match(destination):
                errors.append(f"plan: 残ったリスクの表の「{cells[0]}」の守る先が {'、'.join(RISK_DESTINATIONS)} のどれでも始まらない")
            elif unknown:
                errors.append(f"plan: 残ったリスクの表の「{cells[0]}」の守る先 {', '.join(unknown)} が `## Acceptance Criteria` に無い")
    return errors, kinds


def written_paths(text):
    return [token.rstrip(".").removeprefix("./") for token in PATH_TOKEN.findall(text) if "/" in token or "." in token.strip(".")]


def required_documents(review):
    documents = []
    for requirement, cell in REQUIREMENT_ROW.findall(review):
        row = DOCUMENT_ROW.match(cell)
        documents.extend((requirement, path) for path in written_paths(row.group(1) if row else ""))
    return documents


def unwritten_document_findings(repo, review, files, plan):
    root = Path(repo).resolve()
    changed = {path for path in [*outside_paths(repo, files), *changed_files(repo, files)] if (root / path).resolve() != plan.resolve()}
    return [
        f"document: 要求の表の {requirement} の文書 {path} が、作業ツリーの実装で変わっていない (文書を書くか、要求の表の path を直す)"
        for requirement, path in required_documents(review)
        if not any(candidate == path.rstrip("/") or candidate.startswith(path.rstrip("/") + "/") for candidate in changed)
    ]


def plan_check(plan):
    plan = Path(plan).expanduser()
    errors, kinds = plan_findings(plan, gate_required=False)
    if errors:
        return errors
    gate = GATE_LINE.findall(plan_sections(plan.read_text(encoding="utf-8"))["MECE Review"][0])[0].strip()
    print(f"planned: {', '.join(sorted(kinds)) or 'AC なし'}")
    if not GATE_READY.fullmatch(gate):
        print(f"gate: {gate} (ready でないので、受け入れテストを書かない)")
    return []


def spike_record(work):
    return Path(git(work, "rev-parse", "--absolute-git-dir").strip()) / SPIKE_RECORD


def content_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def spike_open(repo, files):
    missing = [path for path in files if not (Path(repo) / path).is_file()]
    if missing:
        return [f"spike: {', '.join(missing)} が無い"]
    texts = {path: (Path(repo) / path).read_text(encoding="utf-8") for path in files if path.endswith(".md")}
    plans = [path for path, text in texts.items() if PLAN_HEADING.search(text)]
    if len(plans) > 1:
        return [f"plan: 計画の候補が複数ある ({', '.join(plans)})。計画は 1 つだけ渡す"]
    baseline = outside_digest(texts[plans[0]]) if plans else ""
    files = [path for path in files if path not in plans]
    outside = outside_the_repo(files)
    if outside:
        return [f"spike: {', '.join(outside)} は repo からの相対 path でない"]
    work = Path(tempfile.mkdtemp(prefix="define-done-spike-")) / "tree"
    git(repo, "worktree", "add", "-q", "--detach", str(work), "HEAD")
    ignored = git(repo, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z").split("\0")
    linked = [path.rstrip("/") for path in ignored if path.endswith("/") and any(path.rstrip("/") == name or path.rstrip("/").endswith("/" + name) for name in DEPENDENCY_DIRS)]
    for path in linked:
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        (work / path).symlink_to((Path(repo) / path).resolve())
    for path in files:
        (work / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(repo) / path, work / path)
    spike_record(work).write_text(json.dumps({"linked": linked, "copied": {path: content_digest(work / path) for path in files}, "plan": baseline}), encoding="utf-8")
    print(f"worktree: {work}")
    env_files = sorted(path for path in ignored if posixpath.basename(path).startswith(".env"))
    if env_files:
        print(f"env: {', '.join(env_files)} は複製に無い (git が無視する file)。複製の中でテストを流すときは、runner の flag で repo の file を指す")
    return []


def spike_close(repo, work):
    work = Path(work)
    try:
        record = json.loads(spike_record(work).read_text(encoding="utf-8"))
    except (RuntimeError, OSError, json.JSONDecodeError):
        record = {}
    copied = record.get("copied")
    if not isinstance(copied, dict) or outside_the_repo(copied):
        return [f"spike: {work} は `spike-open` が作った複製でない"]
    edited_in_copy, conflicting = [], []
    for path, opened in copied.items():
        in_copy, in_repo = content_digest(work / path), content_digest(Path(repo) / path)
        if None in (in_copy, in_repo) or (in_copy != in_repo and opened not in (in_copy, in_repo)):
            conflicting.append(path)
        elif in_copy != in_repo and in_repo == opened:
            edited_in_copy.append(path)
    linked_files = [path for path in edited_in_copy if (work / path).is_symlink() or (Path(repo) / path).is_symlink()]
    if conflicting:
        return [f"spike: 複製の {', '.join(conflicting)} が repo と食い違う (repo と複製の両方で別の形に直したか、片方で消している。片方に揃えて流し直す)"]
    if linked_files:
        return [f"spike: 複製だけで直した {', '.join(linked_files)} は symlink なので repo へ写さない (repo で直す)"]
    git(work, "add", "-N", "--", ".")
    diff = git(work, "diff", "--binary", "HEAD", "--", ".", *[f":(exclude){path}" for path in [*record["linked"], *copied]])
    if not diff.strip():
        return ["spike: 複製に試作の実装の変更が無い"]
    patch = work.parent / "spike.patch"
    baseline = record.get("plan")
    patch.write_text((f"{PLAN_BASELINE}: {baseline}\n" if baseline else "") + diff, encoding="utf-8")
    for path in edited_in_copy:
        try:
            shutil.copy2(work / path, Path(repo) / path)
        except OSError as exc:
            return [f"spike: 複製だけで直した {path} を repo へ写せなかった ({exc})"]
        print(f"synced: {path} (複製だけで直した中身を repo へ写した)")
    git(repo, "worktree", "remove", "--force", str(work))
    print(f"spike: {patch}")
    print(f"deviations: 試作が計画の決定と違う形を取ったなら、`## MECE Review` の `### {REJECTED_DECISIONS}` の表に書き、`check` の JSON の \"deviations\" に決定の ID を挙げる (違わなければ空の配列)")
    return []


def risk_rows(review):
    rows = []
    for title, text in subsections(review):
        if RESIDUAL_RISKS in title:
            rows.extend((cells[0], cells[1].lstrip("`* ")) for _, cells in table_rows(text)[1:] if len(cells) > 1)
    return rows


def guarded_risks(repo, review):
    errors, files, implementation_risks = [], [], []
    for risk, destination in risk_rows(review):
        existing = EXISTING_TEST_ROW.match(destination)
        if IMPLEMENTATION_TEST_ROW.match(destination):
            implementation_risks.append(risk)
        elif existing:
            tracked = [path for path in written_paths(existing.group(1)) if tracked_at_head(repo, path)]
            if not tracked:
                errors.append(f"guard: 残ったリスクの表の「{risk}」の守る先の既存のテストが HEAD に無い (`既存のテスト:` の後に、変更の前からあるテストのファイルを repo からの相対 path で書く)")
            files.extend(tracked)
    return errors, list(dict.fromkeys(files)), implementation_risks


def decision_findings(review, deviations):
    if deviations is None:
        return []
    rejected = next((text for title, text in subsections(review) if title == REJECTED_DECISIONS), "")
    recorded = {cells[0].strip("`* ") for _, cells in table_rows(rejected)[1:] if cells and cells[0].strip("`* ")}
    declared = {str(decision).strip() for decision in deviations}
    errors = [f"deviations: {decision} を申告したが、`## MECE Review` の `### {REJECTED_DECISIONS}` の表に行が無い (`| <決定の ID> | <拒んだ検査とその理由> | <代わりに取る形> |` を書く)" for decision in sorted(declared - recorded)]
    errors += [f"deviations: `### {REJECTED_DECISIONS}` の表に {decision} があるが、標準入力の JSON の \"deviations\" に挙げていない" for decision in sorted(recorded - declared)]
    return errors


def implementation_test_findings(implementation_tests, implementation_risks, complete):
    errors = []
    for test in implementation_tests:
        if not test["risk"] or not test["file"] or not test["name"] or "\n" in test["name"]:
            errors.append(f"impl_tests: 対応 {test} の risk、file、name のどれかが読めない")
        elif test["risk"] not in implementation_risks:
            errors.append(f"impl_tests: 「{test['risk']}」は、残ったリスクの表の守る先が `実装のテスト:` の行のリスクでない (表のリスクの文をそのまま渡す)")
    if complete:
        mapped = {test["risk"] for test in implementation_tests}
        errors.extend(f"impl_tests: 残ったリスクの表の「{risk}」を守る実装のテストの対応が無い (標準入力の JSON の \"impl_tests\" に risk、file、name を挙げる)" for risk in implementation_risks if risk not in mapped)
    return errors


def test_label(entry):
    return next((name for name in entry["names"] if name), "")


def test_identity(entry):
    return {"files": entry["files"], "names": entry["names"]}


def guard_findings(repo, guard, implementation_tests, tree):
    if not guard["command"]:
        return []
    _, output, entries = run_tests(repo, guard["command"])
    errors = []
    for path in guard["files"]:
        states = [entry["state"] for entry in entries if in_files(entry, [path])]
        if "fail" in states:
            errors.append(f"guard: 既存のテスト {path} が{tree}で落ちた (実装が既存の保証を壊していないかを確かめる)")
        elif "pass" not in states:
            errors.append(f"guard: 既存のテスト {path} が{tree}で実行されなかった (guard_command がそのファイルを流し、結果を {REPORT_PLACEHOLDER} に書くようにする)")
    for test in implementation_tests:
        states = [entry["state"] for entry in entries if matches(entry, test)]
        if not states:
            errors.append(f"guard: 実装のテスト「{test['name']}」({test['file']}) が{tree}で実行されなかった (guard_command がそのファイルを流し、テスト名の対応を確かめる)")
        elif any(state != "pass" for state in states):
            errors.append(f"guard: 実装のテスト「{test['name']}」({test['file']}) が{tree}で通らない")
    failed = [test_identity(entry) for entry in entries if entry["state"] == "fail"]
    others = [test_label(test) for test in failed if not in_files(test, guard["files"]) and not any(matches(test, given) for given in implementation_tests)]
    if others:
        errors.append(f"guard: {tree}で落ちたテストがある: {'; '.join(f'「{name}」' for name in others[:FAILED_TESTS_SHOWN])}{f' ほか {len(others) - FAILED_TESTS_SHOWN} 件' if len(others) > FAILED_TESTS_SHOWN else ''} (要求が変える振る舞いを固定しているテストなら書き直し、標準入力の JSON の \"rewrites\" に file と理由を挙げる。そうでなければ実装が既存の保証を壊している)")
    unsettled = []
    for test in unsettled_tests(repo, guard["plan"]):
        states = {entry["state"] for entry in entries if test_identity(entry) == test}
        if in_files(test, list(guard["rewrites"])) or states & RUN_STATES == {"pass"}:
            continue
        if not states & RUN_STATES:
            errors.append(f"guard: 前の check で落ちたテスト「{test_label(test)}」が{tree}で流れていない (guard_command を絞らずに流す。そのテストを書き直したか、消したか、skip にしたなら、標準入力の JSON の \"rewrites\" に file と理由を挙げる)")
        unsettled.append(test)
    keep_unsettled(repo, guard["plan"], unsettled + [test for test in failed if test not in unsettled])
    if errors:
        print(output[-4000:])
    else:
        print(f"guard: pass ({tree})")
    return errors


def remembered(repo):
    record = Path(repo) / git(repo, "rev-parse", "--git-common-dir").strip() / CHECK_RECORD
    try:
        return record, json.loads(record.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return record, {}


def write_record(record, known):
    try:
        record.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def update_entry(repo, plan, **fields):
    record, known = remembered(repo)
    key = str(plan.resolve())
    known[key] = {**known.pop(key, {}), **fields}
    write_record(record, known)


def remember(repo, plan, checked):
    update_entry(repo, plan, outcome=checked)


def tree_at_head(repo):
    return [Path(git(repo, "rev-parse", "--show-toplevel").strip()).resolve().as_posix(), subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", "HEAD"], capture_output=True, text=True).stdout.strip()]


def with_previous_input(repo, given):
    named = str(given.get("plan") or "")
    if not named:
        return given, {}
    plan, at = named_plan(repo, named), tree_at_head(repo)
    previous = remembered(repo)[1].get(str(plan.resolve()), {}).get("input", {})
    inherited = {key: value for key, value in previous.get("spec", {}).items() if key not in given} if previous.get("at") == at else {}
    if inherited:
        print(f"inherited: {', '.join(sorted(inherited))} (この計画の前の check の入力。変える鍵は JSON に渡し、外す鍵は空の値を渡す)")
    for key in INHERITED_COMMANDS:
        if inherited.get(key):
            print(f"inherited {key}: {inherited[key]}")
    spec = {**inherited, **given}
    update_entry(repo, plan, input={"at": at, "spec": {key: value for key, value in spec.items() if key not in INPUT_GIVEN_EVERY_TIME}})
    return spec, inherited


def unsettled_tests(repo, plan):
    return remembered(repo)[1].get(str(plan.resolve()), {}).get("unsettled", [])


def keep_unsettled(repo, plan, unsettled):
    update_entry(repo, plan, unsettled=unsettled)


def ran_names(entries, path):
    return [next((name for name in entry["names"] if name), "") for entry in entries if in_files(entry, [path])]


def tracked_at_head(repo, path):
    return subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"HEAD:{path}"], capture_output=True).returncode == 0


def line_changes(repo, path):
    if not tracked_at_head(repo, path):
        return (Path(repo) / path).read_text(encoding="utf-8", errors="replace").splitlines(), []
    diff = git(repo, "diff", "--no-color", "--no-ext-diff", "-U0", "HEAD", "--", path).splitlines()
    hunks = diff[next((index for index, line in enumerate(diff) if line.startswith("@@")), len(diff)):]
    added = [line[1:] for line in hunks if line.startswith("+")]
    unterminated = {line[1:] for line, following in zip(hunks, hunks[1:]) if line.startswith("-") and following == NO_NEWLINE}
    removed = [line[1:] for line in hunks if line.startswith("-") and not IMPORT_LINE.match(line[1:]) and not (line[1:] in unterminated and line[1:] in added)]
    return added, removed


def place_findings(repo, paths, new_dirs):
    errors = []
    for directory in sorted({posixpath.dirname(path) for path in paths}):
        declared = any(directory == made or directory.startswith(made + "/") for made in new_dirs)
        if directory and not declared and not tracked_at_head(repo, directory):
            errors.append(f"place: {directory}/ は HEAD に無い。既存のテストの置き場所に書く。repo の規則 (製品コードの構造を写す、など) が新しいディレクトリを求めるときと、依頼が名指しした置き場所が無いときだけ、標準入力の JSON の \"new_dirs\" に path と理由を挙げる")
    return errors


def existing_findings(repo, paths, rewrites, worktree):
    declared = "要求が既存のテストの固定する振る舞いを変えるときと、実装の後のレビューが振る舞いを変えずに整理したときだけ" if worktree else "要求が既存のテストの固定する振る舞いを変えるときだけ"
    errors = []
    for path in paths:
        added, removed = line_changes(repo, path)
        if removed and path not in rewrites:
            errors.append(f"existing: {path} の既存の行を {len(removed)} 行、変えるか消している (最初の行: {removed[0].strip()})。既存のテストと補助には足すだけにする (import の行は数えない)。{declared}、標準入力の JSON の \"rewrites\" に file と理由を挙げる")
        if any(AC_ID.search(line) for line in added):
            errors.append(f"tests: {path} に AC-ID を書かない (AC との対応は標準入力の JSON で渡す)")
    return errors


def noted(entries, key):
    return {str(entry.get(key, "")).rstrip("/"): str(entry.get("reason", "")).strip() for entry in entries or [] if isinstance(entry, dict)}


def check(repo, spec_text):
    try:
        given = json.loads(spec_text)
    except json.JSONDecodeError as exc:
        return [f"spec: 標準入力の JSON を読めない ({exc})"]
    spec, inherited = with_previous_input(repo, given)
    plan, errors = examine(repo, given, spec)
    if errors and inherited:
        errors = [*errors, f"inherited: 上の理由が前の check から引き継いだ鍵 ({', '.join(sorted(inherited))}) にあるなら、その鍵を JSON に渡し直すか、空の値を渡して外す"]
    if plan and errors:
        remember(repo, plan, {"failed": errors})
    return errors


def examine(repo, given, spec):
    named = str(spec.get("plan") or "")
    test_command, check_command, spike = str(spec.get("test_command") or ""), str(spec.get("check_command") or ""), str(spec.get("spike") or "")
    mapping = [{"ac": str(test.get("ac", "")), "file": str(test.get("file", "")), "name": str(test.get("name", ""))} for test in spec.get("tests") or []]
    written_files = list(dict.fromkeys([*(spec.get("files") or []), *[test["file"] for test in mapping if test["file"]]]))
    files = list(dict.fromkeys([*written_files, *plan_inside(repo, named)]))
    rewrites, new_dirs = noted(spec.get("rewrites"), "file"), noted(spec.get("new_dirs"), "path")
    implemented = sorted({str(ac) for ac in spec.get("implemented") or []})
    worktree, guard_command, deviations = spec.get("worktree") is True, str(spec.get("guard_command") or ""), spec.get("deviations")
    implementation_tests = [{"risk": str(test.get("risk", "")).strip(), "file": str(test.get("file", "")), "name": str(test.get("name", ""))} for test in spec.get("impl_tests") or [] if isinstance(test, dict)]
    errors = []
    if mapping and REPORT_PLACEHOLDER not in test_command:
        errors.append(f"command: test_command に結果の出力先 {REPORT_PLACEHOLDER} が無い")
    if guard_command and REPORT_PLACEHOLDER not in guard_command:
        errors.append(f"command: guard_command に結果の出力先 {REPORT_PLACEHOLDER} が無い")
    if worktree and spike:
        errors.append("worktree: `worktree` と `spike` は一緒に渡さない (実装の前は試作の patch を `spike` に、実装の後は `\"worktree\": true` を渡す)")
    if deviations is not None and not isinstance(deviations, list):
        errors.append("deviations: 決定の ID の配列で渡す (違う形を取った決定が無ければ空の配列)")
    elif spike and deviations is None:
        errors.append(f"deviations: 試作が計画の決定と違う形を取ったかを申告する。違わなければ `\"deviations\": []` を渡す。違えば決定の ID を挙げ、`## MECE Review` の `### {REJECTED_DECISIONS}` の表に書く (計画の 4 節の外は直さない)")
    outside = outside_the_repo(files)
    missing = [path for path in files if not (Path(repo) / path).is_file()]
    if outside:
        errors.append(f"files: {', '.join(outside)} は repo からの相対 path でない (`files` と `tests` のファイルは repo からの相対 path で渡す。repo の外の計画は `plan` に渡す)")
    elif missing:
        errors.append(f"files: {', '.join(missing)} が無い")
    elif written_files and not changed_files(repo, written_files):
        errors.append("files: 渡したファイルがどれも HEAD から変わっていない (`tests` に受け入れテストを書いたファイルを、`files` に足した補助と期待値のファイルを渡す)")
    for test in mapping:
        if not AC_ID.fullmatch(test["ac"]) or not test["name"] or "\n" in test["name"]:
            errors.append(f"tests: 対応 {test} の AC-ID かテスト名が読めない")
        elif not test["file"]:
            errors.append(f"tests: {test['ac']} の対応にテストのファイルが無い (`file` に repo からの相対 path を書く)")
    for key, reasons in (("rewrites", rewrites), ("new_dirs", new_dirs)):
        errors.extend(f"{key}: {target or '名前の無い項目'} の理由が無い" for target, reason in reasons.items() if not target or not reason)
    if errors:
        return None, errors
    plan, errors = locate_plan(repo, named, files)
    if errors:
        return None, errors
    errors, kinds = plan_findings(plan, {test["ac"] for test in mapping})
    if not mapping and not errors:
        ignored = [key for key in ("spike", "implemented", *(() if worktree else ("guard_command", "impl_tests"))) if given.get(key)]
        return plan, without_criteria(repo, plan, files, ignored, worktree, check_command, {"command": guard_command, "rewrites": rewrites}, implementation_tests)
    errors.extend(f"implemented: {ac} はテストを対応させた `[規則]` の基準でない" for ac in implemented if kinds.get(ac, "rule") != "rule" or ac not in {test["ac"] for test in mapping})
    root = Path(repo).resolve()
    written = [path for path in files if (root / path).resolve() != plan.resolve()]
    errors += place_findings(repo, written, new_dirs) + existing_findings(repo, written, rewrites, worktree)
    if spike:
        errors.extend(spike_findings(repo, spike, files))
        if not errors:
            errors.extend(baseline_findings(plan, spike))
    guard_files, implementation_risks = [], []
    if not errors:
        review = plan_sections(plan.read_text(encoding="utf-8"))["MECE Review"][0]
        found, guard_files, implementation_risks = guarded_risks(repo, review)
        errors += found + decision_findings(review, deviations) + implementation_test_findings(implementation_tests, implementation_risks, worktree)
        if spike and not guard_command:
            errors.append(f"guard: 試作の実装のある tree で repo の test command 全体を流すコマンドを `guard_command` に渡す (試作が落とす既存のテストを、実装の前にすべて見つける。結果を {REPORT_PLACEHOLDER} に JUnit XML か RSpec の JSON で書く)")
        elif worktree and not guard_command and (guard_files or implementation_tests):
            errors.append(f"guard: 残ったリスクの表の既存のテストと実装のテストを実装のある tree で流すコマンドを `guard_command` に渡す (結果を {REPORT_PLACEHOLDER} に JUnit XML か RSpec の JSON で書く)")
        if worktree:
            errors += unwritten_document_findings(repo, review, files, plan)
    aside = SetAside(repo, outside_paths(repo, files))
    if worktree and not errors and not aside.paths:
        errors.append("worktree: 渡したファイルの外に変更が無い (実装が作業ツリーに無い。実装が HEAD に入っているなら `worktree` を渡さず、標準入力の JSON の \"implemented\" に基準を挙げる)")
    if errors:
        return plan, errors
    new_files = [path for path in written if not tracked_at_head(repo, path)]
    guard = {"command": guard_command, "files": guard_files, "tests": implementation_tests, "plan": plan, "rewrites": rewrites}
    try:
        proved, passing = {}, set()
        if worktree:
            errors, proved = worktree_findings(repo, test_command, new_files, mapping, kinds, check_command, guard, aside.paths)
            passing = {ac for ac, state in proved.items() if state == "pass"}
        elif aside.paths and not spike:
            passing = passing_criteria(kind_states(repo, test_command, new_files, mapping, kinds, implementation_tests))
        if not errors:
            manifest = worktree_manifest(repo, aside.paths) if worktree else ("", [])
            aside.stash()
            try:
                errors = check_in_tree(repo, aside, test_command, new_files, mapping, kinds, spike, "" if worktree else check_command, passing, implemented, guard, proved, manifest)
            finally:
                if manifest[0]:
                    Path(manifest[0]).unlink(missing_ok=True)
        if not errors:
            print(f"checked: {', '.join(sorted(kinds))}")
            remember(repo, plan, {"acs": sorted(kinds), "files": written, "rewrites": rewrites, "new_dirs": new_dirs, "implemented": implemented, "spike": str(Path(spike).expanduser().absolute()) if spike else "", "worktree": worktree, "impl_tests": implementation_tests if worktree else []})
    except RuntimeError as exc:
        errors = [f"git: {exc}"]
    except subprocess.TimeoutExpired as exc:
        errors = [f"command: {exc.timeout:.0f} 秒で終わらなかった ({exc.cmd})"]
    except BaseException:
        for error in aside.restore():
            print(error)
        raise
    return plan, errors + aside.restore()


def without_criteria(repo, plan, files, ignored, worktree, check_command, guard, implementation_tests):
    sections = plan_sections(plan.read_text(encoding="utf-8"))
    if CRITERION_LINE.findall(sections["Acceptance Criteria"][0]):
        return ["tests: AC とテストの対応が無い"]
    root = Path(repo).resolve()
    written = [path for path in files if (root / path).resolve() != plan.resolve()]
    errors = [f"files: AC が 0 件の計画には受け入れテストを書かない ({', '.join(written)})"] if written else []
    errors += [f"spec: AC が 0 件の計画には {', '.join(ignored)} を渡さない (実装の前は計画だけを確かめる。実装の後は `\"worktree\": true` と `guard_command`、`impl_tests` で残ったリスクの表のテストを流す)"] if ignored else []
    found, guard_files, implementation_risks = guarded_risks(repo, sections["MECE Review"][0])
    errors += found
    if worktree and not errors:
        errors += implementation_test_findings(implementation_tests, implementation_risks, True)
        if not guard["command"] and (guard_files or implementation_tests):
            errors.append(f"guard: 残ったリスクの表の既存のテストと実装のテストを実装のある tree で流すコマンドを `guard_command` に渡す (結果を {REPORT_PLACEHOLDER} に JUnit XML か RSpec の JSON で書く)")
        if not errors and not outside_paths(repo, files):
            errors.append("worktree: 計画の外に変更が無い (実装が作業ツリーに無い。実装が HEAD に入っているなら `worktree` を渡さない)")
        if not errors:
            errors += unwritten_document_findings(repo, sections["MECE Review"][0], files, plan)
    if worktree and not errors:
        errors = (run_check(repo, check_command) if check_command else []) or guard_findings(repo, {**guard, "files": guard_files, "plan": plan}, implementation_tests, "作業ツリーの実装")
    if errors:
        return errors
    print("checked: AC なし")
    remember(repo, plan, {"acs": [], "files": [], "rewrites": {}, "new_dirs": {}, "implemented": [], "spike": "", "worktree": worktree, "impl_tests": implementation_tests if worktree else []})
    return []


def worktree_manifest(repo, paths):
    manifests = [path for path in dependency_manifests(paths) if tracked_at_head(repo, path)]
    if not manifests:
        return "", []
    handle, patch = tempfile.mkstemp(prefix="define-done-manifest-", suffix=".patch")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(git(repo, "diff", "--binary", "HEAD", "--", *manifests))
    return patch, manifests


def worktree_findings(repo, test_command, new_files, mapping, kinds, check_command, guard, changed):
    trial = kind_states(repo, test_command, new_files, mapping, kinds, guard["tests"])
    errors = trial["unmatched"] + list(trial["missing"].values())
    for ac, state in sorted(trial["outcomes"].items()):
        if state != "pass" and state != "missing":
            errors.append(f"worktree: {ac} が作業ツリーの実装で通らない (実装を直す。実装の途中で種類だけを確かめるなら `worktree` を渡さない)")
    if errors:
        print(trial["output"][-4000:])
        return errors, trial["outcomes"]
    errors = run_check(repo, check_command) if check_command else []
    if not errors:
        errors = guard_findings(repo, guard, guard["tests"], "作業ツリーの実装")
    if not errors:
        errors = document_findings(repo, changed, trial["outcomes"], test_command, new_files, mapping, kinds, guard["tests"])
    return errors, trial["outcomes"]


def is_file_entry(entry, test_files):
    return any(same_file(name, path) for name in entry["names"] if name for path in test_files)


def kind_states(repo, test_command, new_files, mapping, kinds, implementation_tests=()):
    code, output, entries = run_tests(repo, test_command)
    unmatched = []
    mapped_files = {test["file"] for test in mapping}
    mapped_new_files = [path for path in new_files if path in mapped_files]
    unmapped_new_files = [path for path in new_files if path not in mapped_files]
    for entry in entries:
        in_new_file = in_files(entry, mapped_new_files) or at_path(entry, unmapped_new_files)
        if in_new_file and not is_file_entry(entry, new_files) and not any(matches(entry, test) for test in [*mapping, *implementation_tests]):
            unmatched.append(f"tests: 対応する AC が無いテスト「{next(name for name in entry['names'] if name)}」がある")
    states = states_by_ac(entries, mapping)
    outcomes = {ac: outcome(states.get(ac)) for ac in kinds}
    missing = {}
    for ac, state in sorted(outcomes.items()):
        if state == "missing":
            files = sorted({test["file"] for test in mapping if test["ac"] == ac})
            ran = [name for path in files for name in ran_names(entries, path)]
            hint = f" このファイルで流れたテスト: {'; '.join(ran)}" if ran else ""
            missing[ac] = f"missing: {ac} のテストが実行されなかった (テスト名の対応か、import やセットアップの失敗を直す)。{hint}".rstrip("。 ")
    never_ran = {ac for ac in missing if "skipped" not in states.get(ac, [])}
    return {"outcomes": outcomes, "states": states, "unmatched": unmatched, "missing": missing, "never_ran": never_ran, "output": output}


def passing_criteria(run):
    if run["unmatched"] or run["missing"]:
        return set()
    return {ac for ac, state in run["outcomes"].items() if state == "pass"}


UNLOADED_HINT = "変更前の tree に無い module をテストが静的に import していると、テストは落ちずに実行されない。試作の実装の patch を `spike` に渡すか、その module を実行時に import する"


def check_in_tree(repo, aside, test_command, new_files, mapping, kinds, spike, check_command, passing, implemented, guard, proved, manifest=("", [])):
    if check_command and not spike:
        errors = run_check(repo, check_command)
        if errors:
            return errors
    run = kind_states(repo, test_command, new_files, mapping, kinds, guard["tests"])
    now, output = run["outcomes"], run["output"]
    unloaded = {ac for ac in run["never_ran"] if kinds[ac] == "rule"}
    errors = run["unmatched"] + [message for ac, message in run["missing"].items() if ac not in unloaded]
    if spike and not errors:
        patch = str(Path(spike).resolve())
        git(repo, "apply", patch)
        try:
            trial = kind_states(repo, test_command, new_files, mapping, kinds, guard["tests"])
            proved, passing = trial["outcomes"], passing_criteria(trial)
            errors = trial["unmatched"] + list(trial["missing"].values())
            for ac, state in sorted(proved.items()):
                if state != "pass" and state != "missing":
                    errors.append(f"spike: {ac} が試作の実装で通らない (テストと要求のどちらかを確かめる)")
            if errors:
                print(trial["output"][-4000:])
            elif check_command:
                errors = run_check(repo, check_command)
            if not errors:
                errors = guard_findings(repo, guard, [], "試作の実装")
            if not errors:
                errors = document_findings(repo, patch_paths(git(repo, "apply", "--numstat", patch)), proved, test_command, new_files, mapping, kinds, guard["tests"])
        finally:
            git(repo, "apply", "-R", patch)
        if errors:
            return errors
        manifest = (patch, dependency_manifests(patch_paths(git(repo, "apply", "--numstat", patch))))
    if manifest[1] and not errors:
        candidates = {ac for ac, kind in kinds.items() if kind == "rule" and ac not in implemented and proved.get(ac) == "pass"}
        errors = manifest_only_findings(repo, *manifest, candidates, test_command, new_files, mapping, kinds, guard["tests"])
        if errors:
            return errors
    implementation = ("spike" if spike else "worktree") if proved else ""
    for ac in sorted(unloaded - passing):
        errors.append(f"{run['missing'][ac]}。{UNLOADED_HINT}")
    if aside.sha and any(error.startswith("missing:") for error in errors):
        errors.append(f"missing: 渡したファイルの外の変更 ({len(aside.paths)} 件) は退避して流している。受け入れテストが、渡していない変更に頼っていないかを確かめる")
    for ac in sorted(unloaded & passing):
        now[ac] = outcome(["fail" if state == "missing" else state for state in run["states"][ac]])
        print(f"unloaded: {ac} のテストは変更前の tree で読み込めず実行されなかった。実装のある tree では通ったので、落ちたものと数える")
    for ac, kind in sorted(kinds.items()):
        state = now[ac]
        expected = "fail" if kind == "rule" and ac not in implemented else "pass"
        print(f"{ac}: {kind}{' implemented' if ac in implemented else ''}{f' {implementation}={proved[ac]}' if implementation else ''} now={state}")
        if state != "missing" and state != expected:
            hint = " (実装が HEAD に入っているなら、標準入力の JSON の \"implemented\" に挙げる)" if kind == "rule" and state == "pass" else ""
            errors.append(f"kind: {ac} は{'規則' if kind == 'rule' else '非影響'}の基準だが、今の tree で {state} だった{hint}")
    if errors:
        print(output[-4000:])
    return errors


def report(repo, named):
    known = remembered(repo)[1]
    key = str(named_plan(repo, named).resolve()) if named else next((plan for plan in reversed(known) if "outcome" in known[plan]), "")
    if not key:
        return ["report: `check` が通った計画の記録が無い (計画の path を渡す)"]
    outcome = known.get(key, {}).get("outcome", {})
    try:
        print("\n".join(final_answer(Path(key), outcome)))
    except (OSError, KeyError, IndexError):
        return [f"plan: 計画 {key} から最終回答を組み立てられない (4 節と `- Gate:` の行を確かめる)"]
    return ["report: 直近の `check` が落ちている (先頭の理由を直して流し直す)"] if outcome.get("failed") else []


def main(argv=None, stdin=None):
    parser = argparse.ArgumentParser(prog="check_done.py")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").add_argument("repo", type=Path)
    sub.add_parser("plan").add_argument("plan", type=Path)
    report_parser = sub.add_parser("report")
    report_parser.add_argument("repo", type=Path)
    report_parser.add_argument("plan", nargs="?", default="")
    spike_open_parser = sub.add_parser("spike-open")
    spike_open_parser.add_argument("repo", type=Path)
    spike_open_parser.add_argument("files", nargs="*")
    spike_close_parser = sub.add_parser("spike-close")
    spike_close_parser.add_argument("repo", type=Path)
    spike_close_parser.add_argument("worktree", type=Path)
    args = parser.parse_args(argv)
    code = run_command(args, stdin)
    print(f"exit: {code}")
    return code


def run_command(args, stdin):
    try:
        if args.command == "check":
            errors = check(args.repo, sys.stdin.read() if stdin is None else stdin)
        elif args.command == "plan":
            errors = plan_check(args.plan)
        elif args.command == "report":
            errors = report(args.repo, args.plan)
        elif args.command == "spike-open":
            errors = spike_open(args.repo, args.files)
        else:
            errors = spike_close(args.repo, args.worktree)
    except RuntimeError as exc:
        errors = [f"git: {exc}"]
    for error in errors:
        print(error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
