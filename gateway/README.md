# Private Mem0 Gateway

Separate service; never expose to browsers or the public internet.

- Uvicorn enforces mutual TLS and requires a client certificate signed by the dedicated worker-client CA.
- Use a CA dedicated to this worker identity; do not reuse a broad internal CA.
- The worker holds only its mTLS certificate/key, gateway CA bundle, and an exact `MEM0_GATEWAY_ALLOWED_AUTHORITY` pin matching the URL authority. Missing or mismatched pins fail closed.
- Only this service holds the Mem0 OSS admin key and Supabase service-role credential.
- Restrict ingress to the worker and egress to the configured Supabase and pinned Mem0 OSS hosts.
- The worker can call only POST /internal/v1/worker/process-batch with bounded limit/lease controls. The gateway itself claims, authorizes, processes and settles outbox events.
- Never log request bodies, note text, credentials, certificates or raw provider responses.
- Worker and gateway HTTP clients ignore ambient proxy environment variables; outbound destinations are exact-authority pinned and redirects are disabled.
- Worker batch request timeout is bounded at 120 seconds. Keep normal batch sizes small; the database lease is extended by authorization RPCs while a batch is processed.
- Remote writes and mapping writes are separate systems. Retries must be idempotent: an upsert retry discovers the source-note metadata before creating; deletion retries tolerate already-missing items/namespaces. Crash-window tests exercise remote-write-success/mapping-failure cases against the pinned Mem0 OSS server.

Required gateway environment: MEM0_GATEWAY_ENABLED=true, MEM0_GATEWAY_TLS_CERT, MEM0_GATEWAY_TLS_KEY, MEM0_GATEWAY_CLIENT_CA, SUPABASE_URL, SUPABASE_ALLOWED_AUTHORITY, SUPABASE_SERVICE_ROLE_KEY, MEM0_BASE_URL, MEM0_ALLOWED_AUTHORITY, MEM0_API_KEY. The configured exact Supabase and Mem0 authorities must match the allowlisted values; userinfo, query strings, fragments and Mem0 base paths are rejected.

Apply 0041_mem0_gateway_authorization.sql only after a separate approved production migration plan. Keep the gateway disabled until deployment and security review are explicitly approved.

Build: docker build -f gateway/Dockerfile -t pwa-mem0-gateway .
Expose port 8443 only on a private network. Do not deploy this branch automatically.
