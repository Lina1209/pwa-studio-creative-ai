# Community action rate-limit rollout

Status: code and migration prepared for review; **not deployed and not applied to Supabase**.

## Atomic limits

The PostgreSQL RPC serializes each user/action pair with a transaction-scoped advisory lock. Limits are rolling windows:

| Action | Limit |
|---|---:|
| Public profile search | 12 per 60 seconds |
| Public profile view | 30 per 60 seconds |
| Report submission | 5 per 24 hours |
| Block/unblock actions | 10 per 60 seconds |

- Accepted attempts are recorded atomically before the application action.
- A rejected attempt returns HTTP 429 with `Retry-After`.
- If the database/RPC is unavailable, the action fails closed with HTTP 503.
- Rate events are pruned for the same user/action whenever that action is attempted again.
- The event table has RLS enabled, no client grants, and only the server service role can execute the RPC.

## Required rollout order

1. Inspect the live Supabase migration ledger and schema; confirm migration 0008 from the direct-message protection branch is applied first.
2. Review `0009_community_action_rate_limits.sql` for conflicts and existing object names.
3. Apply the migration in a controlled window.
4. Verify RLS, grants, and RPC execute ACLs from a non-service client and from the server service role.
5. Test every action at its limit and the next rejected request; test concurrent requests for the same user/action.
6. Deploy the backend only after the RPC is verified. Missing RPC intentionally blocks protected actions with HTTP 503.
7. Monitor 429/503 responses and rate-event table growth.

## Scope and limitations

- This limits activity per authenticated account. It is not device/IP fingerprinting and does not independently prevent a person from creating multiple accounts.
- It covers profile search, public profile views, report creation, and block/unblock. It does not yet limit notification reads, conversation listing, report review by admins, uploads, reactions, follows, or future public gallery actions.
- Limits are conservative starting values and should be adjusted only after legitimate usage is observed.
- A failed operation after rate admission still consumes its slot until the window expires. This is intentional to reduce retry abuse.

## Production safety

No live SQL, Render settings, secrets, deployment, or merge was performed.
