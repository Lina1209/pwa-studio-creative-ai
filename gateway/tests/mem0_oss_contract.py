"""Contract integration against the pinned upstream Mem0 OSS REST server.

This uses synthetic owners and notes, an isolated pgvector database, and a local
OpenAI-compatible embedding stub. No real provider or user data is involved.
"""
from __future__ import annotations
import os,sys,uuid,time
from pathlib import Path
import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import Gateway,Upsert,DeleteNote,DeleteGeneration,Reconcile

BASE=os.environ.get("MEM0_TEST_URL","http://127.0.0.1:18888")
ADMIN=os.environ["MEM0_TEST_ADMIN_KEY"]
OWNER_A=uuid.UUID("11111111-1111-4111-8111-111111111111")
OWNER_B=uuid.UUID("22222222-2222-4222-8222-222222222222")
NOTE_A=uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
NOTE_B=uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
NOTE_C=uuid.UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
CLAIM=uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")

class LiveMem0Gateway(Gateway):
    def __init__(self):
        super().__init__({
            "MEM0_GATEWAY_ENABLED":"true",
            "SUPABASE_URL":"https://db.example.test",
            "SUPABASE_ALLOWED_AUTHORITY":"db.example.test",
            "SUPABASE_SERVICE_ROLE_KEY":"synthetic-db-key",
            "MEM0_BASE_URL":BASE,
            "MEM0_ALLOWED_AUTHORITY":"127.0.0.1:18888",
            "MEM0_API_KEY":ADMIN,
            "MEM0_GATEWAY_TLS_CERT":"synthetic",
            "MEM0_GATEWAY_TLS_KEY":"synthetic",
            "MEM0_GATEWAY_CLIENT_CA":"synthetic",
        })
        self.notes={
            (str(OWNER_A),str(NOTE_A)):{"content":"synthetic preference for tenant A","category":"preference"},
            (str(OWNER_B),str(NOTE_B)):{"content":"synthetic preference for tenant B","category":"preference"},
            (str(OWNER_A),str(NOTE_C)):{"content":"synthetic note for crash recovery","category":"preference"},
        }
        self.maps={}
        self.consent=True
    def check(self): return None
    def rpc(self,name,payload):
        owner=payload.get("p_user_id") or payload.get("p_owner_id")
        assistant=payload.get("p_assistant_id")
        note=payload.get("p_source_note_id")
        gen=payload.get("p_consent_generation")
        if name=="mem0_gateway_authorize_event":
            key=(str(owner),str(note)) if note else None
            row=self.notes.get(key) if key else None
            return {"authorized":True,"stale":not self.consent,"note_content":row["content"] if row else None,
                    "category":row["category"] if row else None,
                    "mapped_memory_id":self.maps.get((str(owner),assistant,str(note),gen)) if note else None}
        if name=="mem0_set_memory_map":
            self.maps[(str(owner),assistant,str(note),payload["p_consent_version"])]=payload["p_mem0_memory_id"]
            return True
        if name=="mem0_delete_memory_map":
            self.maps.pop((str(owner),assistant,str(note),payload["p_consent_version"]),None)
            return True
        if name=="mem0_clear_generation_map":
            for k in list(self.maps):
                if k[0]==str(owner) and k[1]==assistant and k[3]==payload["p_consent_version"]: self.maps.pop(k,None)
            return True
        raise AssertionError("unexpected RPC "+name)
    def dbreq(self,method,path,params=None,payload=None):
        if method=="GET" and path=="assistant_memories":
            owner=(params or {}).get("user_id","").removeprefix("eq.")
            assistant=(params or {}).get("assistant_id","").removeprefix("eq.")
            rows=[]
            for (u,n),v in self.notes.items():
                if u==owner: rows.append({"id":n,"category":v["category"],"content":v["content"]})
            return rows
        raise AssertionError("unexpected DB request "+method+" "+path)

def require(condition,message):
    if not condition: raise AssertionError(message)

def wait_ready():
    for _ in range(90):
        try:
            r=httpx.get(BASE+"/docs",timeout=2)
            if r.status_code==200:return
        except httpx.HTTPError: pass
        time.sleep(2)
    raise RuntimeError("Pinned Mem0 OSS REST server did not become ready.")

def run():
    wait_ready()
    gateway=LiveMem0Gateway()
    a=Upsert(event_id=1,claim_token=CLAIM,owner_id=OWNER_A,assistant_id="kati",note_id=NOTE_A,consent_generation=1)
    b=Upsert(event_id=2,claim_token=CLAIM,owner_id=OWNER_B,assistant_id="kati",note_id=NOTE_B,consent_generation=1)
    ra=gateway.upsert(a); rb=gateway.upsert(b)
    require(ra["outcome"]=="upserted" and rb["outcome"]=="upserted","create/upsert failed")
    ida=gateway.maps[(str(OWNER_A),"kati",str(NOTE_A),1)]
    idb=gateway.maps[(str(OWNER_B),"kati",str(NOTE_B),1)]
    require(ida!=idb,"tenants unexpectedly share a Mem0 item ID")
    require(gateway.verify(a,1,NOTE_A,ida),"tenant A item did not verify")
    cross_denied=False
    try: gateway.verify(b,1,NOTE_B,ida)
    except Exception: cross_denied=True
    require(cross_denied,"cross-tenant item verification was not denied")
    # Crash window: remote create succeeds, then mapping write fails.
    cbody=Upsert(event_id=5,claim_token=CLAIM,owner_id=OWNER_A,assistant_id="kati",note_id=NOTE_C,consent_generation=1)
    original_map_set=gateway.map_set
    failed={"once":False}
    def fail_first_map_set(*args,**kwargs):
        if not failed["once"]:
            failed["once"]=True
            raise RuntimeError("synthetic crash after remote upsert before mapping commit")
        return original_map_set(*args,**kwargs)
    gateway.map_set=fail_first_map_set
    try:
        gateway.upsert(cbody)
        raise AssertionError("injected mapping crash was not observed")
    except RuntimeError as exc:
        require("synthetic crash" in str(exc),"unexpected first-attempt error")
    gateway.map_set=original_map_set
    require(gateway.upsert(cbody)["outcome"]=="upserted","upsert retry after mapping crash failed")
    crows=[x for x in gateway.remote(cbody,1) if x.get("metadata",{}).get("source_note_id")==str(NOTE_C)]
    require(len(crows)==1,"upsert retry created duplicate remote memories")
    gateway.notes[(str(OWNER_A),str(NOTE_A))]["content"]="updated synthetic preference for tenant A"
    require(gateway.upsert(a)["outcome"]=="upserted","update failed")
    listed=gateway.remote(a,1)
    item=next((x for x in listed if x.get("id")==ida),None)
    require(item is not None,"updated item missing from scoped list")
    require("updated synthetic preference" in item.get("memory",""),"Mem0 REST update did not persist text")
    delete_body=DeleteNote(event_id=3,claim_token=CLAIM,owner_id=OWNER_A,assistant_id="kati",note_id=NOTE_A,consent_generation=1)
    original_map_del=gateway.map_del
    delete_failed={"once":False}
    def fail_first_map_del(*args,**kwargs):
        if not delete_failed["once"]:
            delete_failed["once"]=True
            raise RuntimeError("synthetic crash after remote delete before mapping cleanup")
        return original_map_del(*args,**kwargs)
    gateway.map_del=fail_first_map_del
    try:
        gateway.delete_note(delete_body)
        raise AssertionError("injected delete mapping crash was not observed")
    except RuntimeError as exc:
        require("synthetic crash" in str(exc),"unexpected delete first-attempt error")
    gateway.map_del=original_map_del
    deleted=gateway.delete_note(delete_body)
    require(deleted["outcome"]=="deleted","delete-note retry after mapping crash failed")
    aremote=gateway.remote(a,1)
    require(not [x for x in aremote if x.get("metadata",{}).get("source_note_id")==str(NOTE_A)],"delete-note left the selected tenant A item behind")
    require(len([x for x in aremote if x.get("metadata",{}).get("source_note_id")==str(NOTE_C)])==1,"delete-note damaged an unrelated note in tenant A")
    require(len(gateway.remote(b,1))==1,"tenant A deletion affected tenant B")
    generation_body=DeleteGeneration(event_id=4,claim_token=CLAIM,owner_id=OWNER_B,assistant_id="kati",target_generation=1,event_generation=2)
    original_rpc=gateway.rpc
    generation_failed={"once":False}
    def fail_generation_map_clear(name,payload):
        if name=="mem0_clear_generation_map" and not generation_failed["once"]:
            generation_failed["once"]=True
            raise RuntimeError("synthetic crash after namespace delete before mapping cleanup")
        return original_rpc(name,payload)
    gateway.rpc=fail_generation_map_clear
    try:
        gateway.delete_generation(generation_body)
        raise AssertionError("injected namespace mapping crash was not observed")
    except RuntimeError as exc:
        require("synthetic crash" in str(exc),"unexpected namespace first-attempt error")
    gateway.rpc=original_rpc
    generation=gateway.delete_generation(generation_body)
    require(generation["outcome"]=="generation_deleted","delete-generation retry after mapping crash failed")
    require(not gateway.remote(b,1),"delete-generation left tenant B memories behind")
    print("PASS: pinned Mem0 OSS CRUD, namespace deletion, tenant isolation, plus crash-retry idempotency after remote upsert/delete failures")

if __name__=="__main__": run()
