# Generation settlement repository adapter — 2026-12-03

Added `backend/app/services/supabase_generation_settlement_repository.py` and focused unit tests.

The adapter:
- Sends only the typed, validated terminal-settlement command to the narrow `settle_generation_job` RPC.
- Uses server-side service-role configuration and existing service-role header helper; no key is exposed to clients.
- Supports an injected RPC transport for deterministic tests.
- Normalizes transport failures without returning response bodies or secret-bearing details.
- Returns only captured/released/exact-replay outcomes; conflicts, missing records, and unknown responses fail closed.
- Rejects estimated usage and malformed monetary/digest/output evidence before making an RPC call.

It does not poll providers, calculate tariff prices, upload output, start a worker, or connect to FastAPI. Provider evidence and durable media metadata must be supplied by a future trusted server-side orchestration layer.

Safety: proposed SQL remains unapplied; no live Supabase, Render, provider, payment or wallet state changed. No PR merge or deployment.
