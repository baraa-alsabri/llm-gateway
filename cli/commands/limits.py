from __future__ import annotations

from decimal import Decimal, InvalidOperation

import typer

from cli.client import fail, request
from cli.rendering import print_json, print_table, with_remaining

app = typer.Typer(no_args_is_help=True)

VALID_TYPES = {"token", "cost"}
VALID_PERIODS = {"daily", "monthly"}


@app.command("set")
def set_limit(
    user_id: int = typer.Argument(..., help="User ID."),
    type_: str = typer.Option(..., "--type", help="Limit type: token or cost."),
    period: str = typer.Option(..., "--period", help="Limit period: daily or monthly."),
    cap: str = typer.Option(..., "--cap", help="Positive cap value."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    limit_type = _require_choice(type_, VALID_TYPES, "type")
    limit_period = _require_choice(period, VALID_PERIODS, "period")
    limit_cap = _require_positive_decimal(cap)

    data = request(
        "PUT",
        f"/admin/users/{user_id}/limits",
        json_body={
            "type": limit_type,
            "period": limit_period,
            "cap": str(limit_cap),
        },
    )
    if json_output:
        print_json(data)
        return
    _print_limits(data)


@app.command("show")
def show_limits(
    user_id: int = typer.Argument(..., help="User ID."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    data = request("GET", f"/admin/users/{user_id}/limits")
    if json_output:
        print_json(data)
        return
    _print_limits(data)


@app.command("reset")
def reset_limits(
    user_id: int = typer.Argument(..., help="User ID."),
    type_: str | None = typer.Option(None, "--type", help="Optional limit type: token or cost."),
    period: str | None = typer.Option(
        None,
        "--period",
        help="Optional period: daily or monthly.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    params = {
        "type": _require_choice(type_, VALID_TYPES, "type") if type_ else None,
        "period": _require_choice(period, VALID_PERIODS, "period") if period else None,
    }
    data = request("POST", f"/admin/users/{user_id}/limits/reset", params=params)
    if json_output:
        print_json(data)
        return
    typer.echo(data.get("detail", "Counters reset."))


def _print_limits(rows: list[dict]) -> None:
    print_table(
        "Usage Limits",
        [
            ("ID", "id"),
            ("Type", "type"),
            ("Period", "period"),
            ("Cap", "cap"),
            ("Current", "current"),
            ("Remaining", "remaining"),
            ("Reset At", "reset_at"),
        ],
        [with_remaining(row) for row in rows],
        empty_message="No limits configured.",
    )


def _require_choice(value: str, choices: set[str], name: str) -> str:
    normalized = value.lower()
    if normalized not in choices:
        fail(f"{name} must be one of: {', '.join(sorted(choices))}.")
    return normalized


def _require_positive_decimal(value: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except (InvalidOperation, ValueError):
        fail("cap must be a decimal number.")
    if parsed <= 0:
        fail("cap must be greater than zero.")
    return parsed
