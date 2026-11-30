import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.image_service import estimate_image, generate_and_store_image, get_owned_image_reference, set_image_favorite


class ImageServiceTests(unittest.TestCase):
    def test_1k_and_2k_quotes(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic portrait of a fictional creative studio mascot."
        one_k = estimate_image(settings, prompt, "1:1", "1K")
        two_k = estimate_image(settings, prompt, "1:1", "2K")
        self.assertEqual(one_k["estimated_cost_usd"], 0.067)
        self.assertEqual(two_k["estimated_cost_usd"], 0.101)
        self.assertTrue(one_k["can_generate"])

    def test_generation_disabled_until_paid_tier_is_verified(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="unverified")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        self.assertFalse(quote["can_generate"])

    def test_reference_image_changes_quote_and_is_not_persisted_as_plain_text(self):
        settings = Settings()
        prompt = "A cinematic portrait of a fictional studio mascot."
        a = estimate_image(settings, prompt, "1:1", "1K")
        b = estimate_image(settings, prompt, "1:1", "1K",
                            __import__("base64").b64encode(b"reference-one").decode(), "image/png")
        c = estimate_image(settings, prompt, "1:1", "1K",
                            __import__("base64").b64encode(b"reference-two").decode(), "image/png")
        self.assertNotEqual(a["quote_id"], b["quote_id"])
        self.assertNotEqual(b["quote_id"], c["quote_id"])
        self.assertTrue(b["reference_image_attached"])

    def test_rejects_unsupported_reference_image(self):
        settings = Settings()
        with self.assertRaises(HTTPException) as raised:
            estimate_image(settings, "A cinematic portrait of a fictional studio mascot.",
                           "1:1", "1K", "aGVsbG8=", "image/gif")
        self.assertEqual(raised.exception.status_code, 422)


    def test_same_prompt_receives_a_fresh_single_use_quote(self):
        settings = Settings()
        prompt = "A cinematic portrait of a fictional studio mascot."
        first = estimate_image(settings, prompt, "1:1", "1K")
        second = estimate_image(settings, prompt, "1:1", "1K")
        self.assertNotEqual(first["quote_id"], second["quote_id"])

    def test_quote_id_changes_when_prompt_changes(self):
        settings = Settings()
        a = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        b = estimate_image(settings, "A watercolor portrait of a fictional studio mascot.", "1:1", "1K")
        self.assertNotEqual(a["quote_id"], b["quote_id"])

    @patch("app.services.image_service._rest", side_effect=[[], False])
    @patch("app.services.image_service.create_generation_job")
    def test_sixth_daily_generation_is_blocked(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_image(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic portrait of a fictional studio mascot.",
                                     aspect_ratio="1:1", image_size="1K", quote_id=quote["quote_id"],
                                     quote_nonce=quote["quote_nonce"])
        self.assertEqual(raised.exception.status_code, 429)
        self.assertEqual(rest.call_args_list[-1].args[1], "POST")
        create_job.assert_not_called()

    @patch("app.services.image_service._rest", return_value=[{"id": "already-used"}])
    @patch("app.services.image_service.create_generation_job")
    def test_replayed_quote_is_rejected(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_image(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic portrait of a fictional studio mascot.",
                                     aspect_ratio="1:1", image_size="1K", quote_id=quote["quote_id"],
                                     quote_nonce=quote["quote_nonce"])
        self.assertEqual(raised.exception.status_code, 409)
        create_job.assert_not_called()

    @patch("app.services.image_service._rest", side_effect=[[{"id": "asset-1"}], None])
    def test_favorite_add_is_owner_scoped_and_idempotent(self, rest):
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        result = set_image_favorite(settings, "owner-1", "asset-1", True)
        self.assertEqual(result, {"asset_id": "asset-1", "is_favorite": True})
        self.assertEqual(rest.call_args_list[0].args[1], "GET")
        self.assertEqual(rest.call_args_list[0].kwargs["params"]["owner_id"], "eq.owner-1")
        self.assertEqual(rest.call_args_list[1].args[1], "POST")
        self.assertIn("merge-duplicates", rest.call_args_list[1].kwargs["headers"]["Prefer"])

    @patch("app.services.image_service._rest", side_effect=[[{"id": "asset-1"}], None])
    def test_unfavorite_removes_only_relation_not_media_asset(self, rest):
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        result = set_image_favorite(settings, "owner-1", "asset-1", False)
        self.assertEqual(result, {"asset_id": "asset-1", "is_favorite": False})
        self.assertEqual(rest.call_args_list[1].args[1], "DELETE")
        self.assertEqual(rest.call_args_list[1].args[2], "media_asset_favorites")
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["asset_id"], "eq.asset-1")

    @patch("app.services.image_service._rest", return_value=[])
    @patch("app.services.image_service.create_generation_job")
    @patch("app.services.image_service.generate_gemini_image")
    def test_foreign_or_missing_history_is_rejected_before_paid_generation(self, provider, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_image(
                settings, "owner-1", prompt="A cinematic portrait of a fictional studio mascot.",
                aspect_ratio="1:1", image_size="1K", quote_id=quote["quote_id"],
                quote_nonce=quote["quote_nonce"], version_group_id="00000000-0000-0000-0000-000000000099",
            )
        self.assertEqual(raised.exception.status_code, 404)
        rest.assert_called_once()
        provider.assert_not_called()
        create_job.assert_not_called()


    @patch("app.services.image_service._rest", return_value=[])
    def test_cannot_favorite_another_users_image(self, rest):
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            set_image_favorite(settings, "owner-1", "asset-owned-by-someone-else", True)
        self.assertEqual(raised.exception.status_code, 404)
        rest.assert_called_once()


    @patch("app.services.image_service._rest", side_effect=[[{"id": "collection-1"}], [{"id": "asset-1"}], None])
    def test_add_image_to_owned_collection_checks_both_owners(self, rest):
        from app.services.image_service import add_image_to_collection
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        result = add_image_to_collection(settings, "owner-1", "collection-1", "asset-1")
        self.assertTrue(result["added"])
        self.assertEqual(rest.call_args_list[0].kwargs["params"]["owner_id"], "eq.owner-1")
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["owner_id"], "eq.owner-1")
        self.assertEqual(rest.call_args_list[2].args[2], "media_asset_collection_items")

    @patch("app.services.image_service._rest", return_value=[])
    def test_cannot_add_another_users_asset_to_collection(self, rest):
        from app.services.image_service import add_image_to_collection
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            add_image_to_collection(settings, "owner-1", "collection-1", "asset-owned-by-other")
        self.assertEqual(raised.exception.status_code, 404)


    @patch("app.services.image_service.list_saved_images", return_value=[
        {"id": "asset-1"}, {"id": "asset-2"}, {"id": "asset-3"}
    ])
    @patch("app.services.image_service._rest", side_effect=[
        [{"id": "collection-1"}], [{"asset_id": "asset-2"}, {"asset_id": "asset-3"}]
    ])
    def test_collection_images_returns_only_collection_members(self, rest, list_images):
        from app.services.image_service import list_image_collection_assets
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        result = list_image_collection_assets(settings, "owner-1", "collection-1")
        self.assertEqual([item["id"] for item in result], ["asset-2", "asset-3"])
        self.assertEqual(rest.call_args_list[0].kwargs["params"]["owner_id"], "eq.owner-1")
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["collection_id"], "eq.collection-1")
        list_images.assert_called_once_with(settings, "owner-1", limit=60)

    @patch("app.services.image_service._rest", return_value=[])
    def test_cannot_open_another_users_collection(self, rest):
        from app.services.image_service import list_image_collection_assets
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            list_image_collection_assets(settings, "owner-1", "collection-owned-by-other")
        self.assertEqual(raised.exception.status_code, 404)


    @patch("app.services.image_service._rest", side_effect=[
        [{"id": "asset-1"}], [{"id": "group-1"}], None
    ])
    def test_create_version_history_starts_with_original_asset(self, rest):
        from app.services.image_service import create_image_version_group
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        result = create_image_version_group(settings, "owner-1", "asset-1", "Мой персонаж")
        self.assertEqual(result["version_count"], 1)
        self.assertEqual(rest.call_args_list[0].kwargs["params"]["owner_id"], "eq.owner-1")
        self.assertEqual(rest.call_args_list[2].kwargs["json_body"]["version_number"], 1)
        self.assertEqual(rest.call_args_list[2].kwargs["json_body"]["asset_id"], "asset-1")

    @patch("app.services.image_service._rest", side_effect=[
        [{"id": "group-1"}], [{"id": "asset-2"}], [], [{"version_number": 2}], None
    ])
    def test_add_image_version_increments_version_number_for_owned_assets(self, rest):
        from app.services.image_service import add_image_version
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        result = add_image_version(settings, "owner-1", "group-1", "asset-2", "Новый образ")
        self.assertEqual(result["version_number"], 3)
        self.assertEqual(rest.call_args_list[0].kwargs["params"]["owner_id"], "eq.owner-1")
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["owner_id"], "eq.owner-1")
        self.assertEqual(rest.call_args_list[4].kwargs["json_body"]["label"], "Новый образ")

    @patch("app.services.image_service._rest", return_value=[])
    def test_cannot_add_image_to_another_users_version_history(self, rest):
        from app.services.image_service import add_image_version
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            add_image_version(settings, "owner-1", "group-owned-by-other", "asset-1")
        self.assertEqual(raised.exception.status_code, 404)
        rest.assert_called_once()

    @patch("app.services.image_service.list_saved_images", return_value=[{"id": "asset-1", "image_url": "signed"}])
    @patch("app.services.image_service._rest", side_effect=[
        [{"id": "group-1"}], [{"asset_id": "asset-1", "version_number": 1, "label": "Оригинал"}]
    ])
    def test_list_versions_returns_only_owned_group_images(self, rest, list_images):
        from app.services.image_service import list_image_versions
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        result = list_image_versions(settings, "owner-1", "group-1")
        self.assertEqual(result[0]["image_url"], "signed")
        self.assertEqual(result[0]["version_number"], 1)
        list_images.assert_called_once_with(settings, "owner-1", limit=60)


    @patch("app.services.image_service._rest", return_value=[])
    @patch("app.services.image_service.httpx.Client")
    def test_private_reference_rejects_missing_or_foreign_asset_before_storage_read(self, client, rest):
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            get_owned_image_reference(settings, "owner-1", "asset-not-owned")
        self.assertEqual(raised.exception.status_code, 404)
        client.assert_not_called()
        self.assertEqual(rest.call_args.kwargs["params"]["owner_id"], "eq.owner-1")

    @patch("app.services.image_service._rest", return_value=[{
        "object_path": "another-owner/images/private.png",
        "mime_type": "image/png",
        "file_size_bytes": 1024,
    }])
    @patch("app.services.image_service.httpx.Client")
    def test_private_reference_rejects_object_path_outside_owner_prefix(self, client, rest):
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            get_owned_image_reference(settings, "owner-1", "asset-1")
        self.assertEqual(raised.exception.status_code, 404)
        client.assert_not_called()

    @patch("app.services.image_service._rest", return_value=[{
        "object_path": "owner-1/images/large.png",
        "mime_type": "image/png",
        "file_size_bytes": 5 * 1024 * 1024 + 1,
    }])
    @patch("app.services.image_service.httpx.Client")
    def test_private_reference_rejects_oversized_metadata_before_storage_read(self, client, rest):
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            get_owned_image_reference(settings, "owner-1", "asset-1")
        self.assertEqual(raised.exception.status_code, 413)
        client.assert_not_called()

    @patch("app.services.image_service._rest", return_value=[{
        "object_path": "owner-1/images/animated.gif",
        "mime_type": "image/gif",
        "file_size_bytes": 1024,
    }])
    @patch("app.services.image_service.httpx.Client")
    def test_private_reference_rejects_unsupported_mime_before_storage_read(self, client, rest):
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        with self.assertRaises(HTTPException) as raised:
            get_owned_image_reference(settings, "owner-1", "asset-1")
        self.assertEqual(raised.exception.status_code, 404)
        client.assert_not_called()


    @patch("app.services.image_service._rest", return_value=[{
        "object_path": "owner-1/images/streamed.png",
        "mime_type": "image/png",
        "file_size_bytes": 1024,
    }])
    @patch("app.services.image_service.httpx.Client")
    def test_private_reference_stops_stream_when_actual_body_exceeds_five_mb(self, client_class, rest):
        from unittest.mock import MagicMock
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        client = MagicMock()
        response = MagicMock()
        response.headers = {}
        response.iter_bytes.return_value = iter([b"x" * (5 * 1024 * 1024), b"y"])
        client_class.return_value.__enter__.return_value = client
        client.stream.return_value.__enter__.return_value = response

        with self.assertRaises(HTTPException) as raised:
            get_owned_image_reference(settings, "owner-1", "asset-1")

        self.assertEqual(raised.exception.status_code, 413)
        response.iter_bytes.assert_called_once()
        self.assertEqual(rest.call_args.kwargs["params"]["owner_id"], "eq.owner-1")

    @patch("app.services.image_service._rest", return_value=[{
        "object_path": "owner-1/images/small.png",
        "mime_type": "image/png",
        "file_size_bytes": 8,
    }])
    @patch("app.services.image_service.httpx.Client")
    def test_private_reference_returns_small_streamed_image(self, client_class, rest):
        from unittest.mock import MagicMock
        settings = Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test-role")
        client = MagicMock()
        response = MagicMock()
        response.headers = {}
        response.iter_bytes.return_value = iter([b"PNG", b"DATA"])
        client_class.return_value.__enter__.return_value = client
        client.stream.return_value.__enter__.return_value = response

        content, mime_type = get_owned_image_reference(settings, "owner-1", "asset-1")

        self.assertEqual(content, b"PNGDATA")
        self.assertEqual(mime_type, "image/png")
        client.stream.assert_called_once()


if __name__ == "__main__":
    unittest.main()
