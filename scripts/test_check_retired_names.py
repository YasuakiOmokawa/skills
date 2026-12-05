import unittest

from scripts.check_retired_names import mention_errors, retired_names

LOG = "\n".join([
    "D\tplugins/create-pr/.claude-plugin/plugin.json",
    "R089\tplugins/review-design/.claude-plugin/plugin.json\tplugins/ground-design/.claude-plugin/plugin.json",
    "D\tplugins/ground-design/.claude-plugin/plugin.json",
    "D\tplugins/revived/.claude-plugin/plugin.json",
])


class CheckRetiredNamesTest(unittest.TestCase):
    def test_deleted_and_renamed_away_plugins_are_retired_unless_live_again(self):
        self.assertEqual({"create-pr", "review-design", "ground-design"}, retired_names(LOG, {"revived"}))

    def test_slash_invocation_of_a_retired_plugin_in_reader_facing_text_fails(self):
        errors = mention_errors({"create-pr"}, {"README.md": "後続は /create-pr で出す"})
        self.assertEqual(["README.md: mentions retired plugin 'create-pr'"], errors)

    def test_longer_live_name_containing_a_retired_name_passes(self):
        self.assertEqual([], mention_errors({"create-pr"}, {"README.md": "`create-pr-body` と create_pr"}))


if __name__ == "__main__":
    unittest.main()
