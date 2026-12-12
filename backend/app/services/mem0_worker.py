"""Thin mTLS trigger for the private Mem0 gateway.

This worker deliberately has no Supabase service-role key and no Mem0 key.
The gateway claims, authorizes, processes and settles outbox events itself.
"""
from __future__ import annotations
from app.core.config import Settings
from app.services.mem0_gateway_client import Mem0GatewayClient

class Mem0WorkerError(RuntimeError):
    pass

class Mem0OutboxWorker:
    def __init__(self,settings:Settings,gateway:Mem0GatewayClient|None=None):
        self.gateway=gateway or Mem0GatewayClient(settings)
    def process_batch(self,*,limit:int=1,lease_seconds:int=600)->dict:
        return self.gateway.process_batch(limit=limit,lease_seconds=lease_seconds)
