from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

from litellm import acompletion, completion_cost, cost_per_token, stream_chunk_builder
from litellm.litellm_core_utils.streaming_handler import CustomStreamWrapper

from app.config import settings


class LLMTimeoutError(Exception):
    """Raised when an upstream LLM provider does not respond in time."""


def detect_stream(
    request: dict[str, Any] | None = None,
    response: Any = None,
) -> bool:
    if request is not None:
        return bool(request.get("stream", False))
    return isinstance(response, CustomStreamWrapper)


async def create_chat_completion(
    provider_api_key: str,
    request_body: dict[str, Any],
) -> dict[str, Any]:
    try:
        response = await asyncio.wait_for(
            acompletion(api_key=provider_api_key, **request_body),
            timeout=settings.LLM_TIMEOUT_SECONDS,
        )
    except TimeoutError as exc:
        raise LLMTimeoutError("LLM request timed out") from exc

    if hasattr(response, "model_dump"):
        return response.model_dump()
    return dict(response)


async def calculate_completion_cost(
    response: Any,
    model: str | None = None,
    is_stream: bool = False,
) -> Decimal:
    try:
        if is_stream:
            chunks = response if isinstance(response, list) else [
                chunk async for chunk in response
            ]
            response = stream_chunk_builder(chunks, messages=None)

        cost = completion_cost(completion_response=response)
        if cost:
            return Decimal(str(cost))
    except Exception:
        pass

    usage = _usage(response)
    if usage is None:
        return Decimal("0")

    model_name = model or _value(response, "model")
    if model_name is None:
        return Decimal("0")

    try:
        prompt_cost, completion_cost_value = cost_per_token(
            model=model_name,
            prompt_tokens=_value(usage, "prompt_tokens") or 0,
            completion_tokens=_value(usage, "completion_tokens") or 0,
        )
        return Decimal(str(prompt_cost)) + Decimal(str(completion_cost_value))
    except Exception:
        return Decimal("0")


def _usage(response: Any) -> Any:
    return _value(response, "usage")


def _value(source: Any, key: str) -> Any:
    if isinstance(source, dict):
        return source.get(key)
    return getattr(source, key, None)
