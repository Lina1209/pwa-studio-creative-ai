import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas import VideoGenerationPrepareRequest
from app.services.video_generation_service import prepare_video_request, transition_video_job_state

OWNER = "11111111-1111-4111-8111-111111111111"
CHARACTER = "33333333-3333-4333-8333-333333333333"
ASSET = "44444444-4444-4444-8444-444444444444"


class VideoRequestSchemaTests(unittest.TestCase):
    def test_accepts_bounded_video_brief(self):
        payload = VideoGenerationPrepareRequest(
            prompt="A phoenix flies across a cinematic mountain landscape.",
            duration_seconds=30,
            resolution="1080p",
            rights_confirmed=True,
        )
        self.assertEqual(payload.duration_seconds, 30)
        self.assertEqual(payload.resolution, "1080p")

    def test_rejects_duration_outside_supported_contract(self):
        for duration in (0, 31):
            with self.subTest(duration=duration):
                with self.assertRaises(ValidationError):
                    VideoGenerationPrepareRequest(
                        prompt="A phoenix flies across a cinematic mountain landscape.",
                        duration_seconds=duration,
                        rights_confirmed=True,
                    )

    def test_rejects_more_than_eight_reference_assets(self):
        with self.assertRaises(ValidationError):
            VideoGenerationPrepareRequest(
                prompt="A phoenix flies across a cinematic mountain landscape.",
                reference_asset_ids=[f"asset-{i}" for i in range(9)],
                rights_confirmed=True,
            )


class VideoJobStateTransitionTests(unittest.TestCase):
    def test_valid_progression_and_fast_provider_completion(self):
        self.assertEqual(transition_video_job_state("quoted", "reserved"), "reserved")
        self.assertEqual(transition_video_job_state("reserved", "submitted"), "submitted")
        self.assertEqual(transition_video_job_state("submitted", "succeeded"), "succeeded")

    def test_repeated_webhook_state_is_idempotent(self):
        self.assertEqual(transition_video_job_state("processing", "processing"), "processing")
        self.assertEqual(transition_video_job_state("succeeded", "succeeded"), "succeeded")

    def test_uncertain_job_can_be_reconciled(self):
        self.assertEqual(transition_video_job_state("uncertain", "succeeded"), "succeeded")
        self.assertEqual(transition_video_job_state("uncertain", "failed"), "failed")

    def test_terminal_state_cannot_be_reopened(self):
        for target in ("quoted", "reserved", "submitted", "processing", "failed"):
            with self.subTest(target=target):
                with self.assertRaises(HTTPException) as caught:
                    transition_video_job_state("succeeded", target)
                self.assertEqual(caught.exception.status_code, 409)

    def test_invalid_state_is_rejected(self):
        with self.assertRaises(HTTPException) as caught:
            transition_video_job_state("unknown", "processing")
        self.assertEqual(caught.exception.status_code, 422)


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
    @patch("app.services.video_generation_service.ensure_project_owned", return_value=None)
    def test_prepare_without_references_is_provider_disabled_and_non_mutating(self, ensure_project, request):
        result = prepare_video_request(self.settings, OWNER, self.payload)
        self.assertEqual(result["status"], "prepared")
        self.assertFalse(result["provider_submission_enabled"])
        self.assertEqual(result["reference_assets"], [])
        self.assertIsNone(result["project_id"])
        ensure_project.assert_called_once_with(self.settings, OWNER, None)
        request.assert_not_called()

    @patch("app.services.video_generation_service._request")
    @patch("app.services.video_generation_service.ensure_project_owned", return_value="55555555-5555-4555-8555-555555555555")
    def test_prepare_preserves_verified_owned_project_without_provider_submission(self, ensure_project, request):
        project_id = "55555555-5555-4555-8555-555555555555"
        payload = self.payload.model_copy(update={"project_id": project_id})
        result = prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(result["project_id"], project_id)
        ensure_project.assert_called_once_with(self.settings, OWNER, project_id)
        self.assertFalse(result["provider_submission_enabled"])
        request.assert_not_called()

    @patch("app.services.video_generation_service._request")
    @patch("app.services.video_generation_service.ensure_project_owned", side_effect=HTTPException(status_code=404, detail="Project not found."))
    def test_unowned_project_is_rejected_before_reference_lookup(self, ensure_project, request):
        payload = self.payload.model_copy(update={
            "project_id": "55555555-5555-4555-8555-555555555555",
            "reference_asset_ids": [ASSET],
        })
        with self.assertRaises(HTTPException) as caught:
            prepare_video_request(self.settings, OWNER, payload)
        self.assertEqual(caught.exception.status_code, 404)
        ensure_project.assert_called_once()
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
    def test_rejects_webp_and_gif_references_before_admission(self, request):
        for mime_type in ("image/webp", "image/gif"):
            with self.subTest(mime_type=mime_type):
                request.return_value = [{
                    "id": ASSET, "file_name": "reference", "file_type": mime_type,
                }]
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
