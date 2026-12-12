from __future__ import annotations
import os
from uuid import UUID
from typing import Literal
from urllib.parse import urlsplit
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid")
class Common(Strict):
    event_id:int=Field(gt=0)
    claim_token:UUID
    owner_id:UUID
    assistant_id:Literal["kati","pixel","finance_auditor"]
class Upsert(Common):
    note_id:UUID
    consent_generation:int=Field(ge=0)
class Reconcile(Common):
    consent_generation:int=Field(ge=0)
    cursor:UUID|None=None
class DeleteNote(Common):
    note_id:UUID
    consent_generation:int=Field(ge=0)
class DeleteGeneration(Common):
    target_generation:int=Field(ge=0)
    event_generation:int=Field(ge=1)
class ProcessBatch(Strict):
    limit:int=Field(ge=1,le=50)
    lease_seconds:int=Field(ge=10,le=600)

class Gateway:
    def __init__(self,env=None):
        e=env or os.environ
        self.db=(e.get("SUPABASE_URL") or "").rstrip("/")
        self.dbkey=e.get("SUPABASE_SERVICE_ROLE_KEY")
        self.db_allowed_authority=(e.get("SUPABASE_ALLOWED_AUTHORITY") or "").lower()
        self.mem=(e.get("MEM0_BASE_URL") or "").rstrip("/")
        self.mem_allowed_authority=(e.get("MEM0_ALLOWED_AUTHORITY") or "").lower()
        self.memkey=e.get("MEM0_API_KEY")
        db_parts=urlsplit(self.db)
        mem_parts=urlsplit(self.mem)
        self.enabled=e.get("MEM0_GATEWAY_ENABLED","false").lower()=="true"
        self.cert=e.get("MEM0_GATEWAY_TLS_CERT")
        self.key=e.get("MEM0_GATEWAY_TLS_KEY")
        self.ca=e.get("MEM0_GATEWAY_CLIENT_CA")
        self.ready=bool(
            self.enabled and self.dbkey and self.memkey and self.cert and self.key and self.ca
            and db_parts.scheme=="https" and db_parts.hostname
            and db_parts.netloc.lower()==self.db_allowed_authority
            and not db_parts.username and not db_parts.password and not db_parts.query and not db_parts.fragment
            and mem_parts.scheme=="https" and mem_parts.netloc.lower()==self.mem_allowed_authority
            and not mem_parts.username and not mem_parts.password and not mem_parts.query and not mem_parts.fragment
            and mem_parts.path in ("","/")
        )
    def check(self):
        if not self.ready: raise HTTPException(503,"Memory gateway is disabled or not configured.")
    def dbreq(self,method,path,params=None,payload=None):
        self.check()
        try:
            r=httpx.request(method,f"{self.db}/rest/v1/{path}",headers={"apikey":self.dbkey,"Authorization":f"Bearer {self.dbkey}","Content-Type":"application/json"},params=params,json=payload,timeout=10,trust_env=False)
            r.raise_for_status()
            return r.json() if r.content else []
        except httpx.HTTPError as exc: raise HTTPException(503,"Canonical memory database unavailable.") from exc
    def rpc(self,name,payload): return self.dbreq("POST",f"rpc/{name}",payload=payload)
    def memreq(self,method,path,params=None,payload=None,allow_404=False):
        self.check()
        try:
            r=httpx.request(method,f"{self.mem}{path}",headers={"X-API-Key":self.memkey,"Content-Type":"application/json"},params=params,json=payload,timeout=10,follow_redirects=False,trust_env=False)
            if allow_404 and r.status_code == 404: return None
            r.raise_for_status()
            return r.json() if r.content else {}
        except httpx.HTTPError as exc: raise HTTPException(503,"Private memory store unavailable.") from exc
    def authorize(self,b,op,note=None,gen=None,target=None):
        r=self.rpc("mem0_gateway_authorize_event",{"p_event_id":b.event_id,"p_claim_token":str(b.claim_token),"p_owner_id":str(b.owner_id),"p_assistant_id":b.assistant_id,"p_operation":op,"p_source_note_id":str(note) if note else None,"p_consent_generation":gen,"p_target_generation":target})
        if isinstance(r,list) and len(r)==1:r=r[0]
        if not isinstance(r,dict) or r.get("authorized") is not True: raise HTTPException(403,"Memory event authorization failed.")
        return r
    @staticmethod
    def ns(b,g): return f"pwa:{b.owner_id}:{b.assistant_id}:v{g}"
    def remote(self,b,g):
        r=self.memreq("GET","/memories",params={"user_id":self.ns(b,g),"agent_id":b.assistant_id,"top_k":1000})
        rows=r if isinstance(r,list) else r.get("results",r.get("memories",[])) if isinstance(r,dict) else []
        if len(rows)>=1000: raise HTTPException(503,"Remote namespace exceeds safe reconciliation bound.")
        return [x for x in rows if isinstance(x,dict) and x.get("user_id")==self.ns(b,g) and x.get("agent_id")==b.assistant_id]
    def verify(self,b,g,note,mid):
        try: UUID(str(mid))
        except (ValueError,TypeError): raise HTTPException(404,"Memory item not found.")
        r=self.memreq("GET",f"/memories/{mid}",allow_404=True)
        if r is None: return False
        m=r.get("metadata") if isinstance(r,dict) else None
        if not isinstance(r,dict) or r.get("user_id")!=self.ns(b,g) or r.get("agent_id")!=b.assistant_id or not isinstance(m,dict) or m.get("source_note_id")!=str(note) or m.get("consent_version")!=g:
            raise HTTPException(404,"Memory item not found.")
        return True
    def map_set(self,b,note,mid,g):
        self.rpc("mem0_set_memory_map",{"p_user_id":str(b.owner_id),"p_assistant_id":b.assistant_id,"p_source_note_id":str(note),"p_mem0_memory_id":mid,"p_consent_version":g})
    def map_del(self,b,note,g):
        self.rpc("mem0_delete_memory_map",{"p_user_id":str(b.owner_id),"p_assistant_id":b.assistant_id,"p_source_note_id":str(note),"p_consent_version":g})
    def ensure_current(self,b,g,note=None):
        if isinstance(b,Reconcile):
            result=self.authorize(b,"reconcile",gen=g)
        else:
            result=self.authorize(b,"upsert",note,g)
        return None if result.get("stale") is True else result
    def upsert_remote(self,b,note,content,category,g,remote_cache=None):
        live=self.ensure_current(b,g,note)
        if live is None: return False
        if not isinstance(b,Reconcile):
            content=live.get("note_content")
            category=live.get("category")
            if not isinstance(content,str) or not content.strip() or not isinstance(category,str): return False
        rows=remote_cache if remote_cache is not None else self.remote(b,g)
        matches=[x for x in rows if isinstance(x.get("metadata"),dict) and x["metadata"].get("source_note_id")==str(note) and x["metadata"].get("consent_version")==g]
        meta={"source":"pwa_studio_canonical_note","source_note_id":str(note),"category":category,"consent_version":g}
        if matches:
            matches.sort(key=lambda x:str(x.get("id","")))
            mid=matches[0].get("id")
            if self.verify(b,g,note,mid):
                live=self.ensure_current(b,g,note)
                if live is None: return False
                if not isinstance(b,Reconcile):
                    content=live.get("note_content")
                    category=live.get("category")
                    if not isinstance(content,str) or not content.strip() or not isinstance(category,str): return False
                    meta={"source":"pwa_studio_canonical_note","source_note_id":str(note),"category":category,"consent_version":g}
                self.memreq("PUT",f"/memories/{mid}",payload={"text":content,"metadata":meta})
                for dup in matches[1:]:
                    if self.verify(b,g,note,dup.get("id")):
                        self.memreq("DELETE",f"/memories/{dup['id']}",allow_404=True)
            else:
                matches=[]
        if not matches:
            live=self.ensure_current(b,g,note)
            if live is None: return False
            if not isinstance(b,Reconcile):
                content=live.get("note_content")
                category=live.get("category")
                if not isinstance(content,str) or not content.strip() or not isinstance(category,str): return False
                meta={"source":"pwa_studio_canonical_note","source_note_id":str(note),"category":category,"consent_version":g}
            out=self.memreq("POST","/memories",payload={"messages":[{"role":"user","content":content}],"user_id":self.ns(b,g),"agent_id":b.assistant_id,"metadata":meta,"infer":False})
            rr=out.get("results",[]) if isinstance(out,dict) else []
            mid=rr[0].get("id") if rr and isinstance(rr[0],dict) else out.get("id") if isinstance(out,dict) else None
        if not isinstance(mid,str): raise HTTPException(503,"Memory store returned no stable identifier.")
        self.map_set(b,note,mid,g)
        return True
    def upsert(self,b):
        a=self.authorize(b,"upsert",b.note_id,b.consent_generation)
        if a.get("stale"): return {"accepted":True,"outcome":"stale"}
        text=a.get("note_content"); category=a.get("category")
        if not isinstance(text,str) or not text.strip() or not isinstance(category,str): raise HTTPException(503,"Canonical note unavailable.")
        if not self.upsert_remote(b,b.note_id,text,category,b.consent_generation):
            return {"accepted":True,"outcome":"stale"}
        return {"accepted":True,"outcome":"upserted"}
    def delete_note(self,b):
        a=self.authorize(b,"delete_note",b.note_id,b.consent_generation)
        if a.get("stale"): return {"accepted":True,"outcome":"stale"}
        ids=set()
        if a.get("mapped_memory_id"): ids.add(str(a["mapped_memory_id"]))
        for x in self.remote(b,b.consent_generation):
            m=x.get("metadata")
            if isinstance(m,dict) and m.get("source_note_id")==str(b.note_id) and x.get("id"): ids.add(str(x["id"]))
        for mid in ids:
            latest=self.authorize(b,"delete_note",b.note_id,b.consent_generation)
            if latest.get("stale"): return {"accepted":True,"outcome":"stale"}
            if self.verify(b,b.consent_generation,b.note_id,mid):
                self.memreq("DELETE",f"/memories/{mid}",allow_404=True)
        self.map_del(b,b.note_id,b.consent_generation)
        return {"accepted":True,"outcome":"deleted"}
    def reconcile(self,b):
        initial=self.authorize(b,"reconcile",gen=b.consent_generation)
        if initial.get("stale"): return {"accepted":True,"outcome":"stale"}
        notes=[]; cursor=b.cursor
        while True:
            live=self.authorize(b,"reconcile",gen=b.consent_generation)
            if live.get("stale"): return {"accepted":True,"outcome":"stale"}
            p={"select":"id,category,content","user_id":f"eq.{b.owner_id}","assistant_id":f"eq.{b.assistant_id}","order":"id.asc","limit":"250"}
            if cursor:p["id"]=f"gt.{cursor}"
            page=self.dbreq("GET","assistant_memories",params=p)
            if not isinstance(page,list): raise HTTPException(503,"Invalid canonical page.")
            if not page:break
            notes.extend(page)
            if len(notes)>5000:raise HTTPException(503,"Canonical namespace exceeds safe bound.")
            cursor=UUID(str(page[-1]["id"]))
            if len(page)<250:break
        keep=set()
        remote_cache=self.remote(b,b.consent_generation)
        for n in notes:
            nid=UUID(str(n["id"])); keep.add(str(nid))
            if not self.upsert_remote(b,nid,n["content"],n["category"],b.consent_generation,remote_cache=remote_cache):
                return {"accepted":True,"outcome":"stale"}
        for x in self.remote(b,b.consent_generation):
            m=x.get("metadata"); source=m.get("source_note_id") if isinstance(m,dict) else None
            if source and source not in keep:
                try:nid=UUID(str(source))
                except ValueError:continue
                live=self.authorize(b,"reconcile",gen=b.consent_generation)
                if live.get("stale"): return {"accepted":True,"outcome":"stale"}
                if self.verify(b,b.consent_generation,nid,x.get("id")):
                    self.memreq("DELETE",f"/memories/{x['id']}",allow_404=True)
                self.map_del(b,nid,b.consent_generation)
        return {"accepted":True,"outcome":"reconciled","notes":len(notes)}
    def delete_generation(self,b):
        self.authorize(b,"delete_generation",gen=b.event_generation,target=b.target_generation)
        self.memreq("DELETE","/memories",params={"user_id":self.ns(b,b.target_generation),"agent_id":b.assistant_id},allow_404=True)
        self.rpc("mem0_clear_generation_map",{"p_user_id":str(b.owner_id),"p_assistant_id":b.assistant_id,"p_consent_version":b.target_generation})
        return {"accepted":True,"outcome":"generation_deleted"}
    @staticmethod
    def event_generation(payload,key):
        value=payload.get(key)
        if isinstance(value,bool) or not isinstance(value,int) or value<0:
            raise ValueError("invalid_event_generation")
        return value
    def process_event(self,event):
        if not isinstance(event,dict): raise ValueError("invalid_claimed_event")
        event_id=event.get("id")
        if isinstance(event_id,bool) or not isinstance(event_id,int) or event_id<=0: raise ValueError("invalid_event_id")
        claim=UUID(str(event.get("claim_token")))
        owner=UUID(str(event.get("user_id")))
        assistant=event.get("assistant_id")
        if assistant not in {"kati","pixel","finance_auditor"}: raise ValueError("invalid_assistant_space")
        payload=event.get("payload") if isinstance(event.get("payload"),dict) else {}
        common={"event_id":event_id,"claim_token":claim,"owner_id":owner,"assistant_id":assistant}
        kind=event.get("event_type")
        if kind=="upsert_note":
            body=Upsert(**common,note_id=UUID(str(event.get("source_note_id"))),consent_generation=self.event_generation(payload,"consent_version"))
            return self.upsert(body).get("outcome","upserted")
        if kind=="sync_namespace":
            body=Reconcile(**common,consent_generation=self.event_generation(payload,"consent_version"),cursor=None)
            return self.reconcile(body).get("outcome","reconciled")
        if kind=="delete_note":
            body=DeleteNote(**common,note_id=UUID(str(event.get("source_note_id"))),consent_generation=self.event_generation(payload,"consent_version"))
            return self.delete_note(body).get("outcome","deleted")
        if kind=="delete_namespace":
            body=DeleteGeneration(**common,target_generation=self.event_generation(payload,"target_consent_version"),event_generation=self.event_generation(payload,"consent_version"))
            if body.target_generation+1!=body.event_generation: raise ValueError("invalid_delete_generation")
            return self.delete_generation(body).get("outcome","generation_deleted")
        raise ValueError("unknown_event_type")
    def process_batch(self,body):
        self.check()
        claimed=self.rpc("mem0_claim_sync_events",{"p_limit":body.limit,"p_lease_seconds":body.lease_seconds})
        if not isinstance(claimed,list): raise HTTPException(503,"Queue claim response is invalid.")
        completed=retried=stale=0
        outcomes={}
        for event in claimed:
            if not isinstance(event,dict):
                retried+=1
                continue
            event_id=event.get("id")
            token=event.get("claim_token")
            try:
                outcome=self.process_event(event)
                done=self.rpc("mem0_complete_sync_event",{"p_event_id":event_id,"p_claim_token":token})
                if done is True:
                    completed+=1
                    outcomes[outcome]=outcomes.get(outcome,0)+1
                else:
                    stale+=1
            except Exception as exc:
                try:
                    code=("gateway_authorization_denied" if isinstance(exc,HTTPException) and exc.status_code==403
                          else "mem0_gateway_unavailable" if isinstance(exc,HTTPException) and exc.status_code>=500
                          else "invalid_event_payload" if isinstance(exc,(ValueError,TypeError,KeyError))
                          else "worker_error")
                    self.rpc("mem0_fail_sync_event",{"p_event_id":event_id,"p_claim_token":token,"p_error_code":code})
                except Exception:
                    pass
                retried+=1
        return {"accepted":True,"claimed":len(claimed),"completed":completed,"retried":retried,"stale_claims":stale,"outcomes":outcomes}

gateway=Gateway()
app=FastAPI(title="Private Mem0 Gateway",docs_url=None,redoc_url=None,openapi_url=None)

@app.middleware("http")
async def require_tls_transport(request: Request, call_next):
    if request.scope.get("scheme") != "https":
        return JSONResponse(status_code=421,content={"detail":"Mutual TLS transport is required."})
    return await call_next(request)
@app.get("/internal/health")
def health(): return {"ok":gateway.ready}
@app.post("/internal/v1/worker/process-batch")
def process_batch(b:ProcessBatch): return gateway.process_batch(b)
