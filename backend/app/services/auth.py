from dataclasses import dataclass
from functools import lru_cache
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
    return canonical if value.lower() == canonical else None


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
    return StudioUser(user_id=user_id, email=email, role=role)


def require_admin(user: StudioUser = Depends(get_current_user)) -> StudioUser:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access is required.")
    return user
