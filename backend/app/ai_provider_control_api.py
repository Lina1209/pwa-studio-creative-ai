from fastapi import APIRouter, Depends, Response

from app.core.config import get_settings
from app.services.auth import StudioUser, require_owner_finance
from app.services.owner_access_audit_service import audit_owner_access
from app.services.ai_provider_control_service import build_provider_catalog

router = APIRouter()


@router.get("/api/admin/ai/providers")
def admin_ai_provider_catalog(
    response: Response,
    user: StudioUser = Depends(require_owner_finance),
):
    """Read-only AI Control Center foundation; does not probe or call providers."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    settings = get_settings()
    audit_owner_access(settings, user.user_id, "owner.finance.read", "ai_provider_catalog")
    return build_provider_catalog(settings)
