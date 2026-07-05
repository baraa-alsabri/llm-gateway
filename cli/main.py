import typer

from cli.client import GatewayConfigSource
from cli.commands import keys, limits, logs, providers, users

app = typer.Typer(
    help="Admin CLI for the LLM gateway.",
    no_args_is_help=True,
    invoke_without_command=True,
)


@app.callback()
def main(
    ctx: typer.Context,
    gateway_url: str | None = typer.Option(
        None,
        "--gateway-url",
        envvar="GATEWAY_URL",
        help="Gateway base URL. Also read from GATEWAY_URL or .env.",
    ),
    admin_token: str | None = typer.Option(
        None,
        "--admin-token",
        envvar="ADMIN_TOKEN",
        help="Admin bearer token. Also read from ADMIN_TOKEN or .env.",
    ),
    timeout: float = typer.Option(
        30.0,
        "--timeout",
        min=0.1,
        help="HTTP timeout in seconds.",
    ),
) -> None:
    ctx.obj = GatewayConfigSource(
        gateway_url=gateway_url,
        admin_token=admin_token,
        timeout=timeout,
    )


app.add_typer(providers.app, name="providers", help="Manage provider master keys.")
app.add_typer(users.app, name="users", help="Manage gateway users.")
app.add_typer(keys.app, name="keys", help="Manage user gateway API keys.")
app.add_typer(limits.app, name="limits", help="Manage usage limits and counters.")
app.add_typer(logs.app, name="logs", help="Read request logs and usage summaries.")


if __name__ == "__main__":
    app()
