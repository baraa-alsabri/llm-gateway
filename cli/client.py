from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import click
import httpx
import typer
from rich.console import Console

err_console = Console(stderr=True)


@dataclass(frozen=True)
class GatewayConfig:
    gateway_url: str
    admin_token: str
    timeout: float = 30.0

    @classmethod
    def from_sources(
        cls,
        gateway_url: str | None = None,
        admin_token: str | None = None,
        timeout: float = 30.0,
    ) -> "GatewayConfig":
        env_file = _read_dotenv()
        resolved_url = _first_present(
            gateway_url,
            os.getenv("GATEWAY_URL"),
            env_file.get("GATEWAY_URL"),
        )
        resolved_token = _first_present(
            admin_token,
            os.getenv("ADMIN_TOKEN"),
            env_file.get("ADMIN_TOKEN"),
        )

        missing = []
        if not resolved_url:
            missing.append("GATEWAY_URL")
        if not resolved_token:
            missing.append("ADMIN_TOKEN")
        if missing:
            fail(
                "Missing "
                + ", ".join(missing)
                + ". Set them in the environment or in a local .env file."
            )

        assert resolved_url is not None
        assert resolved_token is not None

        normalized_url = resolved_url.rstrip("/")
        if not normalized_url.startswith(("http://", "https://")):
            fail("GATEWAY_URL must start with http:// or https://.")

        return cls(
            gateway_url=normalized_url,
            admin_token=resolved_token,
            timeout=timeout,
        )


@dataclass(frozen=True)
class GatewayConfigSource:
    gateway_url: str | None = None
    admin_token: str | None = None
    timeout: float = 30.0

    def resolve(self) -> GatewayConfig:
        return GatewayConfig.from_sources(
            gateway_url=self.gateway_url,
            admin_token=self.admin_token,
            timeout=self.timeout,
        )


class AdminClient:
    def __init__(self, config: GatewayConfig):
        self._client = httpx.Client(
            base_url=config.gateway_url,
            headers={
                "Authorization": f"Bearer {config.admin_token}",
                "Accept": "application/json",
            },
            timeout=config.timeout,
        )

    def __enter__(self) -> "AdminClient":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self._client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        clean_params = _without_none(params)
        try:
            response = self._client.request(
                method,
                path,
                json=json_body,
                params=clean_params,
            )
        except httpx.RequestError as exc:
            fail(f"Could not reach gateway at {self._client.base_url}: {exc}")

        if response.status_code >= 400:
            fail(_format_http_error(response))

        if response.status_code == 204 or not response.content:
            return None

        try:
            return response.json()
        except ValueError:
            return response.text


def get_config() -> GatewayConfig:
    ctx = click.get_current_context(silent=True)
    parsed_sources: dict[str, Any] = {}
    while ctx is not None:
        if isinstance(ctx.obj, GatewayConfig):
            return ctx.obj
        if isinstance(ctx.obj, GatewayConfigSource):
            return ctx.obj.resolve()
        parsed_sources.update(
            {
                key: value
                for key, value in ctx.params.items()
                if key in {"gateway_url", "admin_token", "timeout"} and value is not None
            }
        )
        ctx = ctx.parent
    parsed_sources = {**_read_root_options_from_argv(), **parsed_sources}
    if parsed_sources:
        return GatewayConfig.from_sources(
            gateway_url=parsed_sources.get("gateway_url"),
            admin_token=parsed_sources.get("admin_token"),
            timeout=parsed_sources.get("timeout", 30.0),
        )
    return GatewayConfig.from_sources()


def _read_root_options_from_argv() -> dict[str, Any]:
    values: dict[str, Any] = {}
    args = sys.argv[1:]
    option_names = {
        "--gateway-url": "gateway_url",
        "--admin-token": "admin_token",
        "--timeout": "timeout",
    }

    index = 0
    while index < len(args):
        arg = args[index]
        matched = False
        for flag, key in option_names.items():
            if arg == flag and index + 1 < len(args):
                values[key] = _coerce_root_option(key, args[index + 1])
                index += 2
                matched = True
                break
            if arg.startswith(flag + "="):
                values[key] = _coerce_root_option(key, arg.split("=", 1)[1])
                index += 1
                matched = True
                break
        if not matched:
            index += 1

    return values


def _coerce_root_option(key: str, value: str) -> Any:
    if key == "timeout":
        try:
            return float(value)
        except ValueError:
            fail("timeout must be a number.")
    return value


def request(
    method: str,
    path: str,
    *,
    json_body: Any | None = None,
    params: Mapping[str, Any] | None = None,
) -> Any:
    with AdminClient(get_config()) as client:
        return client.request(method, path, json_body=json_body, params=params)


def fail(message: str) -> None:
    err_console.print(f"[bold red]Error:[/bold red] {message}")
    raise typer.Exit(1)


def require_any(payload: Mapping[str, Any], message: str) -> None:
    if not payload:
        fail(message)


def confirm_or_exit(message: str, yes: bool) -> None:
    if yes:
        return
    if not typer.confirm(message):
        raise typer.Exit()


def _format_http_error(response: httpx.Response) -> str:
    detail: Any
    try:
        body = response.json()
        detail = body.get("detail", body)
    except ValueError:
        detail = response.text.strip() or response.reason_phrase

    if isinstance(detail, list):
        detail = "; ".join(_format_detail_item(item) for item in detail)
    elif isinstance(detail, dict):
        detail = ", ".join(f"{key}={value}" for key, value in detail.items())

    return f"{response.status_code} {response.reason_phrase}: {detail}"


def _format_detail_item(item: Any) -> str:
    if isinstance(item, dict):
        loc = ".".join(str(part) for part in item.get("loc", []))
        msg = item.get("msg", item)
        return f"{loc}: {msg}" if loc else str(msg)
    return str(item)


def _without_none(values: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not values:
        return None
    return {key: value for key, value in values.items() if value is not None}


def _first_present(*values: str | None) -> str | None:
    for value in values:
        if value is not None and value.strip():
            return value.strip()
    return None


def _read_dotenv() -> dict[str, str | None]:
    path = Path.cwd() / ".env"
    if not path.exists():
        return {}

    try:
        from dotenv import dotenv_values
    except ImportError:
        return {}

    return dict(dotenv_values(path))
