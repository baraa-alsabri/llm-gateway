from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_USERNAME", "test")
os.environ.setdefault("DATABASE_PASSWORD", "test")
os.environ.setdefault("DATABASE_HOSTNAME", "localhost")
os.environ.setdefault("DATABASE_PORT", "5432")
os.environ.setdefault("DATABASE_NAME", "test")
os.environ.setdefault("ADMIN_TOKEN", "test-admin")
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ.setdefault("REDIS_HOSTNAME", "localhost")
os.environ.setdefault("REDIS_PORT", "6379")
os.environ.setdefault("REDIS_DB", "0")
os.environ.setdefault("LLM_TIMEOUT_SECONDS", "0.5")

from app.database import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.middleware import require_gateway_key  # noqa: E402
from app.models import ApiKey, User  # noqa: E402


class ScalarResult:
    def __init__(self, value: Any):
        self.value = value

    def scalar_one_or_none(self) -> Any:
        return self.value

    def scalar_one(self) -> Any:
        return self.value

    def scalars(self) -> "ScalarResult":
        return self

    def all(self) -> list[Any]:
        if self.value is None:
            return []
        if isinstance(self.value, list):
            return self.value
        return [self.value]


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def set(self, key: str, value: Any, ex: int | None = None) -> None:
        self.values[key] = str(value)
        if ex is not None:
            self.expirations[key] = ex

    async def incrbyfloat(self, key: str, amount: float) -> float:
        value = float(self.values.get(key, 0)) + float(amount)
        self.values[key] = str(value)
        return value

    async def ttl(self, key: str) -> int:
        if key not in self.values:
            return -2
        return self.expirations.get(key, -1)

    async def expire(self, key: str, seconds: int) -> None:
        self.expirations[key] = seconds


class ProviderDb:
    def __init__(self, encrypted_key: str | None):
        self.encrypted_key = encrypted_key

    async def execute(self, statement: Any) -> ScalarResult:
        return ScalarResult(self.encrypted_key)


class AdminDb:
    def __init__(self, user: User | None = None):
        self.user = user
        self.added: list[Any] = []
        self.deleted: list[Any] = []

    async def get(self, model: Any, row_id: int) -> Any:
        return self.user if self.user and self.user.id == row_id else None

    async def scalar(self, statement: Any) -> Any:
        return None

    async def execute(self, statement: Any) -> ScalarResult:
        return ScalarResult([])

    def add(self, row: Any) -> None:
        self.added.append(row)

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None

    async def refresh(self, row: Any) -> None:
        if getattr(row, "id", None) is None:
            row.id = 1
        now = datetime.now(timezone.utc)
        if getattr(row, "created_at", None) is None:
            row.created_at = now
        if getattr(row, "updated_at", None) is None:
            row.updated_at = now

    async def delete(self, row: Any) -> None:
        self.deleted.append(row)


@pytest.fixture
def app():
    test_app = create_app(enable_lifespan=False)
    test_app.state.redis = FakeRedis()
    yield test_app
    test_app.dependency_overrides.clear()


@pytest.fixture
def client(app):
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def override_db(app) -> Callable[[Any], Any]:
    def apply(db: Any) -> Any:
        async def _get_db() -> AsyncIterator[Any]:
            yield db

        app.dependency_overrides[get_db] = _get_db
        return db

    return apply


@pytest.fixture
def override_gateway_auth(app) -> Callable[[list[str] | None], tuple[User, ApiKey]]:
    def apply(allowed_models: list[str] | None = None) -> tuple[User, ApiKey]:
        user = User(id=1, name="Acme", label="acme")
        api_key = ApiKey(
            id=10,
            user_id=1,
            key_hash="0" * 64,
            key_prefix="sk-test",
            label="test",
            allowed_models=allowed_models or ["openai/gpt-4.1"],
        )

        async def _auth() -> tuple[User, ApiKey]:
            return user, api_key

        app.dependency_overrides[require_gateway_key] = _auth
        return user, api_key

    return apply


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-admin"}
