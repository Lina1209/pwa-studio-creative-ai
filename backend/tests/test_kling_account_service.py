import unittest
from unittest.mock import Mock, patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services import kling_account_service as service


class KlingAccountBalanceTests(unittest.TestCase):
    def setUp(self):
        service._reset_cache_for_tests()
        self.settings = Settings(
            kling_api_key="test-key-never-return-this",
            kling_api_base_url="https://api-singapore.klingai.com",
        )

    def tearDown(self):
        service._reset_cache_for_tests()

    @patch("app.services.kling_account_service.httpx.get")
    def test_fetches_and_normalizes_resource_packs(self, get):
        response = Mock()
        response.json.return_value = {
            "code": 0,
            "data": {
                "code": 0,
                "resource_pack_subscribe_infos": [{
                    "resource_pack_name": "Video Pack",
                    "resource_pack_type": "decreasing_total",
                    "resource_pack_tier": "flagship",
                    "resource_pack_applicable_models": "Kling 4.0",
                    "total_quantity": 200,
                    "remaining_quantity": 118,
                    "purchase_time": 1726124664368,
                    "effective_time": 1726124664368,
                    "invalid_time": 1727366400000,
                    "status": "online",
                }],
            },
        }
        get.return_value = response

        result = service.get_kling_account_balance(self.settings)

        self.assertEqual(result["provider"], "kling")
        self.assertEqual(result["packages"][0]["remaining_quantity"], 118.0)
        self.assertEqual(result["packages"][0]["status"], "online")
        self.assertNotIn("test-key-never-return-this", str(result))
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer test-key-never-return-this")
        self.assertFalse(get.call_args.kwargs["follow_redirects"])

    @patch("app.services.kling_account_service.httpx.get")
    def test_caches_for_sixty_seconds_to_respect_qps(self, get):
        response = Mock()
        response.json.return_value = {"code": 0, "data": {"code": 0, "resource_pack_subscribe_infos": []}}
        get.return_value = response

        first = service.get_kling_account_balance(self.settings)
        second = service.get_kling_account_balance(self.settings)

        self.assertEqual(first, second)
        get.assert_called_once()

    @patch("app.services.kling_account_service.httpx.get")
    def test_missing_key_fails_closed_without_http(self, get):
        settings = Settings(kling_api_base_url="https://api-singapore.klingai.com")
        with self.assertRaises(HTTPException) as caught:
            service.get_kling_account_balance(settings)
        self.assertEqual(caught.exception.status_code, 503)
        get.assert_not_called()

    @patch("app.services.kling_account_service.httpx.get")
    def test_rejects_untrusted_api_host(self, get):
        settings = Settings(kling_api_key="secret", kling_api_base_url="https://attacker.example")
        with self.assertRaises(HTTPException) as caught:
            service.get_kling_account_balance(settings)
        self.assertEqual(caught.exception.status_code, 503)
        get.assert_not_called()

    @patch("app.services.kling_account_service.httpx.get")
    def test_rejects_custom_port_on_provider_host(self, get):
        settings = Settings(kling_api_key="secret", kling_api_base_url="https://api-singapore.klingai.com:8443")
        with self.assertRaises(HTTPException) as caught:
            service.get_kling_account_balance(settings)
        self.assertEqual(caught.exception.status_code, 503)
        get.assert_not_called()

    @patch("app.services.kling_account_service.httpx.get")
    def test_upstream_auth_or_network_error_is_sanitized(self, get):
        get.side_effect = httpx.ConnectError("secret provider detail")
        with self.assertRaises(HTTPException) as caught:
            service.get_kling_account_balance(self.settings)
        self.assertEqual(caught.exception.status_code, 503)
        self.assertNotIn("secret provider detail", str(caught.exception.detail))

    @patch("app.services.kling_account_service.httpx.get")
    def test_invalid_provider_payload_fails_closed(self, get):
        response = Mock()
        response.json.return_value = {"code": 0, "data": {"resource_pack_subscribe_infos": "unexpected"}}
        get.return_value = response
        with self.assertRaises(HTTPException) as caught:
            service.get_kling_account_balance(self.settings)
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
