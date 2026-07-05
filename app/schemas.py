from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# Re-use the same enum definitions from models so values stay in sync.
# If this import causes circular issues, move the three enums to
# app/enums.py and import from there in both models and schemas.
from app.models import UsagePeriod, UsageType

# ─── Providers ────────────────────────────────────────────────────────────────


class ProviderCreate(BaseModel):
    provider: str = Field(..., max_length=50)
    key: str  # plaintext; encrypted before storage, never returned


class ProviderResponse(BaseModel):
    id: int
    provider: str
    masked_key: str
    added_at: datetime
    updated_at: datetime


# ─── API Keys ─────────────────────────────────────────────────────────────────
# Defined before Users because UserDetail embeds these.


class ApiKeyCreate(BaseModel):
    allowed_models: List[str] = Field(default_factory=list)
    label: Optional[str] = Field(None, max_length=255)


class ApiKeyUpdate(BaseModel):
    allowed_models: Optional[List[str]] = None
    label: Optional[str] = None


class ApiKeyResponse(BaseModel):
    id: int
    user_id: int
    key_prefix: str  # first 16 chars shown; full key never returned after creation
    label: Optional[str]
    allowed_models: Optional[list]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ApiKeyCreateResponse(ApiKeyResponse):
    """Returned exactly once on key creation — plaintext_key is never stored."""

    plaintext_key: str


# ─── Limits ───────────────────────────────────────────────────────────────────
# Defined before Users because UserDetail embeds these.


class UsageLimitItem(BaseModel):
    type: UsageType  # token, cost
    period: UsagePeriod  # daily, monthly
    cap: Decimal = Field(..., gt=0)


class UsageLimitResponse(BaseModel):
    id: int
    user_id: int
    type: UsageType
    period: UsagePeriod
    cap: Decimal

    model_config = ConfigDict(from_attributes=True)


class UsageLimitWithCounter(UsageLimitResponse):
    current: float | None = None
    reset_at: datetime | None = None


# ─── Users ────────────────────────────────────────────────────────────────────


class UserCreate(BaseModel):
    name: str = Field(..., max_length=255)
    label: str = Field(..., max_length=255)


class UserUpdate(BaseModel):
    name: str = Field(None, max_length=255)
    label: str = Field(None, max_length=255)


class UserResponse(BaseModel):
    id: int
    name: str
    label: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserListItem(UserResponse):
    """For GET /admin/users — adds aggregate key count."""

    key_count: int


class UserDetail(UserResponse):
    """For GET /admin/users/{user_id} — full breakdown."""

    keys: List[ApiKeyResponse]
    limits: List[UsageLimitWithCounter]


# ─── Logs ─────────────────────────────────────────────────────────────────────


class LogResponse(BaseModel):
    id: int
    request_id: str
    user_id: Optional[int]
    api_key_id: Optional[int]
    provider: str
    model: str
    call_type: str
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    total_tokens: Optional[int]
    request: dict[str, Any]
    response: dict[str, Any]
    cost_usd: Optional[Decimal]
    status: str
    error_message: Optional[str]
    is_streaming: bool | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ─── Usage summary ────────────────────────────────────────────────────────────


class ModelUsage(BaseModel):
    model: str
    requests: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: Decimal


class DayUsage(BaseModel):
    date: str  # ISO-8601 date string "2025-01-15"
    requests: int
    total_tokens: int
    cost_usd: Decimal


class UsageSummary(BaseModel):
    total_requests: int
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    total_cost_usd: Decimal
    by_model: List[ModelUsage]
    by_day: List[DayUsage]
