"""Authenticated atomic character-reference attach route tests."""
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import Settings
from app.services.auth import StudioUser, get_current_user, get_platform_active_user

OWNER = "11111111-1111-4111-8111-111111111111"
CHARACTER = "22222222-2222-4222-8222-222222222222"
LOCAL_REFERENCE = "33333333-3333-4333-8333-333333333333"
SLOT = "44444444-4444-4444-8444-444444444444"
ASSET = "55555555-5555-4555-8555-555555555555"
RECEIPT = "66666666-6666-4666-8666-666666666666"
OPERATION = "77777777-7777-4777-8777-777777777777"
DIGEST = "a" * 64


class CharacterReferenceAttachRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        user = StudioUser(user_id=OWNER, email="creator@example.test", role="creator")
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_platform_active_user] = lambda: user

    def tearDown(self):
        app.dependency_overrides.clear()

    def payload(self):
        return {
            "expected_character_version": 1,
            "slot_id": SLOT,
            "asset_local_reference_id": LOCAL_REFERENCE,
            "operation_id": OPERATION,
            "expected_sha256": DIGEST,
            "expected_size_bytes": 128,
            "expected_file_type": "image/png",
            "display_name": "Portrait reference",
        }

    @patch("app.main.attach_character_reference", return_value={
        "character_id": CHARACTER,
        "character_version": 2,
        "slot_id": SLOT,
        "asset_local_reference_id": LOCAL_REFERENCE,
        "asset_id": ASSET,
        "attachment_status": "attached",
        "operation_id": OPERATION,
        "receipt_id": RECEIPT,
    })
    def test_success_uses_authenticated_owner_and_returns_private_no_store_receipt(self, attach):
        response = self.client.post(
            f"/api/characters/{CHARACTER}/references/attach",
            json=self.payload(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["attachment_status"], "attached")
        self.assertEqual(response.json()["character_version"], 2)
        self.assertEqual(response.json()["receipt_id"], RECEIPT)
        self.assertEqual(response.headers["cache-control"], "private, no-store, max-age=0")
        self.assertEqual(response.headers["pragma"], "no-cache")
        attach.assert_called_once()
        args = attach.call_args.args
        self.assertEqual(args[1], OWNER)
        self.assertEqual(args[2], CHARACTER)
        self.assertEqual(args[3]["slot_id"], SLOT)
        self.assertEqual(args[3]["asset_local_reference_id"], LOCAL_REFERENCE)
        self.assertEqual(args[3]["operation_id"].__str__(), OPERATION)

    @patch("app.main.attach_character_reference", side_effect=HTTPException(
        status_code=409, detail="Character passport was changed on another device."
    ))
    def test_stale_version_is_returned_as_conflict(self, attach):
        response = self.client.post(
            f"/api/characters/{CHARACTER}/references/attach",
            json=self.payload(),
        )
        self.assertEqual(response.status_code, 409)
        attach.assert_called_once()

    @patch("app.main.attach_character_reference", side_effect=HTTPException(
        status_code=404, detail="Character not found."
    ))
    def test_foreign_or_missing_character_is_not_disclosed(self, attach):
        response = self.client.post(
            f"/api/characters/{CHARACTER}/references/attach",
            json=self.payload(),
        )
        self.assertEqual(response.status_code, 404)
        attach.assert_called_once()

    @patch("app.main.attach_character_reference")
    def test_invalid_fingerprint_is_rejected_before_repository_call(self, attach):
        body = self.payload()
        body["expected_sha256"] = "not-a-sha256"
        response = self.client.post(
            f"/api/characters/{CHARACTER}/references/attach",
            json=body,
        )
        self.assertEqual(response.status_code, 422)
        attach.assert_not_called()

    @patch("app.main.attach_character_reference")
    def test_client_cannot_supply_owner_id_or_unknown_fields(self, attach):
        body = self.payload()
        body["owner_id"] = "99999999-9999-4999-8999-999999999999"
        response = self.client.post(
            f"/api/characters/{CHARACTER}/references/attach",
            json=body,
        )
        self.assertEqual(response.status_code, 422)
        attach.assert_not_called()

    @patch("app.services.auth.get_settings", return_value=Settings(supabase_url="https://auth.example.test"))
    def test_missing_authentication_is_rejected(self, get_settings):
        app.dependency_overrides.clear()
        response = self.client.post(
            f"/api/characters/{CHARACTER}/references/attach",
            json=self.payload(),
        )
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
