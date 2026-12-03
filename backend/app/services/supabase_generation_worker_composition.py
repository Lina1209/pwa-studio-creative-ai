"""Composition root for the encrypted generation outbox repository.

This wires the service-role outbox RPC adapter to the trusted AES-GCM payload
loader. It deliberately does not construct or run a worker and never contacts
a generation provider.
"""
from __future__ import annotations

from typing import Callable

from app.core.config import Settings
from app.services.supabase_encrypted_generation_payload_loader import (
    build_supabase_encrypted_generation_payload_loader,
)
from app.services.supabase_generation_outbox_repository import (
    SupabaseGenerationOutboxRepository,
)


def build_supabase_generation_outbox_repository(
    settings: Settings,
    *,
    rpc_call: Callable[[str, dict], object] | None = None,
    timeout_seconds: float = 5.0,
) -> SupabaseGenerationOutboxRepository:
    """Build a fail-closed repository with encrypted payload loading.

    The same injected RPC transport is used by the outbox repository and the
    encrypted payload fetcher, which keeps tests deterministic. In production,
    both use server-side Supabase service-role configuration. No worker is
    started by this factory.
    """
    payload_loader = build_supabase_encrypted_generation_payload_loader(
        settings,
        rpc_call=rpc_call,
    )
    return SupabaseGenerationOutboxRepository(
        settings,
        job_loader=payload_loader,
        timeout_seconds=timeout_seconds,
        rpc_call=rpc_call,
    )
