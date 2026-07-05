from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Sequence

from rich.console import Console
from rich.table import Table

console = Console()

Column = tuple[str, str]


def print_json(data: Any) -> None:
    console.print_json(json.dumps(data, indent=2, default=str))


def print_table(
    title: str,
    columns: Sequence[Column],
    rows: Iterable[Mapping[str, Any]],
    *,
    empty_message: str = "No records found.",
) -> None:
    materialized_rows = list(rows)
    if not materialized_rows:
        console.print(empty_message)
        return

    table = Table(title=title, show_lines=False, expand=False)
    for heading, _ in columns:
        justify = "right" if _looks_numeric_heading(heading) else "left"
        table.add_column(heading, overflow="fold", justify=justify)

    for row in materialized_rows:
        table.add_row(*(_format_value(row.get(key)) for _, key in columns))

    console.print(table)


def print_record(title: str, values: Mapping[str, Any]) -> None:
    table = Table(title=title, show_header=False, expand=False)
    table.add_column("Field", style="bold")
    table.add_column("Value", overflow="fold")

    for key, value in values.items():
        table.add_row(str(key), _format_value(value))

    console.print(table)


def print_usage_summary(summary: Mapping[str, Any]) -> None:
    print_record(
        "Usage Totals",
        {
            "Requests": summary.get("total_requests"),
            "Input tokens": summary.get("total_input_tokens"),
            "Output tokens": summary.get("total_output_tokens"),
            "Total tokens": summary.get("total_tokens"),
            "Cost USD": summary.get("total_cost_usd"),
        },
    )
    print_table(
        "Usage By Model",
        [
            ("Model", "model"),
            ("Requests", "requests"),
            ("Input", "input_tokens"),
            ("Output", "output_tokens"),
            ("Total", "total_tokens"),
            ("Cost USD", "cost_usd"),
        ],
        summary.get("by_model", []),
        empty_message="No model usage found.",
    )
    print_table(
        "Usage By Day",
        [
            ("Date", "date"),
            ("Requests", "requests"),
            ("Total Tokens", "total_tokens"),
            ("Cost USD", "cost_usd"),
        ],
        summary.get("by_day", []),
        empty_message="No daily usage found.",
    )


def with_remaining(row: Mapping[str, Any]) -> dict[str, Any]:
    enriched = dict(row)
    cap = _to_decimal(row.get("cap"))
    current = _to_decimal(row.get("current"))
    enriched["remaining"] = cap - current if cap is not None and current is not None else None
    return enriched


def _format_value(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(item) for item in value) if value else "-"
    if isinstance(value, dict):
        return json.dumps(value, default=str, separators=(",", ": "))
    return str(value)


def _looks_numeric_heading(heading: str) -> bool:
    normalized = heading.lower()
    numeric_words = (
        "id",
        "count",
        "tokens",
        "cost",
        "cap",
        "current",
        "remaining",
        "requests",
    )
    return any(word in normalized for word in numeric_words)


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
