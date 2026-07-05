from fastapi import Depends, status, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app.database import get_db, get_redis
from app.models import User, ApiKey
from app.services.auth import authenticate_gateway_key
from app.services.limits import redis_key

security = HTTPBearer()


async def require_gateway_key(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> tuple[User, ApiKey]:

    return await authenticate_gateway_key(
        db=db,
        plaintext_key=credentials.credentials,
    )


async def verify_allowed_model(api_key: ApiKey, model: str) -> None:
    if model not in api_key.allowed_models:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Model '{model}' is not allowed for this gateway API key.",
        )


async def verify_limit(
    user_id: int,
    redis: Redis = Depends(get_redis),
) -> None:
    for period in ("daily", "monthly"):
        for limit_type in ("token", "cost"):
            limit_value = await redis.get(redis_key("limit", user_id, limit_type, period))
            if limit_value:  # if not, this is a user without limit
                usage_value = await redis.get(redis_key("usage", user_id, limit_type, period))
                if not usage_value:
                    usage_value = 0

                if float(usage_value) >= float(limit_value):
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=(
                            "Rate limit exceeded. "
                            f"type:{limit_type}, period:{period}"
                        ),
                    )
