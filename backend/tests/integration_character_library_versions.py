"""Disposable PostgreSQL tests for append-only character profile revisions."""
import os
import uuid

import psycopg

OWNER = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000002"


def run():
    character_id = str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute(
            "insert into auth.users(id) values (%s),(%s) on conflict (id) do nothing",
            (OWNER, OTHER),
        )
        conn.execute(
            "insert into public.character_library(id,owner_id,name,description,appearance_lock,voice_profile) "
            "values (%s,%s,'Original Hero','First draft','{\"hair\":\"red\"}'::jsonb,'{\"voice\":\"A\"}'::jsonb)",
            (character_id, OWNER),
        )
        conn.execute(
            "update public.character_library set name='Hero Updated', "
            "appearance_lock='{\"hair\":\"auburn\"}'::jsonb where id=%s",
            (character_id,),
        )
        current = conn.execute(
            "select name,version from public.character_library where id=%s",
            (character_id,),
        ).fetchone()
        assert current == ("Hero Updated", 2), current
        history = conn.execute(
            "select version,snapshot from public.character_library_versions "
            "where character_id=%s order by version",
            (character_id,),
        ).fetchall()
        assert len(history) == 1, history
        assert history[0][0] == 1
        assert history[0][1]["name"] == "Original Hero"
        assert history[0][1]["appearance_lock"] == {"hair": "red"}

        with conn.transaction():
            conn.execute("set local role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (OWNER,))
            assert conn.execute(
                "select count(*) from public.character_library_versions where character_id=%s",
                (character_id,),
            ).fetchone()[0] == 1
            assert conn.execute(
                "select count(*) from public.character_library_versions where owner_id=%s",
                (OTHER,),
            ).fetchone()[0] == 0
            try:
                with conn.transaction():
                    conn.execute(
                        "delete from public.character_library_versions where character_id=%s",
                        (character_id,),
                    )
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("authenticated user could delete immutable character history")

    print("PASS: profile edits atomically archive the previous version and increment the current version.")
    print("PASS: authenticated users can read only their own history and cannot mutate it.")


if __name__ == "__main__":
    run()
