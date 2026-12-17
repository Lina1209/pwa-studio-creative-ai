"""Opt-in isolated assistant memory and read-only owner finance API."""
from __future__ import annotations

from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.services.auth import (
    StudioUser, get_current_user, require_owner_finance, require_owner_workspace,
)
from app.services.memory_service import (
    get_memory_bundle, set_memory_consent, create_memory_note,
    update_memory_note, delete_memory_note, delete_all_memory,
)
from app.services.owner_access_audit_service import audit_owner_access
from app.services.owner_accountant_service import collect_owner_finance_snapshot

router = APIRouter()
ASSISTANT_SPACES = {"kati", "pixel", "finance_auditor"}


class MemoryConsentRequest(BaseModel):
    enabled: bool


class MemoryNoteRequest(BaseModel):
    category: Literal["project", "workflow", "preference", "other"] = "other"
    content: str = Field(min_length=1, max_length=300)


def _require_memory_enabled() -> None:
    if not get_settings().assistant_memory_enabled:
        raise HTTPException(
            status_code=503,
            detail="Assistant memory is disabled until its schema rollout is approved.",
        )


def _authorize_space(assistant_id: str, user: StudioUser) -> None:
    if assistant_id not in ASSISTANT_SPACES:
        raise HTTPException(status_code=404, detail="Unknown assistant memory space.")
    if assistant_id == "finance_auditor":
        # Do not accept the transitional email-based admin role for finance.
        require_owner_workspace(user)
        require_owner_finance(user)
        audit_owner_access(
            get_settings(), user.user_id,
            "owner.finance.memory.manage", "accountant_memory",
        )


@router.get(f"{get_settings().api_prefix}/assistant-memory/{{assistant_id}}")
def assistant_memory_bundle(
    assistant_id: str, user: StudioUser = Depends(get_current_user),
):
    _require_memory_enabled()
    _authorize_space(assistant_id, user)
    return get_memory_bundle(get_settings(), user.user_id, assistant_id)


@router.put(f"{get_settings().api_prefix}/assistant-memory/{{assistant_id}}/consent")
def assistant_memory_consent(
    assistant_id: str, payload: MemoryConsentRequest,
    user: StudioUser = Depends(get_current_user),
):
    _require_memory_enabled()
    _authorize_space(assistant_id, user)
    return set_memory_consent(get_settings(), user.user_id, assistant_id, payload.enabled)


@router.post(f"{get_settings().api_prefix}/assistant-memory/{{assistant_id}}/notes", status_code=201)
def assistant_memory_create_note(
    assistant_id: str, payload: MemoryNoteRequest,
    user: StudioUser = Depends(get_current_user),
):
    _require_memory_enabled()
    _authorize_space(assistant_id, user)
    return create_memory_note(
        get_settings(), user.user_id, assistant_id, payload.category, payload.content,
    )


@router.patch(f"{get_settings().api_prefix}/assistant-memory/{{assistant_id}}/notes/{{note_id}}")
def assistant_memory_update_note(
    assistant_id: str, note_id: UUID, payload: MemoryNoteRequest,
    user: StudioUser = Depends(get_current_user),
):
    _require_memory_enabled()
    _authorize_space(assistant_id, user)
    return update_memory_note(
        get_settings(), user.user_id, assistant_id, str(note_id), payload.category, payload.content,
    )


@router.delete(f"{get_settings().api_prefix}/assistant-memory/{{assistant_id}}/notes/{{note_id}}")
def assistant_memory_delete_note(
    assistant_id: str, note_id: UUID, user: StudioUser = Depends(get_current_user),
):
    _require_memory_enabled()
    _authorize_space(assistant_id, user)
    return delete_memory_note(get_settings(), user.user_id, assistant_id, str(note_id))


@router.delete(f"{get_settings().api_prefix}/assistant-memory/{{assistant_id}}/notes")
def assistant_memory_delete_all(
    assistant_id: str, user: StudioUser = Depends(get_current_user),
):
    _require_memory_enabled()
    _authorize_space(assistant_id, user)
    return delete_all_memory(get_settings(), user.user_id, assistant_id)


@router.get(f"{get_settings().api_prefix}/admin/finance/summary")
def owner_finance_summary(user: StudioUser = Depends(require_owner_finance)):
    """Fresh-MFA, immutable-owner, audited, read-only finance snapshot."""
    settings = get_settings()
    audit_owner_access(settings, user.user_id, "owner.finance.read", "finance_summary")
    return collect_owner_finance_snapshot(settings)
