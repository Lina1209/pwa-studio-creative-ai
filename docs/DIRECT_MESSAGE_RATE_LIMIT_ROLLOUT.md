# Direct-message rate-limit rollout

Status: implementation prepared for review; **not deployed and not applied to Supabase**.

## Behavior

- Enforces a rolling 60-second limit of 20 accepted send attempts per sender.
- Uses a PostgreSQL transaction-scoped advisory lock per sender, so concurrent requests cannot all pass a read-then-insert check.
- Different senders do not block one another.
- A rate-limited response returns HTTP 429 and a `Retry-After` header.
- If the RPC or Supabase store is unavailable, sending fails closed with HTTP 503.
- A rate slot is consumed before the message insert. If a later database operation fails, that slot remains consumed until it ages out; this is deliberately conservative and avoids retry storms.

## Required rollout order

1. Review `supabase/migrations/0008_atomic_direct_message_rate_limit.sql` against the live schema and migration ledger.
2. Apply the migration in a controlled window.
3. Verify the table has RLS enabled and no client grants/policies; verify only `service_role` can execute the RPC.
4. Test one sender at the limit, the next rejected request, retry-after timing, and concurrent sends from the same sender.
5. Test two different senders concurrently to confirm their limits are independent.
6. Deploy backend code only after the RPC is verified. Missing RPC intentionally blocks sends with HTTP 503 rather than bypassing protection.
7. Monitor 429/503 rates and retained rate-event rows. Old events are pruned for a sender whenever that sender sends again.

## Limitations

- This is a per-account throttle, not an IP/device fingerprint system; it does not by itself stop multi-account abuse or block evasion.
- It protects the direct-message send endpoint only. Profile search, reports, reactions, uploads, and future community actions need their own atomic limits.
- The rolling window is 60 seconds with a default cap of 20 accepted attempts. Tune only after observing legitimate traffic.
- The database migration and tests have not been executed against the live Supabase project.

## No production action taken

No live SQL, secrets, Render settings, deployment, or merge was performed.
