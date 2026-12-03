"""Composition root for the trusted encrypted generation payload loader.

This factory wires the service-role RPC fetcher to the AES-GCM loader. It
fails closed unless the dedicated server-side encryption key is configured.
It does not start workers or contact providers.
"""
from __future__ import annotations

from typing import Callable

from app.core.config import Settings
from app.services.encrypted_generation_payload_loader import (
    EncryptedGenerationPayloadLoader,
    GenerationPayloadLoadError,
)
from app.services.supabase_encrypted_generation_payload_fetcher import (
    SupabaseEncryptedGenerationPayloadFetcher,
)


def build_supabase_encrypted_generation_payload_loader(
    settings: Settings,
    *,
    rpc_call: Callable[[str, dict], object] | None = None,
) -> EncryptedGenerationPayloadLoader:
    """Build the encrypted loader using only server-side settings."""
    encoded_key = settings.generation_payload_encryption_key
    if not isinstance(encoded_key, str) or not encoded_key.strip():
        raise GenerationPayloadLoadError(
            "generation payload encryption key is not configured"
        )
    fetcher = SupabaseEncryptedGenerationPayloadFetcher(
        settings,
        rpc_call=rpc_call,
    )
    return EncryptedGenerationPayloadLoader(
        encoded_key=encoded_key,
        fetch_record=fetcher,
    )
