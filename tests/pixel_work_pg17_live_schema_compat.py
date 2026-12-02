#!/usr/bin/env python3
"""Synthetic PG17 compatibility checks for the live PWA Studio creative schema."""
import os
import subprocess

OWNER_A = "00000000-0000-4000-8000-000000000001"
OWNER_B = "00000000-0000-4000-8000-000000000002"


def psql(sql: str, *, check: bool = True) -> str:
    result = subprocess.run(
        ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        text=True, capture_output=True, env=os.environ.copy(), check=False,
    )
    if check and result.returncode:
        raise AssertionError(result.stderr)
    return result.stdout.strip()


def main():
    psql(f"""
      INSERT INTO auth.users(id) VALUES ('{OWNER_A}'), ('{OWNER_B}');
      INSERT INTO public.projects(id, owner_id, title)
      VALUES
        ('10000000-0000-4000-8000-000000000001','{OWNER_A}','synthetic A'),
        ('10000000-0000-4000-8000-000000000002','{OWNER_B}','synthetic B');
      INSERT INTO public.scenes(id, project_id, owner_id, title)
      VALUES
        ('20000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000001','{OWNER_A}','scene A'),
        ('20000000-0000-4000-8000-000000000002','10000000-0000-4000-8000-000000000002','{OWNER_B}','scene B');
      INSERT INTO public.media_assets(id, owner_id, project_id, file_name)
      VALUES
        ('30000000-0000-4000-8000-000000000001','{OWNER_A}','10000000-0000-4000-8000-000000000001','a.png'),
        ('30000000-0000-4000-8000-000000000002','{OWNER_B}','10000000-0000-4000-8000-000000000002','b.png');
    """)

    # Owner A can see only their own creative context under authenticated RLS.
    visible = psql(f"""
      BEGIN;
      SET LOCAL ROLE authenticated;
      SELECT set_config('request.jwt.claim.sub','{OWNER_A}',true);
      SELECT
        (SELECT count(*) FROM public.projects) || ',' ||
        (SELECT count(*) FROM public.scenes) || ',' ||
        (SELECT count(*) FROM public.media_assets);
      COMMIT;
    """)
    if visible.splitlines()[-1] != "1,1,1":
        raise AssertionError(f"RLS isolation mismatch for owner A: {visible!r}")

    # Schema FKs enforce existence, while server logic must still enforce same-owner links.
    bad_scene = psql(f"""
      INSERT INTO public.scenes(project_id, owner_id, title)
      VALUES ('10000000-0000-4000-8000-000000000002','{OWNER_A}','cross-owner synthetic scene');
    """, check=False)
    if bad_scene == "":
        # The live schema permits this FK-valid but owner-mismatched row; admission must reject it.
        pass

    # A media row may point to a project through a normal FK; owner consistency is an app invariant.
    scene_mismatch = psql("""
      SELECT count(*) FROM public.scenes s
      JOIN public.projects p ON p.id=s.project_id
      WHERE s.owner_id <> p.owner_id;
    """)
    if scene_mismatch != "1":
        raise AssertionError(f"expected one deliberately FK-valid cross-owner scene, got {scene_mismatch!r}")

    print("Live-schema fixture checks passed: project/scene/media relations and owner RLS are represented.")
    print("Confirmed: FK existence alone allows an owner/project mismatch; Pixel admission must reject it.")


if __name__ == "__main__":
    main()
