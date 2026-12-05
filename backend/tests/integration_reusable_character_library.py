"""Disposable PostgreSQL checks for reusable owner-scoped character identities."""
import os
import uuid

import psycopg

OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def must_reject_fk(conn, statement, params, label):
    try:
        with conn.transaction():
            conn.execute(statement, params)
    except psycopg.errors.ForeignKeyViolation:
        return
    raise AssertionError(f"cross-owner character reference was accepted: {label}")


def run():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        # Existing fixture setup from the preceding migration replay test is repeated
        # intentionally: this test is independently executable in the same CI job.
        conn.execute("insert into auth.users(id) values (%s), (%s) on conflict (id) do nothing", (OWNER_A, OWNER_B))
        project_a, project_b, project_c = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        conn.execute(
            "insert into public.projects(id,owner_id,title) values (%s,%s,'A'),(%s,%s,'B'),(%s,%s,'C')",
            (project_a, OWNER_A, project_b, OWNER_A, project_c, OWNER_B),
        )

        library_id = str(uuid.uuid4())
        conn.execute(
            "insert into public.character_library(id,owner_id,name,description,appearance_lock,voice_profile) "
            "values (%s,%s,'Lina Hero','Canonical identity',%s::jsonb,%s::jsonb)",
            (library_id, OWNER_A, '{"hair":"red","eyes":"green"}', '{"voice":"ru-RU"}'),
        )
        character_a, character_b = str(uuid.uuid4()), str(uuid.uuid4())
        conn.execute(
            "insert into public.project_characters(id,owner_id,project_id,name,description,library_character_id) "
            "values (%s,%s,%s,'Hero in film A','Snapshot A',%s),"
            "(%s,%s,%s,'Hero in film B','Snapshot B',%s)",
            (character_a, OWNER_A, project_a, library_id,
             character_b, OWNER_A, project_b, library_id),
        )

        assert conn.execute(
            "select count(*) from public.project_characters "
            "where owner_id=%s and library_character_id=%s",
            (OWNER_A, library_id),
        ).fetchone()[0] == 2

        must_reject_fk(
            conn,
            "insert into public.project_characters(owner_id,project_id,name,library_character_id) "
            "values (%s,%s,'Foreign link',%s)",
            (OWNER_B, project_c, library_id),
            "project character linked to another owner's library identity",
        )

        with conn.transaction():
            conn.execute("set local role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (OWNER_A,))
            assert conn.execute(
                "select count(*) from public.character_library where id=%s", (library_id,)
            ).fetchone()[0] == 1
            assert conn.execute(
                "select count(*) from public.character_library where owner_id=%s", (OWNER_B,)
            ).fetchone()[0] == 0
            try:
                with conn.transaction():
                    conn.execute(
                        "insert into public.character_library(owner_id,name) values (%s,'Forbidden')",
                        (OWNER_B,),
                    )
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("RLS allowed creating another owner's character identity")

        # Removing a canonical identity detaches project snapshots, never deletes them.
        conn.execute("delete from public.character_library where id=%s", (library_id,))
        assert conn.execute(
            "select count(*) from public.project_characters where id in (%s,%s)",
            (character_a, character_b),
        ).fetchone()[0] == 2
        assert conn.execute(
            "select count(*) from public.project_characters "
            "where id in (%s,%s) and library_character_id is null",
            (character_a, character_b),
        ).fetchone()[0] == 2

    print("PASS: one owner-private character identity can be reused across multiple projects.")
    print("PASS: cross-owner links are rejected and RLS prevents cross-owner library access.")
    print("PASS: deleting a library identity detaches, but preserves, project character snapshots.")


if __name__ == "__main__":
    run()
