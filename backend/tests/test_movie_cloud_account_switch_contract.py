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

    def test_sync_pins_delete_and_tombstone_queue_to_originating_user(self):
        delete = self.sync.split("const { error: deleteError }", 1)[1].split(
            "const localProjects", 1
        )[0]
        self.assertIn('eq("owner_id", userId)', delete)
        self.assertIn("readMovieTombstones(userId)", self.sync)
        self.assertIn("writeMovieTombstones(", delete)
        self.assertIn("), userId);", delete)
        self.assertIn("if (!requestIsCurrent()) return;", delete)

    def test_sync_checks_auth_generation_before_local_reads_and_feedback(self):
        self.assertIn("const requestVersion = authContextVersion;", self.sync)
        self.assertIn("authContextVersion === requestVersion", self.sync)
        self.assertIn("if (!requestIsCurrent()) return;\n        const localProjects", self.sync)
        self.assertIn('if (!requestIsCurrent()) return;\n        const feedback = $("#movieFeedback");', self.sync)
        self.assertIn('if (!requestIsCurrent()) return;\n        const feedback = $("#movieFeedback");', self.sync)
        self.assertIn("if (!requestIsCurrent()) return;\n        const feedback = $(\"#movieFeedback\");", self.sync)

    def test_cloud_load_does_not_clear_new_users_deletion_queue(self):
        deletion = self.load.split("const { error: deleteError }", 1)[1].split(
            "writeMovieTombstones([], userId)", 1
        )[0]
        self.assertIn("if (!requestIsCurrent()) return;", deletion)
        self.assertIn("writeMovieTombstones([], userId)", self.load)
        self.assertIn("readMovieTombstones(userId)", self.load)

    def test_stale_load_errors_do_not_overwrite_current_users_feedback(self):
        self.assertIn("const requestVersion = authContextVersion;", self.load)
        self.assertIn("authContextVersion === requestVersion", self.load)
        self.assertIn('if (!requestIsCurrent()) return;\n      const feedback = $("#movieFeedback");', self.load)

    def test_tombstone_helpers_accept_explicit_account_identity(self):
        self.assertIn("const movieDeletedKey = (ownerId = authSession?.user?.id)", self.js)
        self.assertIn("const readMovieTombstones = (ownerId = authSession?.user?.id)", self.js)
        self.assertIn("const writeMovieTombstones = (ids, ownerId = authSession?.user?.id)", self.js)


if __name__ == "__main__":
    unittest.main()
