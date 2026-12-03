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


def test_real_rs256_jwt_signature_is_verified(monkeypatch):
    import time

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    class KeyedJwksClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public_key)

    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(
            supabase_url="https://unit-test.supabase.co",
            owner_user_id=OWNER_ID,
        ),
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda url: KeyedJwksClient())

    token = jwt.encode(
        {
            "sub": OWNER_ID,
            "email": "owner@example.test",
            "iss": "https://unit-test.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        private_key,
        algorithm="RS256",
    )

    user = auth.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    assert user.role == "admin"
    assert user.user_id == OWNER_ID


def test_invalid_rs256_signature_is_rejected(monkeypatch):
    import time

    import jwt
    import pytest
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import HTTPException

    trusted_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    untrusted_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class KeyedJwksClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=trusted_private_key.public_key())

    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(supabase_url="https://unit-test.supabase.co", owner_user_id=OWNER_ID),
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda url: KeyedJwksClient())

    token = jwt.encode(
        {
            "sub": OWNER_ID,
            "iss": "https://unit-test.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        untrusted_private_key,
        algorithm="RS256",
    )

    with pytest.raises(HTTPException) as error:
        auth.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    assert error.value.status_code == 401


def test_expired_rs256_jwt_is_rejected(monkeypatch):
    import time

    import jwt
    import pytest
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import HTTPException

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class KeyedJwksClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=private_key.public_key())

    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(supabase_url="https://unit-test.supabase.co", owner_user_id=OWNER_ID),
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda url: KeyedJwksClient())
    token = jwt.encode(
        {
            "sub": OWNER_ID,
            "iss": "https://unit-test.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) - 60,
        },
        private_key,
        algorithm="RS256",
    )

    with pytest.raises(HTTPException) as error:
        auth.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    assert error.value.status_code == 401


def test_wrong_issuer_and_audience_are_rejected(monkeypatch):
    import time

    import jwt
    import pytest
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import HTTPException

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class KeyedJwksClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=private_key.public_key())

    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(supabase_url="https://unit-test.supabase.co", owner_user_id=OWNER_ID),
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda url: KeyedJwksClient())

    for claim, wrong_value in (
        ("iss", "https://attacker.example/auth/v1"),
        ("aud", "other-service"),
    ):
        claims = {
            "sub": OWNER_ID,
            "iss": "https://unit-test.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        }
        claims[claim] = wrong_value
        token = jwt.encode(claims, private_key, algorithm="RS256")

        with pytest.raises(HTTPException) as error:
            auth.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
        assert error.value.status_code == 401


def test_hs256_token_is_rejected_even_with_valid_claims(monkeypatch):
    import time

    import jwt
    import pytest
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi import HTTPException

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class KeyedJwksClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=private_key.public_key())

    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(supabase_url="https://unit-test.supabase.co", owner_user_id=OWNER_ID),
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda url: KeyedJwksClient())
    token = jwt.encode(
        {
            "sub": OWNER_ID,
            "iss": "https://unit-test.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        "attacker-controlled-shared-secret",
        algorithm="HS256",
    )

    with pytest.raises(HTTPException) as error:
        auth.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    assert error.value.status_code == 401
