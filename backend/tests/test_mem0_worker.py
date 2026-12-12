import unittest
from types import SimpleNamespace
from unittest.mock import patch
from app.services.mem0_worker import Mem0OutboxWorker

OWNER="12345678-1234-4234-8234-123456789abc"
NOTE="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
CLAIM="dddddddd-dddd-4ddd-8ddd-dddddddddddd"

class FakeResponse:
    def __init__(self,payload=None):
        self.payload=payload; self.content=b"{}" if payload is not None else b""
    def raise_for_status(self): return None
    def json(self): return self.payload

class FakeGateway:
    ready=True
    def __init__(self): self.calls=[]
    def execute(self,operation,payload):
        self.calls.append((operation,payload))
        return {"accepted":True}

class Mem0WorkerGatewayTests(unittest.TestCase):
    def setUp(self):
        self.settings=SimpleNamespace(supabase_url="https://example.supabase.co",supabase_service_role_key="service-role-test-key")
        self.gateway=FakeGateway()
        self.worker=Mem0OutboxWorker(self.settings,self.gateway)

    @patch("app.services.mem0_worker.httpx.request")
    def test_upsert_sends_only_identifiers_to_gateway(self,request):
        request.side_effect=[
            FakeResponse([{"id":101,"user_id":OWNER,"assistant_id":"kati","event_type":"upsert_note","source_note_id":NOTE,"payload":{"consent_version":2},"claim_token":CLAIM}]),
            FakeResponse(True),
        ]
        result=self.worker.process_batch()
        self.assertEqual(result["completed"],1)
        self.assertEqual(result["outcomes"],{"note_upserted":1})
        operation,payload=self.gateway.calls[0]
        self.assertEqual(operation,"upsert")
        self.assertEqual(payload,{"event_id":101,"claim_token":CLAIM,"owner_id":OWNER,"assistant_id":"kati","note_id":NOTE,"consent_generation":2})
        self.assertFalse({"content","text","memory_id","mem0_memory_id"} & set(payload))
        self.assertEqual(request.call_count,2)

    @patch("app.services.mem0_worker.httpx.request")
    def test_namespace_reconcile_is_single_gateway_operation(self,request):
        request.side_effect=[
            FakeResponse([{"id":102,"user_id":OWNER,"assistant_id":"pixel","event_type":"sync_namespace","payload":{"consent_version":4},"claim_token":CLAIM}]),
            FakeResponse(True),
        ]
        result=self.worker.process_batch()
        self.assertEqual(result["completed"],1)
        self.assertEqual(self.gateway.calls,[("reconcile",{"event_id":102,"claim_token":CLAIM,"owner_id":OWNER,"assistant_id":"pixel","consent_generation":4,"cursor":None})])

    @patch("app.services.mem0_worker.httpx.request")
    def test_delete_namespace_carries_only_generation_pair(self,request):
        request.side_effect=[
            FakeResponse([{"id":103,"user_id":OWNER,"assistant_id":"kati","event_type":"delete_namespace","payload":{"consent_version":3,"target_consent_version":2},"claim_token":CLAIM}]),
            FakeResponse(True),
        ]
        result=self.worker.process_batch()
        self.assertEqual(result["completed"],1)
        self.assertEqual(self.gateway.calls,[("delete_generation",{"event_id":103,"claim_token":CLAIM,"owner_id":OWNER,"assistant_id":"kati","target_generation":2,"event_generation":3})])

    @patch("app.services.mem0_worker.httpx.request")
    def test_disabled_gateway_does_not_claim_queue(self,request):
        self.gateway.ready=False
        self.assertEqual(self.worker.process_batch(),{"claimed":0,"completed":0,"retried":0,"disabled":True})
        request.assert_not_called()
        self.assertEqual(self.gateway.calls,[])

    @patch("app.services.mem0_worker.httpx.request")
    def test_invalid_event_does_not_call_gateway_and_is_retried(self,request):
        request.side_effect=[
            FakeResponse([{"id":104,"user_id":OWNER,"assistant_id":"kati","event_type":"unknown","payload":{},"claim_token":CLAIM}]),
            FakeResponse("retry"),
        ]
        result=self.worker.process_batch()
        self.assertEqual(result["retried"],1)
        self.assertEqual(self.gateway.calls,[])

if __name__=="__main__": unittest.main()
