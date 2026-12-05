import unittest

from scripts.check_pr_title import title_errors


class CheckPrTitleTest(unittest.TestCase):
    def test_bump_title_names_the_new_top_level_version(self):
        self.assertEqual([], title_errors("chore: define-done を直す (v24.1.0)", "24.0.0", "24.1.0"))

    def test_bump_title_with_a_stale_version_fails_because_release_notes_key_on_it(self):
        self.assertEqual(1, len(title_errors("chore: define-done を直す (v24.0.0)", "24.0.0", "24.1.0")))

    def test_bump_title_without_chore_prefix_fails(self):
        self.assertEqual(1, len(title_errors("feat: x (v24.1.0)", "24.0.0", "24.1.0")))

    def test_title_is_free_without_a_bump(self):
        self.assertEqual([], title_errors("docs: typo", "24.0.0", "24.0.0"))


if __name__ == "__main__":
    unittest.main()
