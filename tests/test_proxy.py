from __future__ import annotations

import asyncio

from app import utils
from app.database import get_db
from app.services import llm, logs
from tests.conftest import ProviderDb


def test_chat_completion_success_uses_mocked_llm(
    app,
    client,
    monkeypatch,
    override_db,
    override_gateway_auth,
):
    encrypted_key = utils.fernet().encrypt(b"provider-secret").decode()
    override_db(ProviderDb(encrypted_key))
    override_gateway_auth(["openai/gpt-4.1"])

    async def fake_completion(provider_api_key, request_body):
        assert provider_api_key == "provider-secret"
        return {
            "id": "chatcmpl-test",
            "model": request_body["model"],
            "usage": {
                "prompt_tokens": 4,
                "completion_tokens": 5,
                "total_tokens": 9,
            },
            "choices": [{"message": {"role": "assistant", "content": "ok"}}],
        }

    async def fake_cost(response, model, is_stream=False):
        return 0

    async def fake_write_log(row):
        return None

    monkeypatch.setattr(llm, "create_chat_completion", fake_completion)
    monkeypatch.setattr(llm, "calculate_completion_cost", fake_cost)
    monkeypatch.setattr(logs, "write_log", fake_write_log)

    response = client.post(
        "/v1/chat/completions",
        json={"model": "openai/gpt-4.1", "messages": [{"role": "user", "content": "hi"}]},
    )

    assert response.status_code == 200
    assert response.headers["x-request-id"]
    assert response.json()["id"] == "chatcmpl-test"


def test_chat_completion_timeout_returns_504(
    app,
    client,
    monkeypatch,
    override_db,
    override_gateway_auth,
):
    encrypted_key = utils.fernet().encrypt(b"provider-secret").decode()
    override_db(ProviderDb(encrypted_key))
    override_gateway_auth(["openai/gpt-4.1"])

    async def timeout_completion(provider_api_key, request_body):
        raise asyncio.TimeoutError

    async def fake_write_log(row):
        return None

    monkeypatch.setattr(llm, "create_chat_completion", timeout_completion)
    monkeypatch.setattr(logs, "write_log", fake_write_log)

    response = client.post(
        "/v1/chat/completions",
        headers={"X-Request-ID": "req-timeout"},
        json={"model": "openai/gpt-4.1", "messages": [{"role": "user", "content": "hi"}]},
    )

    assert response.status_code == 504
    assert response.headers["x-request-id"] == "req-timeout"
    assert response.json() == {
        "error": {
            "code": "llm_timeout",
            "message": "LLM request timed out.",
            "type": "server_error",
        }
    }


def test_chat_completion_forbidden_model_never_calls_llm(
    client,
    monkeypatch,
    override_db,
    override_gateway_auth,
):
    override_db(ProviderDb("unused"))
    override_gateway_auth(["openai/gpt-4.1"])
    called = False

    async def fake_completion(provider_api_key, request_body):
        nonlocal called
        called = True

    monkeypatch.setattr(llm, "create_chat_completion", fake_completion)

    response = client.post(
        "/v1/chat/completions",
        json={"model": "anthropic/claude", "messages": []},
    )

    assert response.status_code == 403
    assert called is False
    assert response.json()["error"]["code"] == "forbidden"


def test_missing_body_uses_error_envelope(client, override_gateway_auth):
    override_gateway_auth(["openai/gpt-4.1"])

    response = client.post("/v1/chat/completions")

    assert response.status_code == 422
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message", "type"}
    assert response.headers["x-request-id"]
