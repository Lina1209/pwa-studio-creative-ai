"""Regression contracts for Mini Cinema project history and owner-scoped cloud reads."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "app.js").read_text(encoding="utf-8")


class MovieHistoryDeepSnapshotTests(unittest.TestCase):
    def test_movie_history_snapshot_is_detached_from_nested_project_data(self):
        start = SOURCE.index("const movieSnapshot = project =>")
        end = SOURCE.index("const addMovieVersion", start)
        snapshot = SOURCE[start:end]
        self.assertIn("JSON.parse(JSON.stringify(project))", snapshot)
        self.assertIn("delete copy.versions", snapshot)
        self.assertNotIn("const copy={...project}", snapshot)

    def test_cloud_movie_list_is_explicitly_scoped_to_the_captured_owner(self):
        start = SOURCE.index("const loadMovieProjectsFromCloud = async () =>")
        end = SOURCE.index("const movieRead = () =>", start)
        loader = SOURCE[start:end]
        project_filter = loader.index('.eq("project_type", "movie")')
        owner_filter = loader.index('.eq("owner_id", userId)')
        order = loader.index('.order("updated_at", { ascending: false })')
        self.assertLess(project_filter, owner_filter)
        self.assertLess(owner_filter, order)

    def test_restore_rejects_invalid_snapshot_and_preserves_live_identity_and_history(self):
        start = SOURCE.index('const restore=makeAction("Восстановить эту версию"')
        end = SOURCE.index('restore.classList.add("movie-history-restore")', start)
        restore = SOURCE[start:end]
        self.assertIn('!restored || typeof restored!=="object" || Array.isArray(restored)', restore)
        self.assertIn("id:live.id", restore)
        self.assertIn("versions:keepVersions", restore)
        self.assertIn("updatedAt:new Date().toISOString()", restore)

    def test_restore_reopens_the_workbench_stage_that_was_visible(self):
        start = SOURCE.index('const restore=makeAction("Восстановить эту версию"')
        end = SOURCE.index('restore.classList.add("movie-history-restore")', start)
        restore = SOURCE[start:end]
        self.assertIn('workflowPanel?.getAttribute("data-active-stage")', restore)
        self.assertIn("openMovieDetailsStage(live.id)", restore)
        self.assertIn("openMovieOverview(live.id)", restore)
        self.assertIn("openMovieStage(live.id,stageIndex)", restore)


if __name__ == "__main__":
    unittest.main()
