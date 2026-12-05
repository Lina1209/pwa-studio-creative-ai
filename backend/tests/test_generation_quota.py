import unittest
from unittest.mock import Mock

from fastapi import HTTPException

from app.services.generation_quota import create_job_with_quota


class GenerationQuotaTests(unittest.TestCase):
    def setUp(self):
        self.settings = object()
        self.owner = "00000000-0000-0000-0000-000000000001"

    def test_reserves_then_creates_then_releases(self):
        calls = []
        def rest(settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if path.endswith("reserve_generation_quota"):
                return {"allowed": True, "reservation_id": "reservation-1"}
            return True
        create = Mock(return_value={"id": "job-1"})
        result = create_job_with_quota(
            self.settings, self.owner, "image", 5, 86400, create, rest
        )
        self.assertEqual(result, {"id": "job-1"})
        self.assertEqual(calls[0][1], "rpc/reserve_generation_quota")
        self.assertEqual(calls[0][2]["json_body"]["p_limit"], 5)
        self.assertEqual(calls[1][1], "rpc/attach_generation_quota_reservation")
        self.assertEqual(calls[2][1], "rpc/release_generation_quota")
        create.assert_called_once_with()

    def test_denied_reservation_never_creates_job(self):
        rest = Mock(return_value={"allowed": False, "reservation_id": None})
        create = Mock()
        with self.assertRaises(HTTPException) as raised:
            create_job_with_quota(self.settings, self.owner, "video", 2, 86400, create, rest)
        self.assertEqual(raised.exception.status_code, 429)
        create.assert_not_called()
        rest.assert_called_once()

    def test_failed_job_creation_still_releases_reservation(self):
        calls = []
        def rest(settings, method, path, **kwargs):
            calls.append(path)
            if path.endswith("reserve_generation_quota"):
                return {"allowed": True, "reservation_id": "reservation-2"}
            return True
        def create():
            raise RuntimeError("insert failed")
        with self.assertRaisesRegex(RuntimeError, "insert failed"):
            create_job_with_quota(self.settings, self.owner, "speech", 3, 3600, create, rest)
        self.assertEqual(calls, ["rpc/reserve_generation_quota", "rpc/release_generation_quota"])

    def test_release_failure_does_not_mask_created_job(self):
        def rest(settings, method, path, **kwargs):
            if path.endswith("reserve_generation_quota"):
                return {"allowed": True, "reservation_id": "reservation-3"}
            raise RuntimeError("temporary release failure")
        result = create_job_with_quota(
            self.settings, self.owner, "music", 3, 86400,
            lambda: {"id": "job-2"}, rest,
        )
        self.assertEqual(result, {"id": "job-2"})

    def test_quote_is_claimed_atomically_before_quota_and_attached_to_job(self):
        calls = []
        def rest(settings, method, path, **kwargs):
            calls.append((path, kwargs.get("json_body")))
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-1"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": True, "reservation_id": "reservation-1"}
            if path.endswith("attach_generation_quote_claim"):
                return True
            return True
        result = create_job_with_quota(
            self.settings, self.owner, "image", 5, 86400,
            lambda: {"id": "job-quote-1"}, rest, quote_id="a" * 64,
        )
        self.assertEqual(result, {"id": "job-quote-1"})
        self.assertEqual([c[0] for c in calls], [
            "rpc/claim_generation_quote",
            "rpc/reserve_generation_quota",
            "rpc/attach_generation_quota_reservation",
            "rpc/attach_generation_quote_claim",
            "rpc/release_generation_quota",
        ])
        self.assertEqual(calls[0][1]["p_quote_id"], "a" * 64)
        self.assertEqual(calls[3][1]["p_job_id"], "job-quote-1")

    def test_denied_quote_claim_never_reserves_quota_or_creates_job(self):
        calls = []
        def rest(settings, method, path, **kwargs):
            calls.append(path)
            return {"allowed": False, "claim_id": None}
        create = Mock()
        with self.assertRaises(HTTPException) as raised:
            create_job_with_quota(
                self.settings, self.owner, "video", 2, 86400,
                create, rest, quote_id="b" * 64,
            )
        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(calls, ["rpc/claim_generation_quote"])
        create.assert_not_called()

    def test_quota_denial_releases_pending_quote_claim(self):
        calls = []
        def rest(settings, method, path, **kwargs):
            calls.append(path)
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-2"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": False, "reservation_id": None}
            return True
        with self.assertRaises(HTTPException) as raised:
            create_job_with_quota(
                self.settings, self.owner, "speech", 3, 3600,
                Mock(), rest, quote_id="c" * 64,
            )
        self.assertEqual(raised.exception.status_code, 429)
        self.assertEqual(calls, [
            "rpc/claim_generation_quote",
            "rpc/reserve_generation_quota",
            "rpc/release_generation_quote_claim",
        ])


if __name__ == "__main__":
    unittest.main()
