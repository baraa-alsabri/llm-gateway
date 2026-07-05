import logging
from datetime import datetime, timezone, timedelta
from typing import Literal
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models import User, UsageLimit

logger = logging.getLogger(__name__)


def redis_key(
    key_init: Literal["usage", "limit"],
    user_id: int,
    limit_type: Literal["cost", "token"],
    period: Literal["daily", "monthly"],
) -> str:
    return f"{key_init}:{user_id}:{limit_type}:{period}"


def ttl_for_period(period: Literal["daily", "monthly"]) -> int:
    """Seconds until the end of the current UTC period. Minimum 1s."""
    now = datetime.now(timezone.utc)
    if period == "daily":
        end = (now + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
    elif period == "monthly":
        end = now.replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )

        if end.month == 12:
            end = end.replace(year=end.year + 1, month=1)
        else:
            end = end.replace(month=end.month + 1)

    return max(1, int((end - now).total_seconds()))


async def get_counter(
    redis: Redis, user_id: int, limit_type: Literal["cost", "token"], period: str
) -> float:
    value = await redis.get(redis_key("usage", user_id, limit_type, period))
    if value is None:
        return 0.0
    return float(value)


async def increment_counter(
    redis: Redis, user: User, cost: float, total_tokens: int
) -> None:
    for period in ("daily", "monthly"):
        for limit_type, value in {"token": total_tokens, "cost": cost}.items():
            limit_key = redis_key("limit", user.id, limit_type, period)
            limit_value = await redis.get(limit_key)
            if limit_value:  # if not, this is a user without limit
                usage_key = redis_key("usage", user.id, limit_type, period)
                await redis.incrbyfloat(usage_key, value)
                # Set the TTL if this is a brand new key for the period
                # redis.ttl() returns -1 if the key exists but has no TTL set
                if await redis.ttl(usage_key) < 0:
                    await redis.expire(usage_key, ttl_for_period(period))

async def set_usage_counter(
    redis: Redis,
    user_id: int,
    limit_type: Literal["cost", "token"] | None,
    period: Literal["daily", "monthly"] | None,
    value: float,
) -> None:
    limit_types = [limit_type] if limit_type else ["token", "cost"]
    periods = [period] if period else ["daily", "monthly"]

    for current_type in limit_types:
        for current_period in periods:
            key = redis_key("usage", user_id, current_type, current_period)
            await redis.set(key, value, ex=ttl_for_period(current_period))


async def set_limit_counter(
    redis: Redis,
    db: AsyncSession,
    user_id: int,
    limit_type: Literal["cost", "token"],
    period: Literal["daily", "monthly"],
) -> None:
    stmt = select(UsageLimit.cap).where(
        UsageLimit.user_id == user_id,
        UsageLimit.type == limit_type,
        UsageLimit.period == period,
    )
    result = await db.execute(stmt)
    cap = result.scalar_one_or_none()

    if cap:
        await redis.set(
            redis_key("limit", user_id, limit_type, period), str(cap)
        )  # Has no TTL. Gets updated or deleted based on database changes


async def rebuild_counters_from_logs(redis: Redis, db: AsyncSession) -> None:
    """
    Called once on startup (fresh boot or crash restart).
    Reads current-period usage from request_logs and writes it into Redis.
    Only touches users who actually have logs in the current window.
    """
    # Import here to avoid a circular import at module load time
    from app.services.logs import get_period_usage_totals

    logger.info("Rebuilding Redis counters from request_logs...")
    rebuilt = 0

    for period in ("daily", "monthly"):
        rows = await get_period_usage_totals(db, period)
        for row in rows:
            user_id = row["user_id"]
            for limit_type in ("token", "cost"):
                await set_limit_counter(redis, db, user_id, limit_type, period)
                await set_usage_counter(
                    redis, user_id, limit_type, period, row[limit_type]
                )
                rebuilt += 1

    logger.info("Redis counters rebuilt: %d user-period entries.", rebuilt)
