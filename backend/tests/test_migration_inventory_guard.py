import re
import unittest
from collections import defaultdict
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = REPO_ROOT / "supabase" / "migrations"


def numbered_migrations():
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    grouped = defaultdict(list)
    for path in files:
        match = re.match(r"^(\d+)_", path.name)
        if match:
            grouped[match.group(1)].append(path.name)
    return files, grouped


class MigrationInventoryGuardTests(unittest.TestCase):
    def test_migration_directory_exists_and_has_sql_files(self):
        self.assertTrue(MIGRATIONS_DIR.is_dir(), MIGRATIONS_DIR)
        files, _ = numbered_migrations()
        self.assertTrue(files, "No SQL migration files were found.")

    def test_known_0005_collision_is_explicit_and_no_new_collisions_exist(self):
        _, grouped = numbered_migrations()
        duplicates = {
            prefix: sorted(names)
            for prefix, names in grouped.items()
            if len(names) > 1
        }
        self.assertEqual(
            set(duplicates),
            {"0005"},
            f"Unexpected migration prefix collisions: {duplicates}",
        )
        self.assertEqual(
            set(duplicates["0005"]),
            {
                "0005_cloud_projects_and_storage.sql",
                "0005_moderation_admin.sql",
            },
        )


if __name__ == "__main__":
    unittest.main()
