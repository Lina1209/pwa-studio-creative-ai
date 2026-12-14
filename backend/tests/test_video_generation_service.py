import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.schemas import VideoGenerationPrepareRequest
from app.services.video_generation_service import prepare_video_request

OWNER = "11111111-1111-4111-8111-111111111111"
CHARACTER = "33333333-3333-4333-8333-333333333333"
ASSET = "44444444-4444-4444-8444-444444444444"


class VideoGenerationPreparationTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-test-only",
        )
        self.payload = VideoGenerationPrepareRequest(
            prompt="A cinematic phoenix heroine rises above a distant mountain.",
            rights_confirmed=True,
        )

    @patch("app.services.video_generation_service._request")
    def test_prepare_without_references_is_provider_disabled_and_non_mutating(self, request):
        result = prepare_video_request(self.settings, OWNER, self.payload)
        self.assertEqual(result["status"], "prepared")
        self.assertFalse(result["provider_submission_enabled"])
        self.assertEqual(result["reference_assets"], [])
        request.assert_not_called()

    @patch("app.services.video_generation_service._request")
    def test_requires_rights_confirmation(self, request):
        payload = self.payload.model_copy(update={"rights_confirmed": False})
        with self.assertRaises(HTTPException) as caught:
            prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(caught.exception.status_code, 403)
        request.assert_not_called()

    @patch("app.services.video_generation_service._request")
    def test_real_person_requires_separate_likeness_consent(self, request):
        payload = self.payload.model_copy(update={"uses_real_person": True})
        with self.assertRaises(HTTPException) as caught:
            prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(caught.exception.status_code, 403)
        request.assert_not_called()

    @patch("app.services.video_generation_service._request")
    def test_voice_profile_requires_separate_voice_consent(self, request):
        payload = self.payload.model_copy(update={"voice_profile_id": "voice-123"})
        with self.assertRaises(HTTPException) as caught:
            prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(caught.exception.status_code, 403)
        request.assert_not_called()

    @patch("app.services.video_generation_service._request")
    @patch("app.services.video_generation_service._owned_character")
    def test_character_and_reference_are_owner_scoped_and_must_be_linked(self, character, request):
        character.return_value = {
            "id": CHARACTER, "name": "Ариана — Феникс",
            "description": "Phoenix heroine", "appearance_notes": "Fiery red hair",
            "is_archived": False,
        }
        request.side_effect = [
            [{"id": ASSET, "file_name": "ariana.png", "file_type": "image/png"}],
            [{"asset_id": ASSET}],
        ]
        payload = self.payload.model_copy(update={
            "character_id": CHARACTER, "reference_asset_ids": [ASSET],
        })
        result = prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(result["character"]["name"], "Ариана — Феникс")
        self.assertEqual(result["reference_assets"][0]["asset_id"], ASSET)
        self.assertEqual(character.call_args.args[1], OWNER)
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertFalse(result["provider_submission_enabled"])

    @patch("app.services.video_generation_service._request")
    def test_foreign_or_missing_asset_is_not_disclosed(self, request):
        request.return_value = []
        payload = self.payload.model_copy(update={"reference_asset_ids": [ASSET]})
        with self.assertRaises(HTTPException) as caught:
            prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertIn("not found", caught.exception.detail)
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch("app.services.video_generation_service._request")
    def test_rejects_video_as_character_reference(self, request):
        request.return_value = [{"id": ASSET, "file_name": "clip.mp4", "file_type": "video/mp4"}]
        payload = self.payload.model_copy(update={"reference_asset_ids": [ASSET]})
        with self.assertRaises(HTTPException) as caught:
            prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(caught.exception.status_code, 415)

    @patch("app.services.video_generation_service._request")
    def test_rejects_duplicate_reference_ids(self, request):
        payload = self.payload.model_copy(update={"reference_asset_ids": [ASSET, ASSET]})
        with self.assertRaises(HTTPException) as caught:
            prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(caught.exception.status_code, 422)
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
