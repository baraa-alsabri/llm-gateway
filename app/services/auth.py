from fastapi import status, HTTPException, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from secrets import compare_digest

from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from hashlib import sha256

from app.config import settings
from ..models import User, ApiKey

security = HTTPBearer(auto_error=False)


def authenticate_admin_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not compare_digest(credentials.credentials, settings.ADMIN_TOKEN)
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin token",
        )


async def authenticate_gateway_key(
    db: AsyncSession,
    plaintext_key: str,
) -> tuple[User, ApiKey]:
    key_hash = sha256(plaintext_key.encode()).hexdigest()

    result = await db.execute(
        select(ApiKey)
        .options(selectinload(ApiKey.user))
        .where(ApiKey.key_hash == key_hash)
    )

    api_key = result.scalar_one_or_none()

    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid gateway API key",
        )

    user = api_key.user

    return user, api_key
