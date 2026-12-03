import base64
from unittest.mock import Mock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.services.auth import StudioUser
from app.services.pixel_work_supabase_adapter import (
    SupabasePixelWorkAdmissionAdapter, _stable_task_id,
)
from app.services.work_policy import WorkTaskKind

USER_ID = "11111111-1111-4111-8111-111111111111"
TASK_ID = "22222222-2222-4222-8222-222222222222"
KEY = base64.b64encode(b"x" * 32).decode("ascii")


def settings(**overrides):
    values = dict(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="not-a-real-key",
        pixel_work_admission_enabled=True,
        pixel_work_budget_account_id="studio-pixel-operating-account",
        pixel_work_payload_encryption_key=KEY,
        pixel_work_payload_key_id="pixel-v1",
    )
    values.update(overrides)
    return Settings(**values)


def principal(user_id=USER_ID):
    return StudioUser(user_id=user_id, email=None, role="creator")


def mock_rpc(client_cls, body):
    response = Mock()
    response.json.return_value = body
    client = Mock()
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    client.post.return_value = response
    client_cls.return_value = client
    return client, response


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_admission_sends_only_encrypted_payload_and_verified_identity(client_cls):
    expected_task_id = _stable_task_id(USER_ID, "request-0001")
    client, response = mock_rpc(client_cls, {
        "outcome": "created", "task_id": expected_task_id, "status": "queued",
    })
    result = SupabasePixelWorkAdmissionAdapter(settings()).admit(
        principal=principal(), instruction="Private repository review instructions",
        task_kind=WorkTaskKind.REPOSITORY_AUDIT, idempotency_key="request-0001",
    )
    assert result == {"task_id": expected_task_id, "status": "queued", "created": True}
    payload = client.post.call_args.kwargs["json"]
    assert payload["p_verified_requester_id"] == USER_ID
    assert payload["p_budget_account_id"] == "studio-pixel-operating-account"
    assert payload["p_agent_key"] == "pixel_work"
    assert payload["p_task_kind"] == "repository_audit"
    assert payload["p_idempotency_key"] == "request-0001"
    assert len(payload["p_request_fingerprint"]) == 64
    assert set(payload["p_payload_envelope"]) == {"version", "key_id", "nonce", "ciphertext"}
    assert "Private repository review instructions" not in str(payload)
    assert response.raise_for_status.called


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_duplicate_retry_returns_same_task_without_claiming_new_creation(client_cls):
    task_id = _stable_task_id(USER_ID, "request-0002")
    mock_rpc(client_cls, {"outcome": "duplicate", "task_id": task_id, "status": "queued"})
    result = SupabasePixelWorkAdmissionAdapter(settings()).admit(
        principal=principal(), instruction="same task",
        task_kind=WorkTaskKind.RESEARCH, idempotency_key="request-0002",
    )
    assert result == {"task_id": task_id, "status": "queued", "created": False}


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_idempotency_payload_conflict_is_409(client_cls):
    task_id = _stable_task_id(USER_ID, "request-0003")
    mock_rpc(client_cls, {"outcome": "conflict", "task_id": task_id, "status": "queued"})
    with pytest.raises(HTTPException) as error:
        SupabasePixelWorkAdmissionAdapter(settings()).admit(
            principal=principal(), instruction="changed payload",
            task_kind=WorkTaskKind.RESEARCH, idempotency_key="request-0003",
        )
    assert error.value.status_code == 409


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_disabled_gate_never_calls_database(client_cls):
    with pytest.raises(HTTPException) as error:
        SupabasePixelWorkAdmissionAdapter(settings(pixel_work_admission_enabled=False)).admit(
            principal=principal(), instruction="do not execute",
            task_kind=WorkTaskKind.RESEARCH, idempotency_key="request-0004",
        )
    assert error.value.status_code == 503
    client_cls.assert_not_called()


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_incomplete_server_configuration_never_calls_database(client_cls):
    with pytest.raises(HTTPException) as error:
        SupabasePixelWorkAdmissionAdapter(settings(pixel_work_payload_encryption_key=None)).admit(
            principal=principal(), instruction="do not execute",
            task_kind=WorkTaskKind.RESEARCH, idempotency_key="request-0005",
        )
    assert error.value.status_code == 503
    client_cls.assert_not_called()


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_status_returns_minimal_owner_scoped_fields(client_cls):
    mock_rpc(client_cls, {
        "found": True, "task_id": TASK_ID, "requested_by_user_id": USER_ID,
        "task_kind": "research", "status": "queued",
        "prompt": "must not be returned", "ledger": {"balance": 100},
    })
    result = SupabasePixelWorkAdmissionAdapter(settings()).get_task_status(
        principal=principal(), task_id=TASK_ID,
    )
    assert result == {"task_id": TASK_ID, "status": "queued", "task_kind": "research"}
    assert "prompt" not in result and "ledger" not in result


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_status_hides_cross_user_task_even_if_rpc_returns_it(client_cls):
    mock_rpc(client_cls, {
        "found": True, "task_id": TASK_ID,
        "requested_by_user_id": "33333333-3333-4333-8333-333333333333",
        "task_kind": "research", "status": "queued",
    })
    with pytest.raises(HTTPException) as error:
        SupabasePixelWorkAdmissionAdapter(settings()).get_task_status(
            principal=principal(), task_id=TASK_ID,
        )
    assert error.value.status_code == 404


@patch("app.services.pixel_work_supabase_adapter.httpx.Client")
def test_rpc_network_error_fails_closed(client_cls):
    client = Mock()
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    client.post.side_effect = httpx.ConnectError("offline")
    client_cls.return_value = client
    with pytest.raises(HTTPException) as error:
        SupabasePixelWorkAdmissionAdapter(settings()).admit(
            principal=principal(), instruction="research",
            task_kind=WorkTaskKind.RESEARCH, idempotency_key="request-0006",
        )
    assert error.value.status_code == 503
