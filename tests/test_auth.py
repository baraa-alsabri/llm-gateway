from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.models import ApiKey, User
from app.services.auth import authenticate_gateway_key
from app.utils import hash_key
from tests.conftest import ScalarResult


class AuthDb:
    def __init__(self, api_key: ApiKey | None):
        self.api_key = api_key

    async def execute(self, statement):
        return ScalarResult(self.api_key)


@pytest.mark.asyncio
async def test_gateway_key_auth_rejects_unknown_key():
    with pytest.raises(HTTPException) as exc:
        await authenticate_gateway_key(AuthDb(None), "missing")

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid gateway API key"


@pytest.mark.asyncio
async def test_gateway_key_auth_accepts_hashed_key():
    plaintext = "sk-test"
    user = User(id=1, name="Acme", label="acme")
    api_key = ApiKey(
        id=1,
        user_id=1,
        key_hash=hash_key(plaintext),
        key_prefix="sk-test",
        allowed_models=["openai/gpt-4.1"],
    )
    api_key.user = user

    authenticated_user, authenticated_key = await authenticate_gateway_key(
        AuthDb(api_key),
        plaintext,
    )

    assert authenticated_user is user
    assert authenticated_key is api_key


def test_admin_auth_errors_use_envelope_and_request_id(client):
    response = client.get("/admin/providers")

    assert response.status_code == 401
    assert "x-request-id" in response.headers
    assert response.json() == {
        "error": {
            "code": "unauthorized",
            "message": "Invalid admin token",
            "type": "request_error",
        }
    }
