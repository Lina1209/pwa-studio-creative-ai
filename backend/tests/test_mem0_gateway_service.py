import importlib.util
from pathlib import Path
import unittest
import sys
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

ROOT=Path(__file__).resolve().parents[2]
SPEC=importlib.util.spec_from_file_location("private_mem0_gateway",ROOT/"gateway"/"app.py")
MODULE=importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name]=MODULE
SPEC.loader.exec_module(MODULE)

class GatewayTests(unittest.TestCase):
    def env(self,**extra):
        data={"MEM0_GATEWAY_ENABLED":"true","MEM0_GATEWAY_TLS_CERT":"/cert","MEM0_GATEWAY_TLS_KEY":"/key","MEM0_GATEWAY_CLIENT_CA":"/ca","SUPABASE_URL":"https://db.example","SUPABASE_ALLOWED_AUTHORITY":"db.example","SUPABASE_SERVICE_ROLE_KEY":"synthetic","MEM0_BASE_URL":"https://mem0.internal","MEM0_ALLOWED_AUTHORITY":"mem0.internal","MEM0_API_KEY":"synthetic-admin"}
        data.update(extra)
        return data
    def test_gateway_requires_explicit_enablement_and_all_credentials(self):
        self.assertFalse(MODULE.Gateway(self.env(MEM0_GATEWAY_ENABLED="false")).ready)
        self.assertFalse(MODULE.Gateway(self.env(MEM0_API_KEY="")).ready)
        self.assertTrue(MODULE.Gateway(self.env()).ready)
    def test_gateway_requires_https_and_exact_egress_pins(self):
        self.assertFalse(MODULE.Gateway(self.env(MEM0_BASE_URL="http://mem0.internal")).ready)
        self.assertFalse(MODULE.Gateway(self.env(SUPABASE_URL="http://db.example")).ready)
        self.assertFalse(MODULE.Gateway(self.env(MEM0_BASE_URL="https://attacker.example")).ready)
        self.assertFalse(MODULE.Gateway(self.env(SUPABASE_URL="https://attacker.example")).ready)
        self.assertFalse(MODULE.Gateway(self.env(MEM0_BASE_URL="https://user:secret@mem0.internal")).ready)
        self.assertFalse(MODULE.Gateway(self.env(MEM0_BASE_URL="https://mem0.internal:9443")).ready)
    def test_gateway_app_rejects_plain_http_even_if_mislaunched(self):
        response=TestClient(MODULE.app).get("/internal/health")
        self.assertEqual(response.status_code,421)
    def test_batch_model_rejects_claim_ids_note_text_and_arbitrary_fields(self):
        for extra in ({"event_id":99},{"owner_id":"12345678-1234-4234-8234-123456789abc"},{"content":"secret"},{"mem0_memory_id":"arbitrary"}):
            with self.subTest(extra=extra),self.assertRaises(ValidationError):
                MODULE.ProcessBatch(limit=1,lease_seconds=60,**extra)
    def test_gateway_claims_and_settles_batch_itself(self):
        g=MODULE.Gateway(self.env())
        calls=[]
        def fake_rpc(name,payload):
            calls.append((name,payload))
            if name=="mem0_claim_sync_events":
                return [{"id":55,"claim_token":"dddddddd-dddd-4ddd-8ddd-dddddddddddd"}]
            if name=="mem0_complete_sync_event": return True
            raise AssertionError(name)
        g.rpc=fake_rpc
        g.process_event=lambda event:"note_upserted"
        result=g.process_batch(MODULE.ProcessBatch(limit=2,lease_seconds=90))
        self.assertEqual(result,{"accepted":True,"claimed":1,"completed":1,"retried":0,"stale_claims":0,"outcomes":{"note_upserted":1}})
        self.assertEqual([x[0] for x in calls],["mem0_claim_sync_events","mem0_complete_sync_event"])
    def test_process_event_does_not_copy_outbox_note_text_into_worker_contract(self):
        g=MODULE.Gateway(self.env())
        captured=[]
        g.upsert=lambda body: captured.append(body) or {"accepted":True,"outcome":"upserted"}
        event={"id":56,"claim_token":"dddddddd-dddd-4ddd-8ddd-dddddddddddd","user_id":"12345678-1234-4234-8234-123456789abc","assistant_id":"kati","event_type":"upsert_note","source_note_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","payload":{"consent_version":2,"content":"legacy duplicated note text"}}
        self.assertEqual(g.process_event(event),"upserted")
        self.assertEqual(len(captured),1)
        self.assertFalse(hasattr(captured[0],"content"))
    def test_gateway_failures_return_claim_to_retry_queue(self):
        g=MODULE.Gateway(self.env())
        calls=[]
        def fake_rpc(name,payload):
            calls.append(name)
            if name=="mem0_claim_sync_events":
                return [{"id":57,"claim_token":"dddddddd-dddd-4ddd-8ddd-dddddddddddd"}]
            if name=="mem0_fail_sync_event": return "retry"
            raise AssertionError(name)
        g.rpc=fake_rpc
        def fail_event(_event): raise HTTPException(503,"synthetic unavailable")
        g.process_event=fail_event
        result=g.process_batch(MODULE.ProcessBatch(limit=1,lease_seconds=60))
        self.assertEqual(result["retried"],1)
        self.assertEqual(calls,["mem0_claim_sync_events","mem0_fail_sync_event"])
    def test_worker_payload_models_reject_note_text_and_mem0_ids(self):
        base={"event_id":1,"claim_token":"dddddddd-dddd-4ddd-8ddd-dddddddddddd","owner_id":"12345678-1234-4234-8234-123456789abc","assistant_id":"kati","note_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","consent_generation":1}
        for key in ("content","text","memory_id","mem0_memory_id","upstream_url"):
            with self.subTest(key=key), self.assertRaises(ValidationError):
                MODULE.Upsert(**{**base,key:"not-allowed"})
    def test_gateway_authorization_fails_closed_on_rpc_denial(self):
        g=MODULE.Gateway(self.env())
        g.rpc=lambda *_args,**_kwargs: {"authorized":False}
        body=MODULE.Upsert(event_id=1,claim_token="dddddddd-dddd-4ddd-8ddd-dddddddddddd",owner_id="12345678-1234-4234-8234-123456789abc",assistant_id="kati",note_id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",consent_generation=1)
        with self.assertRaises(HTTPException) as err:
            g.authorize(body,"upsert",body.note_id,1)
        self.assertEqual(err.exception.status_code,403)
    def test_missing_remote_item_is_treated_as_idempotent_delete(self):
        g=MODULE.Gateway(self.env())
        body=MODULE.DeleteNote(event_id=1,claim_token="dddddddd-dddd-4ddd-8ddd-dddddddddddd",owner_id="12345678-1234-4234-8234-123456789abc",assistant_id="kati",note_id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",consent_generation=1)
        g.authorize=lambda *_args,**_kwargs: {"authorized":True,"mapped_memory_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc"}
        g.remote=lambda *_args,**_kwargs: []
        g.verify=lambda *_args,**_kwargs: False
        deleted=[]
        g.map_del=lambda *_args,**_kwargs: deleted.append(True)
        result=g.delete_note(body)
        self.assertEqual(result,{"accepted":True,"outcome":"deleted"})
        self.assertEqual(deleted,[True])
    def test_gateway_verifies_tenant_and_source_before_remote_mutation(self):
        g=MODULE.Gateway(self.env())
        g.memreq=lambda *_args,**_kwargs: {"id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","user_id":"pwa:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa:kati:v1","agent_id":"kati","metadata":{"source_note_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","consent_version":1}}
        body=MODULE.Upsert(event_id=1,claim_token="dddddddd-dddd-4ddd-8ddd-dddddddddddd",owner_id="12345678-1234-4234-8234-123456789abc",assistant_id="kati",note_id="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",consent_generation=1)
        with self.assertRaises(HTTPException) as err:
            g.verify(body,1,body.note_id,"cccccccc-cccc-4ccc-8ccc-cccccccccccc")
        self.assertEqual(err.exception.status_code,404)


    def test_gateway_upstream_requests_ignore_ambient_proxy_environment(self):
        from unittest.mock import patch
        class Response:
            content=b"[]"
            def raise_for_status(self): return None
            def json(self): return []
        g=MODULE.Gateway(self.env())
        with patch("private_mem0_gateway.httpx.request",return_value=Response()) as request:
            g.dbreq("GET","assistant_memories")
            self.assertIs(request.call_args.kwargs["trust_env"],False)
            g.memreq("GET","/memories")
            self.assertIs(request.call_args.kwargs["trust_env"],False)

if __name__=="__main__": unittest.main()
