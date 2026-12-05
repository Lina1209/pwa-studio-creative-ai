"""Real PostgREST contract for atomic, audited exhausted-cleanup requeue."""
from __future__ import annotations
import json
import os
from uuid import uuid4
import httpx


def rpc(base, job_id, actor_id):
    response = httpx.post(
        f"{base}/rpc/admin_requeue_audio_cleanup",
        json={"p_job_id": str(job_id), "p_actor_user_id": str(actor_id)},
        timeout=10.0,
    )
    response.raise_for_status()
    return response.json()

def main():
    try:
        import psycopg
    except ImportError as exc:
        raise SystemExit('psycopg is required for the disposable PostgREST integration test') from exc

    base = os.environ['POSTGREST_URL'].rstrip('/')
    database_url = os.environ['DATABASE_URL']
    owner_id, actor_id = uuid4(), uuid4()
    job_id, busy_job_id = uuid4(), uuid4()
    marker = {
        "required": True, "exhausted": True, "attempt_count": 8,
        "next_retry_at": None, "metadata_cleanup_pending": False,
        "object_cleanup_pending": True, "media_asset_id": str(uuid4()),
        "object_path": f"{owner_id}/music/example.mp3",
    }
    with psycopg.connect(database_url) as conn:
        conn.execute("insert into auth.users(id) values (%s)", (actor_id,))
        for current_job_id in (job_id, busy_job_id):
            conn.execute(
                """insert into public.generation_jobs(id, owner_id, kind, settings)
                   values (%s, %s, 'music', %s::jsonb)""",
                (current_job_id, owner_id, json.dumps({"storage_cleanup": marker})),
            )
        conn.execute(
            """insert into public.generation_worker_leases
               (job_id, owner_id, lease_token, worker_id, expires_at)
               values (%s, %s, %s, 'busy-worker', clock_timestamp() + interval '2 minutes')""",
            (busy_job_id, owner_id, uuid4()),
        )

    queued = rpc(base, job_id, actor_id)
    assert queued["status"] == "queued", queued
    with psycopg.connect(DATABASE_URL) as conn:
        row = conn.execute(
            "select settings->'storage_cleanup' from public.generation_jobs where id=%s",
            (job_id,),
        ).fetchone()[0]
        assert row["required"] is True and row["exhausted"] is False
        assert row["attempt_count"] == 0 and row["next_retry_at"] is not None
        assert row["manual_retry_requested_by"] == str(actor_id)
        audit = conn.execute(
            """select action, entity_type from public.admin_audit_log where entity_id=%s""",
            (str(job_id),),
        ).fetchone()
        assert audit == ("audio_cleanup.manual_retry", "generation_job")

    busy = rpc(base, busy_job_id, actor_id)
    assert busy["status"] == "lease_active", busy
    with psycopg.connect(DATABASE_URL) as conn:
        count = conn.execute(
            "select count(*) from public.admin_audit_log where entity_id=%s",
            (str(busy_job_id),),
        ).fetchone()[0]
        assert count == 0
    print("PASS: task requeued and audited atomically; active lease refused.")

if __name__ == "__main__":
    main()
