from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class MovieCloudAccountSwitchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = (ROOT / "app.js").read_text(encoding="utf-8")
        cls.sync = cls.js.split("const scheduleMovieCloudSync = () => {", 1)[1].split(
            "const loadMovieProjectsFromCloud = async () => {", 1
        )[0]
        cls.load = cls.js.split("const loadMovieProjectsFromCloud = async () => {", 1)[1].split(
            "const movieRead = () => {", 1
        )[0]

    def test_sync_stops_after_delete_finishes_for_previous_account(self):
        delete = self.sync.split("const { error: deleteError }", 1)[1].split(
            "const localProjects", 1
        )[0]
        self.assertIn('eq("owner_id", userId)', delete)
        self.assertIn("if (authSession?.user?.id !== userId) return;", delete)

    def test_sync_does_not_update_new_account_feedback(self):
        self.assertIn('if (authSession?.user?.id !== userId) return;\n        const feedback = $("#movieFeedback");', self.sync)

    def test_load_stops_before_clearing_new_account_tombstones(self):
        deletion = self.load.split("const { error: deleteError }", 1)[1].split(
            "writeMovieTombstones([])", 1
        )[0]
        self.assertIn("if (authSession?.user?.id !== userId) return;", deletion)

    def test_load_does_not_update_new_account_feedback(self):
        self.assertIn('if (authSession?.user?.id !== userId) return;\n      const feedback = $("#movieFeedback");', self.load)


if __name__ == "__main__":
    unittest.main()
