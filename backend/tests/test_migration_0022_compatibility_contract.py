"""Static regression guards for the legacy studio_characters migration conflict.

These checks protect the intended SQL contract. They do not replace execution
against a disposable PostgreSQL/Supabase database.
"""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase" / "migrations" / "0022_character_library.sql"
MEDIA_CONTRACT_MIGRATION = ROOT / "supabase" / "migrations" / "0024_media_assets_canonical_write_contract.sql"


class CharacterLibraryMigrationCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION.read_text(encoding="utf-8")
        cls.normalized = re.sub(r"\s+", " ", cls.sql.lower())

    def test_0024_uses_unambiguous_plpgsql_loop_variable(self):
        media_sql = re.sub(r"\\s+", " ", MEDIA_CONTRACT_MIGRATION.read_text(encoding="utf-8").lower())
        self.assertIn("v_column_name text", media_sql)
        self.assertIn("foreach v_column_name in array", media_sql)
        self.assertIn("c.column_name = v_column_name", media_sql)
        self.assertNotIn("c.column_name = column_name", media_sql)

    def test_adds_new_columns_to_existing_0001_table(self):
        for column in ("owner_id", "appearance_notes", "is_archived", "updated_at"):
            self.assertRegex(
                self.normalized,
                rf"add column if not exists {column}\b",
                msg=f"Migration must add legacy-table column {column} idempotently.",
            )

    def test_backfills_owner_id_from_legacy_user_id_before_not_null(self):
        backfill = self.normalized.index("set owner_id = user_id")
        not_null = self.normalized.index("alter column owner_id set not null")
        self.assertLess(backfill, not_null)
        self.assertIn("where owner_id is null", self.normalized)
        self.assertIn("where owner_id is null", self.normalized[backfill:])

    def test_fails_closed_if_legacy_ownership_cannot_be_recovered(self):
        self.assertIn("where owner_id is null", self.normalized)
        self.assertIn("raise exception", self.normalized)
        self.assertIn("user_id", self.normalized)

    def test_owner_foreign_key_is_added_only_when_missing(self):
        self.assertIn("pg_constraint", self.normalized)
        self.assertIn("auth.users", self.normalized)
        self.assertIn("add constraint studio_characters_owner_id_fkey", self.normalized)

    def test_owner_index_is_created_after_compatibility_columns(self):
        index_at = self.normalized.index("create index if not exists studio_characters_owner_updated_idx")
        self.assertLess(self.normalized.index("add column if not exists updated_at"), index_at)
        self.assertLess(self.normalized.index("alter column owner_id set not null"), index_at)

    def test_preserves_legacy_character_data_and_columns(self):
        for legacy_column in ("user_id", "project_id", "reference_image_path", "voice_settings"):
            self.assertIn(legacy_column, self.normalized)
        self.assertNotRegex(
            self.normalized,
            r"\bdrop\s+column\b|\btruncate\s+table\b|\bdelete\s+from\s+public\.studio_characters\b",
        )


    def test_legacy_and_new_writes_keep_ownership_columns_synchronized(self):
        self.assertIn("sync_studio_character_ownership", self.normalized)
        self.assertIn("new.owner_id := new.user_id", self.normalized)
        self.assertIn("new.user_id := new.owner_id", self.normalized)
        self.assertIn("before insert or update of owner_id, user_id", self.normalized)

    def test_reference_table_keeps_owner_scoped_foreign_keys(self):
        self.assertIn("create table if not exists public.studio_character_references", self.normalized)
        self.assertIn("references public.studio_characters(id) on delete cascade", self.normalized)
        self.assertIn("references public.media_assets(id) on delete cascade", self.normalized)


if __name__ == "__main__":
    unittest.main()
