from dataclasses import dataclass
from functools import lru_cache
import time
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient, PyJWTError

from app.core.config import get_settings

bearer = HTTPBearer(auto_error=False)
MAX_BEARER_TOKEN_LENGTH = 8192


@dataclass(frozen=True)
class StudioUser:
    user_id: str
    email: str | None
    role: str
    assurance_level: str | None = None
    mfa_verified_at: int | None = None


@lru_cache
def _jwks_client(url: str) -> PyJWKClient:
    # Bound outbound key-discovery waits and refresh cached signing keys periodically.
    return PyJWKClient(
        f"{url.rstrip('/')}/auth/v1/.well-known/jwks.json",
        timeout=5,
        cache_jwk_set=True,
        lifespan=300,
    )


def _canonical_user_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError):
        return None
    canonical = str(parsed)
    return canonical if value == canonical else None


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> StudioUser:
    settings = get_settings()
    if not settings.supabase_url:
        raise HTTPException(status_code=503, detail="Authentication is not configured yet.")
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="A valid sign-in token is required.")

    token = credentials.credentials
    if not isinstance(token, str) or not token or len(token) > MAX_BEARER_TOKEN_LENGTH:
        raise HTTPException(status_code=401, detail="The sign-in session is invalid or expired.")

    issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
    try:
        signing_key = _jwks_client(settings.supabase_url).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256", "RS256"],
            audience="authenticated",
            issuer=issuer,
            options={"require": ["exp", "sub", "iss", "aud", "role"]},
        )
    except PyJWTError as exc:
        raise HTTPException(status_code=401, detail="The sign-in session is invalid or expired.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Could not verify the sign-in session.") from exc

    # Supabase access tokens for end users must carry this role. In particular,
    # never accept service_role or another project-level token as a user session.
    if claims.get("role") != "authenticated":
        raise HTTPException(status_code=401, detail="The sign-in session is invalid or expired.")

    user_id = _canonical_user_id(claims.get("sub"))
    if user_id is None:
        raise HTTPException(status_code=401, detail="The sign-in token has no valid user identity.")

    email = claims.get("email")
    email = email.lower() if isinstance(email, str) else None
    owner_user_id = (settings.owner_user_id or "").strip()
    if owner_user_id:
        # Preserve the existing immutable UUID setting; email remains transitional
        # only when OWNER_USER_ID has not been configured.
        role = "admin" if owner_user_id.lower() == user_id else "creator"
    else:
        owner_email = (settings.owner_email or "").strip().lower()
        role = "admin" if email and owner_email and email == owner_email else "creator"
    assurance = claims.get("aal")
    assurance_level = assurance if isinstance(assurance, str) and assurance in {"aal1", "aal2"} else None
    # Supabase places the authentication methods reference in `amr`.
    # Only an actual second-factor method timestamp can satisfy the finance step-up.
    amr = claims.get("amr")
    mfa_timestamps = []
    if isinstance(amr, list):
        for item in amr:
            if not isinstance(item, dict) or item.get("method") not in {"totp", "phone"}:
                continue
            timestamp = item.get("timestamp")
            if isinstance(timestamp, (int, float)) and not isinstance(timestamp, bool):
                mfa_timestamps.append(int(timestamp))
    mfa_verified_at = max(mfa_timestamps) if mfa_timestamps else None
    return StudioUser(
        user_id=user_id,
        email=email,
        role=role,
        assurance_level=assurance_level,
        mfa_verified_at=mfa_verified_at,
    )


def require_admin(user: StudioUser = Depends(get_current_user)) -> StudioUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return user



def require_owner_workspace(user: StudioUser = Depends(get_current_user)) -> StudioUser:
    """Require the immutable configured owner UUID; email/admin fallback is not enough."""
    settings = get_settings()
    configured_owner_id = _canonical_user_id((settings.owner_user_id or "").strip())
    if configured_owner_id is None or user.user_id != configured_owner_id:
        raise HTTPException(status_code=403, detail="Owner workspace access is required.")
    return user


FINANCE_MFA_MAX_AGE_SECONDS = 10 * 60
FINANCE_MFA_CLOCK_SKEW_SECONDS = 30


def require_owner_finance(user: StudioUser = Depends(require_owner_workspace)) -> StudioUser:
    """Require AAL2 plus a second-factor proof from the last ten minutes."""
    now = int(time.time())
    verified_at = user.mfa_verified_at
    if (
        user.assurance_level != "aal2"
        or verified_at is None
        or verified_at > now + FINANCE_MFA_CLOCK_SKEW_SECONDS
        or now - verified_at > FINANCE_MFA_MAX_AGE_SECONDS
    ):
        raise HTTPException(
            status_code=403,
            detail="Complete a fresh MFA verification to access the Finance Office.",
        )
    return user



def require_owner_finance_execution(
    user: StudioUser = Depends(require_owner_finance),
) -> StudioUser:
    """Keep all financial mutations disabled until a separately approved rollout."""
    settings = get_settings()
    if not settings.owner_finance_execution_enabled:
        raise HTTPException(
            status_code=403,
            detail="Financial execution is disabled pending a separate owner-approved release.",
        )
    return user
