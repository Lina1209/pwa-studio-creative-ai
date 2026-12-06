from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class MovieCloudAccountSwitchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        start = source.index("const scheduleMovieCloudSync = () => {")
        end = source.index("const movieRead = () => {", start)
        cls.sync = source[start:end]
        start = source.index("const loadMovieProjectsFromCloud = async () => {")
        end = source.index("const movieRead = () => {", start)
        cls.load = source[start:end]

    def test_sync_rechecks_identity_after_delete_before_reading_local_projects(self):
        delete = self.sync.index("if (deleteError) throw deleteError;")
        guard = self.sync.index("if (authSession?.user?.id !== userId) return;", delete)
        local_read = self.sync.index("const localProjects = movieRead()", delete)
        self.assertLess(delete, guard)
        self.assertLess(guard, local_read)

    def test_sync_uses_captured_owner_and_ignores_stale_feedback(self):
        self.assertIn('.eq("owner_id", userId)', self.sync)
        self.assertIn("if (authSession?.user?.id !== userId) return;\n        const feedback", self.sync)
        self.assertIn("if (authSession?.user?.id !== userId) return;\n        console.error(\"Movie cloud sync failed:", self.sync)

    def test_cloud_load_rechecks_identity_after_delete_before_local_merge(self):
        delete = self.load.index("if (deleteError) throw deleteError;")
        guard = self.load.index("if (authSession?.user?.id !== userId) return;", delete)
        merge = self.load.index("const deletedSet", delete)
        self.assertLess(delete, guard)
        self.assertLess(guard, merge)

    def test_stale_cloud_load_errors_do_not_update_new_account_ui(self):
        self.assertIn("if (authSession?.user?.id !== userId) return;\n      console.error(\"Movie cloud load failed:", self.load)


if __name__ == "__main__":
    unittest.main()
