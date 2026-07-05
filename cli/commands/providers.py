from __future__ import annotations

import typer

from cli.client import confirm_or_exit, fail, request
from cli.rendering import print_json, print_table

app = typer.Typer(no_args_is_help=True)


@app.command("create")
def create_provider(
    provider: str = typer.Argument(..., help="Provider name, for example openai."),
    key: str | None = typer.Option(
        None,
        "--key",
        "-k",
        prompt=True,
        hide_input=True,
        help="Plaintext provider API key. Prompted securely when omitted.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    if not key:
        fail("Provider key cannot be empty.")

    data = request(
        "POST",
        "/admin/providers",
        json_body={"provider": provider, "key": key},
    )
    if json_output:
        print_json(data)
        return
    print_table(
        "Provider Created",
        [
            ("ID", "id"),
            ("Provider", "provider"),
            ("Masked Key", "masked_key"),
            ("Added", "added_at"),
            ("Updated", "updated_at"),
        ],
        [data],
    )


@app.command("list")
def list_providers(
    json_output: bool = typer.Option(False, "--json", help="Print raw JSON."),
) -> None:
    data = request("GET", "/admin/providers")
    if json_output:
        print_json(data)
        return
    print_table(
        "Providers",
        [
            ("ID", "id"),
            ("Provider", "provider"),
            ("Masked Key", "masked_key"),
            ("Added", "added_at"),
            ("Updated", "updated_at"),
        ],
        data,
        empty_message="No providers configured.",
    )


@app.command("delete")
def delete_provider(
    provider: str = typer.Argument(..., help="Provider name to delete."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation."),
) -> None:
    confirm_or_exit(f"Delete provider '{provider}'?", yes)
    request("DELETE", f"/admin/providers/{provider}")
    typer.echo(f"Provider '{provider}' deleted.")

