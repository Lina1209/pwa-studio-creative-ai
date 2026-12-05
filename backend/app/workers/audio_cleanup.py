"""One-shot entrypoint for the leased audio cleanup reconciler.

This command is deliberately opt-in and does not start a scheduler or expose
an HTTP endpoint. An external scheduler may invoke it after a separate
operational review and explicit environment opt-in.
"""
from __future__ import annotations

import logging
import os
import sys

import httpx

from app.core.config import get_settings
from app.services.audio_cleanup_reconciler import reconcile_audio_cleanup_markers
from app.services.music_service import _headers, _rest

logger = logging.getLogger("pwa_studio.audio_cleanup_worker")


def _batch_size_from_env() -> int:
    raw = os.getenv("AUDIO_CLEANUP_BATCH_SIZE", "25")
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("AUDIO_CLEANUP_BATCH_SIZE must be an integer") from exc
    if not 1 <= value <= 100:
        raise ValueError("AUDIO_CLEANUP_BATCH_SIZE must be between 1 and 100")
    return value


def run_once(*, environ=None, settings_loader=None, reconciler=None) -> int:
    """Run one bounded batch. Return a process exit code; never log secrets."""
    env = os.environ if environ is None else environ
    if str(env.get("AUDIO_CLEANUP_WORKER_ENABLED", "")).strip().lower() != "true":
        logger.info("Audio cleanup worker is disabled; no work was attempted.")
        return 0

    try:
        batch_size = _batch_size_from_env() if environ is None else _parse_batch_size(
            env.get("AUDIO_CLEANUP_BATCH_SIZE", "25")
        )
        settings = (settings_loader or get_settings)()
        if not settings.supabase_url or not settings.supabase_service_role_key:
            logger.error("Audio cleanup worker is enabled but server storage configuration is incomplete.")
            return 2

        run_reconciler = reconciler or reconcile_audio_cleanup_markers
        stats = run_reconciler(
            settings,
            rest_call=_rest,
            storage_client_factory=httpx.Client,
            headers_factory=_headers,
            batch_size=batch_size,
        )
        # The reconciler returns counters and fixed alert codes only.
        logger.info("Audio cleanup batch finished: %s", stats)
        return 0
    except Exception as exc:
        # Avoid exception text: HTTP libraries may include URLs or response data.
        logger.error("Audio cleanup batch failed (%s).", type(exc).__name__)
        return 1


def _parse_batch_size(raw: object) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("AUDIO_CLEANUP_BATCH_SIZE must be an integer") from exc
    if not 1 <= value <= 100:
        raise ValueError("AUDIO_CLEANUP_BATCH_SIZE must be between 1 and 100")
    return value


def main() -> int:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    return run_once()


if __name__ == "__main__":
    sys.exit(main())
