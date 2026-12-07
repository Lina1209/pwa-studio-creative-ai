from app.core.config import Settings
from app.core.supabase import service_role_headers


def test_secret_api_key_is_not_sent_as_bearer_token():
    key = "sb_secret_example_not_a_real_credential"
    headers = service_role_headers(Settings(supabase_service_role_key=key))

    assert headers["apikey"] == key
    assert "Authorization" not in headers
    assert headers["Content-Type"] == "application/json"


def test_legacy_service_role_jwt_is_sent_as_bearer_token():
    key = "eyJexample.legacy.jwt"
    headers = service_role_headers(Settings(supabase_service_role_key=key))

    assert headers["apikey"] == key
    assert headers["Authorization"] == f"Bearer {key}"


def test_headers_allow_minimal_response_and_auth_only_requests():
    key = "sb_secret_example_not_a_real_credential"
    headers = service_role_headers(
        Settings(supabase_service_role_key=key),
        prefer="return=minimal",
        include_content_type=False,
    )

    assert headers == {"apikey": key, "Prefer": "return=minimal"}
