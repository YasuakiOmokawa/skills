import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "define-done" / "skills" / "define-done" / "scripts" / "check_done.py"

spec = importlib.util.spec_from_file_location("check_done", SCRIPT)
check_done = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_done)


class Repo:
    def __init__(self, root):
        self.root = root
        self.git("init", "-q", "--template=", "-b", "main", ".")
        self.git("config", "user.email", "dev@example.com")
        self.git("config", "user.name", "dev")
        self.git("config", "commit.gpgsign", "false")
        self.write("package.json", '{"type": "module"}\n')
        self.write("src/a.js", "export const f = () => 0;\n")
        self.commit("base")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), "-c", "core.hooksPath=/dev/null", *args], check=True, capture_output=True)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message, *paths):
        self.git("add", *(paths or ["-A"]))
        self.git("commit", "-q", "-m", message)


def run(*argv, stdin=""):
    out = io.StringIO()
    with redirect_stdout(out):
        code = check_done.main(list(argv), stdin)
    return code, out.getvalue()


def plan_text(criteria, gate="ready", rows=None, ids=None, sources="R-1", requirements=("R-1",), bodies=None, requirement_texts=None):
    criteria = [(*criterion, sources)[:3] for criterion in criteria]
    bodies, requirement_texts = bodies or {}, requirement_texts or {}
    listed = ", ".join(ac for ac, _, _ in criteria) if ids is None else ids
    table = rows if rows is not None else [f"| R-1 | {listed} |"]
    return "\n".join([
        "# plan",
        "",
        "## Requirements",
        "",
        *[f"- {requirement}: {requirement_texts.get(requirement, 'f は 1 を返す')} (「f は 1 を返す」 依頼)" for requirement in requirements],
        "",
        "## Ground Review",
        "",
        "無い",
        "",
        "## Acceptance Criteria",
        "",
        *[f"- {ac}: [{kind}] {bodies.get(ac, '振る舞い')} (出典: {cited})" for ac, kind, cited in criteria],
        "",
        "## MECE Review",
        "",
        f"- AC IDs: {listed}",
        f"- Gate: {gate}",
        "",
        "### 要求の表",
        "",
        "| 要求 | 対応 |",
        "|---|---|",
        *table,
        "",
    ])


PLAN = plan_text([("AC-001", "規則"), ("AC-002", "非影響")])


NO_DEVIATION = ()


SUITE_COMMAND = "node --test --test-reporter=junit --test-reporter-destination={report} test/*.test.js"
NO_GUARD = None


def check_spec(command, rule=(), non_impact=(), tests=(), spike="", check_command="", plan="", rewrites=(), new_dirs=(), implemented=(), worktree=False, guard_command="", impl_tests=(), deviations=NO_DEVIATION):
    guard_command = "" if guard_command is NO_GUARD else guard_command or (SUITE_COMMAND if spike else "")
    mapping = [{"ac": ac, "file": file, "name": name} for ac, file, name in tests]
    spec = {"test_command": command, "files": [*rule, *non_impact], "tests": mapping}
    given = [{"risk": risk, "file": file, "name": name} for risk, file, name in impl_tests]
    for key, value in (("plan", plan), ("spike", spike), ("check_command", check_command), ("rewrites", list(rewrites)), ("new_dirs", list(new_dirs)), ("implemented", list(implemented)), ("worktree", worktree), ("guard_command", guard_command), ("impl_tests", given)):
        if value:
            spec[key] = value
    if deviations is not None and (spike or deviations):
        spec["deviations"] = list(deviations)
    return json.dumps(spec)


REPORT_COMMAND = "node --test --test-reporter=junit --test-reporter-destination={report} test/a.rule.test.js test/a.keep.test.js"
HARNESS = "export { f } from '../../src/a.js';\nexport { g } from '../../src/b.js';\nimport { readFileSync } from 'node:fs';\nexport const expected = (name) => readFileSync(new URL(`../golden/${name}`, import.meta.url), 'utf8');\n"
RULE_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { f } from './harness/app.js';\ntest('f returns 1', () => assert.equal(f(), 1));\n"
KEEP_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { g, expected } from './harness/app.js';\ntest('g keeps its text', () => assert.equal(g(), expected('g.txt')));\n"
RULE_FILES = ["test/a.rule.test.js"]
KEEP_FILES = ["test/a.keep.test.js", "test/golden/g.txt", "test/harness/app.js", "plan.md"]
TESTS = [("AC-001", "test/a.rule.test.js", "f returns 1"), ("AC-002", "test/a.keep.test.js", "g keeps its text")]


class CheckCommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        self.repo = Repo(self.root)
        self.repo.write("src/b.js", "export const g = () => 'kept';\n")
        self.repo.write("test/harness/existing.js", "export const existing = true;\n")
        self.repo.write("test/golden/existing.txt", "existing")
        self.repo.commit("b")
        self.repo.write("test/harness/app.js", HARNESS)
        self.repo.write("test/golden/g.txt", "kept")
        self.repo.write("test/a.rule.test.js", RULE_TEST)
        self.repo.write("test/a.keep.test.js", KEEP_TEST)
        self.repo.write("plan.md", PLAN)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, rule=RULE_FILES, keep=KEEP_FILES, tests=TESTS, command=REPORT_COMMAND, **given):
        return run("check", str(self.root), stdin=check_spec(command, rule, keep, tests, **given))

    def head(self):
        return subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


    def implement(self):
        self.repo.write("src/a.js", "export const f = () => 1;\n")
        self.repo.commit("impl")


    OLD_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { existing } from './harness/existing.js';\ntest('AC-009 old stays', () => {\n  assert.equal(existing, true);\n});\n"
    APPENDED_RULE = "import { f } from './harness/app.js';\ntest('f returns 1', () => assert.equal(f(), 1));\n"
    OLD_COMMAND = REPORT_COMMAND.replace("test/a.rule.test.js", "test/old.test.js")

    def commit_old_test(self):
        (self.root / "test/a.rule.test.js").unlink()
        self.repo.write("test/old.test.js", self.OLD_TEST)
        self.repo.commit("old test", "test/old.test.js")

    def check_old_test(self, **given):
        tests = [("AC-001", "test/old.test.js", "f returns 1"), TESTS[1]]
        return self.check(rule=["test/old.test.js"], tests=tests, command=self.OLD_COMMAND, **given)

    def test_check_makes_no_commit_and_leaves_the_files_uncommitted(self):
        before = self.head()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule now=fail", out)
        self.assertIn("AC-002: non-impact now=pass", out)
        self.assertIn("checked: AC-001, AC-002\n", out)
        self.assertEqual(self.head(), before)
        status = subprocess.run(["git", "-C", str(self.root), "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True).stdout
        self.assertEqual(sorted(line[3:] for line in status.splitlines()), sorted(RULE_FILES + KEEP_FILES))

    def test_check_accepts_tests_appended_to_an_existing_test_file(self):
        self.commit_old_test()
        self.repo.write("test/old.test.js", self.OLD_TEST + self.APPENDED_RULE)
        code, out = self.check_old_test()
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule now=fail", out)
        self.assertNotIn("対応する AC が無い", out)
        self.assertNotIn("AC-ID を書かない", out)

    def test_check_accepts_a_name_added_to_an_existing_import_line(self):
        self.commit_old_test()
        widened = self.OLD_TEST.replace("import { existing } from './harness/existing.js';", "import { existing, more } from './harness/existing.js';")
        self.repo.write("test/old.test.js", widened + self.APPENDED_RULE)
        code, out = self.check_old_test()
        self.assertNotIn("existing:", out)

    def test_check_accepts_tests_appended_to_a_file_that_ends_without_a_newline(self):
        (self.root / "test/a.rule.test.js").unlink()
        self.repo.write("test/old.test.js", self.OLD_TEST.rstrip("\n"))
        self.repo.commit("old test", "test/old.test.js")
        self.repo.write("test/old.test.js", self.OLD_TEST + self.APPENDED_RULE)
        code, out = self.check_old_test()
        self.assertEqual(code, 0, out)

    def test_check_refuses_a_changed_line_of_an_existing_test_file(self):
        self.commit_old_test()
        self.repo.write("test/old.test.js", self.OLD_TEST.replace("existing, true", "existing, !false") + self.APPENDED_RULE)
        code, out = self.check_old_test()
        self.assertEqual(code, 1)
        self.assertIn("existing: test/old.test.js の既存の行を 1 行、変えるか消している (最初の行: assert.equal(existing, true);)", out)

    def test_check_accepts_a_rewritten_existing_test_that_is_declared_with_a_reason_and_the_report_lists_it(self):
        self.commit_old_test()
        self.repo.write("test/old.test.js", self.OLD_TEST.replace("existing, true", "existing, !false") + self.APPENDED_RULE)
        code, out = self.check_old_test(rewrites=[{"file": "test/old.test.js", "reason": "R-1 が古い期待を変える"}])
        self.assertEqual(code, 0, out)
        code, answer = run("report", str(self.root))
        self.assertIn("書き直した既存のテスト:\ntest/old.test.js: R-1 が古い期待を変える\n", answer)

    def test_check_refuses_a_file_in_a_directory_that_is_not_at_head(self):
        self.repo.write("test/fresh/extra.txt", "extra")
        code, out = self.check(keep=[*KEEP_FILES, "test/fresh/extra.txt"])
        self.assertEqual(code, 1)
        self.assertIn("place: test/fresh/ は HEAD に無い", out)

    def test_check_accepts_a_new_directory_that_is_declared_with_a_reason_and_the_report_lists_it(self):
        self.repo.write("test/fresh/extra.txt", "extra")
        code, out = self.check(keep=[*KEEP_FILES, "test/fresh/extra.txt"], new_dirs=[{"path": "test/fresh/", "reason": "src/fresh/ を写す"}])
        self.assertEqual(code, 0, out)
        code, answer = run("report", str(self.root))
        self.assertIn("新しく作ったディレクトリ:\ntest/fresh: src/fresh/ を写す\n", answer)

    def test_check_refuses_a_new_directory_declared_without_a_reason(self):
        self.repo.write("test/fresh/extra.txt", "extra")
        code, out = self.check(keep=[*KEEP_FILES, "test/fresh/extra.txt"], new_dirs=[{"path": "test/fresh"}])
        self.assertEqual(code, 1)
        self.assertIn("new_dirs: test/fresh の理由が無い", out)

    def test_check_refuses_a_criterion_without_a_kind_mark(self):
        self.repo.write("plan.md", PLAN.replace("- AC-001: [規則] ", "- AC-001: "))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("plan: AC-001 の行に種類の印", out)

    def test_report_with_a_plan_path_answers_before_any_check(self):
        code, answer = run("report", str(self.root), "plan.md")
        self.assertEqual(code, 0, answer)
        self.assertIn("テストを確かめた AC: 無い", answer)

    def test_report_without_a_checked_plan_fails_and_the_last_line_states_the_exit_code(self):
        code, out = run("report", str(self.root))
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith("exit: 1\n"))

    def test_check_accepts_a_rule_whose_implementation_is_at_head_when_it_is_declared_and_the_report_lists_it(self):
        self.repo.write("src/a.js", "export const f = () => 1;\n")
        self.repo.commit("impl", "src/a.js")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn('"implemented" に挙げる', out)
        code, out = self.check(implemented=["AC-001"])
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule implemented now=pass", out)
        code, answer = run("report", str(self.root))
        self.assertIn("実装の後に確かめた基準 (実装の前に落ちることは確かめていない):\nAC-001\n", answer)

    def test_check_refuses_a_non_impact_criterion_declared_as_implemented(self):
        code, out = self.check(implemented=["AC-002"])
        self.assertEqual(code, 1)
        self.assertIn("implemented: AC-002", out)

    def test_check_leaves_no_report_file_in_the_repo(self):
        self.check()
        self.assertEqual([path.name for path in self.root.iterdir() if path.name.startswith(".define-done-report")], [])

    def test_check_refuses_ac_ids_in_test_code(self):
        self.repo.write("test/a.rule.test.js", RULE_TEST.replace("'f returns 1'", "'AC-001 f returns 1'"))
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "AC-001 f returns 1"), TESTS[1]])
        self.assertEqual(code, 1)
        self.assertIn("AC-ID を書かない", out)

    def test_check_refuses_a_test_without_a_criterion(self):
        self.repo.write("test/a.rule.test.js", RULE_TEST + "test('f is a function', () => assert.equal(typeof f, 'function'));\n")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("対応する AC が無いテスト「f is a function」", out)

    def test_check_refuses_a_criterion_whose_test_name_does_not_match(self):
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "f returns one"), TESTS[1]])
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-001", out)

    def test_check_refuses_a_rule_test_that_already_passes(self):
        before = self.head()
        self.repo.write("plan.md", plan_text([("AC-001", "規則"), ("AC-002", "規則")]))
        code, out = self.check(["test/a.rule.test.js", "test/a.keep.test.js"], ["test/golden/g.txt", "test/harness/app.js", "plan.md"])
        self.assertEqual(code, 1)
        self.assertIn("kind: AC-002", out)
        self.assertEqual(self.head(), before)

    def test_check_refuses_a_non_impact_test_that_fails(self):
        before = self.head()
        self.repo.write("plan.md", plan_text([("AC-001", "非影響"), ("AC-002", "非影響")]))
        code, out = self.check([], ["test/a.rule.test.js", *KEEP_FILES])
        self.assertEqual(code, 1)
        self.assertIn("kind: AC-001", out)
        self.assertEqual(self.head(), before)

    def test_check_refuses_a_command_without_report_output(self):
        code, out = self.check(command="node --test")
        self.assertEqual(code, 1)
        self.assertIn("{report}", out)


    def test_check_refuses_a_test_that_never_ran(self):
        self.repo.write("test/a.rule.test.js", RULE_TEST.replace("./harness/app.js", "./harness/missing.js"))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-001", out)

    def test_a_passing_test_of_the_same_name_in_another_file_is_not_counted(self):
        self.repo.write("test/old.test.js", "import { test } from 'node:test';\ntest('f returns 1', () => {});\n")
        self.repo.commit("old test with the same name", "test/old.test.js")
        command = REPORT_COMMAND.replace("test/a.keep.test.js", "test/a.keep.test.js test/old.test.js")
        code, out = self.check(command=command)
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule now=fail", out)


    def stash_list(self):
        return subprocess.run(["git", "-C", str(self.root), "stash", "list", "--format=%H"], capture_output=True, text=True).stdout.split()

    def write_implementation_in_tree(self):
        self.repo.write("src/a.js", "import { one } from './one.js';\nexport const f = () => one;\n")
        self.repo.write("src/one.js", "export const one = 1;\n")

    def test_check_sets_aside_changes_outside_the_given_files_and_restores_them(self):
        self.write_implementation_in_tree()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule now=fail", out)
        self.assertEqual((self.root / "src/a.js").read_text(), "import { one } from './one.js';\nexport const f = () => one;\n")
        self.assertEqual((self.root / "src/one.js").read_text(), "export const one = 1;\n")
        self.assertEqual(self.stash_list(), [])

    def test_check_with_nothing_outside_the_given_files_leaves_an_existing_stash_alone(self):
        self.repo.write("notes.txt", "draft\n")
        self.repo.git("stash", "push", "-q", "--include-untracked", "--", "notes.txt")
        before = self.stash_list()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.stash_list(), before)
        self.assertFalse((self.root / "notes.txt").exists())

    def test_check_that_sets_aside_changes_keeps_an_existing_stash(self):
        self.repo.write("notes.txt", "draft\n")
        self.repo.git("stash", "push", "-q", "--include-untracked", "--", "notes.txt")
        before = self.stash_list()
        self.write_implementation_in_tree()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.stash_list(), before)
        self.assertTrue((self.root / "src/one.js").exists())

    def test_refused_check_restores_changes_outside_the_given_files(self):
        self.write_implementation_in_tree()
        before = self.head()
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "f returns one"), TESTS[1]])
        self.assertEqual(code, 1)
        self.assertEqual(self.head(), before)
        self.assertTrue((self.root / "src/one.js").exists())
        self.assertEqual(self.stash_list(), [])

    def test_check_keeps_the_set_aside_changes_in_the_stash_when_it_cannot_restore_them(self):
        self.write_implementation_in_tree()
        original = check_done.run_tests

        def locking_run_tests(cwd, command):
            result = original(cwd, command)
            if self.stash_list():
                (self.root / ".git" / "index.lock").write_text("")
            return result

        check_done.run_tests = locking_run_tests
        try:
            code, out = self.check()
        finally:
            check_done.run_tests = original
            (self.root / ".git" / "index.lock").unlink(missing_ok=True)
        self.assertEqual(code, 1)
        self.assertIn("git stash apply", out)
        self.assertEqual(len(self.stash_list()), 1)
        self.repo.git("stash", "pop", "-q")
        self.assertTrue((self.root / "src/one.js").exists())

    def spike_patch(self, body="import { one } from './one.js';\nexport const f = () => one;\n"):
        self.repo.write("src/a.js", body)
        self.repo.write("src/one.js", "export const one = 1;\n")
        self.repo.git("add", "-N", "src/one.js")
        diff = subprocess.run(["git", "-C", str(self.root), "diff", "--", "src"], capture_output=True, text=True, check=True).stdout
        self.repo.git("reset", "-q", "--", "src/one.js")
        (self.root / "src/one.js").unlink()
        self.repo.git("checkout", "--", "src/a.js")
        path = Path(self.tmp.name) / "spike.patch"
        path.write_text(diff, encoding="utf-8")
        return str(path)

    def test_spike_confirms_that_the_rule_tests_pass_with_the_trial_implementation(self):
        patch = self.spike_patch()
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=patch))
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule spike=pass now=fail", out)
        self.assertIn("AC-002: non-impact spike=pass now=pass", out)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0;\n")
        self.assertFalse((self.root / "src/one.js").exists())

    def test_spike_keeps_an_implementation_in_progress(self):
        patch = self.spike_patch()
        self.repo.write("src/a.js", "export const f = () => 0; // wip\n")
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=patch))
        self.assertEqual(code, 0, out)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0; // wip\n")
        self.assertEqual(self.stash_list(), [])

    def test_spike_that_does_not_pass_the_rule_tests_refuses_the_check(self):
        patch = self.spike_patch(body="export const f = () => 2;\n")
        before = self.head()
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=patch))
        self.assertEqual(code, 1)
        self.assertIn("spike: AC-001", out)
        self.assertEqual(self.head(), before)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0;\n")

    def test_spike_patch_that_touches_a_given_file_is_refused(self):
        self.repo.write("test/harness/app.js", HARNESS + "export const extra = 1;\n")
        self.repo.git("add", "-N", "test/harness/app.js")
        diff = subprocess.run(["git", "-C", str(self.root), "diff", "--", "test/harness/app.js"], capture_output=True, text=True, check=True).stdout
        self.repo.git("reset", "-q", "--", "test/harness/app.js")
        self.repo.write("test/harness/app.js", HARNESS)
        path = Path(self.tmp.name) / "bad.patch"
        path.write_text(diff, encoding="utf-8")
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=str(path)))
        self.assertEqual(code, 1)
        self.assertIn("spike:", out)

    def test_spike_without_a_patch_file_is_refused(self):
        missing = str(Path(self.tmp.name) / "none.patch")
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=missing))
        self.assertEqual(code, 1)
        self.assertIn("spike:", out)

    def test_failing_check_command_refuses_the_check(self):
        before = self.head()
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, check_command="node -e \"process.exit(3)\""))
        self.assertEqual(code, 1)
        self.assertIn("check:", out)
        self.assertEqual(self.head(), before)

    def test_check_command_runs_on_the_tree_with_the_trial_implementation(self):
        patch = self.spike_patch()
        check = "node -e \"import('./src/a.js').then((m) => process.exit(m.f() === 1 ? 0 : 1))\""
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=patch, check_command=check))
        self.assertEqual(code, 0, out)
        self.assertIn("check: pass", out)

    def test_unmatched_test_name_lists_the_tests_that_ran_in_that_file(self):
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "suite > f returns 1"), TESTS[1]])
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-001", out)
        self.assertIn("f returns 1", out.split("missing: AC-001")[1].splitlines()[0])


    def refused_plan(self, text):
        self.repo.write("plan.md", text)
        before = self.head()
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.head(), before)
        return out

    def test_check_refuses_a_plan_whose_gate_is_not_ready(self):
        out = self.refused_plan(plan_text([("AC-001", "規則"), ("AC-002", "非影響")], gate="blocked (D1 が R-1 と矛盾する)"))
        self.assertIn("plan: Gate が ready でない", out)

    def test_check_refuses_ac_ids_that_differ_from_the_criteria(self):
        out = self.refused_plan(plan_text([("AC-001", "規則"), ("AC-002", "非影響")], ids="AC-001", rows=["| R-1 | AC-001 |"]))
        self.assertIn("plan: `- AC IDs:`", out)
        self.assertIn("AC-002", out)

    def test_check_refuses_a_test_whose_criterion_is_not_in_the_plan(self):
        out = self.refused_plan(plan_text([("AC-001", "規則")]))
        self.assertIn("plan: テストを対応させた AC-002", out)


    def test_check_refuses_a_source_that_is_not_a_requirement(self):
        out = self.refused_plan(plan_text([("AC-001", "規則", "R-1, R-9"), ("AC-002", "非影響")]))
        self.assertIn("plan: AC-001 の出典 R-9", out)

    def test_check_refuses_a_requirement_row_whose_criteria_do_not_cite_it(self):
        rows = ["| R-1 | AC-001 |", "| R-2 | AC-002 (推奨の帰結を観測する) |"]
        out = self.refused_plan(plan_text([("AC-001", "規則"), ("AC-002", "非影響")], rows=rows, requirements=("R-1", "R-2")))
        self.assertIn("plan: 要求の表は R-2 を AC-002 に対応させているが", out)
        self.assertNotIn("R-1 を", out)

    def test_check_refuses_a_requirement_missing_from_the_table(self):
        out = self.refused_plan(plan_text([("AC-001", "規則"), ("AC-002", "非影響")], requirements=("R-1", "R-2")))
        self.assertIn("plan: R-2 が `## MECE Review` の要求の表に無い", out)

    def test_check_refuses_a_requirement_row_without_a_criterion_or_a_label(self):
        rows = ["| R-1 | AC-001, AC-002 |", "| R-2 | 実装で確かめる |"]
        out = self.refused_plan(plan_text([("AC-001", "規則"), ("AC-002", "非影響")], rows=rows, requirements=("R-1", "R-2")))
        self.assertIn("plan: 要求の表の R-2 の行", out)

    def test_check_accepts_unverified_and_out_of_scope_rows_and_a_row_naming_a_related_criterion(self):
        rows = [
            "| R-1 | AC-001 (値が user の id であることは AC-002 の観測に現れる) |",
            "| R-2 | 未検証: 外から観測する手段が無い |",
            "| R-3 | 範囲外: 規約として enforce-conventions で担保する (描画の結果は AC-002 で守る) |",
            "| R-4 | 不足情報: 上限の値を資料が決めていない (既定: 決めない、行き先: 要求の持ち主) |",
        ]
        criteria = [("AC-001", "規則"), ("AC-002", "非影響", "test/b.test.js")]
        self.repo.write("plan.md", plan_text(criteria, rows=rows, requirements=("R-1", "R-2", "R-3", "R-4")))
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_check_reads_a_plan_outside_the_repo(self):
        (self.root / "plan.md").unlink()
        outside = Path(self.tmp.name) / "489-registration" / "design.md"
        outside.parent.mkdir()
        outside.write_text(PLAN, encoding="utf-8")
        keep = [path for path in KEEP_FILES if path != "plan.md"]
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, keep, TESTS))
        self.assertEqual(code, 1)
        self.assertIn("plan: 計画が渡したファイルに無い", out)
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, keep, TESTS, plan=str(outside)))
        self.assertEqual(code, 0, out)


    def open_spike(self, *files):
        code, out = run("spike-open", str(self.root), *files)
        self.assertEqual(code, 0, out)
        return Path(out.split("worktree: ")[1].splitlines()[0])

    def open_spike_with_the_implementation(self):
        work = self.open_spike("test/a.rule.test.js", "test/harness/app.js")
        self.addCleanup(shutil.rmtree, work.parent, True)
        (work / "src/a.js").write_text("export const f = () => 1;\n")
        return work

    def test_spike_worktree_links_dependencies_and_copies_the_given_files(self):
        self.repo.write(".gitignore", "node_modules/\n")
        self.repo.commit("ignore", ".gitignore")
        self.repo.write("node_modules/dep/index.js", "export const dep = 1;\n")
        self.repo.write("packages/web/node_modules/dep/index.js", "export const dep = 2;\n")
        work = self.open_spike("test/a.rule.test.js", "test/harness/app.js")
        self.addCleanup(shutil.rmtree, work.parent, True)
        self.assertNotIn(self.root.resolve(), work.resolve().parents)
        self.assertTrue((work / "node_modules").is_symlink())
        self.assertEqual((work / "packages/web/node_modules/dep/index.js").read_text(), "export const dep = 2;\n")
        self.assertEqual((work / "test/a.rule.test.js").read_text(), RULE_TEST)
        self.assertEqual((work / "src/a.js").read_text(), "export const f = () => 0;\n")
        self.assertFalse((work / "test/a.keep.test.js").exists())

    def test_spike_close_writes_a_patch_of_the_trial_implementation_only_and_check_accepts_it(self):
        self.repo.write(".gitignore", "node_modules/\n")
        self.repo.commit("ignore", ".gitignore")
        self.repo.write("node_modules/dep/index.js", "export const dep = 1;\n")
        files = [path for path in RULE_FILES + KEEP_FILES if path != "plan.md"]
        work = self.open_spike(*files)
        self.addCleanup(shutil.rmtree, work.parent, True)
        (work / "src/a.js").write_text("import { one } from './one.js';\nexport const f = () => one;\n")
        (work / "src/one.js").write_text("export const one = 1;\n")
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 0, out)
        patch = Path(out.split("spike: ")[1].splitlines()[0])
        self.assertFalse(work.exists())
        self.assertNotIn(self.root.resolve(), patch.resolve().parents)
        text = patch.read_text()
        self.assertIn("src/a.js", text)
        self.assertIn("src/one.js", text)
        self.assertNotIn("node_modules", text)
        self.assertNotIn("test/", text)
        self.assertTrue((self.root / "node_modules/dep/index.js").exists())
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0;\n")
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=str(patch)))
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule spike=pass now=fail", out)

    NUMBER_TEST = RULE_TEST + "test('f returns a number', () => assert.equal(typeof f(), 'number'));\n"
    FINITE_TEST = RULE_TEST + "test('f returns a finite value', () => assert.ok(Number.isFinite(f())));\n"

    def test_spike_close_copies_a_file_edited_only_in_the_worktree_back_to_the_repo(self):
        work = self.open_spike_with_the_implementation()
        (work / "test/a.rule.test.js").write_text(self.NUMBER_TEST)
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 0, out)
        self.assertEqual((self.root / "test/a.rule.test.js").read_text(), self.NUMBER_TEST)

    def test_spike_close_refuses_a_file_edited_differently_in_the_repo_and_the_worktree_and_leaves_the_repo_file(self):
        work = self.open_spike_with_the_implementation()
        (work / "test/a.rule.test.js").write_text(self.NUMBER_TEST)
        self.repo.write("test/a.rule.test.js", self.FINITE_TEST)
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 1)
        self.assertIn("spike: 複製の test/a.rule.test.js が repo と食い違う", out)
        self.assertEqual((self.root / "test/a.rule.test.js").read_text(), self.FINITE_TEST)
        self.assertTrue(work.exists())
        self.repo.git("worktree", "remove", "--force", str(work))

    DECIDED_PLAN = PLAN.replace("# plan\n", "# plan\n\n## 決定\n\n- D1: f が 1 を返す\n", 1)
    REJECTED_DECISION = "\n### 検査が拒んだ決定\n\n| 決定 | 拒んだ検査 | 試作が取った形 |\n|---|---|---|\n| D1 | lint の no-magic が 1 を拒んだ | 定数 ONE を返す |\n"

    def spike_patch_with_plan(self, edit_plan):
        self.repo.write("plan.md", self.DECIDED_PLAN)
        files = [path for path in RULE_FILES + KEEP_FILES if path != "plan.md"]
        code, out = run("spike-open", str(self.root), "plan.md", *files)
        self.assertEqual(code, 0, out)
        work = Path(out.split("worktree: ")[1].splitlines()[0])
        self.addCleanup(shutil.rmtree, work.parent, True)
        (work / "src/a.js").write_text("export const f = () => 1;\n")
        self.repo.write("plan.md", edit_plan(self.DECIDED_PLAN))
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 0, out)
        return out.split("spike: ")[1].splitlines()[0]

    def test_check_refuses_a_plan_whose_decisions_changed_after_spike_open(self):
        patch = self.spike_patch_with_plan(lambda plan: plan.replace("- D1: f が 1 を返す", "- D1: f が定数 ONE を返す"))
        before = self.head()
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=patch))
        self.assertEqual(code, 1)
        self.assertIn("plan: 計画の 4 節の外が `spike-open` の後に変わっている", out)
        self.assertIn("検査が拒んだ決定", out)
        self.assertEqual(self.head(), before)

    def test_check_accepts_a_plan_that_records_the_rejected_decision_in_the_review(self):
        patch = self.spike_patch_with_plan(lambda plan: plan + self.REJECTED_DECISION)
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=patch, deviations=["D1"]))
        self.assertEqual(code, 0, out)
        code, out = run("report", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("検査が拒んだ決定:\n| D1 | lint の no-magic が 1 を拒んだ | 定数 ONE を返す |", out)

    def test_patch_with_the_plan_baseline_still_applies_as_a_starting_point(self):
        patch = self.spike_patch_with_plan(lambda plan: plan)
        self.assertTrue(Path(patch).read_text().startswith("Define-Done-Plan-Outside: "))
        self.repo.git("apply", patch)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 1;\n")


    def test_spike_open_reads_a_plan_outside_the_repo_and_does_not_copy_it(self):
        outside = Path(self.tmp.name) / "plans" / "design.md"
        outside.parent.mkdir()
        outside.write_text(self.DECIDED_PLAN, encoding="utf-8")
        code, out = run("spike-open", str(self.root), str(outside), "test/a.rule.test.js", "test/harness/app.js")
        self.assertEqual(code, 0, out)
        work = Path(out.split("worktree: ")[1].splitlines()[0])
        self.addCleanup(shutil.rmtree, work.parent, True)
        (work / "src/a.js").write_text("export const f = () => 1;\n")
        self.assertEqual(outside.read_text(encoding="utf-8"), self.DECIDED_PLAN)
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 0, out)
        patch = Path(out.split("spike: ")[1].splitlines()[0])
        self.assertTrue(patch.read_text().startswith("Define-Done-Plan-Outside: "))
        self.assertNotIn("design.md", patch.read_text())

    def test_spike_open_refuses_two_plans(self):
        self.repo.write("plans/other.md", PLAN)
        code, out = run("spike-open", str(self.root), "plan.md", "plans/other.md", "test/a.rule.test.js")
        self.assertEqual(code, 1)
        self.assertIn("plan: 計画の候補が複数ある", out)

    REPORTED_PLAN = plan_text(
        [("AC-001", "規則"), ("AC-002", "非影響")],
        rows=["| R-1 | AC-001, AC-002 |", "| R-2 | 範囲外: 規約として enforce-conventions で担保する |"],
        requirements=("R-1", "R-2"),
    ) + "\n### 残ったリスクの表\n\n| リスク | 守る先 |\n|---|---|\n| f が負の数を返す | AC-001 |\n| 空の入力で落ちる | 実装のテスト: 空の入力で 0 を返す |\n| 本番の時計がずれる | 未検証: staging の log |\n"

    def test_report_extracts_the_final_answer_from_the_plan(self):
        self.repo.write("plan.md", self.REPORTED_PLAN)
        self.check()
        code, answer = run("report", str(self.root))
        self.assertEqual(code, 0, answer)
        self.assertIn("要求:\n- R-1: f は 1 を返す (「f は 1 を返す」 依頼)\n- R-2: f は 1 を返す (「f は 1 を返す」 依頼)\n", answer)
        self.assertIn("Gate: ready\n", answer)
        self.assertIn("AC: 規則 1 件、非影響 1 件\n", answer)
        self.assertIn("テストを確かめた AC: AC-001, AC-002\n", answer)
        self.assertIn("ファイル: test/a.rule.test.js, test/a.keep.test.js, test/golden/g.txt, test/harness/app.js\n", answer)
        self.assertIn("基準の無い要求:\n| R-2 | 範囲外: 規約として enforce-conventions で担保する |\n", answer)
        self.assertIn("実装が足すテスト:\n| 空の入力で落ちる | 実装のテスト: 空の入力で 0 を返す |\n", answer)
        self.assertIn("未検証:\n| 本番の時計がずれる | 未検証: staging の log |\n", answer)
        self.assertNotIn("f が負の数を返す", answer)
        self.assertNotIn("検査が拒んだ決定", answer)

    def test_report_still_answers_after_the_implementation_is_committed(self):
        self.repo.write("plan.md", self.REPORTED_PLAN)
        self.check()
        self.implement()
        code, out = run("report", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("要求:\n- R-1: f は 1 を返す (「f は 1 を返す」 依頼)\n", out)
        self.assertIn("AC: 規則 1 件、非影響 1 件\n", out)
        self.assertIn("テストを確かめた AC: AC-001, AC-002\n", out)
        self.assertIn("実装が足すテスト:\n| 空の入力で落ちる | 実装のテスト: 空の入力で 0 を返す |\n", out)

    def test_report_reads_a_plan_outside_the_repo_from_the_given_path(self):
        outside = Path(self.tmp.name) / "plans" / "design.md"
        outside.parent.mkdir()
        outside.write_text(self.REPORTED_PLAN, encoding="utf-8")
        (self.root / "plan.md").unlink()
        keep = [path for path in KEEP_FILES if path != "plan.md"]
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, keep, TESTS, plan=str(outside)))
        self.assertEqual(code, 0, out)
        code, out = run("report", str(self.root), str(outside))
        self.assertEqual(code, 0, out)
        self.assertIn("要求:\n- R-1: ", out)


    GROUND_REVIEWED_PLAN = REPORTED_PLAN.replace(
        "## Ground Review\n\n無い\n",
        "## Ground Review\n\n### 重要なリスクと影響\n\n- f が負の数を返す\n\n### 未決の判断\n\n- 上限の値。既定は決めない。行き先は仕様の持ち主\n\n### 未検証の結論\n\n- 実 browser の応答の形\n  - endpoint ができてから確かめる\n",
    ) + "\n### 指摘\n\n- 確認済み: 全 R-n が基準に対応する\n- 未検証: staging の設定\n"

    def test_report_lists_the_open_decisions_and_unverified_conclusions_of_the_ground_review(self):
        self.repo.write("plan.md", self.GROUND_REVIEWED_PLAN)
        self.check()
        code, out = run("report", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("未決の判断:\n- 上限の値。既定は決めない。行き先は仕様の持ち主\n", out)
        self.assertIn("未検証:\n- 実 browser の応答の形\n  - endpoint ができてから確かめる\n- 未検証: staging の設定\n| 本番の時計がずれる | 未検証: staging の log |\n", out)
        self.assertNotIn("確認済み", out)
        self.assertNotIn("重要なリスク", out)

    def test_report_omits_ground_review_subsections_that_say_there_is_nothing(self):
        plan = self.GROUND_REVIEWED_PLAN.replace("- 上限の値。既定は決めない。行き先は仕様の持ち主", "- 無い").replace("- 実 browser の応答の形\n  - endpoint ができてから確かめる", "なし (grilling で確定済み)")
        self.repo.write("plan.md", plan)
        self.check()
        code, out = run("report", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertNotIn("未決の判断", out)
        self.assertIn("未検証:\n- 未検証: staging の設定\n", out)
        self.assertNotIn("grilling", out)


    def residual_risk_plan(self, destination):
        return PLAN + f"\n### 残ったリスクの表\n\n| リスク | 守る先 |\n|---|---|\n| f が負の数を返す | AC-001, AC-002 |\n| 設定の名前がずれる | 規約 |\n| g の文が変わる | {destination} |\n"

    def test_check_refuses_a_residual_risk_whose_destination_is_not_a_known_form(self):
        before = self.head()
        self.repo.write("plan.md", self.residual_risk_plan("`test/a.keep.test.js` の恒久の規則"))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("plan: 残ったリスクの表の「g の文が変わる」の守る先", out)
        self.assertIn("既存のテスト:", out)
        self.assertNotIn("f が負の数を返す", out)
        self.assertNotIn("設定の名前がずれる", out)
        self.assertEqual(self.head(), before)

    GUARD_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport * as a from '../src/a.js';\ntest('a exports only f', () => assert.deepEqual(Object.keys(a), ['f']));\n"
    GUARD_COMMAND = "node --test --test-reporter=junit --test-reporter-destination={report} test/guard.test.js"
    IMPL_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { f } from '../src/a.js';\ntest('f is exactly 1', () => assert.equal(f(), 1));\n"
    IMPL_COMMAND = "node --test --test-reporter=junit --test-reporter-destination={report} test/impl.test.js"
    IMPL_RISK = "f が 2 を返す"

    def commit_guard_test(self):
        self.repo.write("test/guard.test.js", self.GUARD_TEST)
        self.repo.commit("guard test", "test/guard.test.js")

    def guarded_plan(self):
        self.commit_guard_test()
        self.repo.write("plan.md", self.residual_risk_plan("既存のテスト: `test/guard.test.js`"))

    def implement_in_the_working_tree(self, body="export const f = () => 1;\n"):
        self.repo.write("src/a.js", body)

    def impl_plan(self):
        self.repo.write("plan.md", self.residual_risk_plan("実装のテスト: f に 1 以外を返させる変更で落ちる").replace("g の文が変わる", self.IMPL_RISK))
        self.repo.write("test/impl.test.js", self.IMPL_TEST)

    def test_check_accepts_a_residual_risk_guarded_by_an_existing_test(self):
        self.guarded_plan()
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_check_refuses_an_existing_test_of_the_risk_table_that_is_not_at_head(self):
        self.repo.write("plan.md", self.residual_risk_plan("既存のテスト: test/none.test.js"))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("guard: 残ったリスクの表の「g の文が変わる」の守る先の既存のテストが HEAD に無い", out)

    def test_spike_without_a_guard_command_is_refused(self):
        code, out = self.check(spike=self.spike_patch(), guard_command=NO_GUARD)
        self.assertEqual(code, 1)
        self.assertIn("guard: 試作の実装のある tree で repo の test command 全体を流すコマンドを `guard_command` に渡す", out)

    def test_spike_runs_the_existing_tests_of_the_risk_table_on_the_trial_implementation(self):
        self.guarded_plan()
        code, out = self.check(spike=self.spike_patch(), guard_command=self.GUARD_COMMAND)
        self.assertEqual(code, 0, out)
        self.assertIn("guard: pass (試作の実装)", out)

    def test_spike_that_breaks_an_existing_test_of_the_risk_table_refuses_the_check(self):
        self.guarded_plan()
        patch = self.spike_patch(body="import { one } from './one.js';\nexport const f = () => one;\nexport const extra = 1;\n")
        code, out = self.check(spike=patch, guard_command=self.GUARD_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("guard: 既存のテスト test/guard.test.js が試作の実装で落ちた", out)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0;\n")

    def test_guard_command_that_does_not_run_the_existing_test_refuses_the_check(self):
        self.guarded_plan()
        code, out = self.check(spike=self.spike_patch(), guard_command=REPORT_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("guard: 既存のテスト test/guard.test.js が試作の実装で実行されなかった", out)

    def test_guard_command_without_report_output_is_refused(self):
        self.guarded_plan()
        code, out = self.check(spike=self.spike_patch(), guard_command="node --test test/guard.test.js")
        self.assertEqual(code, 1)
        self.assertIn("command: guard_command に結果の出力先 {report} が無い", out)

    BREAKING_SPIKE = "import { one } from './one.js';\nexport const f = () => one;\nexport const extra = 1;\n"
    BREAKING_IMPLEMENTATION = "export const f = () => 1;\nexport const extra = 1;\n"
    REWRITTEN_GUARD_TEST = GUARD_TEST.replace("a exports only f", "a exports f and extra").replace("['f']", "['extra', 'f']")
    RED_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\ntest('red at head', () => assert.equal(1, 2));\n"
    UNRUN_MAPPING = [("AC-001", "test/a.rule.test.js", "no such test"), TESTS[1]]
    GUARD_REWRITE = [{"file": "test/guard.test.js", "reason": "R-1 が export を足す"}]

    def test_spike_that_breaks_an_existing_test_outside_the_risk_table_refuses_the_check_and_names_it(self):
        self.commit_guard_test()
        code, out = self.check(spike=self.spike_patch(body=self.BREAKING_SPIKE))
        self.assertEqual(code, 1)
        self.assertIn("guard: 試作の実装で落ちたテストがある: 「a exports only f」", out)
        self.assertIn('"rewrites"', out)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0;\n")

    def test_a_test_that_is_already_red_at_head_also_refuses_the_spike(self):
        self.repo.write("test/red.test.js", self.RED_TEST)
        self.repo.commit("red", "test/red.test.js")
        code, out = self.check(spike=self.spike_patch())
        self.assertEqual(code, 1)
        self.assertIn("guard: 試作の実装で落ちたテストがある: 「red at head」", out)

    def break_the_guard_test_with_the_spike(self):
        self.commit_guard_test()
        patch = self.spike_patch(body=self.BREAKING_SPIKE)
        code, out = self.check(spike=patch)
        self.assertEqual(code, 1, out)
        return patch

    def test_a_guard_command_narrowed_after_a_failure_is_refused_even_across_a_check_that_fails_earlier(self):
        patch = self.break_the_guard_test_with_the_spike()
        code, out = self.check(spike=patch, tests=self.UNRUN_MAPPING)
        self.assertEqual(code, 1)
        self.assertNotIn("guard:", out)
        code, out = self.check(spike=patch, guard_command=REPORT_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("guard: 前の check で落ちたテスト「a exports only f」が試作の実装で流れていない", out)

    def test_a_failed_test_that_passes_in_a_later_full_run_is_settled(self):
        self.break_the_guard_test_with_the_spike()
        fixed = self.spike_patch()
        code, out = self.check(spike=fixed)
        self.assertEqual(code, 0, out)
        code, out = self.check(spike=fixed, guard_command=REPORT_COMMAND)
        self.assertEqual(code, 0, out)

    def test_a_failed_test_that_is_rewritten_and_declared_is_settled(self):
        patch = self.break_the_guard_test_with_the_spike()
        self.repo.write("test/guard.test.js", self.REWRITTEN_GUARD_TEST)
        code, out = self.check(keep=[*KEEP_FILES, "test/guard.test.js"], spike=patch, rewrites=self.GUARD_REWRITE)
        self.assertEqual(code, 0, out)

    def test_worktree_refuses_a_failed_test_that_the_implementation_renamed_until_the_rewrite_is_declared(self):
        self.guarded_plan()
        self.implement_in_the_working_tree(self.BREAKING_IMPLEMENTATION)
        code, out = self.check(worktree=True, guard_command=self.GUARD_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("guard: 既存のテスト test/guard.test.js が作業ツリーの実装で落ちた", out)
        self.repo.write("test/guard.test.js", self.REWRITTEN_GUARD_TEST)
        code, out = self.check(worktree=True, guard_command=self.GUARD_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("guard: 前の check で落ちたテスト「a exports only f」が作業ツリーの実装で流れていない", out)
        code, out = self.check(worktree=True, guard_command=self.GUARD_COMMAND, rewrites=self.GUARD_REWRITE)
        self.assertEqual(code, 0, out)
        code, answer = run("report", str(self.root))
        self.assertIn("書き直した既存のテスト:\ntest/guard.test.js: R-1 が export を足す\n", answer)

    def test_a_failed_test_that_is_skipped_afterwards_counts_as_not_run_until_the_rewrite_is_declared(self):
        self.commit_guard_test()
        self.implement_in_the_working_tree(self.BREAKING_IMPLEMENTATION)
        code, out = self.check(worktree=True, guard_command=SUITE_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("guard: 作業ツリーの実装で落ちたテストがある: 「a exports only f」", out)
        self.repo.write("test/guard.test.js", self.GUARD_TEST.replace("test('a exports only f'", "test.skip('a exports only f'"))
        code, out = self.check(worktree=True, guard_command=SUITE_COMMAND)
        self.assertEqual(code, 1, out)
        self.assertIn("guard: 前の check で落ちたテスト「a exports only f」が作業ツリーの実装で流れていない", out)
        code, out = self.check(worktree=True, guard_command=SUITE_COMMAND, rewrites=self.GUARD_REWRITE)
        self.assertEqual(code, 0, out)

    def test_worktree_refuses_any_failing_test_of_the_guard_run(self):
        self.commit_guard_test()
        self.implement_in_the_working_tree(self.BREAKING_IMPLEMENTATION)
        self.impl_plan()
        code, out = self.check(worktree=True, guard_command=SUITE_COMMAND, impl_tests=[(self.IMPL_RISK, "test/impl.test.js", "f is exactly 1")])
        self.assertEqual(code, 1)
        self.assertIn("guard: 作業ツリーの実装で落ちたテストがある: 「a exports only f」", out)

    def test_report_after_a_failed_check_leads_with_the_failure_and_exits_1(self):
        self.assertEqual(self.check()[0], 0)
        code, out = self.check(tests=self.UNRUN_MAPPING)
        self.assertEqual(code, 1)
        code, answer = run("report", str(self.root))
        self.assertEqual(code, 1, answer)
        self.assertTrue(answer.startswith("check: 直近の check が落ちた"), answer)
        self.assertIn("missing: AC-001 のテストが実行されなかった", answer)
        self.assertIn("要求:\n- R-1", answer)
        self.assertIn("テストを確かめた AC: 無い (`check` が通っていない)", answer)
        self.assertNotIn("テストを確かめた AC: AC-001, AC-002", answer)

    def test_a_check_that_passes_after_a_failed_one_restores_the_report(self):
        self.assertEqual(self.check(tests=self.UNRUN_MAPPING)[0], 1)
        self.assertEqual(self.check()[0], 0)
        code, answer = run("report", str(self.root))
        self.assertEqual(code, 0, answer)
        self.assertNotIn("直近の check が落ちた", answer)
        self.assertIn("テストを確かめた AC: AC-001, AC-002", answer)

    def test_worktree_points_a_changed_existing_line_to_a_declared_cleanup_and_the_report_lists_it(self):
        self.commit_old_test()
        self.repo.write("test/old.test.js", self.OLD_TEST.replace("existing, true", "existing, !false") + self.APPENDED_RULE)
        code, out = self.check_old_test()
        self.assertIn("existing: test/old.test.js の既存の行を 1 行", out)
        self.assertNotIn("実装の後のレビュー", out)
        self.implement_in_the_working_tree()
        code, out = self.check_old_test(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("existing: test/old.test.js の既存の行を 1 行", out)
        self.assertIn("実装の後のレビューが振る舞いを変えずに整理したとき", out)
        code, out = self.check_old_test(worktree=True, rewrites=[{"file": "test/old.test.js", "reason": "実装の後のレビューで期待の書き方をそろえた"}])
        self.assertEqual(code, 0, out)
        code, answer = run("report", str(self.root))
        self.assertIn("書き直した既存のテスト:\ntest/old.test.js: 実装の後のレビューで期待の書き方をそろえた\n", answer)

    def test_spike_without_a_deviation_declaration_is_refused(self):
        code, out = self.check(spike=self.spike_patch(), deviations=None)
        self.assertEqual(code, 1)
        self.assertIn('deviations: 試作が計画の決定と違う形を取ったかを申告する。違わなければ `"deviations": []` を渡す', out)

    def test_a_declared_deviation_that_the_review_does_not_record_is_refused(self):
        code, out = self.check(spike=self.spike_patch(), deviations=["D1"])
        self.assertEqual(code, 1)
        self.assertIn("deviations: D1 を申告したが、`## MECE Review` の `### 検査が拒んだ決定` の表に行が無い", out)

    def test_a_rejected_decision_of_the_review_that_is_not_declared_is_refused(self):
        patch = self.spike_patch_with_plan(lambda plan: plan + self.REJECTED_DECISION)
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, TESTS, spike=patch))
        self.assertEqual(code, 1)
        self.assertIn('deviations: `### 検査が拒んだ決定` の表に D1 があるが、標準入力の JSON の "deviations" に挙げていない', out)

    def test_spike_close_asks_for_the_deviation_declaration(self):
        work = self.open_spike_with_the_implementation()
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 0, out)
        self.assertIn('deviations: 試作が計画の決定と違う形を取ったなら、`## MECE Review` の `### 検査が拒んだ決定` の表に書き、`check` の JSON の "deviations" に決定の ID を挙げる', out)

    def test_worktree_confirms_every_criterion_on_the_implementation_in_the_working_tree(self):
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True)
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule worktree=pass now=fail", out)
        self.assertIn("AC-002: non-impact worktree=pass now=pass", out)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 1;\n")
        self.assertEqual(self.stash_list(), [])
        code, answer = run("report", str(self.root))
        self.assertIn("実装: 作業ツリーの実装で、テストを対応させた基準がすべて通った", answer)

    def test_worktree_refuses_an_implementation_that_fails_a_criterion_and_keeps_it(self):
        self.implement_in_the_working_tree("export const f = () => 2;\n")
        code, out = self.check(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("worktree: AC-001 が作業ツリーの実装で通らない", out)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 2;\n")
        self.assertEqual(self.stash_list(), [])

    def test_check_without_worktree_does_not_require_an_implementation_in_progress_to_pass(self):
        self.implement_in_the_working_tree("export const f = () => 2;\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule now=fail", out)

    def test_worktree_runs_the_check_command_on_the_working_tree_and_not_on_the_head_tree(self):
        self.implement_in_the_working_tree()
        check = "node -e \"import('./src/a.js').then((m) => process.exit(m.f() === 1 ? 0 : 1))\""
        code, out = self.check(worktree=True, check_command=check)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("check: pass"), 1)

    def test_worktree_with_a_spike_is_refused(self):
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True, spike=str(Path(self.tmp.name) / "none.patch"))
        self.assertEqual(code, 1)
        self.assertIn("worktree: `worktree` と `spike` は一緒に渡さない", out)

    def test_worktree_without_a_change_outside_the_given_files_is_refused_and_points_to_implemented(self):
        code, out = self.check(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("worktree: 渡したファイルの外に変更が無い", out)
        self.assertIn('"implemented"', out)

    def test_worktree_refuses_an_implementation_test_row_without_a_mapped_test(self):
        self.impl_plan()
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True, guard_command=self.IMPL_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("impl_tests: 残ったリスクの表の「f が 2 を返す」を守る実装のテストの対応が無い", out)

    def test_worktree_confirms_the_mapped_implementation_tests_and_the_report_lists_them(self):
        self.impl_plan()
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True, guard_command=self.IMPL_COMMAND, impl_tests=[(self.IMPL_RISK, "test/impl.test.js", "f is exactly 1")])
        self.assertEqual(code, 0, out)
        self.assertIn("guard: pass (作業ツリーの実装)", out)
        self.assertTrue((self.root / "test/impl.test.js").exists())
        code, answer = run("report", str(self.root))
        self.assertIn("実装のテストの対応 (作業ツリーの実装で通った):\nf が 2 を返す: test/impl.test.js「f is exactly 1」\n", answer)

    def test_worktree_refuses_a_mapped_implementation_test_that_did_not_run(self):
        self.impl_plan()
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True, guard_command=self.IMPL_COMMAND, impl_tests=[(self.IMPL_RISK, "test/impl.test.js", "f is never 2")])
        self.assertEqual(code, 1)
        self.assertIn("guard: 実装のテスト「f is never 2」(test/impl.test.js) が作業ツリーの実装で実行されなかった", out)

    def test_worktree_refuses_a_mapped_implementation_test_that_fails(self):
        self.impl_plan()
        self.repo.write("test/impl.test.js", self.IMPL_TEST.replace("f(), 1", "f(), 3"))
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True, guard_command=self.IMPL_COMMAND, impl_tests=[(self.IMPL_RISK, "test/impl.test.js", "f is exactly 1")])
        self.assertEqual(code, 1)
        self.assertIn("guard: 実装のテスト「f is exactly 1」(test/impl.test.js) が作業ツリーの実装で通らない", out)

    def test_an_implementation_test_mapped_to_a_risk_that_the_table_does_not_guard_by_one_is_refused(self):
        self.impl_plan()
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True, guard_command=self.IMPL_COMMAND, impl_tests=[(self.IMPL_RISK, "test/impl.test.js", "f is exactly 1"), ("設定の名前がずれる", "test/impl.test.js", "f is exactly 1")])
        self.assertEqual(code, 1)
        self.assertIn("impl_tests: 「設定の名前がずれる」は、残ったリスクの表の守る先が `実装のテスト:` の行のリスクでない", out)

    def test_worktree_accepts_an_implementation_test_written_in_a_new_acceptance_test_file(self):
        self.impl_plan()
        (self.root / "test/impl.test.js").unlink()
        self.repo.write("test/a.rule.test.js", RULE_TEST + "test('f is exactly 1', () => assert.equal(f(), 1));\n")
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True, guard_command=REPORT_COMMAND, impl_tests=[(self.IMPL_RISK, "test/a.rule.test.js", "f is exactly 1")])
        self.assertEqual(code, 0, out)
        self.assertNotIn("対応する AC が無い", out)

    def test_an_existing_test_path_followed_by_japanese_text_without_a_space_is_refused_as_not_at_head(self):
        self.commit_guard_test()
        self.repo.write("plan.md", self.residual_risk_plan("既存のテスト: test/guard.test.jsが落ちる"))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("guard: 残ったリスクの表の「g の文が変わる」の守る先の既存のテストが HEAD に無い (`既存のテスト:` の後に、変更の前からあるテストのファイルを repo からの相対 path で書く)", out)

    def test_an_existing_test_path_followed_by_text_after_a_space_is_read(self):
        self.commit_guard_test()
        self.repo.write("plan.md", self.residual_risk_plan("既存のテスト: test/guard.test.js が落ちる"))
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_worktree_with_a_check_command_that_rewrites_a_file_outside_the_given_files_reports_the_mismatch(self):
        self.implement_in_the_working_tree()
        rewrite = "node -e \"require('fs').appendFileSync('src/a.js', '// formatted\\n')\""
        code, out = self.check(worktree=True, check_command=rewrite)
        self.assertEqual(code, 1, out)
        self.assertIn("set-aside: 受け入れテストの外の変更を戻せなかった (戻した変更が退避の前と一致しない)", out)
        self.assertIn("export const f = () => 1;", (self.root / "src/a.js").read_text())
        self.assertEqual(len(self.stash_list()), 1)

    def test_worktree_runs_the_existing_tests_of_the_risk_table_on_the_working_tree(self):
        self.guarded_plan()
        self.implement_in_the_working_tree("export const f = () => 1;\nexport const extra = 1;\n")
        code, out = self.check(worktree=True, guard_command=self.GUARD_COMMAND)
        self.assertEqual(code, 1)
        self.assertIn("guard: 既存のテスト test/guard.test.js が作業ツリーの実装で落ちた", out)

    def test_check_refuses_a_residual_risk_guarded_by_a_criterion_that_is_not_in_the_plan(self):
        self.repo.write("plan.md", self.residual_risk_plan("AC-009"))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("plan: 残ったリスクの表の「g の文が変わる」の守る先 AC-009 が", out)

    def test_spike_close_refuses_a_directory_that_spike_open_did_not_make(self):
        code, out = run("spike-close", str(self.root), str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("spike:", out)
        self.assertTrue((self.root / "src/a.js").exists())


    TWO_TESTS = RULE_TEST + "test('f is not 0', () => assert.notEqual(f(), 0));\n"


    def outside_state(self):
        return [
            subprocess.run(["git", "-C", str(self.root), *args, "--", "src"], capture_output=True, text=True, check=True).stdout
            for args in (["status", "--porcelain", "--untracked-files=all"], ["diff", "--cached"], ["diff"])
        ]

    def stage_every_kind_of_change(self):
        for name in ("c", "d", "e"):
            self.repo.write(f"src/{name}.js", f"export const {name} = 0;\n")
        self.repo.commit("more", "src")
        self.repo.git("mv", "src/b.js", "src/renamed.js")
        self.repo.git("rm", "-q", "src/c.js")
        self.repo.git("rm", "-q", "--cached", "src/d.js")
        self.repo.write("src/e.js", "export const e = 1;\n")
        self.repo.git("add", "src/e.js")
        self.repo.write("src/e.js", "export const e = 2;\n")
        self.repo.write("src/added.js", "export const added = 1;\n")
        self.repo.git("add", "src/added.js")

    def test_check_sets_aside_staged_renames_and_deletions_and_restores_the_index(self):
        self.stage_every_kind_of_change()
        before = self.outside_state()
        self.assertIn("R  src/b.js -> src/renamed.js", before[0])
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("AC-002: non-impact now=pass", out)
        self.assertEqual(self.outside_state(), before)
        self.assertEqual(self.stash_list(), [])

    def test_refused_check_restores_staged_renames_and_deletions(self):
        self.stage_every_kind_of_change()
        before = self.outside_state()
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "f returns one"), TESTS[1]])
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-001", out)
        self.assertEqual(self.outside_state(), before)
        self.assertEqual(self.stash_list(), [])

    def test_check_restores_a_change_that_is_only_in_the_index(self):
        self.repo.write("src/b.js", "export const g = () => 'staged';\n")
        self.repo.git("add", "src/b.js")
        self.repo.write("src/b.js", "export const g = () => 'kept';\n")
        before = self.outside_state()
        self.assertIn("MM src/b.js", before[0])
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.outside_state(), before)
        self.assertEqual(self.stash_list(), [])

    def test_check_with_only_an_index_deletion_outside_it_runs_on_the_head_tree(self):
        self.repo.git("rm", "-q", "--cached", "src/b.js")
        before = self.outside_state()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.outside_state(), before)
        self.assertEqual(self.stash_list(), [])

    def test_check_drops_the_stash_that_a_failed_set_aside_left_with_the_tree_untouched(self):
        self.write_implementation_in_tree()
        before = self.outside_state()
        original = check_done.git

        def failing_after_storing(repo, *args):
            if args[:2] == ("stash", "push"):
                original(repo, "stash", "store", "-q", "-m", "left behind", original(repo, "stash", "create").strip())
                raise RuntimeError("fatal: pathspec did not match any files")
            return original(repo, *args)

        check_done.git = failing_after_storing
        try:
            code, out = self.check()
        finally:
            check_done.git = original
        self.assertEqual(code, 1)
        self.assertIn("git: fatal: pathspec", out)
        self.assertEqual(self.outside_state(), before)
        self.assertEqual(self.stash_list(), [])

    def test_missing_test_with_changes_set_aside_points_to_what_the_given_files_rely_on(self):
        self.write_implementation_in_tree()
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "f returns one"), TESTS[1]])
        self.assertEqual(code, 1)
        self.assertIn("missing: 渡したファイルの外の変更 (2 件) は退避して流している", out)
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "f returns one"), TESTS[1]])
        self.assertEqual(code, 1)
        self.repo.git("checkout", "--", "src/a.js")
        (self.root / "src/one.js").unlink()
        code, out = self.check(tests=[("AC-001", "test/a.rule.test.js", "f returns one"), TESTS[1]])
        self.assertNotIn("退避して流している", out)

    def test_check_refuses_a_requirement_that_only_says_a_check_command_passes(self):
        plan = plan_text([("AC-001", "規則"), ("AC-002", "非影響")], rows=["| R-1 | AC-001, AC-002 |", "| R-2 | 範囲外: 規約として enforce-conventions で担保する |"], requirements=("R-1", "R-2"))
        self.repo.write("plan.md", plan.replace("- R-2: f は 1 を返す (「f は 1 を返す」 依頼)", "- R-2: `npm run check` が通る (「`npm run check` が通る」 issue#1)"))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("plan: R-2 は検査コマンドが通ることだけを述べている", out)
        self.assertNotIn("R-1 は", out)

    def test_check_refuses_a_requirement_that_says_what_is_not_built_yet(self):
        plan = plan_text([("AC-001", "規則"), ("AC-002", "非影響")], rows=["| R-1 | AC-001, AC-002 |", "| R-2 | 範囲外: 規約として enforce-conventions で担保する |"], requirements=("R-1", "R-2"))
        for text in ("画面はまだ作らない", "管理画面での一覧は今回は作らない"):
            self.repo.write("plan.md", plan.replace("- R-2: f は 1 を返す (「f は 1 を返す」 依頼)", f"- R-2: {text} (「{text} (#2)。」 issue#1)"))
            code, out = self.check()
            self.assertEqual(code, 1, text)
            self.assertIn("plan: R-2 は今回は作らないものを述べている", out)

    def test_check_accepts_requirements_that_state_outcomes_with_similar_words(self):
        plan = plan_text([("AC-001", "規則"), ("AC-002", "非影響")], sources="R-1, R-2, R-3", rows=["| R-1 | AC-001, AC-002 |", "| R-2 | AC-001 |", "| R-3 | AC-001 |"], requirements=("R-1", "R-2", "R-3"))
        plan = plan.replace("- R-2: f は 1 を返す (「f は 1 を返す」 依頼)", "- R-2: 許可した `https://app.example.com` は検査を通る (「許可した origin は通る」 依頼)")
        plan = plan.replace("- R-3: f は 1 を返す (「f は 1 を返す」 依頼)", "- R-3: まだ有効な招待があれば新しい招待を作らない (「有効な招待があれば作らない」 依頼)")
        self.repo.write("plan.md", plan)
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def check_with_plan_outside(self):
        outside = Path(self.tmp.name) / "plans" / "design.md"
        outside.parent.mkdir()
        outside.write_text(self.REPORTED_PLAN, encoding="utf-8")
        (self.root / "plan.md").unlink()
        keep = [path for path in KEEP_FILES if path != "plan.md"]
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, keep, TESTS, plan=str(outside)))
        self.assertEqual(code, 0, out)
        return outside

    def test_report_finds_the_plan_outside_the_repo_that_the_check_was_given(self):
        self.check_with_plan_outside()
        code, out = run("report", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("要求:\n- R-1: ", out)


    def test_report_without_a_path_fails_once_the_remembered_plan_is_gone(self):
        self.check_with_plan_outside().unlink()
        code, out = run("report", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("plan: ", out)

    def test_spike_open_names_the_ignored_env_files_that_the_worktree_lacks(self):
        self.repo.write(".gitignore", ".env*\n!.env.example\n")
        self.repo.write(".env.example", "DATABASE_URL=\n")
        self.repo.commit("ignore", ".gitignore", ".env.example")
        code, out = run("spike-open", str(self.root), "test/a.rule.test.js", "test/harness/app.js")
        self.assertEqual(code, 0, out)
        self.addCleanup(shutil.rmtree, Path(out.split("worktree: ")[1].splitlines()[0]).parent, True)
        self.assertNotIn("env:", out)
        self.repo.write(".env", "DATABASE_URL=postgres://localhost/test\n")
        self.repo.write(".env.test", "DATABASE_URL=postgres://localhost/test\n")
        code, out = run("spike-open", str(self.root), "test/a.rule.test.js", "test/harness/app.js")
        self.assertEqual(code, 0, out)
        self.addCleanup(shutil.rmtree, Path(out.split("worktree: ")[1].splitlines()[0]).parent, True)
        self.assertIn("env: .env, .env.test は複製に無い", out)


    BODIES = {"AC-001": "f は 1 を返す", "AC-002": "g は変わらない"}
    NAMED_PLAN = plan_text([("AC-001", "規則"), ("AC-002", "非影響")], bodies=BODIES)


    NEW_HARNESS = "export { one } from '../../src/one.js';\n"
    RULE_TEST_ON_NEW_MODULE = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { f } from './harness/app.js';\nimport { one } from './harness/new.js';\ntest('f returns 1', () => assert.equal(f(), one));\n"

    def write_rule_test_on_a_module_that_head_lacks(self):
        self.repo.write("test/harness/new.js", self.NEW_HARNESS)
        self.repo.write("test/a.rule.test.js", self.RULE_TEST_ON_NEW_MODULE)


    def test_check_counts_a_rule_test_that_cannot_load_before_the_change_as_failing_when_it_passes_with_the_trial_implementation(self):
        patch = self.spike_patch()
        self.write_rule_test_on_a_module_that_head_lacks()
        keep = [*KEEP_FILES, "test/harness/new.js"]
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, keep, TESTS, spike=patch))
        self.assertEqual(code, 0, out)
        self.assertIn("unloaded: AC-001", out)
        self.assertIn("AC-001: rule spike=pass now=fail", out)
        self.assertFalse((self.root / "src/one.js").exists())

    def test_check_refuses_a_rule_test_that_cannot_load_when_no_tree_shows_it_passing(self):
        self.write_rule_test_on_a_module_that_head_lacks()
        code, out = self.check(keep=[*KEEP_FILES, "test/harness/new.js"])
        self.assertEqual(code, 1)
        line = next(line for line in out.splitlines() if line.startswith("missing: AC-001"))
        self.assertIn("spike", line)


    def test_spike_with_a_test_name_that_does_not_match_states_the_reason_and_the_exit_code(self):
        patch = self.spike_patch()
        tests = [TESTS[0], ("AC-002", "test/a.keep.test.js", "g keeps its texts")]
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, tests, spike=patch))
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-002", out)
        self.assertIn("exit: 1", out)

    def test_spike_refused_before_the_trial_restores_changes_outside_the_given_files(self):
        patch = self.spike_patch()
        self.repo.write("src/a.js", "export const f = () => 0; // wip\n")
        tests = [TESTS[0], ("AC-002", "test/a.keep.test.js", "g keeps its texts")]
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, KEEP_FILES, tests, spike=patch))
        self.assertEqual(code, 1)
        self.assertEqual(self.stash_list(), [])
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0; // wip\n")

    def check_with_a_test_run_that_raises_after_the_set_aside(self, error):
        self.write_implementation_in_tree()
        original = check_done.run_tests

        def raising_run_tests(cwd, command):
            if self.stash_list():
                raise error
            return original(cwd, command)

        check_done.run_tests = raising_run_tests
        try:
            return self.check()
        finally:
            check_done.run_tests = original

    def test_test_command_that_times_out_after_the_set_aside_states_the_reason_and_restores_the_changes(self):
        code, out = self.check_with_a_test_run_that_raises_after_the_set_aside(subprocess.TimeoutExpired("node --test", 1800))
        self.assertEqual(code, 1)
        self.assertIn("command: 1800 秒で終わらなかった (node --test)", out)
        self.assertEqual(self.stash_list(), [])
        self.assertTrue((self.root / "src/one.js").exists())

    def test_an_interrupt_after_the_set_aside_restores_the_changes_before_it_propagates(self):
        with self.assertRaises(KeyboardInterrupt):
            self.check_with_a_test_run_that_raises_after_the_set_aside(KeyboardInterrupt())
        self.assertEqual(self.stash_list(), [])
        self.assertTrue((self.root / "src/one.js").exists())

    VACUOUS_TEST = "test('g is a function', () => assert.equal(typeof g, 'function'));\n"

    def test_check_refuses_a_rule_with_a_test_that_passes_before_the_change_and_a_test_that_cannot_load(self):
        patch = self.spike_patch()
        self.write_rule_test_on_a_module_that_head_lacks()
        self.repo.write("test/a.keep.test.js", KEEP_TEST + self.VACUOUS_TEST)
        tests = [*TESTS, ("AC-001", "test/a.keep.test.js", "g is a function")]
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, [*KEEP_FILES, "test/harness/new.js"], tests, spike=patch))
        self.assertEqual(code, 1)
        self.assertIn("kind: AC-001 は規則の基準だが、今の tree で mixed だった", out)

    def test_check_counts_a_rule_with_a_failing_test_and_a_test_that_cannot_load_as_failing(self):
        patch = self.spike_patch()
        self.repo.write("test/harness/new.js", self.NEW_HARNESS)
        self.repo.write("test/a.new.test.js", "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { one } from './harness/new.js';\ntest('one is 1', () => assert.equal(one, 1));\n")
        tests = [*TESTS, ("AC-001", "test/a.new.test.js", "one is 1")]
        spec = check_spec(REPORT_COMMAND + " test/a.new.test.js", [*RULE_FILES, "test/a.new.test.js"], [*KEEP_FILES, "test/harness/new.js"], tests, spike=patch)
        code, out = run("check", str(self.root), stdin=spec)
        self.assertEqual(code, 0, out)
        self.assertIn("unloaded: AC-001", out)
        self.assertIn("AC-001: rule spike=pass now=fail", out)

    def test_check_refuses_a_new_test_file_whose_tests_have_no_criterion(self):
        self.repo.write("test/a.extra.test.js", "import { test } from 'node:test';\ntest('extra', () => {});\n")
        code, out = self.check(keep=[*KEEP_FILES, "test/a.extra.test.js"], command=REPORT_COMMAND + " test/a.extra.test.js")
        self.assertEqual(code, 1)
        self.assertIn("対応する AC が無いテスト「extra」", out)

    def test_check_refuses_a_requirement_row_that_names_its_criterion_after_other_text(self):
        self.repo.write("plan.md", plan_text([("AC-001", "規則"), ("AC-002", "非影響")], rows=["| R-1 | 対応は後で決める (参考: AC-001) |"]))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("要求の表の R-1 の行が、対応する AC でも", out)

    def test_check_accepts_a_requirement_row_whose_criteria_are_in_backticks(self):
        self.repo.write("plan.md", plan_text([("AC-001", "規則"), ("AC-002", "非影響")], rows=["| R-1 | `AC-001`, `AC-002` |"]))
        code, out = self.check()
        self.assertEqual(code, 0, out)


    def test_check_refuses_a_skipped_test(self):
        self.repo.write("test/a.rule.test.js", RULE_TEST.replace("test('f returns 1', ", "test('f returns 1', { skip: true }, "))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-001", out)

    def test_check_refuses_a_non_impact_test_that_cannot_load_before_the_change_even_when_it_passes_with_the_trial_implementation(self):
        patch = self.spike_patch()
        self.repo.write("test/harness/new.js", self.NEW_HARNESS)
        self.repo.write("test/a.keep.test.js", "import './harness/new.js';\n" + KEEP_TEST)
        code, out = run("check", str(self.root), stdin=check_spec(REPORT_COMMAND, RULE_FILES, [*KEEP_FILES, "test/harness/new.js"], TESTS, spike=patch))
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-002", out)


    def test_check_refuses_a_rule_with_a_passing_test_and_a_test_that_cannot_load_when_the_working_tree_holds_the_implementation(self):
        self.write_implementation_in_tree()
        self.write_rule_test_on_a_module_that_head_lacks()
        self.repo.write("test/a.keep.test.js", KEEP_TEST + self.VACUOUS_TEST)
        tests = [*TESTS, ("AC-001", "test/a.keep.test.js", "g is a function")]
        code, out = self.check(keep=[*KEEP_FILES, "test/harness/new.js"], tests=tests)
        self.assertEqual(code, 1)
        self.assertIn("kind: AC-001 は規則の基準だが、今の tree で mixed だった", out)
        self.assertTrue((self.root / "src/one.js").exists())

    IMPL_FILE_COMMAND = REPORT_COMMAND + " test/impl.test.js"

    def test_worktree_accepts_a_new_implementation_test_file_given_with_the_acceptance_tests_when_its_tests_are_mapped(self):
        self.impl_plan()
        self.implement_in_the_working_tree()
        code, out = self.check(keep=[*KEEP_FILES, "test/impl.test.js"], command=self.IMPL_FILE_COMMAND, worktree=True, guard_command=self.IMPL_COMMAND, impl_tests=[(self.IMPL_RISK, "test/impl.test.js", "f is exactly 1")])
        self.assertEqual(code, 0, out)

    def test_worktree_refuses_a_new_implementation_test_file_given_with_the_acceptance_tests_when_a_test_has_no_mapping(self):
        self.impl_plan()
        self.repo.write("test/impl.test.js", self.IMPL_TEST + "test('f is a number', () => assert.equal(typeof f(), 'number'));\n")
        self.implement_in_the_working_tree()
        code, out = self.check(keep=[*KEEP_FILES, "test/impl.test.js"], command=self.IMPL_FILE_COMMAND, worktree=True, guard_command=self.IMPL_COMMAND, impl_tests=[(self.IMPL_RISK, "test/impl.test.js", "f is exactly 1")])
        self.assertEqual(code, 1)
        self.assertIn("対応する AC が無いテスト「f is a number」", out)

    def test_spike_accepts_an_implementation_test_written_in_a_new_acceptance_test_file(self):
        self.impl_plan()
        (self.root / "test/impl.test.js").unlink()
        patch = self.spike_patch()
        self.repo.write("test/a.rule.test.js", RULE_TEST + "test('f is exactly 1', () => assert.equal(f(), 1));\n")
        code, out = self.check(spike=patch, impl_tests=[(self.IMPL_RISK, "test/a.rule.test.js", "f is exactly 1")])
        self.assertEqual(code, 0, out)
        self.assertNotIn("対応する AC が無い", out)

    MANIFEST_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { readFileSync } from 'node:fs';\ntest('f returns 1', () => {\n  const { dependencies } = JSON.parse(readFileSync('package.json', 'utf8'));\n  assert.ok(Number(dependencies.dep.split('.')[0]) >= 2);\n});\n"

    def pin_dependency(self, version):
        self.repo.write("package.json", f'{{"type": "module", "dependencies": {{"dep": "{version}"}}}}\n')

    def spike_patch_of(self, edit):
        edit()
        diff = subprocess.run(["git", "-C", str(self.root), "diff", "--", "package.json", "src"], capture_output=True, text=True, check=True).stdout
        self.repo.git("checkout", "--", "package.json", "src")
        path = Path(self.tmp.name) / "spike.patch"
        path.write_text(diff, encoding="utf-8")
        return str(path)

    def test_check_refuses_a_rule_test_that_passes_with_only_the_dependency_manifest_of_the_spike(self):
        self.pin_dependency("1.0.0")
        self.repo.commit("dep", "package.json")
        self.repo.write("test/a.rule.test.js", self.MANIFEST_TEST)
        patch = self.spike_patch_of(lambda: (self.pin_dependency("2.0.0"), self.repo.write("src/a.js", "export const f = () => 1;\n")))
        code, out = self.check(spike=patch)
        self.assertEqual(code, 1)
        self.assertIn("kind: AC-001 は規則の基準だが、依存の宣言と lock の変更 (package.json) だけで通る", out)
        self.assertEqual(json.loads((self.root / "package.json").read_text())["dependencies"]["dep"], "1.0.0")
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0;\n")

    def test_check_accepts_a_rule_test_that_needs_the_code_of_a_spike_that_also_bumps_a_dependency(self):
        self.pin_dependency("1.0.0")
        self.repo.commit("dep", "package.json")
        patch = self.spike_patch_of(lambda: (self.pin_dependency("2.0.0"), self.repo.write("src/a.js", "export const f = () => 1;\n")))
        code, out = self.check(spike=patch)
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule spike=pass now=fail", out)

    def test_worktree_refuses_a_rule_test_that_passes_with_only_the_dependency_manifest_of_the_working_tree(self):
        self.pin_dependency("1.0.0")
        self.repo.commit("dep", "package.json")
        self.repo.write("test/a.rule.test.js", self.MANIFEST_TEST)
        self.pin_dependency("2.0.0")
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("kind: AC-001 は規則の基準だが、依存の宣言と lock の変更 (package.json) だけで通る", out)
        self.assertEqual(json.loads((self.root / "package.json").read_text())["dependencies"]["dep"], "2.0.0")
        self.assertEqual(self.stash_list(), [])

    NO_CRITERIA_PLAN = plan_text([], ids="なし", rows=["| R-1 | 範囲外: 規約として enforce-conventions で担保する |"])

    def test_check_verifies_a_plan_without_criteria_and_runs_no_tests(self):
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN)
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": []}))
        self.assertEqual(code, 0, out)
        self.assertIn("checked: AC なし", out)
        code, answer = run("report", str(self.root))
        self.assertEqual(code, 0, answer)
        self.assertIn("AC: 規則 0 件、非影響 0 件", answer)
        self.assertIn("テストを確かめた AC: 無い (AC が 0 件)", answer)

    def test_check_without_criteria_still_verifies_the_plan(self):
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN.replace("| R-1 | 範囲外", "| R-1 | 対応無し"))
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": []}))
        self.assertEqual(code, 1)
        self.assertIn("plan: 要求の表の R-1 の行が、対応する AC でも", out)

    def test_check_without_criteria_refuses_keys_it_would_ignore(self):
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN)
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "spike": "x.patch", "deviations": []}))
        self.assertEqual(code, 1)
        self.assertIn("spec: AC が 0 件の計画には spike を渡さない", out)

    def test_check_without_criteria_refuses_a_guard_command_before_the_implementation(self):
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN)
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "guard_command": self.GUARDED_COMMAND}))
        self.assertEqual(code, 1)
        self.assertIn("spec: AC が 0 件の計画には guard_command を渡さない", out)

    GUARDED_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { f } from '../src/a.js';\ntest('f stays 0', () => assert.equal(f(), 0));\n"
    GUARDED_COMMAND = "node --test --test-reporter=junit --test-reporter-destination={report} test/guarded.test.js"
    GUARDED_PLAN = NO_CRITERIA_PLAN + "\n### 残ったリスクの表\n\n| リスク | 守る先 |\n|---|---|\n| 実装が f の値を変える | 既存のテスト: test/guarded.test.js |\n"

    def guarded_plan_with_implementation(self, source):
        self.repo.write("test/guarded.test.js", self.GUARDED_TEST)
        self.repo.commit("guarded", "test/guarded.test.js")
        self.repo.write("plan.md", self.GUARDED_PLAN)
        self.repo.write(*source)

    def test_worktree_without_criteria_runs_the_existing_test_of_the_residual_risks_on_the_implementation(self):
        self.guarded_plan_with_implementation(("src/b.js", "export const g = () => 'changed';\n"))
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True, "guard_command": self.GUARDED_COMMAND}))
        self.assertEqual(code, 0, out)
        self.assertIn("guard: pass (作業ツリーの実装)", out)
        self.assertIn("checked: AC なし", out)
        code, answer = run("report", str(self.root))
        self.assertEqual(code, 0, answer)
        self.assertIn("実装: 作業ツリーの実装で、渡した check_command と guard_command が通った", answer)

    def test_worktree_without_criteria_refuses_an_implementation_that_breaks_the_existing_test(self):
        self.guarded_plan_with_implementation(("src/a.js", "export const f = () => 1;\n"))
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True, "guard_command": self.GUARDED_COMMAND}))
        self.assertEqual(code, 1)
        self.assertIn("guard: 既存のテスト test/guarded.test.js が作業ツリーの実装で落ちた", out)

    def test_report_after_a_failed_check_without_criteria_leads_with_the_failure(self):
        self.guarded_plan_with_implementation(("src/a.js", "export const f = () => 1;\n"))
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True, "guard_command": self.GUARDED_COMMAND}))
        self.assertEqual(code, 1)
        code, answer = run("report", str(self.root))
        self.assertEqual(code, 1, answer)
        self.assertTrue(answer.startswith("check: 直近の check が落ちた"), answer)
        self.assertIn("guard: 既存のテスト test/guarded.test.js が作業ツリーの実装で落ちた", answer)

    def test_worktree_without_criteria_asks_for_a_guard_command_when_the_residual_risks_name_an_existing_test(self):
        self.guarded_plan_with_implementation(("src/b.js", "export const g = () => 'changed';\n"))
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True}))
        self.assertEqual(code, 1)
        self.assertIn("guard: 残ったリスクの表の既存のテストと実装のテストを実装のある tree で流すコマンドを `guard_command` に渡す", out)

    def test_worktree_without_criteria_runs_the_check_command(self):
        self.guarded_plan_with_implementation(("src/b.js", "export const g = () => 'changed';\n"))
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True, "guard_command": self.GUARDED_COMMAND, "check_command": "exit 3"}))
        self.assertEqual(code, 1)
        self.assertIn("check: check_command が exit 3 で落ちた", out)

    IMPLEMENTED_PLAN = NO_CRITERIA_PLAN + "\n### 残ったリスクの表\n\n| リスク | 守る先 |\n|---|---|\n| f が 1 を返さない | 実装のテスト: f を呼ぶと 1 を返す |\n"
    IMPLEMENTED_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { f } from '../src/a.js';\ntest('f returns 1', () => assert.equal(f(), 1));\n"
    IMPLEMENTED_COMMAND = "node --test --test-reporter=junit --test-reporter-destination={report} test/impl.test.js"

    def test_worktree_without_criteria_runs_the_implementation_tests_of_the_residual_risks(self):
        self.repo.write("plan.md", self.IMPLEMENTED_PLAN)
        self.repo.write("src/a.js", "export const f = () => 1;\n")
        self.repo.write("test/impl.test.js", self.IMPLEMENTED_TEST)
        given = [{"risk": "f が 1 を返さない", "file": "test/impl.test.js", "name": "f returns 1"}]
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True, "guard_command": self.IMPLEMENTED_COMMAND, "impl_tests": given}))
        self.assertEqual(code, 0, out)
        code, answer = run("report", str(self.root))
        self.assertIn("f が 1 を返さない: test/impl.test.js「f returns 1」", answer)

    def test_worktree_without_criteria_refuses_a_residual_risk_without_its_implementation_test(self):
        self.repo.write("plan.md", self.IMPLEMENTED_PLAN)
        self.repo.write("src/a.js", "export const f = () => 1;\n")
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True}))
        self.assertEqual(code, 1)
        self.assertIn("impl_tests: 残ったリスクの表の「f が 1 を返さない」を守る実装のテストの対応が無い", out)

    def test_worktree_without_criteria_refuses_a_working_tree_without_an_implementation(self):
        for path in ("test/a.rule.test.js", "test/a.keep.test.js", "test/golden/g.txt", "test/harness/app.js"):
            (self.root / path).unlink()
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN)
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": [], "worktree": True}))
        self.assertEqual(code, 1)
        self.assertIn("worktree: 計画の外に変更が無い", out)

    def test_check_without_criteria_refuses_an_existing_test_guard_missing_at_head(self):
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN + "\n### 残ったリスク\n\n| リスク | 守る先 |\n|---|---|\n| 次の版上げで実行時の import が戻る | 既存のテスト: test/none.test.js |\n")
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": []}))
        self.assertEqual(code, 1)
        self.assertIn("guard: 残ったリスクの表の「次の版上げで実行時の import が戻る」の守る先の既存のテストが HEAD に無い", out)

    def test_worktree_keeps_a_missing_criterion_when_the_dependency_manifest_changed(self):
        self.pin_dependency("1.0.0")
        self.repo.commit("dep", "package.json")
        self.repo.write("test/a.keep.test.js", "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { one } from '../src/one.js';\ntest('g keeps its text', () => assert.equal(one, 1));\n")
        self.pin_dependency("2.0.0")
        self.write_implementation_in_tree()
        code, out = self.check(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("missing: AC-002 のテストが実行されなかった", out)
        self.assertEqual(self.stash_list(), [])

    def test_check_refuses_no_tests_for_a_plan_with_criteria(self):
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"], "tests": []}))
        self.assertEqual(code, 1)
        self.assertIn("tests: AC とテストの対応が無い", out)

    def test_spike_close_writes_a_patch_when_dependency_dirs_are_ignored_without_a_trailing_slash(self):
        self.repo.write(".gitignore", "node_modules\n")
        self.repo.commit("ignore", ".gitignore")
        self.repo.write("node_modules/dep/index.js", "export const dep = 1;\n")
        work = self.open_spike_with_the_implementation()
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 0, out)
        text = Path(out.split("spike: ")[1].splitlines()[0]).read_text()
        self.assertIn("src/a.js", text)
        self.assertNotIn("node_modules", text)
        self.assertNotIn("test/", text)


    DOCUMENT_ROWS = ["| R-1 | AC-001, AC-002 |", "| R-2 | 文書: README.md |"]
    DOCUMENT_PLAN = plan_text([("AC-001", "規則"), ("AC-002", "非影響")], rows=DOCUMENT_ROWS, requirements=("R-1", "R-2"))
    CHANGELOG_TEST = "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { readFileSync } from 'node:fs';\ntest('f returns 1', () => assert.match(readFileSync('CHANGELOG.md', 'utf8'), /^## 1\\.1\\.0$/m));\n"
    USAGE_TEST = CHANGELOG_TEST.replace("CHANGELOG.md", "docs/usage.md")
    RELEASED = "# Changelog\n\n## 1.0.0\n"
    NEXT_RELEASE = "# Changelog\n\n## 1.1.0\n\n## 1.0.0\n"

    def plan_with_body(self, body, sources="R-1"):
        self.repo.write("plan.md", plan_text([("AC-001", "規則"), ("AC-002", "非影響")], bodies={"AC-001": body}, sources=sources))
        return run("plan", str(self.root / "plan.md"))

    def commit_changelog(self):
        self.repo.write("CHANGELOG.md", self.RELEASED)
        self.repo.commit("changelog", "CHANGELOG.md")

    def spike_patch_touching(self, edit, *paths):
        edit()
        self.repo.git("add", "-N", "--", *paths)
        diff = subprocess.run(["git", "-C", str(self.root), "diff", "--", *paths], capture_output=True, text=True, check=True).stdout
        self.repo.git("reset", "-q", "--", *paths)
        for path in paths:
            if check_done.tracked_at_head(self.root, path):
                self.repo.git("checkout", "--", path)
            else:
                (self.root / path).unlink()
        patch = Path(self.tmp.name) / "spike.patch"
        patch.write_text(diff, encoding="utf-8")
        return str(patch)

    def write_code_and_next_release(self):
        self.repo.write("src/a.js", "export const f = () => 1;\n")
        self.repo.write("CHANGELOG.md", self.NEXT_RELEASE)

    def test_plan_reports_the_criteria_of_a_plan_before_any_test_is_mapped(self):
        code, out = run("plan", str(self.root / "plan.md"))
        self.assertEqual(code, 0, out)
        self.assertIn("planned: AC-001, AC-002\n", out)
        self.assertNotIn("gate:", out)

    def test_plan_accepts_a_gate_that_is_not_ready_and_tells_not_to_write_tests(self):
        self.repo.write("plan.md", plan_text([("AC-001", "規則")], gate="not ready (R-2 を扱う決定が無い)"))
        code, out = run("plan", str(self.root / "plan.md"))
        self.assertEqual(code, 0, out)
        self.assertIn("gate: not ready (R-2 を扱う決定が無い) (ready でないので、受け入れテストを書かない)", out)

    def test_plan_refuses_a_criterion_whose_source_is_not_a_requirement_of_the_plan(self):
        self.repo.write("plan.md", plan_text([("AC-001", "規則", "R-9")], rows=["| R-1 | 未検証: 観測の手段が無い |"]))
        code, out = run("plan", str(self.root / "plan.md"))
        self.assertEqual(code, 1)
        self.assertIn("plan: AC-001 の出典 R-9 が `## Requirements` に無い", out)

    def test_plan_refuses_a_criterion_that_names_a_document(self):
        code, out = self.plan_with_body("`CHANGELOG.md` に 1.1.0 の見出しがある")
        self.assertEqual(code, 1)
        self.assertIn("plan: AC-001 の本文が、文書、依存の宣言、開発の設定のファイル (CHANGELOG.md) を名指ししている", out)
        self.assertIn("`文書: <path>`", out)

    def test_check_refuses_a_criterion_that_names_a_document_before_it_runs_any_test(self):
        self.repo.write("plan.md", plan_text([("AC-001", "規則"), ("AC-002", "非影響")], bodies={"AC-002": "`docs/runbook/staging.md` に secret を回す節が残る"}))
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("plan: AC-002 の本文が、文書、依存の宣言、開発の設定のファイル (docs/runbook/staging.md) を名指ししている", out)
        self.assertNotIn("now=", out)

    def test_plan_refuses_criteria_that_name_a_file_beside_the_product(self):
        named = {
            "README.mdに使い方の節がある": "README.md",
            "READMEに使い方の節がある": "README",
            "CHANGELOGに 1.1.0 の見出しがある": "CHANGELOG",
            "ADR-0020 の Status は、置き換えた ADR を指す": "ADR-0020",
            "package.jsonの版は 2 以上である": "package.json",
            "`packages/sdk/package.json` の `peerDependencies` は SDK だけを宣言する": "packages/sdk/package.json",
            "`bun.lock` の SDK は 7.0.0 に解かれる": "bun.lock",
            "`.github/workflows/publish.yml` は build の後に publish を流す": ".github/workflows/publish.yml",
            "`dependabot.yml` は npm を毎週調べる": "dependabot.yml",
            "`bunfig.toml` の除外は 2 件だけである": "bunfig.toml",
            "`docker-compose.e2e.yml` の e2e は package を read-only で mount する": "docker-compose.e2e.yml",
        }
        for body, name in named.items():
            with self.subTest(body=body):
                code, out = self.plan_with_body(body)
                self.assertEqual(code, 1)
                self.assertIn(f"のファイル ({name}) を名指ししている", out)

    def test_plan_accepts_criteria_that_name_what_the_product_reads_or_serves_at_run_time(self):
        bodies = [
            "プロセスの起動後に `config/limits.json` の `perMinute` を書き換えても、上限は起動時の値のまま変わらない",
            "license が無効な事業所の要求には 403 を返す",
            "`/docs/readme` を開くと 200 を返す",
            "`content/post.mdx` の題名が記事の見出しに出る",
            "`npm pack` の一覧に `dist/index.js` がある",
            "`docker compose up` で、アプリは host の `127.0.0.1:3100` に開く",
        ]
        for body in bodies:
            with self.subTest(body=body):
                code, out = self.plan_with_body(body)
                self.assertEqual(code, 0, out)

    def test_plan_accepts_a_document_named_as_the_source_of_a_criterion(self):
        code, out = self.plan_with_body("要求の無い入力は今までどおり拒む", sources="R-1, docs/invariants.md")
        self.assertEqual(code, 0, out)

    def test_check_accepts_a_requirement_sent_to_a_document_and_reports_it(self):
        self.repo.write("plan.md", self.DOCUMENT_PLAN)
        code, out = self.check()
        self.assertEqual(code, 0, out)
        code, answer = run("report", str(self.root))
        self.assertEqual(code, 0, answer)
        self.assertIn("基準の無い要求:\n| R-2 | 文書: README.md |", answer)

    def test_plan_refuses_a_document_row_that_names_no_path(self):
        self.repo.write("plan.md", plan_text([("AC-001", "規則")], rows=["| R-1 | AC-001 |", "| R-2 | 文書: 運用の手順 |"], requirements=("R-1", "R-2")))
        code, out = run("plan", str(self.root / "plan.md"))
        self.assertEqual(code, 1)
        self.assertIn("plan: 要求の表の R-2 の `文書:` の行に path が無い", out)

    def test_worktree_refuses_a_document_row_whose_document_the_implementation_did_not_write(self):
        self.repo.write("plan.md", self.DOCUMENT_PLAN)
        self.implement_in_the_working_tree()
        code, out = self.check(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("document: 要求の表の R-2 の文書 README.md が、作業ツリーの実装で変わっていない", out)

    def test_worktree_accepts_a_document_row_whose_document_the_implementation_wrote(self):
        self.repo.write("plan.md", self.DOCUMENT_PLAN)
        self.implement_in_the_working_tree()
        self.repo.write("README.md", "# 使い方\n")
        code, out = self.check(worktree=True)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.root / "README.md").read_text(), "# 使い方\n")

    def test_worktree_checks_the_document_row_of_a_plan_without_criteria(self):
        (self.root / "test/a.rule.test.js").unlink()
        (self.root / "test/a.keep.test.js").unlink()
        shutil.rmtree(self.root / "test/harness")
        (self.root / "test/golden/g.txt").unlink()
        self.repo.git("checkout", "--", "test")
        self.repo.write("plan.md", plan_text([], ids="なし", rows=["| R-1 | 文書: docs/runbook/ |"]))
        spec = json.dumps({"files": ["plan.md"], "tests": [], "worktree": True})
        self.repo.write("src/a.js", "export const f = () => 1;\n")
        code, out = run("check", str(self.root), stdin=spec)
        self.assertEqual(code, 1)
        self.assertIn("document: 要求の表の R-1 の文書 docs/runbook/ が、作業ツリーの実装で変わっていない", out)
        self.repo.write("docs/runbook/staging.md", "# secret を回す\n")
        code, out = run("check", str(self.root), stdin=spec)
        self.assertEqual(code, 0, out)
        self.assertIn("checked: AC なし", out)

    def test_check_refuses_a_test_that_stops_passing_without_the_document_change_of_the_spike(self):
        self.commit_changelog()
        self.repo.write("test/a.rule.test.js", self.CHANGELOG_TEST)
        patch = self.spike_patch_touching(self.write_code_and_next_release, "src/a.js", "CHANGELOG.md")
        code, out = self.check(spike=patch)
        self.assertEqual(code, 1)
        self.assertIn("document: AC-001 は、文書の変更 (CHANGELOG.md) を戻すと通らなくなる (fail)", out)
        self.assertEqual((self.root / "CHANGELOG.md").read_text(), self.RELEASED)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 0;\n")
        self.assertEqual(self.stash_list(), [])

    def test_check_refuses_a_test_that_reads_a_document_the_spike_creates(self):
        self.repo.write("test/a.rule.test.js", self.USAGE_TEST)
        patch = self.spike_patch_touching(lambda: (self.repo.write("src/a.js", "export const f = () => 1;\n"), self.repo.write("docs/usage.md", "## 1.1.0\n")), "src/a.js", "docs/usage.md")
        code, out = self.check(spike=patch)
        self.assertEqual(code, 1)
        self.assertIn("document: AC-001 は、文書の変更 (docs/usage.md) を戻すと通らなくなる (fail)", out)
        self.assertFalse((self.root / "docs/usage.md").exists())
        self.assertEqual(self.stash_list(), [])

    def test_check_refuses_only_the_document_reading_test_of_a_file_that_also_holds_a_behaviour_test(self):
        self.commit_changelog()
        self.repo.write("plan.md", plan_text([("AC-001", "規則"), ("AC-002", "非影響"), ("AC-003", "規則")]))
        self.repo.write("test/a.rule.test.js", RULE_TEST + "import { readFileSync } from 'node:fs';\ntest('the changelog names the release', () => assert.match(readFileSync('CHANGELOG.md', 'utf8'), /^## 1\\.1\\.0$/m));\n")
        patch = self.spike_patch_touching(self.write_code_and_next_release, "src/a.js", "CHANGELOG.md")
        code, out = self.check(spike=patch, tests=[*TESTS, ("AC-003", "test/a.rule.test.js", "the changelog names the release")])
        self.assertEqual(code, 1)
        self.assertIn("document: AC-003 は、文書の変更 (CHANGELOG.md) を戻すと通らなくなる (fail)", out)
        self.assertNotIn("document: AC-001", out)

    def test_check_accepts_behaviour_tests_of_a_spike_that_also_writes_a_document(self):
        self.commit_changelog()
        patch = self.spike_patch_touching(self.write_code_and_next_release, "src/a.js", "CHANGELOG.md")
        code, out = self.check(spike=patch)
        self.assertEqual(code, 0, out)
        self.assertIn("AC-001: rule spike=pass now=fail", out)
        self.assertEqual((self.root / "CHANGELOG.md").read_text(), self.RELEASED)

    def test_worktree_refuses_a_test_that_stops_passing_without_the_document_change_of_the_working_tree(self):
        self.commit_changelog()
        self.repo.write("test/a.rule.test.js", self.CHANGELOG_TEST)
        self.write_code_and_next_release()
        code, out = self.check(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("document: AC-001 は、文書の変更 (CHANGELOG.md) を戻すと通らなくなる (fail)", out)
        self.assertEqual((self.root / "CHANGELOG.md").read_text(), self.NEXT_RELEASE)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 1;\n")
        self.assertEqual(self.stash_list(), [])

    def test_worktree_refuses_a_test_that_reads_a_document_the_working_tree_creates(self):
        self.repo.write("test/a.rule.test.js", self.USAGE_TEST)
        self.implement_in_the_working_tree()
        self.repo.write("docs/usage.md", "## 1.1.0\n")
        code, out = self.check(worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("document: AC-001 は、文書の変更 (docs/usage.md) を戻すと通らなくなる (fail)", out)
        self.assertEqual((self.root / "docs/usage.md").read_text(), "## 1.1.0\n")
        self.assertEqual(self.stash_list(), [])

    def test_worktree_accepts_behaviour_tests_of_an_implementation_that_also_writes_a_document(self):
        self.commit_changelog()
        self.write_code_and_next_release()
        code, out = self.check(worktree=True)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.root / "CHANGELOG.md").read_text(), self.NEXT_RELEASE)
        self.assertEqual(self.stash_list(), [])

    def test_a_test_run_that_times_out_without_the_document_change_restores_the_document(self):
        self.commit_changelog()
        self.write_code_and_next_release()
        original = check_done.run_tests

        def raising_run_tests(cwd, command):
            if self.stash_list():
                raise subprocess.TimeoutExpired("node --test", 1800)
            return original(cwd, command)

        check_done.run_tests = raising_run_tests
        try:
            code, out = self.check(worktree=True)
        finally:
            check_done.run_tests = original
        self.assertEqual(code, 1)
        self.assertIn("command: 1800 秒で終わらなかった (node --test)", out)
        self.assertEqual((self.root / "CHANGELOG.md").read_text(), self.NEXT_RELEASE)
        self.assertEqual((self.root / "src/a.js").read_text(), "export const f = () => 1;\n")
        self.assertEqual(self.stash_list(), [])

    RULE_ID, KEEP_ID = (ac for ac, _, _ in TESTS)
    TEST_MAPPING = [{"ac": ac, "file": file, "name": name} for ac, file, name in TESTS]

    def check_again(self, **given):
        return run("check", str(self.root), stdin=json.dumps({"plan": "plan.md", **given}))

    def status_of(self, *paths):
        return subprocess.run(["git", "-C", str(self.root), "status", "--porcelain", "--", *paths], capture_output=True, text=True).stdout

    def test_check_given_only_the_plan_checks_again_with_the_input_of_the_previous_check(self):
        code, out = self.check(plan="plan.md")
        self.assertEqual(code, 0, out)
        code, out = self.check_again()
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.RULE_ID}: rule now=fail", out)
        self.assertIn(f"checked: {self.RULE_ID}, {self.KEEP_ID}\n", out)

    def test_check_after_a_refused_check_needs_only_the_plan_and_the_corrected_key(self):
        misnamed = [(self.RULE_ID, "test/a.rule.test.js", "f returns one"), TESTS[1]]
        code, out = self.check(tests=misnamed, plan="plan.md")
        self.assertEqual(code, 1)
        self.assertIn(f"missing: {self.RULE_ID}", out)
        code, out = self.check_again(tests=self.TEST_MAPPING)
        self.assertEqual(code, 0, out)
        self.assertIn(f"checked: {self.RULE_ID}, {self.KEEP_ID}\n", out)

    def test_check_takes_the_test_files_from_the_test_mapping(self):
        code, out = self.check(rule=[], keep=["test/golden/g.txt", "test/harness/app.js", "plan.md"])
        self.assertEqual(code, 0, out)
        self.assertIn(f"checked: {self.RULE_ID}, {self.KEEP_ID}\n", out)

    def test_check_without_the_plan_key_uses_nothing_from_the_previous_check(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        code, out = run("check", str(self.root), stdin=json.dumps({"files": ["plan.md"]}))
        self.assertEqual(code, 1)
        self.assertIn("tests: AC とテストの対応が無い", out)

    def intent_to_add(self, path):
        self.write_implementation_in_tree()
        self.repo.git("add", "-N", path)

    def test_check_passes_with_an_intent_to_add_file_in_the_working_tree(self):
        self.intent_to_add("test/a.rule.test.js")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertNotIn("git:", out)
        self.assertIn(f"{self.RULE_ID}: rule now=fail", out)

    def test_check_leaves_an_intent_to_add_file_intent_to_add(self):
        self.intent_to_add("test/a.rule.test.js")
        self.check()
        self.assertEqual(self.status_of("test/a.rule.test.js"), " A test/a.rule.test.js\n")

    def stage_the_rule_test_and_the_implementation(self):
        self.write_implementation_in_tree()
        self.repo.git("add", "src/a.js", "src/one.js", "test/a.rule.test.js")

    def test_check_passes_with_staged_changes_both_in_and_outside_the_given_files(self):
        self.stage_the_rule_test_and_the_implementation()
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertEqual((self.root / "src/one.js").read_text(), "export const one = 1;\n")
        self.assertEqual(self.stash_list(), [])

    def test_check_leaves_staged_changes_staged(self):
        self.stage_the_rule_test_and_the_implementation()
        self.check()
        self.assertEqual(self.status_of("src", "test/a.rule.test.js"), "M  src/a.js\nA  src/one.js\nA  test/a.rule.test.js\n")

    def test_check_names_a_given_file_outside_the_repo_without_a_git_error(self):
        outside = Path(self.tmp.name) / "outside.md"
        outside.write_text("outside\n", encoding="utf-8")
        code, out = self.check(keep=[*KEEP_FILES, str(outside)])
        self.assertEqual(code, 1)
        self.assertIn(str(outside), out)
        self.assertNotIn("outside repository", out)

    def test_check_after_a_commit_uses_nothing_from_the_previous_check(self):
        code, out = self.check(plan="plan.md")
        self.assertEqual(code, 0, out)
        self.repo.write("README.md", "unrelated\n")
        self.repo.commit("unrelated", "README.md")
        code, out = self.check_again()
        self.assertEqual(code, 1)
        self.assertIn("tests: AC とテストの対応が無い", out)

    def test_check_of_a_plan_that_lost_its_criteria_is_not_refused_for_an_inherited_guard_command(self):
        code, out = self.check(plan="plan.md", guard_command=SUITE_COMMAND)
        self.assertEqual(code, 0, out)
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN)
        code, out = self.check_again(files=[], tests=[])
        self.assertEqual(code, 0, out)
        self.assertIn("checked: AC なし", out)

    def test_check_given_only_the_plan_after_a_spike_check_runs_without_the_trial_implementation(self):
        code, out = self.check(plan="plan.md", spike=self.spike_patch())
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.RULE_ID}: rule spike=pass now=fail", out)
        code, out = self.check_again()
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.RULE_ID}: rule now=fail", out)
        self.assertNotIn("spike=", out)

    def test_check_given_an_empty_value_for_a_key_does_not_inherit_that_key(self):
        self.commit_old_test()
        self.repo.write("test/old.test.js", self.OLD_TEST.replace("existing, true", "existing, !false") + self.APPENDED_RULE)
        code, out = self.check_old_test(plan="plan.md", rewrites=[{"file": "test/old.test.js", "reason": "R-1 が古い期待を変える"}])
        self.assertEqual(code, 0, out)
        code, out = self.check_again(rewrites=[])
        self.assertEqual(code, 1)
        self.assertIn("existing: test/old.test.js の既存の行を 1 行、変えるか消している", out)

    def test_check_with_a_spike_asks_for_the_deviation_declaration_every_time(self):
        patch = self.spike_patch()
        code, out = self.check(plan="plan.md", spike=patch)
        self.assertEqual(code, 0, out)
        code, out = self.check_again(spike=patch)
        self.assertEqual(code, 1)
        self.assertIn("deviations: 試作が計画の決定と違う形を取ったかを申告する", out)

    def test_check_refused_for_an_inherited_key_says_which_keys_it_inherited(self):
        code, out = self.check(plan="plan.md", rule=["test/absent.test.js"])
        self.assertEqual(code, 1)
        code, out = self.check_again(tests=self.TEST_MAPPING)
        self.assertEqual(code, 1)
        self.assertIn("files: test/absent.test.js が無い", out)
        self.assertIn("inherited: 上の理由が前の check から引き継いだ鍵 (files, test_command) にあるなら", out)

    def test_check_refuses_a_test_mapping_without_a_file(self):
        mapping = [{"ac": self.RULE_ID, "name": "f returns 1"}, self.TEST_MAPPING[1]]
        code, out = run("check", str(self.root), stdin=json.dumps({"test_command": REPORT_COMMAND, "files": KEEP_FILES, "tests": mapping}))
        self.assertEqual(code, 1)
        self.assertIn(f"tests: {self.RULE_ID} の対応にテストのファイルが無い", out)

    def test_check_leaves_a_force_added_intent_to_add_file_that_git_ignores_intent_to_add(self):
        self.repo.write(".gitignore", "src/one.js\n")
        self.repo.commit("ignore", ".gitignore")
        self.write_implementation_in_tree()
        self.repo.git("add", "-N", "-f", "src/one.js")
        self.check()
        self.assertEqual(self.status_of("src/one.js"), " A src/one.js\n")
        self.assertEqual((self.root / "src/a.js").read_text(), "import { one } from './one.js';\nexport const f = () => one;\n")
        self.assertEqual(self.stash_list(), [])

    def test_worktree_does_not_count_the_plan_as_the_document_it_asks_for(self):
        for path in ("test/a.rule.test.js", "test/a.keep.test.js", "test/golden/g.txt", "plan.md"):
            (self.root / path).unlink()
        shutil.rmtree(self.root / "test/harness")
        self.repo.git("checkout", "--", "test")
        self.repo.write("docs/runbook/plan.md", plan_text([], ids="なし", rows=["| R-1 | 文書: docs/runbook/ |"]))
        self.repo.write("src/a.js", "export const f = () => 1;\n")
        code, out = run("check", str(self.root), stdin=json.dumps({"plan": "docs/runbook/plan.md", "tests": [], "worktree": True}))
        self.assertEqual(code, 1)
        self.assertIn("document: 要求の表の R-1 の文書 docs/runbook/ が、作業ツリーの実装で変わっていない", out)

    def test_report_after_a_check_refused_for_its_shape_finds_no_checked_plan(self):
        code, out = self.check(command="node --test", plan="plan.md")
        self.assertEqual(code, 1)
        code, out = run("report", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("report: `check` が通った計画の記録が無い", out)

    def test_check_names_a_given_file_that_leaves_the_repo_through_a_parent_directory(self):
        code, out = self.check(keep=[*KEEP_FILES, "../outside.md"])
        self.assertEqual(code, 1)
        self.assertIn("files: ../outside.md", out)
        self.assertNotIn("git:", out)

    def test_check_given_only_the_plan_after_a_working_tree_check_runs_as_a_check_before_the_implementation(self):
        self.write_implementation_in_tree()
        code, out = self.check(plan="plan.md", worktree=True)
        self.assertEqual(code, 0, out)
        self.assertIn("worktree=pass", out)
        code, out = self.check_again()
        self.assertEqual(code, 0, out)
        self.assertNotIn("worktree=", out)

    def test_check_remembers_an_input_that_was_refused_for_its_shape(self):
        code, out = self.check(command="node --test", plan="plan.md")
        self.assertEqual(code, 1)
        self.assertIn("command: test_command", out)
        code, out = self.check_again(test_command=REPORT_COMMAND)
        self.assertEqual(code, 0, out)
        self.assertIn(f"checked: {self.RULE_ID}, {self.KEEP_ID}\n", out)

    def test_check_shows_the_commands_it_inherited(self):
        code, out = self.check(plan="plan.md")
        self.assertEqual(code, 0, out)
        code, out = self.check_again()
        self.assertIn(f"inherited test_command: {REPORT_COMMAND}\n", out)

    def test_check_in_another_working_tree_of_the_repo_uses_nothing_from_the_previous_check(self):
        code, out = self.check(plan="plan.md")
        self.assertEqual(code, 0, out)
        other = Path(self.tmp.name) / "other"
        self.repo.git("worktree", "add", "-q", "--detach", str(other), "HEAD")
        code, out = run("check", str(other), stdin=json.dumps({"plan": str(self.root / "plan.md")}))
        self.assertEqual(code, 1)
        self.assertNotIn("inherited", out)
        self.assertIn("tests: AC とテストの対応が無い", out)

    def test_check_accepts_a_committed_plan_without_criteria_that_is_named_only_by_the_plan_key(self):
        self.repo.write("plan.md", self.NO_CRITERIA_PLAN)
        self.repo.commit("plan", "plan.md")
        code, out = self.check_again(files=[], tests=[])
        self.assertEqual(code, 0, out)
        self.assertIn("checked: AC なし", out)

    def test_worktree_does_not_count_a_plan_named_only_by_the_plan_key_as_the_implementation(self):
        code, out = self.check(rule=[], keep=["test/golden/g.txt", "test/harness/app.js"], plan="plan.md", worktree=True)
        self.assertEqual(code, 1)
        self.assertIn("worktree: 渡したファイルの外に変更が無い", out)

    def test_check_passes_with_an_intent_to_add_file_outside_the_given_files(self):
        self.intent_to_add("src/one.js")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.status_of("src/one.js"), " A src/one.js\n")
        self.assertEqual((self.root / "src/one.js").read_text(), "export const one = 1;\n")

    def test_check_leaves_the_staged_content_of_files_with_carriage_returns_and_other_encodings(self):
        self.write_implementation_in_tree()
        staged = {"src/crlf.js": b"export const two = 2;\r\n", "src/latin1.txt": b"caf\xe9\n"}
        for path, content in staged.items():
            (self.root / path).write_bytes(content)
        self.repo.git("add", "src/a.js", "test/a.rule.test.js", *staged)
        code, out = self.check()
        self.assertEqual(code, 0, out)
        for path, content in staged.items():
            self.assertEqual(subprocess.run(["git", "-C", str(self.root), "show", f":{path}"], capture_output=True).stdout, content)
            self.assertEqual((self.root / path).read_bytes(), content)
        self.assertEqual(self.stash_list(), [])

    def test_spike_close_refused_for_one_file_copies_no_other_file_back(self):
        work = self.open_spike_with_the_implementation()
        (work / "test/harness/app.js").write_text(HARNESS + "export const extra = 1;\n")
        (work / "test/a.rule.test.js").write_text(self.NUMBER_TEST)
        self.repo.write("test/a.rule.test.js", self.FINITE_TEST)
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 1)
        self.assertIn("spike: 複製の test/a.rule.test.js が repo と食い違う", out)
        self.assertEqual((self.root / "test/harness/app.js").read_text(), HARNESS)
        self.repo.git("worktree", "remove", "--force", str(work))

    def test_spike_close_does_not_copy_a_symlink_made_in_the_worktree_back_to_the_repo(self):
        work = self.open_spike_with_the_implementation()
        elsewhere = Path(self.tmp.name) / "elsewhere.js"
        elsewhere.write_text("elsewhere\n")
        (work / "test/a.rule.test.js").unlink()
        (work / "test/a.rule.test.js").symlink_to(elsewhere)
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 1)
        self.assertIn("symlink", out)
        self.assertEqual((self.root / "test/a.rule.test.js").read_text(), RULE_TEST)
        self.repo.git("worktree", "remove", "--force", str(work))

    def test_spike_open_refuses_a_file_that_leaves_the_repo_through_a_parent_directory(self):
        (Path(self.tmp.name) / "outside.js").write_text("outside\n")
        code, out = run("spike-open", str(self.root), "../outside.js")
        self.assertEqual(code, 1)
        self.assertIn("spike: ../outside.js は repo からの相対 path でない", out)

    def test_spike_close_accepts_a_file_edited_only_in_the_repo_and_leaves_the_repo_file(self):
        work = self.open_spike_with_the_implementation()
        self.repo.write("test/a.rule.test.js", self.FINITE_TEST)
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 0, out)
        self.assertNotIn("synced:", out)
        self.assertEqual((self.root / "test/a.rule.test.js").read_text(), self.FINITE_TEST)

    def test_spike_close_refuses_a_worktree_whose_record_lists_the_copied_files_without_their_content(self):
        work = self.open_spike_with_the_implementation()
        record = check_done.spike_record(work)
        known = json.loads(record.read_text(encoding="utf-8"))
        record.write_text(json.dumps({**known, "copied": list(known["copied"])}), encoding="utf-8")
        code, out = run("spike-close", str(self.root), str(work))
        self.assertEqual(code, 1)
        self.assertIn("`spike-open` が作った複製でない", out)
        self.repo.git("worktree", "remove", "--force", str(work))


RSPEC_HARNESS = "require_relative '../../../lib/a'\n"
RSPEC_RULE = "require 'rspec'\nrequire_relative 'harness/app'\nRSpec.describe 'f' do\n  it 'returns 1' do\n    expect(F.call).to eq(1)\n  end\nend\n"
RSPEC_KEEP = "require 'rspec'\nrequire_relative 'harness/app'\nRSpec.describe 'g' do\n  it 'keeps its text' do\n    expect(G.call).to eq('kept')\n  end\nend\n"


class ReportTest(unittest.TestCase):


    def mapped(self, report, file, name):
        test = {"ac": "AC-001", "file": file, "name": name}
        return check_done.states_by_ac(check_done.parse_report(report), [test])

    def test_rspec_json_matches_file_and_full_description(self):
        report = '{"examples": [{"file_path": "./spec/acceptance/a_rule_spec.rb", "full_description": "f returns 1", "description": "returns 1", "status": "failed"}, {"file_path": "./spec/old_spec.rb", "full_description": "f returns 1", "status": "passed"}]}'
        self.assertEqual(self.mapped(report, "spec/acceptance/a_rule_spec.rb", "returns 1"), {"AC-001": ["fail"]})

    def test_rspec_junit_formatter_matches_dotted_classname(self):
        report = '<testsuite><testcase classname="spec.acceptance.a_rule_spec" name="f returns 1"><failure message="x"/></testcase></testsuite>'
        self.assertEqual(self.mapped(report, "spec/acceptance/a_rule_spec.rb", "returns 1"), {"AC-001": ["fail"]})

    def test_bun_junit_matches_relative_file_and_test_name(self):
        report = '<testsuites><testcase name="空のまま送ると誤りを示す" classname="送らせて誤りを示す" file="acceptance/a.test.ts"/></testsuites>'
        self.assertEqual(self.mapped(report, "acceptance/a.test.ts", "空のまま送ると誤りを示す"), {"AC-001": ["pass"]})

    def test_vitest_junit_matches_file_classname_and_describe_path(self):
        report = '<testsuites><testcase classname="web/acceptance/a.test.ts" name="送らせて誤りを示す &gt; 空のまま送ると誤りを示す"/></testsuites>'
        self.assertEqual(self.mapped(report, "web/acceptance/a.test.ts", "空のまま送ると誤りを示す"), {"AC-001": ["pass"]})

    def test_playwright_junit_matches_classname_relative_to_test_dir(self):
        report = '<testsuites><testcase name="送らせて誤りを示す › 空のまま送ると誤りを示す" classname="x.browser.ts"><failure/></testcase></testsuites>'
        self.assertEqual(self.mapped(report, "acceptance-browser/x.browser.ts", "空のまま送ると誤りを示す"), {"AC-001": ["fail"]})

    def test_node_junit_matches_absolute_file(self):
        report = '<testsuites><testcase name="f returns 1" classname="test" file="/tmp/x/repo/test/a.rule.test.js"><failure/></testcase></testsuites>'
        self.assertEqual(self.mapped(report, "test/a.rule.test.js", "f returns 1"), {"AC-001": ["fail"]})

    def test_a_test_reported_with_its_file_is_at_that_path(self):
        relative = check_done.parse_report('<testsuites><testcase name="extra" classname="suite" file="test/a.extra.test.js"/></testsuites>')[0]
        absolute = check_done.parse_report('<testsuites><testcase name="extra" classname="test" file="/repo/test/a.extra.test.js"/></testsuites>')[0]
        self.assertTrue(check_done.at_path(relative, ["test/a.extra.test.js"]))
        self.assertTrue(check_done.at_path(absolute, ["test/a.extra.test.js"]))

    def test_a_suite_named_like_a_new_helper_is_not_at_the_path_of_the_helper(self):
        entry = check_done.parse_report('<testsuites><testcase name="starts" classname="app" file="test/old.test.js"/></testsuites>')[0]
        self.assertTrue(check_done.in_files(entry, ["test/harness/app.js"]))
        self.assertFalse(check_done.at_path(entry, ["test/harness/app.js"]))


    def test_unmatched_test_is_missing(self):
        report = '<testsuites><testcase name="other" file="test/a.rule.test.js"/></testsuites>'
        self.assertEqual(self.mapped(report, "test/a.rule.test.js", "f returns 1"), {"AC-001": ["missing"]})

    @unittest.skipUnless(shutil.which("rspec"), "rspec is not installed")
    def test_check_with_rspec(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = Repo(root)
            repo.write("lib/a.rb", "F = -> { 0 }\nG = -> { 'kept' }\n")
            repo.write("spec/acceptance/harness/existing.rb", "")
            repo.commit("lib")
            repo.write("spec/acceptance/harness/app.rb", RSPEC_HARNESS)
            repo.write("spec/acceptance/a_rule_spec.rb", RSPEC_RULE)
            repo.write("spec/acceptance/a_keep_spec.rb", RSPEC_KEEP)
            repo.write("plan.md", PLAN)
            command = "rspec spec/acceptance/a_rule_spec.rb spec/acceptance/a_keep_spec.rb --format json --out {report}"
            tests = [("AC-001", "spec/acceptance/a_rule_spec.rb", "returns 1"), ("AC-002", "spec/acceptance/a_keep_spec.rb", "keeps its text")]
            code, out = run("check", str(root), stdin=check_spec(command, ["spec/acceptance/a_rule_spec.rb"], ["spec/acceptance/a_keep_spec.rb", "spec/acceptance/harness/app.rb", "plan.md"], tests))
            self.assertEqual(code, 0, out)
            self.assertIn("AC-001: rule now=fail", out)
            self.assertIn("AC-002: non-impact now=pass", out)


if __name__ == "__main__":
    unittest.main()
