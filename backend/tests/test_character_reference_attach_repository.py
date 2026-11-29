"""Tests for the service-role-only atomic character reference attachment boundary."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_upload_repository import attach_character_reference

OWNER = "11111111-1111-4111-8111-111111111111"
CHARACTER = "22222222-2222-4222-8222-222222222222"
SLOT = "33333333-3333-4333-8333-333333333333"
LOCAL_REFERENCE = "44444444-4444-4444-8444-444444444444"
OPERATION = "55555555-5555-4555-8555-555555555555"
ASSET = "66666666-6666-4666-8666-666666666666"
RECEIPT = "77777777-7777-4777-8777-777777777777"
DIGEST = "a" * 64


class CharacterReferenceAttachRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-service-key",
        )
        self.request = {
            "expected_character_version": 3,
            "slot_id": SLOT,
            "asset_local_reference_id": LOCAL_REFERENCE,
            "operation_id": OPERATION,
            "expected_sha256": DIGEST,
            "expected_size_bytes": 128,
            "expected_file_type": "image/png",
            "display_name": "Portrait",
        }
        self.response_body = {
            "character_id": CHARACTER,
            "character_version": 4,
            "slot_id": SLOT,
            "asset_local_reference_id": LOCAL_REFERENCE,
            "asset_id": ASSET,
            "attachment_status": "attached",
            "operation_id": OPERATION,
            "receipt_id": RECEIPT,
        }

    @patch("app.services.media_upload_repository.httpx.post")
    def test_atomic_attach_uses_authenticated_owner_and_service_role_rpc(self, post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = self.response_body
        post.return_value = response

        result = attach_character_reference(self.settings, OWNER, CHARACTER, self.request)

        self.assertEqual(result["asset_id"], ASSET)
        self.assertEqual(result["character_version"], 4)
        self.assertEqual(result["attachment_status"], "attached")
        args = post.call_args
        self.assertEqual(args.args[0], "https://example.supabase.co/rest/v1/rpc/pwa_attach_character_reference_v1")
        self.assertEqual(args.kwargs["headers"]["apikey"], "test-service-key")
        self.assertNotIn("Authorization", args.kwargs["headers"])
        self.assertEqual(args.kwargs["json"]["p_owner_id"], OWNER)
        self.assertEqual(args.kwargs["json"]["p_character_id"], CHARACTER)
        self.assertEqual(args.kwargs["json"]["p_expected_character_version"], 3)
        self.assertEqual(args.kwargs["json"]["p_operation_id"], OPERATION)
        self.assertEqual(args.kwargs["json"]["p_display_name"], "Portrait")

    @patch("app.services.media_upload_repository.httpx.post")
    def test_stale_version_and_integrity_conflicts_map_to_409_without_details(self, post):
        response = httpx.Response(
            400,
            json={"code": "23514", "message": "private SQL detail"},
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/pwa_attach_character_reference_v1"),
        )
        post.side_effect = httpx.HTTPStatusError("bad request", request=response.request, response=response)
        with self.assertRaises(HTTPException) as caught:
            attach_character_reference(self.settings, OWNER, CHARACTER, self.request)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertNotIn("private SQL detail", caught.exception.detail)

    @patch("app.services.media_upload_repository.httpx.post")
    def test_duplicate_physical_object_key_maps_to_409(self, post):
        response = httpx.Response(
            400, json={"code": "23505"},
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/pwa_attach_character_reference_v1"),
        )
        post.side_effect = httpx.HTTPStatusError("duplicate object", request=response.request, response=response)
        with self.assertRaises(HTTPException) as caught:
            attach_character_reference(self.settings, OWNER, CHARACTER, self.request)
        self.assertEqual(caught.exception.status_code, 409)

    @patch("app.services.media_upload_repository.httpx.post")
    def test_invalid_rpc_input_maps_to_422(self, post):
        response = httpx.Response(
            400, json={"code": "22023"},
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/pwa_attach_character_reference_v1"),
        )
        post.side_effect = httpx.HTTPStatusError("bad request", request=response.request, response=response)
        with self.assertRaises(HTTPException) as caught:
            attach_character_reference(self.settings, OWNER, CHARACTER, self.request)
        self.assertEqual(caught.exception.status_code, 422)

    @patch("app.services.media_upload_repository.httpx.post")
    def test_missing_asset_maps_to_hidden_404(self, post):
        response = httpx.Response(
            400, json={"code": "P0002"},
            request=httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/pwa_attach_character_reference_v1"),
        )
        post.side_effect = httpx.HTTPStatusError("not found", request=response.request, response=response)
        with self.assertRaises(HTTPException) as caught:
            attach_character_reference(self.settings, OWNER, CHARACTER, self.request)
        self.assertEqual(caught.exception.status_code, 404)

    @patch("app.services.media_upload_repository.httpx.post")
    def test_response_identity_mismatch_fails_closed(self, post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {**self.response_body, "slot_id": OWNER}
        post.return_value = response
        with self.assertRaises(HTTPException) as caught:
            attach_character_reference(self.settings, OWNER, CHARACTER, self.request)
        self.assertEqual(caught.exception.status_code, 502)

    @patch("app.services.media_upload_repository.httpx.post")
    def test_missing_service_configuration_fails_before_network(self, post):
        settings = Settings(supabase_url="", supabase_service_role_key="")
        with self.assertRaises(HTTPException) as caught:
            attach_character_reference(settings, OWNER, CHARACTER, self.request)
        self.assertEqual(caught.exception.status_code, 503)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
