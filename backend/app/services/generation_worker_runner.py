"""Explicitly gated, single-loop runner for the durable generation worker.

This module does not start threads, processes, schedulers, or FastAPI lifespan
hooks. A deployment must deliberately construct and invoke the runner from a
separate worker process after its operational prerequisites are configured.
"""
from __future__ import annotations

from dataclasses import dataclass
from threading import Event
from typing import Callable, Protocol

from app.services.generation_outbox_worker import (
    GenerationOutboxWorker,
    WorkerBatchResult,
)


class WaitStrategy(Protocol):
    def wait(self, timeout: float) -> bool: ...


@dataclass(frozen=True, slots=True)
class WorkerRunnerResult:
    batches: int = 0
    claimed: int = 0
    delivered: int = 0
    retried: int = 0
    unknown: int = 0
    failed_before_submit: int = 0
    stopped: bool = False


class GenerationWorkerRunner:
    """Run bounded batches serially; disabled by default and never auto-started."""

    def __init__(
        self,
        worker: GenerationOutboxWorker,
        *,
        enabled: bool = False,
        poll_interval_seconds: float = 2.0,
        max_batches: int = 100,
        wait: Callable[[float], bool] | None = None,
    ) -> None:
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be boolean")
        if isinstance(poll_interval_seconds, bool) or not isinstance(
            poll_interval_seconds, (int, float)
        ) or not 0.1 <= poll_interval_seconds <= 300:
            raise ValueError("poll_interval_seconds must be between 0.1 and 300")
        if isinstance(max_batches, bool) or not isinstance(max_batches, int) or not 1 <= max_batches <= 10000:
            raise ValueError("max_batches must be between 1 and 10000")
        self._worker = worker
        self._enabled = enabled
        self._poll_interval = float(poll_interval_seconds)
        self._max_batches = max_batches
        self._wait = wait or Event().wait

    def run(self, stop_event: Event) -> WorkerRunnerResult:
        """Run only when explicitly enabled; stop between batches without abandoning a batch."""
        if not isinstance(stop_event, Event):
            raise ValueError("stop_event must be a threading.Event")
        if not self._enabled:
            return WorkerRunnerResult(stopped=True)

        batches = claimed = delivered = retried = unknown = failed = 0
        while batches < self._max_batches and not stop_event.is_set():
            result: WorkerBatchResult = self._worker.run_once()
            batches += 1
            claimed += result.claimed
            delivered += result.delivered
            retried += result.retried
            unknown += result.unknown
            failed += result.failed_before_submit
            if stop_event.is_set() or batches >= self._max_batches:
                break
            # Empty batches still back off; the stop event interrupts the wait.
            if self._wait(self._poll_interval):
                break

        return WorkerRunnerResult(
            batches=batches,
            claimed=claimed,
            delivered=delivered,
            retried=retried,
            unknown=unknown,
            failed_before_submit=failed,
            stopped=stop_event.is_set() or batches >= self._max_batches,
        )
