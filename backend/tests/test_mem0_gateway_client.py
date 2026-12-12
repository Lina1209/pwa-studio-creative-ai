import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
from app.services.mem0_gateway_client import Mem0GatewayClient

class Response:
    content=b'{"accepted":true,"claimed":1,"completed":1,"retried":0}'
    def raise_for_status(self): pass
    def json(self): return {"accepted":True,"claimed":1,"completed":1,"retried":0}

def settings(**overrides):
    values={"mem0_enabled":True,"mem0_gateway_url":"https://mem0-gateway.internal","mem0_gateway_allowed_authority":"mem0-gateway.internal","mem0_gateway_client_cert":"/run/secrets/worker.crt","mem0_gateway_client_key":"/run/secrets/worker.key","mem0_gateway_ca_bundle":"/run/secrets/gateway-ca.crt"}
    values.update(overrides)
    return SimpleNamespace(**values)

class Mem0GatewayClientTests(unittest.TestCase):
    def test_enabled_gateway_requires_all_mtls_material(self):
        with self.assertRaises(HTTPException):
            Mem0GatewayClient(settings(mem0_gateway_client_key=None))
    def test_legacy_mem0_admin_settings_do_not_make_client_ready(self):
        client=Mem0GatewayClient(SimpleNamespace(mem0_enabled=False,mem0_base_url="http://mem0",mem0_api_key="legacy"))
        self.assertFalse(client.ready)
    def test_gateway_url_must_match_exact_pinned_authority(self):
        for url in ("http://mem0-gateway.internal","https://attacker.example","https://mem0-gateway.internal:9443","https://user:secret@mem0-gateway.internal","https://mem0-gateway.internal/path","https://mem0-gateway.internal/?next=attacker"):
            with self.subTest(url=url):
                self.assertFalse(Mem0GatewayClient(settings(mem0_gateway_url=url)).ready)
        self.assertFalse(Mem0GatewayClient(settings(mem0_gateway_allowed_authority=None)).ready)
    def test_batch_bounds_reject_boolean_and_out_of_range_values(self):
        for limit,lease in [(True,60),(0,60),(51,60),(1,9),(1,601)]:
            with self.subTest(limit=limit,lease=lease),self.assertRaises(ValueError):
                Mem0GatewayClient._validate(limit,lease)
    @patch("app.services.mem0_gateway_client.httpx.post")
    def test_fixed_batch_route_uses_mtls_and_no_redirects(self,post):
        post.return_value=Response()
        client=Mem0GatewayClient(settings())
        result=client.process_batch(limit=3,lease_seconds=240)
        self.assertEqual(result["completed"],1)
        args,kwargs=post.call_args
        self.assertEqual(args[0],"https://mem0-gateway.internal/internal/v1/worker/process-batch")
        self.assertEqual(kwargs["json"],{"limit":3,"lease_seconds":240})
        self.assertEqual(kwargs["cert"],("/run/secrets/worker.crt","/run/secrets/worker.key"))
        self.assertEqual(kwargs["verify"],"/run/secrets/gateway-ca.crt")
        self.assertFalse(kwargs["follow_redirects"])
        self.assertFalse(kwargs["trust_env"])
        self.assertNotIn("X-API-Key",kwargs["headers"])


    @patch("app.services.mem0_gateway_client.httpx.post")
    def test_gateway_client_does_not_send_anything_when_authority_pin_is_missing(self,post):
        client=Mem0GatewayClient(settings(mem0_gateway_allowed_authority=None))
        self.assertFalse(client.ready)
        result=client.process_batch()
        self.assertTrue(result["disabled"])
        post.assert_not_called()
\nif __name__=="__main__": unittest.main()
