from datetime import datetime, timedelta, timezone
from typing import List, Optional
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from app import models, schemas, utils
from app.database import get_db, get_redis
from app.services.auth import authenticate_admin_token
from app.services.limits import set_limit_counter, set_usage_counter, ttl_for_period, get_counter

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(authenticate_admin_token)],
)


async def _get_user_or_404(user_id: int, db: AsyncSession) -> models.User:
    user = await db.get(models.User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


# ─── Providers ────────────────────────────────────────────────────────────────


@router.post(
    "/providers",
    status_code=status.HTTP_201_CREATED,
    response_model=schemas.ProviderResponse,
)
async def create_provider(
    body: schemas.ProviderCreate,
    db: AsyncSession = Depends(get_db),
):
    encrypted_key = utils.fernet().encrypt(body.key.encode()).decode()

    existing = await db.scalar(
        select(models.Provider).where(
            models.Provider.provider == body.provider,
            models.Provider.encrypted_key == encrypted_key,
        )
    )
    if existing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Provider already exists with the same API key.",
        )

    row = models.Provider(provider=body.provider, encrypted_key=encrypted_key)
    db.add(row)
    await db.commit()
    await db.refresh(row)

    return schemas.ProviderResponse(
        id=row.id,
        provider=row.provider,
        masked_key=utils.mask(encrypted_key),
        added_at=row.added_at,
        updated_at=row.updated_at,
    )


@router.get("/providers", response_model=List[schemas.ProviderResponse])
async def list_providers(db: AsyncSession = Depends(get_db)):
    rows = (
        (await db.execute(select(models.Provider).order_by(models.Provider.provider)))
        .scalars()
        .all()
    )

    return [
        schemas.ProviderResponse(
            id=r.id,
            provider=r.provider,
            masked_key=utils.mask(r.encrypted_key),
            added_at=r.added_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@router.delete("/providers/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(provider: str, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(
        select(models.Provider).where(models.Provider.provider == provider)
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Provider not found")
    await db.delete(row)
    await db.commit()


# ─── Users ────────────────────────────────────────────────────────────────────


@router.post(
    "/users",
    status_code=status.HTTP_201_CREATED,
    response_model=schemas.UserResponse,
)
async def create_user(body: schemas.UserCreate, db: AsyncSession = Depends(get_db)):
    try:
        user = models.User(**body.model_dump())
        db.add(user)
        await db.commit()
        await db.refresh(user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Name AND Label already in use"
        )
    return user


@router.get("/users", response_model=List[schemas.UserListItem])
async def list_users(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(models.User, func.count(models.ApiKey.id).label("key_count"))
            .outerjoin(models.ApiKey, models.ApiKey.user_id == models.User.id)
            .group_by(models.User.id)
            .order_by(models.User.id)
        )
    ).all()

    return [
        schemas.UserListItem(
            id=user.id,
            name=user.name,
            label=user.label,
            created_at=user.created_at,
            updated_at=user.updated_at,
            key_count=count,
        )
        for user, count in rows
    ]


@router.get("/users/{user_id}", response_model=schemas.UserDetail)
async def get_user(user_id: int, db: AsyncSession = Depends(get_db)):
    user = await _get_user_or_404(user_id, db)

    keys = (
        (
            await db.execute(
                select(models.ApiKey)
                .where(models.ApiKey.user_id == user_id)
                .order_by(models.ApiKey.created_at.desc())
            )
        )
        .scalars()
        .all()
    )

    limits = (
        (
            await db.execute(
                select(models.UsageLimit).where(models.UsageLimit.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )

    return schemas.UserDetail(
        id=user.id,
        name=user.name,
        label=user.label,
        created_at=user.created_at,
        updated_at=user.updated_at,
        keys=[schemas.ApiKeyResponse.model_validate(k) for k in keys],
        limits=[schemas.UsageLimitWithCounter.model_validate(lim) for lim in limits],
    )


@router.patch("/users/{user_id}", response_model=schemas.UserResponse)
async def update_user(
    user_id: int,
    body: schemas.UserUpdate,
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user_or_404(user_id, db)

    try:
        for field, val in body.model_dump(exclude_unset=True).items():
            setattr(user, field, val)
        await db.commit()
        await db.refresh(user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Name AND Label already in use"
        )

    return user


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, db: AsyncSession = Depends(get_db)):
    user = await _get_user_or_404(user_id, db)
    await db.delete(user)
    await db.commit()


# ─── Keys ─────────────────────────────────────────────────────────────────────


@router.post(
    "/users/{user_id}/keys",
    status_code=status.HTTP_201_CREATED,
    response_model=schemas.ApiKeyCreateResponse,
)
async def create_api_key(
    user_id: int,
    body: schemas.ApiKeyCreate,
    db: AsyncSession = Depends(get_db),
):
    await _get_user_or_404(user_id, db)

    plaintext = utils.generate_gateway_key()
    row = models.ApiKey(
        user_id=user_id,
        key_hash=utils.hash_key(plaintext),
        key_prefix=plaintext[:16],  # "sk-" + first 13 hex chars
        label=body.label,
        allowed_models=body.allowed_models,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)

    return schemas.ApiKeyCreateResponse(
        **schemas.ApiKeyResponse.model_validate(row).model_dump(),
        plaintext_key=plaintext,
    )


@router.get("/users/{user_id}/keys", response_model=List[schemas.ApiKeyResponse])
async def list_api_keys(user_id: int, db: AsyncSession = Depends(get_db)):
    await _get_user_or_404(user_id, db)

    keys = (
        (
            await db.execute(
                select(models.ApiKey)
                .where(models.ApiKey.user_id == user_id)
                .order_by(models.ApiKey.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return keys


@router.patch("/keys/{key_id}", response_model=schemas.ApiKeyResponse)
async def update_api_key(
    key_id: int,
    body: schemas.ApiKeyUpdate,
    db: AsyncSession = Depends(get_db),
):
    key = await db.get(models.ApiKey, key_id)
    if key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Key not found")

    for field, val in body.model_dump(exclude_unset=True).items():
        setattr(key, field, val)

    await db.commit()
    await db.refresh(key)
    return key


@router.delete("/keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(key_id: int, db: AsyncSession = Depends(get_db)):
    key = await db.get(models.ApiKey, key_id)
    if key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Key not found")
    await db.delete(key)
    await db.commit()


# ─── Limits ───────────────────────────────────────────────────────────────────


@router.put(
    "/users/{user_id}/limits",
    response_model=List[schemas.UsageLimitWithCounter],
)
async def upsert_limits(
    user_id: int,
    body: schemas.UsageLimitItem,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    await _get_user_or_404(user_id, db)

    existing: models.UsageLimit | None = await db.scalar(
        select(models.UsageLimit).where(
            models.UsageLimit.user_id == user_id,
            models.UsageLimit.type == body.type,
            models.UsageLimit.period == body.period,
        )
    )
    if existing:
        existing.cap = body.cap
    else:
        db.add(
            models.UsageLimit(
                user_id=user_id,
                type=body.type,
                period=body.period,
                cap=body.cap,
            )
        )

    await db.commit()
    await set_limit_counter(redis, db, user_id, body.type, body.period)

    rows = (
        (
            await db.execute(
                select(models.UsageLimit).where(models.UsageLimit.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )

    now = datetime.now(timezone.utc)
    result = []
    for row in rows:
        current = await get_counter(
            redis, user_id, row.type.value, row.period.value
        )
        reset_at = now + timedelta(seconds=ttl_for_period(row.period.value))
        result.append(
            schemas.UsageLimitWithCounter.model_validate(
                {
                    **schemas.UsageLimitResponse.model_validate(row).model_dump(),
                    "current": Decimal(str(current)),
                    "reset_at": reset_at,
                }
            )
        )
    return result


@router.get(
    "/users/{user_id}/limits",
    response_model=List[schemas.UsageLimitWithCounter],
)
async def get_limits(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    await _get_user_or_404(user_id, db)

    rows = (
        (
            await db.execute(
                select(models.UsageLimit).where(models.UsageLimit.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )

    now = datetime.now(timezone.utc)
    result = []
    for row in rows:
        current = await get_counter(
            redis, user_id, row.type.value, row.period.value
        )
        reset_at = now + timedelta(seconds=ttl_for_period(row.period.value))
        result.append(
            schemas.UsageLimitWithCounter.model_validate(
                {
                    **schemas.UsageLimitResponse.model_validate(row).model_dump(),
                    "current": Decimal(str(current)),
                    "reset_at": reset_at,
                }
            )
        )
    return result


@router.post("/users/{user_id}/limits/reset", status_code=status.HTTP_200_OK)
async def reset_limits(
    user_id: int,
    type: Optional[str] = Query(None, description="Limit type to target, e.g. 'cost'"),
    period: Optional[str] = Query(None, description="Period to target, e.g. 'monthly'"),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    await _get_user_or_404(user_id, db)

    await set_usage_counter(redis, user_id, type, period, 0)

    return {
        "detail": "Counters reset",
        "user_id": user_id,
        "type": type,
        "period": period,
    }


# ─── Logs ─────────────────────────────────────────────────────────────────────


@router.get("/logs", response_model=List[schemas.LogResponse])
async def list_logs(
    user_id: Optional[int] = Query(None),
    model: Optional[str] = Query(None),
    from_: Optional[datetime] = Query(None, alias="from"),
    to: Optional[datetime] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    q = select(models.RequestLog).order_by(models.RequestLog.created_at.desc())
    if user_id is not None:
        q = q.where(models.RequestLog.user_id == user_id)
    if model:
        q = q.where(models.RequestLog.model == model)
    if from_:
        q = q.where(models.RequestLog.created_at >= from_)
    if to:
        q = q.where(models.RequestLog.created_at <= to)
    q = q.limit(limit)
    return (await db.execute(q)).scalars().all()


@router.get("/users/{user_id}/logs", response_model=List[schemas.LogResponse])
async def list_user_logs(
    user_id: int,
    model: Optional[str] = Query(None),
    from_: Optional[datetime] = Query(None, alias="from"),
    to: Optional[datetime] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    await _get_user_or_404(user_id, db)

    q = (
        select(models.RequestLog)
        .where(models.RequestLog.user_id == user_id)
        .order_by(models.RequestLog.created_at.desc())
    )
    if model:
        q = q.where(models.RequestLog.model == model)
    if from_:
        q = q.where(models.RequestLog.created_at >= from_)
    if to:
        q = q.where(models.RequestLog.created_at <= to)
    q = q.limit(limit)
    return (await db.execute(q)).scalars().all()


# ─── Usage ────────────────────────────────────────────────────────────────────


async def _build_usage_summary(
    db: AsyncSession, user_id: Optional[int] = None
) -> schemas.UsageSummary:
    """Shared aggregation logic for both per-user and global usage endpoints."""

    def _apply_filter(q):
        if user_id is not None:
            return q.where(models.RequestLog.user_id == user_id)
        return q

    # ── Totals ──────────────────────────────────────────────────────────────
    total_row = (
        await db.execute(
            _apply_filter(
                select(
                    func.count(models.RequestLog.id),
                    func.coalesce(func.sum(models.RequestLog.input_tokens), 0),
                    func.coalesce(func.sum(models.RequestLog.output_tokens), 0),
                    func.coalesce(func.sum(models.RequestLog.total_tokens), 0),
                    func.coalesce(func.sum(models.RequestLog.cost_usd), 0),
                )
            )
        )
    ).one()

    # ── By model ─────────────────────────────────────────────────────────────
    model_rows = (
        await db.execute(
            _apply_filter(
                select(
                    models.RequestLog.model,
                    func.count(models.RequestLog.id).label("requests"),
                    func.coalesce(func.sum(models.RequestLog.input_tokens), 0).label(
                        "input_tokens"
                    ),
                    func.coalesce(func.sum(models.RequestLog.output_tokens), 0).label(
                        "output_tokens"
                    ),
                    func.coalesce(func.sum(models.RequestLog.total_tokens), 0).label(
                        "total_tokens"
                    ),
                    func.coalesce(func.sum(models.RequestLog.cost_usd), 0).label(
                        "cost_usd"
                    ),
                )
            )
            .group_by(models.RequestLog.model)
            .order_by(func.count(models.RequestLog.id).desc())
        )
    ).all()

    # ── By day ───────────────────────────────────────────────────────────────
    day_expr = func.date_trunc("day", models.RequestLog.created_at)
    day_rows = (
        await db.execute(
            _apply_filter(
                select(
                    day_expr.label("day"),
                    func.count(models.RequestLog.id).label("requests"),
                    func.coalesce(func.sum(models.RequestLog.total_tokens), 0).label(
                        "total_tokens"
                    ),
                    func.coalesce(func.sum(models.RequestLog.cost_usd), 0).label(
                        "cost_usd"
                    ),
                )
            )
            .group_by(day_expr)
            .order_by(day_expr.desc())
        )
    ).all()

    return schemas.UsageSummary(
        total_requests=total_row[0],
        total_input_tokens=total_row[1],
        total_output_tokens=total_row[2],
        total_tokens=total_row[3],
        total_cost_usd=total_row[4],
        by_model=[
            schemas.ModelUsage(
                model=r.model,
                requests=r.requests,
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                total_tokens=r.total_tokens,
                cost_usd=r.cost_usd,
            )
            for r in model_rows
        ],
        by_day=[
            schemas.DayUsage(
                date=r.day.date().isoformat(),
                requests=r.requests,
                total_tokens=r.total_tokens,
                cost_usd=r.cost_usd,
            )
            for r in day_rows
        ],
    )


@router.get("/users/{user_id}/usage", response_model=schemas.UsageSummary)
async def get_user_usage(user_id: int, db: AsyncSession = Depends(get_db)):
    await _get_user_or_404(user_id, db)
    return await _build_usage_summary(db, user_id=user_id)


@router.get("/usage", response_model=schemas.UsageSummary)
async def get_global_usage(db: AsyncSession = Depends(get_db)):
    return await _build_usage_summary(db)
