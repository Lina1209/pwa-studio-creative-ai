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


if __name__ == "__main__":
    unittest.main()
