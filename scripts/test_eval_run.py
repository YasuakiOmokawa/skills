import tempfile
import unittest
from pathlib import Path

from scripts.eval.run import commands, needs_scaffold


class EvalRunTest(unittest.TestCase):
    def test_every_run_grants_write_edit_bash_because_skills_declare_no_allowed_tools(self):
        [run] = commands(Path("p"), [], [], False)
        self.assertEqual(["--allow-tools", "Write,Edit,Bash"], run[run.index("--allow-tools"):run.index("--allow-tools") + 2])
        self.assertEqual(["--judge-model", "sonnet"], run[run.index("--judge-model"):run.index("--judge-model") + 2])

    def test_suite_with_a_scaffold_script_needs_scaffold_and_trust_plugin_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "evals" / "01-a").mkdir(parents=True)
            self.assertFalse(needs_scaffold(root))
            (root / "evals" / "01-a" / "case.yaml").write_text("context:\n  scaffold_script: fixture.sh\n", encoding="utf-8")
            self.assertTrue(needs_scaffold(root))
        [run] = commands(Path("p"), [], [], True)
        self.assertIn("--scaffold", run)
        self.assertIn("--trust-plugin", run)

    def test_each_case_is_a_separate_run_because_the_runner_keeps_only_the_last_case_flag(self):
        runs = commands(Path("p"), ["01-a", "02-b"], ["--runs", "3", "--json", "/out/r.json"], False)
        self.assertEqual(2, len(runs))
        self.assertEqual([["01-a"], ["02-b"]], [[run[run.index("--case") + 1]] for run in runs])
        self.assertEqual(["/out/r-01-a.json", "/out/r-02-b.json"], [run[run.index("--json") + 1] for run in runs])


if __name__ == "__main__":
    unittest.main()
