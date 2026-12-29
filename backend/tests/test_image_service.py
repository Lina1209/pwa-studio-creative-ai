import unittest
from unittest.mock import patch
from uuid import UUID
from fastapi import HTTPException
from app.core.config import Settings
from app.services.image_service import estimate_image, generate_and_store_image

OWNER = "11111111-1111-4111-8111-111111111111"
PROMPT = "A cinematic portrait of a fictional creative studio mascot."

class ImageServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(gemini_api_key="server-test", gemini_api_tier="paid",
            gemini_image_model="gemini-test", supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test")
        self.reserve_patch = patch("app.services.image_service.reserve_creative_job_financials").start()
        self.finish_patch = patch("app.services.image_service.finish_creative_job_financials").start()
        self.balance_patch = patch("app.services.image_service.get_credit_balance",
                                   return_value={"available_credits": 100, "reserved_credits": 0}).start()

    def tearDown(self):
        patch.stopall()

    @patch("app.services.image_service._rest", return_value=None)
    def test_estimate_disables_generation_when_credit_balance_is_insufficient(self, rest):
        self.balance_patch.stop()
        with patch("app.services.image_service.get_credit_balance",
                   return_value={"available_credits": 6, "reserved_credits": 0}):
            quote = estimate_image(self.settings, OWNER, PROMPT, "1:1", "1K")
        self.assertEqual(quote["estimated_credits"], 7)
        self.assertEqual(quote["available_credits"], 6)
        self.assertFalse(quote["credits_sufficient"])
        self.assertFalse(quote["can_generate"])
        rest.assert_called_once()

    @patch("app.services.image_service._rest", return_value=None)
    def test_owner_estimate_ignores_internal_credit_balance_but_keeps_provider_quote(self, rest):
        self.settings.owner_user_id = OWNER
        self.balance_patch.stop()
        with patch("app.services.image_service.get_credit_balance") as balance:
            quote = estimate_image(self.settings, OWNER, PROMPT, "1:1", "1K")
        balance.assert_not_called()
        self.assertTrue(quote["owner_credit_exempt"])
        self.assertTrue(quote["credits_sufficient"])
        self.assertTrue(quote["can_generate"])
        self.assertEqual(quote["estimated_cost_usd"], 0.067)
        self.assertEqual(quote["available_credits"], 0)
        rest.assert_called_once()

    @patch("app.services.image_service._rest", return_value=None)
    def test_estimate_persists_uuid_quote_with_expiry(self, rest):
        quote = estimate_image(self.settings, OWNER, PROMPT, "1:1", "1K")
        UUID(quote["quote_id"])
        self.assertEqual(quote["estimated_cost_usd"], 0.067)
        self.assertEqual(quote["estimated_credits"], 7)
        self.assertEqual(quote["credit_price_version"], "usd-cent-v1")
        self.assertTrue(quote["credits_sufficient"])
        self.assertEqual(quote["available_credits"], 100)
        payload = rest.call_args.kwargs["body"]
        self.assertEqual(payload["owner_id"], OWNER)
        self.assertEqual(payload["model"], "gemini-test")
        self.assertIn("expires_at", payload)

    @patch("app.services.image_service.upload_media")
    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    def test_provider_runs_only_after_quote_consumed_and_upload_is_canonical(self, consume, generate, upload):
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        from app.services.image_provider import GeneratedImage
        generate.return_value = GeneratedImage(b"png-data", "image/png", "gemini-test")
        upload.return_value = {"id": "33333333-3333-4333-8333-333333333333",
                               "file_name": "generated.png", "file_type": "image/png", "metadata": {}}
        rest_calls = []
        def rest(settings, method, path, **kwargs):
            rest_calls.append((method, path, kwargs))
            if path == "generation_jobs":
                return [{"id": "22222222-2222-4222-8222-222222222222"}]
            if path == "media_assets":
                return [{"id": "33333333-3333-4333-8333-333333333333"}]
            return None
        with patch("app.services.image_service._rest", side_effect=rest):
            result = generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444")
        consume.assert_called_once()
        generate.assert_called_once()
        upload.assert_called_once()
        self.assertEqual(upload.call_args.kwargs["idempotency_key"], "gen-image:22222222-2222-4222-8222-222222222222")
        provenance = next(
            kwargs["body"]["metadata"]["provenance"]
            for method, path, kwargs in rest_calls
            if path == "media_assets" and method == "PATCH"
        )
        self.assertEqual(provenance["creator_user_id"], OWNER)
        self.assertEqual(provenance["created_by_user_id"], OWNER)
        self.assertEqual(provenance["studio"], "image")
        self.assertEqual(provenance["origin"], "generated")
        self.assertEqual(provenance["generation_job_id"], "22222222-2222-4222-8222-222222222222")
        self.assertFalse(provenance["rights_confirmed"])
        self.assertEqual(result["asset_id"], "33333333-3333-4333-8333-333333333333")
        self.reserve_patch.assert_called_once()
        reserve_kwargs = self.reserve_patch.call_args.kwargs
        self.assertEqual(reserve_kwargs["owner_id"], OWNER)
        self.assertEqual(reserve_kwargs["generation_job_id"], "22222222-2222-4222-8222-222222222222")
        self.assertEqual(reserve_kwargs["quote_id"], "44444444-4444-4444-8444-444444444444")
        self.assertEqual(reserve_kwargs["idempotency_key"], "44444444-4444-4444-8444-444444444444")
        self.assertEqual(reserve_kwargs["estimated_credits"], 7)
        self.assertEqual(reserve_kwargs["estimated_cost_usd"], 0.067)
        self.assertFalse(reserve_kwargs["operation_snapshot"]["owner_credit_exempt"])
        self.assertEqual(result["credits_charged"], 7)
        self.assertFalse(result["owner_credit_exempt"])
        self.finish_patch.assert_called_once_with(
            self.settings, quote_id="44444444-4444-4444-8444-444444444444",
            status="settled", actual_cost_usd=0.067, cost_basis="estimated",
            note="gemini_image_completed_estimated_cost_not_provider_reported_actual",
        )


    @patch("app.services.image_service.upload_media")
    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    def test_owner_generation_skips_internal_credit_reservation_but_keeps_provider_spend(
        self, consume, generate, upload
    ):
        self.settings.owner_user_id = OWNER
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        from app.services.image_provider import GeneratedImage
        generate.return_value = GeneratedImage(b"png-data", "image/png", "gemini-test")
        upload.return_value = {"id": "33333333-3333-4333-8333-333333333333",
                               "file_name": "generated.png", "file_type": "image/png", "metadata": {}}

        def rest(settings, method, path, **kwargs):
            if path == "generation_jobs":
                return [{"id": "22222222-2222-4222-8222-222222222222"}]
            if path == "media_assets":
                return [{"id": "33333333-3333-4333-8333-333333333333"}]
            return None

        with patch("app.services.image_service._rest", side_effect=rest):
            result = generate_and_store_image(
                self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444",
            )

        self.reserve_patch.assert_called_once()
        reserve_kwargs = self.reserve_patch.call_args.kwargs
        self.assertTrue(reserve_kwargs["operation_snapshot"]["owner_credit_exempt"])
        self.assertEqual(reserve_kwargs["estimated_cost_usd"], 0.067)
        self.assertEqual(result["credits_charged"], 0)
        self.assertTrue(result["owner_credit_exempt"])
        generate.assert_called_once()
        self.finish_patch.assert_called_once_with(
            self.settings, quote_id="44444444-4444-4444-8444-444444444444",
            status="settled", actual_cost_usd=0.067, cost_basis="estimated",
            note="gemini_image_completed_estimated_cost_not_provider_reported_actual",
        )



    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    @patch("app.services.image_service._rest", return_value=None)
    def test_provider_not_called_when_atomic_financial_reservation_fails(
        self, rest, consume, generate
    ):
        from app.services.image_service import reserve_creative_job_financials
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        self.settings.owner_user_id = OWNER
        self.reserve_patch.side_effect = HTTPException(status_code=503, detail="provider budget disabled")
        with self.assertRaises(HTTPException) as caught:
            generate_and_store_image(
                self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444",
            )
        self.assertEqual(caught.exception.status_code, 503)
        generate.assert_not_called()
        self.finish_patch.assert_not_called()
        failed_jobs = [
            call.kwargs["body"] for call in rest.call_args_list
            if call.kwargs.get("body", {}).get("error_code") == "financial_reservation_failed"
        ]
        self.assertTrue(failed_jobs)

    @patch("app.services.image_service.upload_media")
    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    def test_gemini_rate_limit_is_reported_as_429_and_job_is_marked(self, consume, generate, upload):
        from app.services.image_provider import ImageProviderError
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        generate.side_effect = ImageProviderError("provider rate limit", status_code=429)
        with patch("app.services.image_service._rest", return_value=None) as rest:
            with self.assertRaises(HTTPException) as caught:
                generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                    image_size="1K", quote_id="44444444-4444-4444-8444-444444444444")
        self.assertEqual(caught.exception.status_code, 429)
        self.finish_patch.assert_called_once_with(
            self.settings, quote_id="44444444-4444-4444-8444-444444444444",
            status="released", note="provider_definitively_rejected_request",
        )
        upload.assert_not_called()
        failed = [call.kwargs["body"] for call in rest.call_args_list
                  if call.kwargs.get("body", {}).get("status") == "failed"]
        self.assertTrue(failed)
        self.assertEqual(failed[0]["error_code"], "gemini_rate_limited")

    @patch("app.services.image_service.upload_media", side_effect=RuntimeError("storage down"))
    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    @patch("app.services.image_service._rest", return_value=None)
    def test_provider_cost_is_recorded_when_storage_fails_after_generation(
        self, rest, consume, generate, upload
    ):
        from app.services.image_provider import GeneratedImage
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        generate.return_value = GeneratedImage(b"png-data", "image/png", "gemini-test")
        with self.assertRaises(HTTPException) as caught:
            generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444")
        self.assertEqual(caught.exception.status_code, 502)
        failed = [call.kwargs["body"] for call in rest.call_args_list
                  if call.kwargs.get("body", {}).get("status") == "failed"]
        self.assertTrue(failed)
        self.assertNotIn("actual_cost_usd", failed[0])
        self.assertTrue(failed[0]["settings"]["provider_generation_completed"])
        self.assertEqual(failed[0]["error_code"], "image_storage_error")
        self.finish_patch.assert_called_once_with(
            self.settings, quote_id="44444444-4444-4444-8444-444444444444",
            status="settled", actual_cost_usd=0.067, cost_basis="estimated",
            note="provider_completed_storage_or_link_failure_estimated_cost",
        )

    @patch("app.services.image_service.upload_media", side_effect=RuntimeError("storage down"))
    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    @patch("app.services.image_service._rest", return_value=None)
    def test_failed_financial_settlement_is_not_mislabeled_as_settled(
        self, rest, consume, generate, upload
    ):
        from app.services.image_provider import GeneratedImage
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        generate.return_value = GeneratedImage(b"png-data", "image/png", "gemini-test")
        self.finish_patch.side_effect = HTTPException(status_code=503, detail="ledger unavailable")
        with self.assertRaises(HTTPException):
            generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444")
        failed = [call.kwargs["body"] for call in rest.call_args_list
                  if call.kwargs.get("body", {}).get("status") == "failed"]
        self.assertTrue(failed)
        self.assertTrue(failed[-1]["settings"]["provider_generation_completed"])
        self.assertEqual(failed[-1]["settings"]["credit_reservation_status"],
                         "held_for_reconciliation")
        self.finish_patch.assert_called_once()

    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    @patch("app.services.image_service._rest", return_value=None)
    def test_ambiguous_provider_503_keeps_credit_and_spend_reservations(
        self, rest, consume, generate
    ):
        from app.services.image_provider import ImageProviderError
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        generate.side_effect = ImageProviderError("provider unavailable", status_code=503)
        with self.assertRaises(HTTPException) as caught:
            generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444")
        self.assertEqual(caught.exception.status_code, 503)
        self.finish_patch.assert_called_once_with(
            self.settings, quote_id="44444444-4444-4444-8444-444444444444",
            status="uncertain", note="provider_outcome_requires_reconciliation",
        )
        failed = [call.kwargs["body"] for call in rest.call_args_list
                  if call.kwargs.get("body", {}).get("status") == "failed"]
        self.assertTrue(failed)
        self.assertEqual(failed[0]["settings"]["credit_reservation_status"],
                         "held_for_reconciliation")

    @patch("app.services.image_service._rest", return_value=None)
    def test_required_job_patch_fails_closed_when_no_row_is_confirmed(self, rest):
        from app.services.image_service import _patch_job
        with self.assertRaises(HTTPException) as caught:
            _patch_job(self.settings, OWNER, "22222222-2222-4222-8222-222222222222",
                       {"status": "succeeded"}, required=True)
        self.assertEqual(caught.exception.status_code, 502)
        self.assertEqual(rest.call_args.kwargs["prefer"], "return=representation")

    @patch("app.services.image_service._rest")
    def test_recovery_repairs_only_owner_scoped_pending_link(self, rest):
        from app.services.image_service import recover_image_media_link
        job_id = "22222222-2222-4222-8222-222222222222"
        asset_id = "33333333-3333-4333-8333-333333333333"
        rest.side_effect = [
            [{"id": job_id, "owner_id": OWNER, "status": "failed",
              "settings": {"media_asset_id": asset_id, "media_link_pending": True}}],
            [{"id": asset_id, "owner_id": OWNER, "generation_job_id": None, "metadata": {"source": "gemini_image"}}],
            [{"id": asset_id, "generation_job_id": None, "metadata": {"source": "gemini_image"}}],
            [{"id": job_id}],
        ]
        result = recover_image_media_link(self.settings, OWNER, job_id)
        self.assertTrue(result["recovered"])
        calls = rest.call_args_list
        self.assertEqual(calls[0].kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertEqual(calls[1].kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertEqual(calls[2].kwargs["body"]["generation_job_id"], job_id)
        provenance = calls[2].kwargs["body"]["metadata"]["provenance"]
        self.assertEqual(provenance["creator_user_id"], OWNER)
        self.assertEqual(provenance["origin"], "generated")
        self.assertEqual(provenance["studio"], "image")
        self.assertEqual(provenance["generation_job_id"], job_id)
        self.assertFalse(provenance["rights_confirmed"])
        self.assertFalse(calls[3].kwargs["body"]["settings"]["media_link_pending"])
        self.assertEqual(calls[3].kwargs["body"]["status"], "succeeded")

    @patch("app.services.image_service._rest")
    def test_recovery_uses_completed_upload_ledger_when_job_pointer_was_lost(self, rest):
        from app.services.image_service import recover_image_media_link
        job_id = "22222222-2222-4222-8222-222222222222"
        asset_id = "33333333-3333-4333-8333-333333333333"
        rest.side_effect = [
            [{"id": job_id, "owner_id": OWNER, "status": "failed", "settings": {"media_link_pending": True}}],
            [{"media_asset_id": asset_id, "state": "completed"}],
            [{"id": asset_id, "owner_id": OWNER, "generation_job_id": None, "metadata": {}}],
            [{"id": asset_id}],
            [{"id": job_id}],
        ]
        result = recover_image_media_link(self.settings, OWNER, job_id)
        self.assertTrue(result["recovered"])
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["idempotency_key"], f"eq.gen-image:{job_id}")
        self.assertEqual(rest.call_args_list[3].kwargs["params"]["or"],
                         f"(generation_job_id.is.null,generation_job_id.eq.{job_id})")
        recovered_provenance = rest.call_args_list[3].kwargs["body"]["metadata"]["provenance"]
        self.assertEqual(recovered_provenance["creator_user_id"], OWNER)
        self.assertEqual(recovered_provenance["origin"], "generated")
        self.assertEqual(recovered_provenance["generation_job_id"], job_id)
        self.assertEqual(rest.call_args_list[4].kwargs["params"]["settings->>media_asset_id"], "is.null")

    @patch("app.services.image_service._rest")
    def test_recovery_repairs_failed_job_after_success_response_was_lost(self, rest):
        from app.services.image_service import recover_image_media_link
        job_id = "22222222-2222-4222-8222-222222222222"
        asset_id = "33333333-3333-4333-8333-333333333333"
        rest.side_effect = [
            [{"id": job_id, "owner_id": OWNER, "status": "failed",
              "settings": {"media_asset_id": asset_id, "media_link_pending": False}}],
            [{"id": asset_id, "owner_id": OWNER, "generation_job_id": job_id, "metadata": {}}],
            [{"id": asset_id, "generation_job_id": job_id}],
            [{"id": job_id, "status": "succeeded"}],
        ]
        result = recover_image_media_link(self.settings, OWNER, job_id)
        self.assertTrue(result["recovered"])
        self.assertEqual(rest.call_args_list[3].kwargs["params"]["status"], "in.(failed,processing)")
        self.assertEqual(rest.call_args_list[3].kwargs["body"]["status"], "succeeded")

    @patch("app.services.image_service._rest")
    def test_recovery_rejects_missing_or_non_pending_job(self, rest):
        from app.services.image_service import recover_image_media_link
        rest.return_value = [{"id": "22222222-2222-4222-8222-222222222222",
                              "settings": {"media_link_pending": False}}]
        with self.assertRaises(HTTPException) as caught:
            recover_image_media_link(self.settings, OWNER, "22222222-2222-4222-8222-222222222222")
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(rest.call_count, 2)

    @patch("app.services.image_service._rest")
    def test_recovery_does_not_steal_asset_linked_to_another_job(self, rest):
        from app.services.image_service import recover_image_media_link
        job_id = "22222222-2222-4222-8222-222222222222"
        asset_id = "33333333-3333-4333-8333-333333333333"
        rest.side_effect = [
            [{"id": job_id, "settings": {"media_asset_id": asset_id, "media_link_pending": True}}],
            [{"id": asset_id, "generation_job_id": "44444444-4444-4444-8444-444444444444", "metadata": {}}],
        ]
        with self.assertRaises(HTTPException) as caught:
            recover_image_media_link(self.settings, OWNER, job_id)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(rest.call_count, 2)

    @patch("app.services.image_service._consume", side_effect=HTTPException(status_code=409, detail="used"))
    @patch("app.services.image_service.generate_gemini_image")
    def test_provider_not_called_when_quote_cannot_be_consumed(self, generate, consume):
        with self.assertRaises(HTTPException):
            generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444")
        generate.assert_not_called()
        self.reserve_patch.assert_not_called()
        self.finish_patch.assert_not_called()

    @patch("app.services.image_service.generate_gemini_image")
    def test_malformed_quote_id_is_rejected_before_provider_call(self, generate):
        with self.assertRaises(HTTPException) as caught:
            generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="not-a-uuid")
        self.assertEqual(caught.exception.status_code, 422)
        generate.assert_not_called()

    @patch("app.services.image_service.upload_media")
    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._consume")
    @patch("app.services.image_service._rest")
    def test_media_link_failure_keeps_uploaded_asset_and_recovery_pointer(
        self, rest, consume, generate, upload
    ):
        consume.return_value = {"generation_job_id": "22222222-2222-4222-8222-222222222222",
                                "estimated_cost_usd": 0.067}
        from app.services.image_provider import GeneratedImage
        generate.return_value = GeneratedImage(b"png-data", "image/png", "gemini-test")
        asset_id = "33333333-3333-4333-8333-333333333333"
        upload.return_value = {"id": asset_id, "file_name": "generated.png",
                               "file_type": "image/png", "metadata": {}}

        def fail_only_media_link(settings, method, path, **kwargs):
            if method == "PATCH" and path == "media_assets":
                raise RuntimeError("metadata link unavailable")
            if method == "PATCH" and path == "generation_jobs":
                return [{"id": "22222222-2222-4222-8222-222222222222"}]
            return None

        rest.side_effect = fail_only_media_link
        with self.assertRaises(HTTPException) as caught:
            generate_and_store_image(self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444")
        self.assertEqual(caught.exception.status_code, 502)
        upload.assert_called_once()
        job_patches = [call.kwargs.get("body", {}) for call in rest.call_args_list
                       if len(call.args) > 2 and call.args[1] == "PATCH"
                       and call.args[2] == "generation_jobs"]
        pending = [body["settings"] for body in job_patches
                   if body.get("settings", {}).get("media_link_pending") is True]
        self.assertTrue(pending)
        self.assertEqual(pending[0]["media_asset_id"], asset_id)
        failed = [body for body in job_patches if body.get("status") == "failed"]
        self.assertTrue(failed)
        self.assertEqual(failed[-1]["settings"]["media_asset_id"], asset_id)
        self.assertTrue(failed[-1]["settings"]["media_link_pending"])
        self.assertTrue(failed[-1]["settings"]["provider_generation_completed"])
        self.assertFalse(any(len(call.args) > 1 and call.args[1] == "DELETE"
                             for call in rest.call_args_list))


    @patch("app.services.image_service.ensure_project_owned", side_effect=HTTPException(status_code=404, detail="Project not found."))
    @patch("app.services.image_service._consume")
    @patch("app.services.image_service.generate_gemini_image")
    def test_unowned_project_is_rejected_before_quote_consumption_or_provider_call(
        self, generate, consume, ensure_project
    ):
        with self.assertRaises(HTTPException) as caught:
            generate_and_store_image(
                self.settings, OWNER, prompt=PROMPT, aspect_ratio="1:1",
                image_size="1K", quote_id="44444444-4444-4444-8444-444444444444",
                project_id="55555555-5555-4555-8555-555555555555",
            )
        self.assertEqual(caught.exception.status_code, 404)
        ensure_project.assert_called_once_with(
            self.settings, OWNER, "55555555-5555-4555-8555-555555555555"
        )
        consume.assert_not_called()
        generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
