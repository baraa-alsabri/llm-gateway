import logging
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal
from app.models import RequestLog

logger = logging.getLogger(__name__)


# ─── Log entry shape ──────────────────────────────────────────────────────────


async def write_log(row: RequestLog) -> None:
    """Persist one request log row. Opens its own session so it's safe as a
    FastAPI background task. Never raises — warns on failure instead."""
    async with SessionLocal() as db:
        try:
            db.add(row)
            await db.commit()
        except Exception as exc:
            logger.warning("Failed to write request log %s: %s", row.request_id, exc)
            await db.rollback()


def period_start(period: Literal["daily", "monthly"]) -> datetime:
    now = datetime.now(timezone.utc)
    if period == "daily":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def get_period_usage_totals(
    db: AsyncSession, period: Literal["daily", "monthly"]
) -> list[dict]:
    """Sum tokens and cost per user since the start of the current period.
    Called at startup to rebuild Redis counters from the source-of-truth DB."""
    since = period_start(period)

    result = await db.execute(
        select(
            RequestLog.user_id,
            func.coalesce(func.sum(RequestLog.total_tokens), 0).label("token"),
            func.coalesce(func.sum(RequestLog.cost_usd), 0).label("cost"),
        )
        .where(
            RequestLog.user_id.is_not(None),
            RequestLog.status == "success",
            RequestLog.created_at >= since,
        )
        .group_by(RequestLog.user_id)
    )

    return [
        {"user_id": row.user_id, "token": int(row.token), "cost": float(row.cost)}
        for row in result.all()
    ]
