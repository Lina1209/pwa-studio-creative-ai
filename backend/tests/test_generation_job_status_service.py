import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.generation_job_status_service import get_generation_job_status

OWNER = "a1111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
JOB = "33333333-3333-4333-8333-333333333333"


def row(**changes):
    result = {
        "id": JOB,
        "status": "running",
        "job_type": "video_generation",
        "created_at": "2026-11-30T12:00:00Z",
        "updated_at": "2026-11-30T12:01:00Z",
        "completed_at": None,
        "attempt_count": 2,
        "max_attempts": 8,
        "request_snapshot": {"prompt": "must never be returned"},
        "idempotency_key": "private-key",
        "last_error_code": "internal_error",
    }
    result.update(changes)
    return result


class GenerationJobStatusServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-secret",
        )

    @patch("app.services.generation_job_status_service.httpx.Client")
    def test_owner_scoped_query_uses_verified_owner_and_minimal_select(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [row()]
        client.get.return_value = response
        factory.return_value = client

        result = get_generation_job_status(self.settings, OWNER, JOB)

        self.assertEqual(result["id"], JOB)
        self.assertEqual(result["status"], "running")
        self.assertEqual(result["attempt_count"], 2)
        self.assertNotIn("request_snapshot", result)
        self.assertNotIn("idempotency_key", result)
        self.assertNotIn("last_error_code", result)
        call = client.get.call_args
        self.assertEqual(call.args[0], "https://example.supabase.co/rest/v1/generation_jobs")
        self.assertEqual(call.kwargs["params"]["id"], f"eq.{JOB}")
        self.assertEqual(call.kwargs["params"]["user_id"], f"eq.{OWNER}")
        self.assertEqual(call.kwargs["params"]["limit"], "2")
        self.assertNotIn("request_snapshot", call.kwargs["params"]["select"])
        self.assertEqual(call.kwargs["headers"]["apikey"], "server-only-test-secret")
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])
        self.assertNotIn("server-only-test-secret", repr(result))

    @patch("app.services.generation_job_status_service.httpx.Client")
    def test_no_row_is_uniform_404_for_missing_or_foreign_job(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        client.get.return_value = response
        factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            get_generation_job_status(self.settings, OWNER, JOB)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(caught.exception.detail, "Generation job not found.")
        self.assertEqual(client.get.call_args.kwargs["params"]["user_id"], f"eq.{OWNER}")

    def test_noncanonical_or_invalid_ids_fail_before_network(self):
        with patch("app.services.generation_job_status_service.httpx.Client") as factory:
            for owner, job in ((OWNER.upper(), JOB), (OWNER, "not-a-uuid")):
                with self.subTest(owner=owner, job=job), self.assertRaises(HTTPException) as caught:
                    get_generation_job_status(self.settings, owner, job)
                self.assertEqual(caught.exception.status_code, 404)
            factory.assert_not_called()

    def test_missing_server_configuration_fails_closed(self):
        settings = Settings()
        with self.assertRaises(HTTPException) as caught:
            get_generation_job_status(settings, OWNER, JOB)
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.generation_job_status_service.httpx.Client")
    def test_upstream_error_does_not_leak_body_or_secret(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        request = httpx.Request("GET", "https://example.supabase.co/rest/v1/generation_jobs")
        response = httpx.Response(500, request=request, text="private-key prompt leaked")
        client.get.return_value.raise_for_status.side_effect = httpx.HTTPStatusError(
            "private-key prompt leaked", request=request, response=response,
        )
        factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            get_generation_job_status(self.settings, OWNER, JOB)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertNotIn("private-key", str(caught.exception.detail))
        self.assertNotIn("prompt", str(caught.exception.detail))

    @patch("app.services.generation_job_status_service.httpx.Client")
    def test_invalid_database_receipt_fails_closed(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [row(status="unexpected")]
        client.get.return_value = response
        factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            get_generation_job_status(self.settings, OWNER, JOB)
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.generation_job_status_service.httpx.Client")
    def test_duplicate_rows_fail_closed(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [row(), row()]
        client.get.return_value = response
        factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            get_generation_job_status(self.settings, OWNER, JOB)
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
