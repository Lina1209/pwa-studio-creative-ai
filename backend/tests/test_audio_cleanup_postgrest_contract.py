"""Real PostgREST HTTP contract test for audio cleanup marker queries and mutations."""
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import uuid

try:
    import psycopg
except ModuleNotFoundError:  # Imported by generic unit-test discovery; installed in PG contract workflow.
    psycopg = None

OWNER_A = "00000000-0000-0000-0000-000000000001"
OWNER_B = "00000000-0000-0000-0000-000000000002"
TEST_OWNER = str(uuid.uuid4())


def request(method, resource, params=None, body=None):
    query = "?" + urlencode(params or []) if params else ""
    url = os.environ["POSTGREST_URL"].rstrip("/") + "/" + resource + query
    data = json.dumps(body).encode() if body is not None else None
    req = Request(url, data=data, method=method, headers={"Content-Type": "application/json", "Prefer": "return=representation"})
    try:
        with urlopen(req, timeout=10) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else None
    except HTTPError as exc:
        raise AssertionError(f"PostgREST {method} {resource} failed with HTTP {exc.code}") from exc


def main():
    if psycopg is None:
        raise RuntimeError("psycopg is required for the disposable PostgREST contract test")

    ids = [str(uuid.uuid4()) for _ in range(4)]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        for index, job_id in enumerate(ids[:3]):
            conn.execute(
                """insert into public.generation_jobs(id, owner_id, kind, settings, updated_at)
                   values (%s, %s, 'music', %s::jsonb, clock_timestamp() + (%s * interval '1 second'))""",
                (job_id, TEST_OWNER, '{"provider":"lyria","storage_cleanup":{"required":true}}', index),
            )
        conn.execute(
            """insert into public.generation_jobs(id, owner_id, kind, settings, updated_at)
               values (%s, %s, 'speech', '{"provider":"tts","storage_cleanup":{"required":false}}', clock_timestamp())""",
            (ids[3], TEST_OWNER),
        )

    status, rows = request("GET", "generation_jobs", [
        ("select", "id,owner_id,kind,settings"),
        ("owner_id", "eq." + TEST_OWNER),
        ("settings->storage_cleanup->>required", "eq.true"),
        ("order", "updated_at.asc"),
        ("limit", "2"),
    ])
    assert status == 200 and len(rows) == 2, f"expected exactly two matching jobs, got {rows}"
    assert [row["id"] for row in rows] == ids[:2], f"JSON path filter/order/limit mismatch: expected {ids[:2]}, got {rows}"

    asset_a, asset_b = str(uuid.uuid4()), str(uuid.uuid4())
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "insert into public.media_assets(id, owner_id) values (%s, %s), (%s, %s)",
            (asset_a, OWNER_A, asset_b, OWNER_B),
        )

    status, _ = request("DELETE", "media_assets", [
        ("id", "eq." + asset_a), ("owner_id", "eq." + OWNER_A),
    ])
    assert status in (200, 204)
    _, remaining = request("GET", "media_assets", [("id", "eq." + asset_a), ("select", "id")])
    assert remaining == [], "owner-scoped DELETE did not remove the intended metadata row"

    status, _ = request("DELETE", "media_assets", [
        ("id", "eq." + asset_b), ("owner_id", "eq." + OWNER_A),
    ])
    assert status in (200, 204)
    _, protected = request("GET", "media_assets", [("id", "eq." + asset_b), ("select", "id,owner_id")])
    assert len(protected) == 1 and protected[0]["owner_id"] == OWNER_B, "foreign owner's metadata row was deleted"

    patch_settings = {
        "provider": "lyria",
        "storage_cleanup": {"required": False, "metadata_cleanup_pending": False, "object_cleanup_pending": False},
        "unrelated_setting": "must-survive",
    }
    status, updated = request("PATCH", "generation_jobs", [
        ("id", "eq." + ids[0]), ("owner_id", "eq." + TEST_OWNER),
    ], {"settings": patch_settings})
    assert status == 200 and len(updated) == 1
    assert updated[0]["settings"]["provider"] == "lyria"
    assert updated[0]["settings"]["unrelated_setting"] == "must-survive"
    assert updated[0]["settings"]["storage_cleanup"]["required"] is False

    # A wrong owner filter must not update the job.
    request("PATCH", "generation_jobs", [
        ("id", "eq." + ids[1]), ("owner_id", "eq." + OWNER_B),
    ], {"settings": {"storage_cleanup": {"required": False}}})
    _, still_pending = request("GET", "generation_jobs", [
        ("id", "eq." + ids[1]), ("select", "settings"),
    ])
    assert still_pending[0]["settings"]["storage_cleanup"]["required"] is True

    print("PASS: real PostgREST JSON-path filter, ordering/limit, owner-scoped DELETE/PATCH, and JSON settings persistence")


if __name__ == "__main__":
    main()
