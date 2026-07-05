from __future__ import annotations

import typer

from cli.client import request
from cli.rendering import print_json, print_table, print_usage_summary

app = typer.Typer(no_args_is_help=True)


@app.command("list")
def list_logs(
    user_id: int | None = typer.Option(None, "--user-id", help="Filter by user ID."),
    model: str | None = typer.Option(None, "--model", help="Filter by exact model."),
    from_: str | None = typer.Option(None, "--from", help="Start datetime, ISO-8601."),
    to: str | None = typer.Option(None, "--to", help="End datetime, ISO-8601."),
    limit: int = typer.Option(100, "--limit", min=1, max=1000, help="Maximum rows."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    data = request(
        "GET",
        "/admin/logs",
        params={
            "user_id": user_id,
            "model": model,
            "from": from_,
            "to": to,
            "limit": limit,
        },
    )
    if json_output:
        print_json(data)
        return
    _print_logs("Request Logs", data)


@app.command("user")
def list_user_logs(
    user_id: int = typer.Argument(..., help="User ID."),
    model: str | None = typer.Option(None, "--model", help="Filter by exact model."),
    from_: str | None = typer.Option(None, "--from", help="Start datetime, ISO-8601."),
    to: str | None = typer.Option(None, "--to", help="End datetime, ISO-8601."),
    limit: int = typer.Option(100, "--limit", min=1, max=1000, help="Maximum rows."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    data = request(
        "GET",
        f"/admin/users/{user_id}/logs",
        params={"model": model, "from": from_, "to": to, "limit": limit},
    )
    if json_output:
        print_json(data)
        return
    _print_logs(f"Request Logs For User {user_id}", data)


@app.command("usage")
def usage(
    user_id: int | None = typer.Option(None, "--user-id", help="Show usage for one user."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    path = f"/admin/users/{user_id}/usage" if user_id is not None else "/admin/usage"
    data = request("GET", path)
    if json_output:
        print_json(data)
        return
    print_usage_summary(data)


def _print_logs(title: str, rows: list[dict]) -> None:
    print_table(
        title,
        [
            ("ID", "id"),
            ("Created", "created_at"),
            ("User ID", "user_id"),
            ("Key ID", "api_key_id"),
            ("Provider", "provider"),
            ("Model", "model"),
            ("Type", "call_type"),
            ("Status", "status"),
            ("Tokens", "total_tokens"),
            ("Cost USD", "cost_usd"),
            ("Error", "error_message"),
        ],
        rows,
        empty_message="No logs found.",
    )

