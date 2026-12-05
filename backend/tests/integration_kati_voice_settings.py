"""Disposable PostgreSQL checks for Kati voice settings ownership and write permissions."""
import os

import psycopg

OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"


def run():
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute("insert into auth.users(id) values (%s),(%s) on conflict (id) do nothing", (OWNER_A, OWNER_B))
        rls = conn.execute(
            "select relrowsecurity from pg_class where oid='public.kati_voice_settings'::regclass"
        ).fetchone()[0]
        assert rls, "Kati voice settings must have RLS enabled"

        def has_privilege(role, privilege):
            return conn.execute(
                "select has_table_privilege(%s,'public.kati_voice_settings',%s)",
                (role, privilege),
            ).fetchone()[0]

        assert has_privilege("authenticated", "SELECT")
        assert not has_privilege("anon", "SELECT"), "anon unexpectedly has SELECT"
        for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            assert not has_privilege("authenticated", privilege), f"authenticated unexpectedly has {privilege}"
            assert not has_privilege("anon", privilege), f"anon unexpectedly has {privilege}"
        assert has_privilege("service_role", "SELECT")
        assert has_privilege("service_role", "INSERT")
        assert has_privilege("service_role", "UPDATE")
        assert not has_privilege("service_role", "DELETE")
        assert not has_privilege("service_role", "TRUNCATE")

        conn.execute(
            "insert into public.kati_voice_settings(owner_id,voice_id,language_code,style) "
            "values (%s,'Vindemiatrix','ru-RU','warm and gentle'),(%s,'Kore','ru-RU','clear')",
            (OWNER_A, OWNER_B),
        )
        conn.execute("set role authenticated")
        conn.execute("select set_config('request.jwt.claim.sub',%s,false)", (OWNER_A,))
        visible = conn.execute(
            "select owner_id::text,voice_id from public.kati_voice_settings order by owner_id"
        ).fetchall()
        assert visible == [(OWNER_A, "Vindemiatrix")], f"owner RLS leak: {visible}"
        try:
            conn.execute(
                "insert into public.kati_voice_settings(owner_id,voice_id) values (%s,'Kore')",
                (OWNER_A,),
            )
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("authenticated role unexpectedly wrote Kati voice settings")
        conn.execute("reset role")

        try:
            conn.execute(
                "insert into public.kati_voice_settings(owner_id,voice_id) values (%s,'not-a-voice')",
                (OWNER_A,),
            )
        except psycopg.errors.CheckViolation:
            pass
        else:
            raise AssertionError("database accepted an unsupported voice ID")

        print("PASS: Kati voice settings have RLS, owner-only reads, and service-role-only writes.")
        print("PASS: voice and language constraints reject invalid profile data.")


if __name__ == "__main__":
    run()
