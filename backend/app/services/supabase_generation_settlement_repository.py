"""Service-role RPC adapter for atomic generation settlement.

This adapter only submits already verified terminal evidence. It never polls
providers, calculates prices, uploads output, or reads secrets from elsewhere.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
import httpx

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


class GenerationSettlementPersistenceError(RuntimeError):
    """Settlement RPC failed, conflicted, or returned an invalid response."""


@dataclass(frozen=True)
class GenerationSettlementCommand:
    job_id: str
    owner_id: str
    settlement_key: str
    provider_job_id: str
    provider_terminal_status: str
    usage_digest: str
    tariff_snapshot_digest: str
    actual_customer_credits: int
    provider_cost_micro_usd: int
    output_sha256: str | None = None
    media_asset_id: str | None = None
    usage_is_estimated: bool = False

    def __post_init__(self) -> None:
        for name in ("job_id", "owner_id", "settlement_key", "provider_job_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if self.provider_terminal_status not in {"succeeded", "failed", "cancelled"}:
            raise ValueError("provider terminal status is invalid")
        for name in ("usage_digest", "tariff_snapshot_digest"):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise ValueError(f"{name} must be a lowercase SHA-256 digest")
        if self.usage_is_estimated is not False:
            raise ValueError("estimated usage cannot be settled")
        for name in ("actual_customer_credits", "provider_cost_micro_usd"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.provider_terminal_status == "succeeded":
            if not self.output_sha256 or len(self.output_sha256) != 64 or any(
                c not in "0123456789abcdef" for c in self.output_sha256
            ) or not self.media_asset_id:
                raise ValueError("successful settlement requires output digest and media asset")
        elif self.actual_customer_credits != 0 or self.provider_cost_micro_usd != 0 or self.output_sha256 or self.media_asset_id:
            raise ValueError("failed/cancelled settlement requires confirmed zero usage and no output")


class SupabaseGenerationSettlementRepository:
    def __init__(
        self, settings: Settings, *, timeout_seconds: float = 5.0,
        rpc_call: Callable[[str, dict], object] | None = None,
    ) -> None:
        self._settings = settings
        self._timeout_seconds = timeout_seconds
        self._rpc_call = rpc_call

    def _rpc(self, payload: dict) -> object:
        try:
            if self._rpc_call is not None:
                return self._rpc_call("settle_generation_job", payload)
            if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
                raise GenerationSettlementPersistenceError("generation settlement is not configured")
            url = self._settings.supabase_url.rstrip("/") + "/rest/v1/rpc/settle_generation_job"
            headers = service_role_headers(self._settings.supabase_service_role_key, prefer=None)
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                return response.json()
        except GenerationSettlementPersistenceError:
            raise
        except Exception as exc:
            raise GenerationSettlementPersistenceError("generation settlement RPC unavailable") from exc

    def settle(self, command: GenerationSettlementCommand) -> str:
        if not isinstance(command, GenerationSettlementCommand):
            raise ValueError("a validated GenerationSettlementCommand is required")
        payload = {
            "p_job_id": command.job_id,
            "p_owner_id": command.owner_id,
            "p_settlement_key": command.settlement_key,
            "p_provider_job_id": command.provider_job_id,
            "p_provider_terminal_status": command.provider_terminal_status,
            "p_usage_digest": command.usage_digest,
            "p_usage_is_estimated": command.usage_is_estimated,
            "p_tariff_snapshot_digest": command.tariff_snapshot_digest,
            "p_actual_customer_credits": command.actual_customer_credits,
            "p_provider_cost_micro_usd": command.provider_cost_micro_usd,
            "p_output_sha256": command.output_sha256,
            "p_media_asset_id": command.media_asset_id,
        }
        result = self._rpc(payload)
        if isinstance(result, list):
            if len(result) != 1:
                raise GenerationSettlementPersistenceError("invalid settlement RPC scalar response")
            result = result[0]
        if result not in {
            "captured", "released", "already_settled", "settlement_conflict",
            "provider_or_job_state_conflict", "hold_or_tariff_conflict",
            "wallet_account_missing", "job_not_found", "hold_not_found",
        }:
            raise GenerationSettlementPersistenceError("invalid settlement RPC outcome")
        if result in {
            "settlement_conflict", "provider_or_job_state_conflict",
            "hold_or_tariff_conflict", "wallet_account_missing", "job_not_found",
            "hold_not_found",
        }:
            raise GenerationSettlementPersistenceError(f"generation settlement rejected: {result}")
        return result
