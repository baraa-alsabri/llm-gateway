from __future__ import annotations

from typing import List, Optional

import typer

from cli.client import confirm_or_exit, fail, request, require_any
from cli.rendering import console, print_json, print_table

app = typer.Typer(no_args_is_help=True)


@app.command("create")
def create_key(
    user_id: int = typer.Argument(..., help="User ID that will own the key."),
    allowed_models: Optional[List[str]] = typer.Option(
        None,
        "--model",
        "-m",
        help="Allowed model in provider/model form. Repeat for multiple models.",
    ),
    label: str | None = typer.Option(None, "--label", "-l", help="Optional key label."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    payload = {
        "allowed_models": allowed_models or [],
        "label": label,
    }
    data = request("POST", f"/admin/users/{user_id}/keys", json_body=payload)
    if json_output:
        print_json(data)
        return

    plaintext = data.get("plaintext_key")
    console.print(
        "[bold red]WARNING:[/bold red] "
        "This plaintext key is shown once. Store it now."
    )
    console.print(f"[bold]Plaintext key:[/bold] {plaintext}")
    print_table(
        "Key Created",
        [
            ("ID", "id"),
            ("User ID", "user_id"),
            ("Prefix", "key_prefix"),
            ("Label", "label"),
            ("Allowed Models", "allowed_models"),
            ("Created", "created_at"),
        ],
        [data],
    )


@app.command("list")
def list_keys(
    user_id: int = typer.Argument(..., help="User ID."),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    data = request("GET", f"/admin/users/{user_id}/keys")
    if json_output:
        print_json(data)
        return
    _print_key_table("User Keys", data)


@app.command("update")
def update_key(
    key_id: int = typer.Argument(..., help="Key ID."),
    allowed_models: Optional[List[str]] = typer.Option(
        None,
        "--model",
        "-m",
        help="Allowed model in provider/model form. Repeat to replace the list.",
    ),
    clear_models: bool = typer.Option(
        False,
        "--clear-models",
        help="Replace allowed models with an empty list.",
    ),
    label: str | None = typer.Option(None, "--label", "-l", help="New key label."),
    clear_label: bool = typer.Option(
        False,
        "--clear-label",
        help="Set the key label to null.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    if clear_models and allowed_models:
        fail("Use either --model or --clear-models, not both.")
    if clear_label and label is not None:
        fail("Use either --label or --clear-label, not both.")

    payload = {}
    if allowed_models is not None:
        payload["allowed_models"] = allowed_models
    if clear_models:
        payload["allowed_models"] = []
    if label is not None:
        payload["label"] = label
    if clear_label:
        payload["label"] = None
    require_any(payload, "Pass at least one field to update.")

    data = request("PATCH", f"/admin/keys/{key_id}", json_body=payload)
    if json_output:
        print_json(data)
        return
    _print_key_table("Key Updated", [data])


@app.command("revoke")
@app.command("delete")
def revoke_key(
    key_id: int = typer.Argument(..., help="Key ID to revoke."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation."),
) -> None:
    confirm_or_exit(f"Revoke key {key_id} immediately?", yes)
    request("DELETE", f"/admin/keys/{key_id}")
    typer.echo(f"Key {key_id} revoked.")


def _print_key_table(title: str, rows: list[dict]) -> None:
    print_table(
        title,
        [
            ("ID", "id"),
            ("User ID", "user_id"),
            ("Prefix", "key_prefix"),
            ("Label", "label"),
            ("Allowed Models", "allowed_models"),
            ("Created", "created_at"),
        ],
        rows,
        empty_message="No keys found.",
    )
