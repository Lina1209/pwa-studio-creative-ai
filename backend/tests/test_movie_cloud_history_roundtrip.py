from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class MovieCloudHistoryRoundTripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "app.js").read_text(encoding="utf-8")

    def test_cloud_serializer_persists_full_project_snapshot_in_settings(self):
        start = self.source.index("const movieToCloudRow =")
        end = self.source.index("const movieFromCloudRow =", start)
        serializer = self.source[start:end]
        self.assertIn("const snapshot = { ...project, cloudSchemaVersion: 1 }", serializer)
        self.assertIn("settings: snapshot", serializer)
        # Nested scenes, cast IDs, production cards and version history travel together.

    def test_cloud_hydrator_preserves_nested_project_fields_and_versions(self):
        start = self.source.index("const movieFromCloudRow =")
        end = self.source.index("const scheduleMovieCloudSync =", start)
        hydrator = self.source[start:end]
        self.assertIn("...saved", hydrator)
        self.assertIn("versions: Array.isArray(saved.versions) ? saved.versions : []", hydrator)
        self.assertIn("story: saved.story || saved.idea || row.description || \"\"", hydrator)

    def test_cloud_load_merges_by_project_id_and_persists_restored_history(self):
        start = self.source.index("const loadMovieProjectsFromCloud =")
        end = self.source.index("const movieRead =", start)
        loader = self.source[start:end]
        self.assertIn('.eq("owner_id", userId)', loader)
        self.assertIn("const cloudProject = movieFromCloudRow(row)", loader)
        self.assertIn("merged.set(cloudProject.id, cloudProject)", loader)
        self.assertIn("movieWrite(projects)", loader)
        self.assertIn("scheduleMovieCloudSync()", loader)

    def test_history_restore_writes_project_through_cloud_sync_path(self):
        start = self.source.index('const version=makeAction("↶ История версий')
        end = self.source.index('const remove=makeAction("🗑 Удалить"', start)
        restore = self.source[start:end]
        self.assertIn("const restoredProject={...restored,id:live.id,versions:keepVersions", restore)
        self.assertIn("if(movieWrite(latest))", restore)
        self.assertIn("activeMovieId=live.id; editingMovieId=live.id", restore)


if __name__ == "__main__":
    unittest.main()
