from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Request
from fastapi import status
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import utils
from app.database import get_db, get_redis
from app.errors import request_id
from app.middleware import require_gateway_key, verify_allowed_model, verify_limit
from app.models import ApiKey, Provider, RequestLog, User
from app.services import limits, llm, logs

router = APIRouter(prefix="/v1", tags=["Proxy"])


@router.post("/chat/completions")
async def proxy_chat_completions(
    request: Request,
    background_tasks: BackgroundTasks,
    request_body: dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    auth: tuple[User, ApiKey] = Depends(require_gateway_key),
):
    user, api_key = auth
    model_name = _model_name(request_body)

    await verify_allowed_model(api_key=api_key, model=model_name)
    await verify_limit(user.id, redis)

    provider, model = _split_model(model_name)
    encrypted_key = await _provider_key(db, provider)
    provider_api_key = utils.decrypt_key(encrypted_key)

    try:
        response = await llm.create_chat_completion(
            provider_api_key=provider_api_key,
            request_body=request_body,
        )
    except (llm.LLMTimeoutError, asyncio.TimeoutError, TimeoutError) as exc:
        await _write_error_log(request, user, api_key, provider, model, request_body, exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="LLM request timed out.",
        ) from exc
    except Exception as exc:
        await _write_error_log(request, user, api_key, provider, model, request_body, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="LLM request failed.",
        ) from exc

    usage = response.get("usage") or {}
    total_tokens = int(usage.get("total_tokens") or 0)
    cost = await llm.calculate_completion_cost(response, model)
    is_stream = llm.detect_stream(request_body, response)

    await limits.increment_counter(redis, user, float(cost), total_tokens)
    background_tasks.add_task(
        logs.write_log,
        RequestLog(
            request_id=request_id(request),
            user_id=user.id,
            api_key_id=api_key.id,
            provider=provider,
            model=model,
            call_type="chat_completion",
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            total_tokens=total_tokens,
            request=request_body,
            response=response,
            cost_usd=cost,
            status="success",
            error_message=None,
            is_streaming=is_stream,
            created_at=datetime.now(),
        ),
    )

    return response


def _model_name(request_body: dict[str, Any]) -> str:
    model_name = request_body.get("model")
    if not isinstance(model_name, str) or not model_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Request body must include a model.",
        )
    return model_name


def _split_model(model_name: str) -> tuple[str, str]:
    parts = model_name.split("/", 1)
    if len(parts) != 2 or not all(parts):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Model must use provider/model format.",
        )
    return parts[0], parts[1]


async def _provider_key(db: AsyncSession, provider: str) -> str:
    stmt = select(Provider.encrypted_key).where(Provider.provider == provider)
    result = await db.execute(stmt)
    provider_api_key = result.scalar_one_or_none()
    if not provider_api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Provider '{provider}' does not have an API key configured.",
        )
    return provider_api_key


async def _write_error_log(
    request: Request,
    user: User,
    api_key: ApiKey,
    provider: str,
    model: str,
    request_body: dict[str, Any],
    exc: Exception,
) -> None:
    await logs.write_log(
        RequestLog(
            request_id=request_id(request),
            user_id=user.id,
            api_key_id=api_key.id,
            provider=provider,
            model=model,
            call_type="chat_completion",
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            request=request_body,
            response={"error": str(exc)},
            cost_usd=None,
            status="error",
            error_message=str(exc),
            is_streaming=llm.detect_stream(request_body),
            created_at=datetime.now(),
        )
    )
