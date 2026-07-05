from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.middleware import verify_limit
from app.models import User
from app.services.limits import (
    get_counter,
    increment_counter,
    redis_key,
    set_usage_counter,
    ttl_for_period,
)
from tests.conftest import FakeRedis


def test_redis_key_is_stable():
    assert redis_key("usage", 7, "token", "daily") == "usage:7:token:daily"


def test_ttl_for_period_is_positive():
    assert ttl_for_period("daily") > 0
    assert ttl_for_period("monthly") > 0


@pytest.mark.asyncio
async def test_get_counter_returns_zero_for_missing_key():
    assert await get_counter(FakeRedis(), 1, "cost", "monthly") == 0.0


@pytest.mark.asyncio
async def test_set_usage_counter_can_reset_all_periods_and_types():
    redis = FakeRedis()

    await set_usage_counter(redis, 1, None, None, 0)

    assert redis.values == {
        "usage:1:token:daily": "0",
        "usage:1:cost:daily": "0",
        "usage:1:token:monthly": "0",
        "usage:1:cost:monthly": "0",
    }


@pytest.mark.asyncio
async def test_increment_counter_only_updates_configured_limits():
    redis = FakeRedis()
    await redis.set("limit:1:token:daily", 10)
    user = User(id=1, name="Acme", label="acme")

    await increment_counter(redis, user, cost=2.5, total_tokens=3)

    assert redis.values["usage:1:token:daily"] == "3.0"
    assert "usage:1:cost:daily" not in redis.values


@pytest.mark.asyncio
async def test_verify_limit_raises_when_counter_reaches_cap():
    redis = FakeRedis()
    await redis.set("limit:1:token:daily", 10)
    await redis.set("usage:1:token:daily", 10)

    with pytest.raises(HTTPException) as exc:
        await verify_limit(1, redis)

    assert exc.value.status_code == 429
    assert "Rate limit exceeded" in exc.value.detail
