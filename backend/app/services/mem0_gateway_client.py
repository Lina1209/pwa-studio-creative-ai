"""Narrow mTLS trigger client for the private Mem0 gateway.

The worker sends only bounded batch controls. It has no Supabase or Mem0 credential.
"""
from __future__ import annotations
import httpx
from urllib.parse import urlsplit
from fastapi import HTTPException

TIMEOUT_SECONDS=120.0

class Mem0GatewayClient:
    def __init__(self,settings):
        self.enabled=bool(getattr(settings,"mem0_enabled",False))
        self.base_url=(getattr(settings,"mem0_gateway_url",None) or "").rstrip("/")
        self.cert=getattr(settings,"mem0_gateway_client_cert",None)
        self.key=getattr(settings,"mem0_gateway_client_key",None)
        self.ca=getattr(settings,"mem0_gateway_ca_bundle",None)
        self.allowed_authority=(getattr(settings,"mem0_gateway_allowed_authority",None) or "").lower()
        parts=urlsplit(self.base_url)
        valid_url=bool(parts.scheme=="https" and parts.netloc and parts.netloc.lower()==self.allowed_authority
                       and not parts.username and not parts.password and parts.path in ("","/")
                       and not parts.query and not parts.fragment)
        self._ready=bool(self.enabled and self.base_url and self.cert and self.key and self.ca and self.allowed_authority and valid_url)
        if self.enabled and not self._ready:
            raise HTTPException(status_code=503,detail="Private memory gateway mTLS is not fully configured.")
    @property
    def ready(self): return self._ready
    @staticmethod
    def _validate(limit,lease_seconds):
        if isinstance(limit,bool) or not isinstance(limit,int) or not 1<=limit<=50:
            raise ValueError("invalid_batch_limit")
        if isinstance(lease_seconds,bool) or not isinstance(lease_seconds,int) or not 10<=lease_seconds<=600:
            raise ValueError("invalid_lease_seconds")
        return {"limit":limit,"lease_seconds":lease_seconds}
    def process_batch(self,*,limit=1,lease_seconds=600):
        if not self.ready:
            return {"claimed":0,"completed":0,"retried":0,"disabled":True}
        payload=self._validate(limit,lease_seconds)
        try:
            response=httpx.post(f"{self.base_url}/internal/v1/worker/process-batch",
                json=payload,cert=(self.cert,self.key),verify=self.ca,timeout=TIMEOUT_SECONDS,
                follow_redirects=False,trust_env=False,headers={"Content-Type":"application/json"})
            response.raise_for_status()
            data=response.json()
            if not isinstance(data,dict) or data.get("accepted") is not True:
                raise HTTPException(status_code=503,detail="Private memory gateway rejected the batch.")
            return data
        except HTTPException: raise
        except (httpx.HTTPError,ValueError) as exc:
            raise HTTPException(status_code=503,detail="Private memory gateway is temporarily unavailable.") from exc
