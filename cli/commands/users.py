from __future__ import annotations

import typer

from cli.client import AdminClient, confirm_or_exit, get_config, request, require_any
from cli.rendering import (
    console,
    print_json,
    print_record,
    print_table,
    print_usage_summary,
    with_remaining,
)

app = typer.Typer(no_args_is_help=True)


@app.command("create")
def create_user(
    name: str = typer.Option(..., "--name", "-n", help="User display name."),
    label: str = typer.Option(
        ...,
        "--label",
        "-l",
        help="User label in the current API.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    data = request("POST", "/admin/users", json_body={"name": name, "label": label})
    if json_output:
        print_json(data)
        return
    _print_user_table("User Created", [data])


@app.command("list")
def list_users(
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    data = request("GET", "/admin/users")
    if json_output:
        print_json(data)
        return
    print_table(
        "Users",
        [
            ("ID", "id"),
            ("Name", "name"),
            ("Label", "label"),
            ("Keys", "key_count"),
            ("Created", "created_at"),
            ("Updated", "updated_at"),
        ],
        data,
        empty_message="No users found.",
    )


@app.command("show")
def show_user(
    user_id: int = typer.Argument(..., help="User ID."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    with AdminClient(get_config()) as client:
        user = client.request("GET", f"/admin/users/{user_id}")
        limits = client.request("GET", f"/admin/users/{user_id}/limits")
        usage = client.request("GET", f"/admin/users/{user_id}/usage")

    detail = {**user, "limits": limits, "usage": usage}
    if json_output:
        print_json(detail)
        return

    print_record(
        "User Detail",
        {
            "ID": user.get("id"),
            "Name": user.get("name"),
            "Label": user.get("label"),
            "Created": user.get("created_at"),
            "Updated": user.get("updated_at"),
        },
    )
    print_table(
        "User Keys",
        [
            ("ID", "id"),
            ("Prefix", "key_prefix"),
            ("Label", "label"),
            ("Allowed Models", "allowed_models"),
            ("Created", "created_at"),
        ],
        user.get("keys", []),
        empty_message="No keys for this user.",
    )
    print_table(
        "User Limits",
        [
            ("ID", "id"),
            ("Type", "type"),
            ("Period", "period"),
            ("Cap", "cap"),
            ("Current", "current"),
            ("Remaining", "remaining"),
            ("Reset At", "reset_at"),
        ],
        [with_remaining(row) for row in limits],
        empty_message="No limits for this user.",
    )
    console.rule("Usage")
    print_usage_summary(usage)


@app.command("update")
def update_user(
    user_id: int = typer.Argument(..., help="User ID."),
    name: str | None = typer.Option(None, "--name", "-n", help="New user name."),
    label: str | None = typer.Option(
        None,
        "--label",
        "-l",
        help="New user label.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    payload = {
        key: value
        for key, value in {"name": name, "label": label}.items()
        if value is not None
    }
    require_any(payload, "Pass at least one field to update.")

    data = request("PATCH", f"/admin/users/{user_id}", json_body=payload)
    if json_output:
        print_json(data)
        return
    _print_user_table("User Updated", [data])


@app.command("delete")
def delete_user(
    user_id: int = typer.Argument(..., help="User ID to delete."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation."),
) -> None:
    confirm_or_exit(f"Hard delete user {user_id} and all of their keys?", yes)
    request("DELETE", f"/admin/users/{user_id}")
    typer.echo(f"User {user_id} deleted.")


def _print_user_table(title: str, rows: list[dict]) -> None:
    print_table(
        title,
        [
            ("ID", "id"),
            ("Name", "name"),
            ("Label", "label"),
            ("Created", "created_at"),
            ("Updated", "updated_at"),
        ],
        rows,
    )
