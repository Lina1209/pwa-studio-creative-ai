import unittest
from datetime import datetime, timezone

from app.services.authorship_policy import build_asset_provenance, evaluate_publication


OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
JOB = "33333333-3333-4333-8333-333333333333"


class AuthorshipPolicyTests(unittest.TestCase):
    def provenance(self, **overrides):
        values = {
            "actor_id": OWNER,
            "studio": "music",
            "origin": "generated",
            "generation_job_id": JOB,
            "rights_confirmed": True,
            "likeness_consent": True,
            "voice_consent": True,
            "created_at": datetime(2026, 12, 11, tzinfo=timezone.utc),
        }
        values.update(overrides)
        return build_asset_provenance(**values)

    def test_creator_is_derived_from_authenticated_actor(self):
        row = self.provenance()
        self.assertEqual(row["creator_user_id"], OWNER)
        self.assertEqual(row["created_by_user_id"], OWNER)
        self.assertEqual(row["generation_job_id"], JOB)
        self.assertEqual(row["studio"], "music")

    def test_media_library_is_a_supported_upload_origin(self):
        row = build_asset_provenance(OWNER, "media_library", "uploaded")
        self.assertEqual(row["creator_user_id"], OWNER)
        self.assertEqual(row["studio"], "media_library")
        self.assertEqual(row["origin"], "uploaded")
        self.assertFalse(row["rights_confirmed"])

    def test_generated_asset_requires_job_and_upload_cannot_claim_job(self):
        with self.assertRaisesRegex(ValueError, "generation_job_required"):
            build_asset_provenance(OWNER, "image", "generated")
        with self.assertRaisesRegex(ValueError, "generation_job_not_allowed"):
            build_asset_provenance(OWNER, "image", "uploaded", generation_job_id=JOB)

    def test_unknown_studio_and_invalid_actor_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "unsupported_studio"):
            build_asset_provenance(OWNER, "unknown_module", "uploaded")
        with self.assertRaisesRegex(ValueError, "invalid_actor_id"):
            build_asset_provenance("not-a-uuid", "image", "uploaded")

    def test_publication_requires_same_authenticated_owner(self):
        row = self.provenance()
        result = evaluate_publication(OTHER, OWNER, row, moderation_status="approved")
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, "not_asset_creator")

    def test_publication_requires_rights_and_moderation(self):
        row = self.provenance(rights_confirmed=False)
        self.assertEqual(
            evaluate_publication(OWNER, OWNER, row, moderation_status="approved").reason,
            "rights_confirmation_required",
        )
        row = self.provenance()
        self.assertEqual(
            evaluate_publication(OWNER, OWNER, row, moderation_status="pending").reason,
            "moderation_approval_required",
        )

    def test_likeness_and_voice_consent_are_separate_gates(self):
        row = self.provenance(likeness_consent=False, voice_consent=False)
        self.assertEqual(
            evaluate_publication(
                OWNER, OWNER, row, moderation_status="approved",
                includes_third_party_likeness=True,
            ).reason,
            "likeness_consent_required",
        )
        self.assertEqual(
            evaluate_publication(
                OWNER, OWNER, row, moderation_status="approved",
                includes_cloned_or_identifiable_voice=True,
            ).reason,
            "voice_consent_required",
        )

    def test_publication_allowed_only_when_all_required_gates_pass(self):
        result = evaluate_publication(
            OWNER, OWNER, self.provenance(), moderation_status="approved",
            includes_third_party_likeness=True,
            includes_cloned_or_identifiable_voice=True,
        )
        self.assertTrue(result.allowed)
        self.assertEqual(result.reason, "publication_allowed")

    def test_unknown_moderation_state_denies(self):
        result = evaluate_publication(OWNER, OWNER, self.provenance(), moderation_status="unknown")
        self.assertFalse(result.allowed)


if __name__ == "__main__":
    unittest.main()
