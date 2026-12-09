# Mem0 outbox worker — staged integration contract

The worker in `backend/app/services/mem0_worker.py` is a private job component, not an HTTP endpoint.

## Current behavior

- Claims a bounded batch through service-role-only public RPCs; the underlying queue and mapping tables remain in the private schema.
- Serializes claims per owner/assistant space, including namespace rebuild/deletion events, so independent worker processes cannot process the same space concurrently.
- Reads canonical notes from Supabase; queued content is never treated as authoritative.
- Re-checks consent and generation before each Mem0 HTTP request.
- Uses a separate Mem0 `user_id` namespace for each consent generation.
- Uses exact `source_note_id` reconciliation to make interrupted add/map operations recoverable.
- Namespace rebuilds reconcile orphaned PWA-tagged records by exact memory ID, while leaving untagged records untouched.
- Renews the queue lease before every remote Mem0 request; default batch size is one space to bound work.
- Stores mappings by owner, assistant, source note, and consent generation.
- Deletes only exact memory IDs or an exact old-generation namespace.
- Settles claims with lease tokens; retry/backoff and dead-letter handling remain in the database RPC.

## Run contract

The worker is not scheduled or exposed by the API. A private process may call:

```python
from app.core.config import get_settings
from app.services.mem0_worker import Mem0OutboxWorker

worker = Mem0OutboxWorker(get_settings())
result = worker.process_batch(limit=1, lease_seconds=600)
```

Do not run this until the migration chain is approved/applied, Mem0 OSS is deployed privately with authentication and HTTPS, and the operator explicitly enables `MEM0_ENABLED`. Keep the Mem0 server inaccessible from the public internet.

## Remaining release gates

1. Review the full migration chain from 0012 through 0031 on a disposable database and on a production-like Supabase staging project.
2. Confirm the deployed Mem0 OSS version's GET/list response shape and metadata retention with synthetic data only.
3. Run multi-process concurrency, lease expiry, opt-out/re-consent race, provider outage, and remote-delete recovery tests.
4. Add an operator-controlled private scheduler with bounded frequency, observability, and pause switch.
5. Validate data retention, user export/deletion, backups, and provider terms before any real user memory is synchronized.

No real Mem0 service, user memory, live Supabase database, Render deployment, or paid API was used by this implementation.
