"""Two-worker HTTP integration for the audio cleanup reconciler and lease RPCs."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
import json
import os
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import uuid

try:
    import psycopg
except ModuleNotFoundError:  # Installed only in the dedicated disposable PostgreSQL workflow.
    psycopg = None

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.core.config import Settings
from app.services.audio_cleanup_reconciler import reconcile_audio_cleanup_markers

OWNER = str(uuid.uuid4())
JOB = str(uuid.uuid4())
ASSET = str(uuid.uuid4())
GET_BARRIER = Barrier(2)
DELETE_LOCK = Lock()
DELETE_COUNT = 0


def rest_call(_settings, method, resource, params=None, json_body=None):
    query = "?" + urlencode(params or {}) if params else ""
    url = os.environ["POSTGREST_URL"].rstrip("/") + "/" + resource + query
    data = json.dumps(json_body).encode() if json_body is not None else None
    request = Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Prefer": "return=representation"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            raw = response.read()
            result = json.loads(raw) if raw else None
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1200]
        raise AssertionError(
            f"PostgREST {method} {resource} returned HTTP {exc.code}; URL={url}; body={detail}"
        ) from exc
    if method == "GET" and resource == "generation_jobs":
        GET_BARRIER.wait(timeout=10)
    return result


class DeleteResponse:
    status_code = 200

    def raise_for_status(self):
        return None


class StorageClient:
    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def delete(self, url, **kwargs):
        global DELETE_COUNT
        with DELETE_LOCK:
            DELETE_COUNT += 1
        # Hold the first worker long enough for the other worker to contend.
        time.sleep(0.6)
        return DeleteResponse()


def main():
    if psycopg is None:
        raise RuntimeError("psycopg is required for this disposable PostgREST integration test")
    settings = Settings(
        supabase_url="https://storage.invalid",
        supabase_service_role_key="disposable-test-role",
    )
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            """insert into public.generation_jobs(id, owner_id, kind, settings, updated_at)
               values (%s, %s, 'music', %s::jsonb, clock_timestamp())""",
            (
                JOB,
                OWNER,
                json.dumps({
                    "provider": "lyria",
                    "storage_cleanup": {
                        "required": True,
                        "bucket_id": "studio-media",
                        "object_path": f"{OWNER}/music/test.mp3",
                        "media_asset_id": ASSET,
                        "metadata_cleanup_pending": True,
                        "object_cleanup_pending": True,
                        "attempt_count": 0,
                    },
                }),
            ),
        )
        conn.execute(
            "insert into public.media_assets(id, owner_id) values (%s, %s)",
            (ASSET, OWNER),
        )

    def run_worker():
        return reconcile_audio_cleanup_markers(
            settings,
            rest_call=rest_call,
            storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
            batch_size=5,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run_worker(), range(2)))

    assert sum(result["completed"] for result in results) == 1, results
    assert sum(result["lease_conflict"] for result in results) == 1, results
    assert sum(result["lease_release_failed"] for result in results) == 0, results
    assert DELETE_COUNT == 1, f"expected one Storage delete, got {DELETE_COUNT}"

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        row = conn.execute(
            "select settings->'storage_cleanup'->>'required' from public.generation_jobs where id = %s",
            (JOB,),
        ).fetchone()
        assert row == ("false",), row
        asset = conn.execute("select id from public.media_assets where id = %s", (ASSET,)).fetchone()
        assert asset is None, "metadata row should have been deleted exactly once"

    print("PASS: two concurrent reconcilers contend through real PostgREST RPC; exactly one performs cleanup, persists completion, and releases its fenced lease")


if __name__ == "__main__":
    main()
