import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
from app.services.mem0_gateway_client import Mem0GatewayClient

OWNER="12345678-1234-4234-8234-123456789abc"
NOTE="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
CLAIM="dddddddd-dddd-4ddd-8ddd-dddddddddddd"

class Response:
    content=b'{"accepted":true}'
    def raise_for_status(self): pass
    def json(self): return {"accepted":True}

def settings(**overrides):
    values={"mem0_enabled":True,"mem0_gateway_url":"https://mem0-gateway.internal","mem0_gateway_client_cert":"/run/secrets/worker.crt","mem0_gateway_client_key":"/run/secrets/worker.key","mem0_gateway_ca_bundle":"/run/secrets/gateway-ca.crt"}
    values.update(overrides)
    return SimpleNamespace(**values)

class Mem0GatewayClientTests(unittest.TestCase):
    def test_enabled_gateway_requires_all_mtls_material(self):
        with self.assertRaises(HTTPException):
            Mem0GatewayClient(settings(mem0_gateway_client_key=None))

    def test_legacy_mem0_admin_settings_do_not_make_client_ready(self):
        client=Mem0GatewayClient(SimpleNamespace(mem0_enabled=False,mem0_base_url="http://mem0",mem0_api_key="legacy"))
        self.assertFalse(client.ready)

    def test_non_https_gateway_is_rejected(self):
        with self.assertRaises(HTTPException):
            Mem0GatewayClient(settings(mem0_gateway_url="http://gateway.internal"))

    def test_payload_rejects_note_text_and_arbitrary_mem0_ids(self):
        client=Mem0GatewayClient(settings())
        base={"event_id":1,"claim_token":CLAIM,"owner_id":OWNER,"assistant_id":"kati","note_id":NOTE,"consent_generation":1}
        for forbidden in ("content","text","memory_id","mem0_memory_id","upstream_url","path"):
            with self.subTest(forbidden=forbidden), self.assertRaises(ValueError):
                client._validate("upsert",{**base,forbidden:"not-allowed"})

    @patch("app.services.mem0_gateway_client.httpx.post")
    def test_fixed_operation_uses_mtls_and_no_redirects(self,post):
        post.return_value=Response()
        client=Mem0GatewayClient(settings())
        payload={"event_id":1,"claim_token":CLAIM,"owner_id":OWNER,"assistant_id":"kati","note_id":NOTE,"consent_generation":1}
        self.assertEqual(client.execute("upsert",payload),{"accepted":True})
        kwargs=post.call_args.kwargs
        self.assertEqual(kwargs["cert"],("/run/secrets/worker.crt","/run/secrets/worker.key"))
        self.assertEqual(kwargs["verify"],"/run/secrets/gateway-ca.crt")
        self.assertFalse(kwargs["follow_redirects"])
        self.assertNotIn("X-API-Key",kwargs["headers"])

if __name__=="__main__": unittest.main()
