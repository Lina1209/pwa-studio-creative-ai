import unittest
from types import SimpleNamespace
from app.services.mem0_worker import Mem0OutboxWorker

class FakeGateway:
    ready=True
    def __init__(self): self.calls=[]
    def process_batch(self,**kwargs):
        self.calls.append(kwargs)
        return {"accepted":True,"claimed":2,"completed":2,"retried":0}

class Mem0WorkerGatewayTests(unittest.TestCase):
    def test_worker_needs_no_supabase_or_mem0_admin_credentials(self):
        gateway=FakeGateway()
        worker=Mem0OutboxWorker(SimpleNamespace(),gateway)
        result=worker.process_batch(limit=4,lease_seconds=300)
        self.assertEqual(result,{"accepted":True,"claimed":2,"completed":2,"retried":0})
        self.assertEqual(gateway.calls,[{"limit":4,"lease_seconds":300}])
    def test_worker_delegates_only_bounded_batch_controls(self):
        gateway=FakeGateway()
        worker=Mem0OutboxWorker(SimpleNamespace(),gateway)
        worker.process_batch()
        self.assertEqual(gateway.calls,[{"limit":1,"lease_seconds":600}])

if __name__=="__main__": unittest.main()
