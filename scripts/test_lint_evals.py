import tempfile
import unittest
from pathlib import Path

from scripts.lint_evals import (
    git_init_errors,
    machine_path_errors,
    npm_install_errors,
    repository_errors,
)

NEGATIVE_GRADER = "---\ntype: tool_used\ntool: Skill\ninput_match: sample\nmin: 0\nmax: 0\narm: both\n---\n"
FIRED_GRADER = "---\ntype: tool_used\ntool: Skill\ninput_match: sample\nmin: 1\n---\n"
OUTCOME_GRADER = "---\ntype: llm\nfocus: last_message\n---\ncriterion\n"


class LintEvalsTest(unittest.TestCase):
    def write_case(self, root, case, prompt="do the task\n", graders=None, files=None):
        case_dir = root / "plugins" / "sample" / "evals" / case
        (case_dir / "graders").mkdir(parents=True)
        (case_dir / "prompt.md").write_text(prompt, encoding="utf-8")
        for name, text in (graders or {"outcome": OUTCOME_GRADER, "not-fired": NEGATIVE_GRADER}).items():
            (case_dir / "graders" / f"{name}.md").write_text(text, encoding="utf-8")
        for name, text in (files or {}).items():
            (case_dir / name).write_text(text, encoding="utf-8")

    def errors_for(self, **case):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_case(root, "01-a", **case)
            return repository_errors(root)

    def test_suite_with_a_negative_case_and_outcome_graders_passes(self):
        self.assertEqual([], self.errors_for())

    def test_bare_git_init_fails_because_the_sandbox_denies_writes_to_git_hooks(self):
        self.assertTrue(git_init_errors("git init -q -b main ."))
        self.assertEqual([], git_init_errors("git init -q --template= --separate-git-dir=../repo.gitdir -b main ."))

    def test_bare_remote_needs_only_the_empty_template(self):
        self.assertEqual([], git_init_errors("git init -q --bare --template= ../remote.git"))

    def test_home_and_absolute_machine_paths_fail_because_the_sandbox_home_is_sealed(self):
        for path in ("cat ~/.zshrc", "cd /Users/me/repo", "ls $HOME/x", "cp a /tmp/b"):
            self.assertTrue(machine_path_errors(path), path)
        self.assertEqual([], machine_path_errors("GET /api/users and https://example.com/tmp/x"))

    def test_scaffold_npm_install_needs_dev_dependencies_because_scaffold_runs_with_node_env_production(self):
        self.assertIn("'npm install --no-audit' needs --include=dev", npm_install_errors("npm install --no-audit"))

    def test_scaffold_npm_install_needs_system_ca_because_scaffold_drops_node_extra_ca_certs(self):
        errors = npm_install_errors("npm install --include=dev")
        self.assertEqual(["'npm install --include=dev' needs NODE_OPTIONS=--use-system-ca"], errors)
        self.assertEqual([], npm_install_errors("NODE_OPTIONS=--use-system-ca npm install --include=dev"))

    def test_scaffold_script_named_by_case_yaml_is_linted(self):
        errors = self.errors_for(files={"case.yaml": "context:\n  scaffold_script: fixture.sh\n", "fixture.sh": "npm ci\n"})
        self.assertTrue(any("fixture.sh" in error and "--include=dev" in error for error in errors))

    def test_case_measured_only_by_tool_used_fails(self):
        errors = self.errors_for(graders={"fired": FIRED_GRADER, "not-fired": NEGATIVE_GRADER})
        self.assertTrue(any("every grader is tool_used" in error for error in errors))

    def test_suite_without_a_case_where_the_skill_must_not_fire_fails(self):
        errors = self.errors_for(graders={"outcome": OUTCOME_GRADER, "fired": FIRED_GRADER})
        self.assertTrue(any("no negative case" in error for error in errors))

    def test_chain_suite_needs_no_negative_case(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case_dir = root / "evals-chain" / "chain-a"
            (case_dir / "graders").mkdir(parents=True)
            (case_dir / "prompt.md").write_text("task\n", encoding="utf-8")
            (case_dir / "graders" / "done.md").write_text(OUTCOME_GRADER, encoding="utf-8")
            self.assertEqual([], repository_errors(root))

    def test_this_repository_passes(self):
        self.assertEqual([], repository_errors(Path(__file__).resolve().parent.parent))


if __name__ == "__main__":
    unittest.main()
