import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.generation_job_history_service import list_generation_jobs

OWNER = "a1111111-1111-4111-8111-111111111111"
JOB = "33333333-3333-4333-8333-333333333333"


def row(**changes):
    result = {
        "id": JOB,
        "status": "retry_wait",
        "job_type": "video_generation",
        "created_at": "2026-11-30T12:00:00Z",
        "updated_at": "2026-11-30T12:01:00Z",
        "completed_at": None,
        "attempt_count": 2,
        "max_attempts": 8,
        "request_snapshot": {"prompt": "private"},
        "provider": "private-provider",
        "idempotency_key": "private-key",
        "lease_token": "private-lease",
    }
    result.update(changes)
    return result


class GenerationJobHistoryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-secret",
        )

    @patch("app.services.generation_job_history_service.httpx.Client")
    def test_history_query_is_owner_scoped_bounded_and_minimal(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [row()]
        client.get.return_value = response
        factory.return_value = client

        result = list_generation_jobs(self.settings, OWNER, limit=10, offset=20)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], JOB)
        self.assertEqual(result[0]["status"], "retry_wait")
        self.assertNotIn("request_snapshot", result[0])
        self.assertNotIn("provider", result[0])
        self.assertNotIn("idempotency_key", result[0])
        self.assertNotIn("lease_token", result[0])
        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["user_id"], f"eq.{OWNER}")
        self.assertEqual(params["limit"], "10")
        self.assertEqual(params["offset"], "20")
        self.assertEqual(params["order"], "created_at.desc,id.desc")
        self.assertNotIn("request_snapshot", params["select"])
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])

    def test_pagination_bounds_are_enforced_before_network(self):
        with patch("app.services.generation_job_history_service.httpx.Client") as factory:
            for limit, offset in ((0, 0), (51, 0), (20, -1), (20, 10001), (True, 0)):
                with self.subTest(limit=limit, offset=offset), self.assertRaises(HTTPException):
                    list_generation_jobs(self.settings, OWNER, limit, offset)
            factory.assert_not_called()

    def test_invalid_owner_fails_before_network(self):
        with patch("app.services.generation_job_history_service.httpx.Client") as factory:
            with self.assertRaises(HTTPException) as caught:
                list_generation_jobs(self.settings, "not-a-uuid")
            self.assertEqual(caught.exception.status_code, 404)
            factory.assert_not_called()

    def test_missing_server_configuration_fails_closed(self):
        with self.assertRaises(HTTPException) as caught:
            list_generation_jobs(Settings(), OWNER)
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.generation_job_history_service.httpx.Client")
    def test_malformed_rows_fail_closed(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [row(status="unknown")]
        client.get.return_value = response
        factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            list_generation_jobs(self.settings, OWNER)
        self.assertEqual(caught.exception.status_code, 503)

    @patch("app.services.generation_job_history_service.httpx.Client")
    def test_upstream_error_is_redacted(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        request = httpx.Request("GET", "https://example.supabase.co/rest/v1/generation_jobs")
        response = httpx.Response(500, request=request, text="private-key prompt")
        client.get.return_value.raise_for_status.side_effect = httpx.HTTPStatusError(
            "private-key prompt", request=request, response=response,
        )
        factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            list_generation_jobs(self.settings, OWNER)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertNotIn("private-key", str(caught.exception.detail))


if __name__ == "__main__":
    unittest.main()
