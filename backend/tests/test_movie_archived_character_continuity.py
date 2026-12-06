from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]

class MovieArchivedCharacterContinuityTests(unittest.TestCase):
    def test_mini_cinema_loads_archived_characters_for_existing_projects(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertEqual(source.count('apiRequest("/api/characters?include_archived=true")'), 2)

    def test_archived_characters_are_visible_but_not_added_to_new_casts(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertGreaterEqual(source.count('checkbox.disabled=Boolean(character.is_archived)&&!checkbox.checked'), 2)
        self.assertGreaterEqual(source.count('В архиве · сохранён для ранее созданных фильмов'), 2)

    def test_archived_selected_character_can_still_be_removed_from_existing_project(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn('if(checkbox.checked)selectedIds.add(character.id);else selectedIds.delete(character.id);', source)
        self.assertIn('if(checkbox.checked)movieCharacterSelection.add(character.id);else movieCharacterSelection.delete(character.id);', source)

if __name__ == "__main__":
    unittest.main()
