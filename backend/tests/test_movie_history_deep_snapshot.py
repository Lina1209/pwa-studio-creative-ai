from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class MovieHistoryDeepSnapshotTests(unittest.TestCase):
    def test_movie_snapshot_deep_clones_nested_project_data(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        start = source.index("const movieSnapshot = project =>")
        end = source.index("const addMovieVersion", start)
        snapshot = source[start:end]
        self.assertIn("JSON.parse(JSON.stringify(project))", snapshot)
        self.assertNotIn("const copy={...project}", snapshot)

    def test_snapshot_excludes_nested_version_history_but_keeps_project_fields(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        start = source.index("const movieSnapshot = project =>")
        end = source.index("const addMovieVersion", start)
        snapshot = source[start:end]
        self.assertIn("delete copy.versions", snapshot)
        # A deep clone preserves JSON-compatible nested scenes, character assignments,
        # and reference asset IDs without sharing mutable objects with the live project.
        self.assertIn("JSON.parse(JSON.stringify(project))", snapshot)



    def test_history_restore_replaces_full_project_and_reactivates_it(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        start = source.index('const version=makeAction("↶ История версий')
        end = source.index('const remove=makeAction("🗑 Удалить"', start)
        restore = source[start:end]
        self.assertIn("const restoredProject={...restored,id:live.id,versions:keepVersions", restore)
        self.assertIn("activeMovieId=live.id; editingMovieId=live.id", restore)
        self.assertIn("updateMovieStageCards()", restore)
        self.assertIn("latest[latest.findIndex(item=>item.id===project.id)]=restoredProject", restore)

    def test_history_restore_refreshes_the_visible_workbench_view(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        start = source.index('const version=makeAction("↶ История версий')
        end = source.index('const remove=makeAction("🗑 Удалить"', start)
        restore = source[start:end]
        self.assertIn('const wasWorkbenchVisible=!!workflowPanel&&!workflowPanel.hidden', restore)
        self.assertIn('const previousView=workflowPanel?.getAttribute("data-active-stage")||""', restore)
        self.assertIn('openMovieDetailsStage(live.id)', restore)
        self.assertIn('openMovieStage(live.id,stageIndex)', restore)
        self.assertIn('openMovieOverview(live.id)', restore)
        self.assertIn('Рабочая панель обновлена', restore)

    def test_restored_snapshot_retains_character_and_scene_reference_fields(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        start = source.index('const version=makeAction("↶ История версий')
        end = source.index('const remove=makeAction("🗑 Удалить"', start)
        restore = source[start:end]
        # Full snapshot spread preserves characterLibraryIds, sceneProductionCards,
        # per-scene characterIds, and future asset_id fields without rebuilding only text.
        self.assertIn("...restored", restore)
        self.assertIn("versions:keepVersions", restore)

if __name__ == "__main__":
    unittest.main()
