from types import SimpleNamespace

from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import Settings
from app.services import auth


OWNER_ID = "11111111-1111-4111-8111-111111111111"
CREATOR_ID = "22222222-2222-4222-8222-222222222222"
TOKEN = "header.payload.signature"


class FakeJwksClient:
    def get_signing_key_from_jwt(self, token):
        assert token == TOKEN
        return SimpleNamespace(key="test-public-key")


def authenticate(monkeypatch, *, user_id, email, owner_user_id=None, owner_email=None):
    decoded = {
        "sub": user_id,
        "email": email,
        "iss": "https://unit-test.supabase.co/auth/v1",
        "aud": "authenticated",
        "exp": 2_000_000_000,
    }
    decode_calls = []

    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(
            supabase_url="https://unit-test.supabase.co",
            owner_user_id=owner_user_id,
            owner_email=owner_email,
        ),
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda url: FakeJwksClient())

    def fake_decode(token, key, **kwargs):
        decode_calls.append((token, key, kwargs))
        return decoded

    monkeypatch.setattr(auth.jwt, "decode", fake_decode)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=TOKEN)
    result = auth.get_current_user(credentials)
    return result, decode_calls


def test_configured_owner_uuid_is_authoritative_over_email(monkeypatch):
    user, calls = authenticate(
        monkeypatch,
        user_id=CREATOR_ID,
        email="owner@example.test",
        owner_user_id=OWNER_ID,
        owner_email="owner@example.test",
    )

    assert user.role == "creator"
    assert user.user_id == CREATOR_ID
    assert len(calls) == 1


def test_exact_configured_owner_uuid_receives_admin_role(monkeypatch):
    user, calls = authenticate(
        monkeypatch,
        user_id=OWNER_ID,
        email="different@example.test",
        owner_user_id=OWNER_ID,
        owner_email="owner@example.test",
    )

    assert user.role == "admin"
    assert user.user_id == OWNER_ID
    assert calls[0][2]["algorithms"] == ["ES256", "RS256"]
    assert calls[0][2]["audience"] == "authenticated"
    assert calls[0][2]["issuer"] == "https://unit-test.supabase.co/auth/v1"
    assert calls[0][2]["options"] == {"require": ["exp", "sub", "iss", "aud"]}


def test_email_is_only_a_transitional_fallback_without_owner_uuid(monkeypatch):
    user, _ = authenticate(
        monkeypatch,
        user_id=CREATOR_ID,
        email=" OWNER@example.test ",
        owner_user_id=None,
        owner_email="owner@example.test",
    )

    # JWT email claims are normalized to lowercase, not whitespace-trimmed.
    assert user.role == "creator"


def test_email_fallback_is_case_insensitive_when_uuid_is_unset(monkeypatch):
    user, _ = authenticate(
        monkeypatch,
        user_id=CREATOR_ID,
        email="OWNER@example.test",
        owner_user_id="",
        owner_email="owner@example.test",
    )

    assert user.role == "admin"
