"""PostgreSQL repository for the private media deletion worker.

All SQL targets the disposable-schema contract by default. Production schema
names are intentionally not configurable by user/job input; a future staging
implementation must be separately reviewed against its migration and grants.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Sequence

from app.services.media_deletion_lifecycle import (
    AssetDeletionState,
    DeletionEvent,
    DeletionEventState,
    DeletionLifecycle,
)
from app.services.media_deletion_worker_cycle import ClaimedDeletion


class PostgresMediaDeletionRepository:
    """Atomic claim/finalize adapter using an injected psycopg-compatible factory."""

    def __init__(self, connection_factory: Callable[[], object]):
        self._connection_factory = connection_factory

    def claim_batch(
        self,
        *,
        now: datetime,
        batch_size: int,
        lease_seconds: int,
        lease_token_factory: Callable[[], str],
    ) -> Sequence[ClaimedDeletion]:
        if batch_size < 1 or batch_size > 100 or lease_seconds < 1:
            raise ValueError("invalid claim bounds")

        claimed_items: list[ClaimedDeletion] = []
        with self._connection_factory() as conn:
            with conn.transaction():
                rows = conn.execute(
                    """
                    SELECT id
                    FROM media_delete_test.outbox
                    WHERE (
                        state IN ('pending', 'retry') AND available_at <= %s
                    ) OR (
                        state = 'processing' AND lease_expires_at <= %s
                    )
                    ORDER BY available_at, id
                    FOR UPDATE SKIP LOCKED
                    LIMIT %s
                    """,
                    (now, now, batch_size),
                ).fetchall()

                for (event_id,) in rows:
                    token = lease_token_factory()
                    if not token:
                        raise ValueError("lease token factory returned an empty token")
                    row = conn.execute(
                        """
                        UPDATE media_delete_test.outbox
                        SET state='processing',
                            attempt_count=attempt_count + 1,
                            lease_token=%s,
                            lease_expires_at=%s + (%s * interval '1 second'),
                            lease_generation=lease_generation + 1
                        WHERE id=%s
                        RETURNING id, asset_id, owner_id, state, attempt_count,
                                  available_at, lease_token, lease_expires_at,
                                  lease_generation
                        """,
                        (token, now, lease_seconds, event_id),
                    ).fetchone()
                    if row is None:
                        raise RuntimeError("locked outbox row disappeared")
                    (
                        returned_id, asset_id, owner_id, state, attempts,
                        available_at, lease_token, lease_expires_at, generation,
                    ) = row
                    lifecycle_row = conn.execute(
                        """
                        SELECT l.state, a.object_path
                        FROM media_delete_test.lifecycle l
                        JOIN media_delete_test.assets a
                          ON a.id=l.asset_id AND a.owner_id=l.owner_id
                        WHERE l.asset_id=%s AND l.owner_id=%s
                        """,
                        (asset_id, owner_id),
                    ).fetchone()
                    if lifecycle_row is None:
                        raise RuntimeError("deletion lifecycle or asset row is missing")
                    lifecycle_state, object_path = lifecycle_row
                    claimed_items.append(
                        ClaimedDeletion(
                            event=DeletionEvent(
                                event_id=str(returned_id),
                                asset_id=str(asset_id),
                                owner_id=str(owner_id),
                                state=DeletionEventState(state),
                                attempt_count=attempts,
                                available_at=available_at,
                                lease_token=lease_token,
                                lease_expires_at=lease_expires_at,
                                lease_generation=generation,
                            ),
                            lifecycle=DeletionLifecycle(
                                asset_id=str(asset_id),
                                owner_id=str(owner_id),
                                state=AssetDeletionState(lifecycle_state),
                            ),
                            object_path=object_path,
                        )
                    )
        return claimed_items

    def commit_finalization(
        self,
        *,
        claimed: ClaimedDeletion,
        event: DeletionEvent,
        lifecycle: DeletionLifecycle,
        now: datetime,
    ) -> bool:
        original = claimed.event
        with self._connection_factory() as conn:
            with conn.transaction():
                updated = conn.execute(
                    """
                    UPDATE media_delete_test.outbox
                    SET state=%s, attempt_count=%s, available_at=%s,
                        lease_token=NULL, lease_expires_at=NULL
                    WHERE id=%s AND state='processing'
                      AND lease_token=%s AND lease_generation=%s
                      AND lease_expires_at > %s
                    """,
                    (
                        event.state.value,
                        event.attempt_count,
                        event.available_at or now,
                        original.event_id,
                        original.lease_token,
                        original.lease_generation,
                        now,
                    ),
                )
                if updated.rowcount != 1:
                    return False

                lifecycle_update = conn.execute(
                    """
                    UPDATE media_delete_test.lifecycle
                    SET state=%s
                    WHERE asset_id=%s AND owner_id=%s
                      AND state='pending_storage_delete'
                    """,
                    (
                        lifecycle.state.value,
                        original.asset_id,
                        original.owner_id,
                    ),
                )
                if lifecycle_update.rowcount != 1:
                    raise RuntimeError("lifecycle transition failed; transaction rolled back")
        return True
