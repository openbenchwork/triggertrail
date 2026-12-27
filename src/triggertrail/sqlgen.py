"""SQL rendering helpers: literals, identifiers, repro scripts and statement splitting."""

from __future__ import annotations

import re
import sqlite3
from typing import Any, Iterable, Sequence

from .config import Config
from .model import Finding, Op, sequence_to_sql, terminate

_PRAGMA_RT_RE = re.compile(r"recursive_triggers\s*=\s*([A-Za-z0-9_]+)", re.IGNORECASE)


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def effective_initial_pragma(ops: Sequence[Op]) -> tuple[str, int] | None:
    """Return (raw value, numeric state) of the first recursive_triggers pragma, if any.

    Only a pragma that appears before the first data operation counts as the
    initial connection state.
    """
    for op in ops:
        if op.kind == "pragma":
            match = _PRAGMA_RT_RE.search(op.statements[0])
            if match:
                raw = match.group(1)
                try:
                    state = int(raw)
                except ValueError:
                    state = 1 if raw.upper() in ("ON", "TRUE", "YES") else 0
                return raw, state
            continue
        return None
    return None


def ensure_initial_pragma(ops: Sequence[Op]) -> tuple[Op, ...]:
    """Make the initial ``recursive_triggers`` state explicit in a rendered repro."""
    result = tuple(ops)
    if effective_initial_pragma(result) is not None:
        return result
    return (Op("pragma", ("PRAGMA recursive_triggers = OFF",)), *result)


def repro_statement_count(ops: Sequence[Op]) -> int:
    """Statement count of the standalone repro (explicit initial pragma included)."""
    explicit = ensure_initial_pragma(ops)
    return sum(op.statement_count() for op in explicit)


def _compact(value: Any, limit: int = 120) -> str:
    text = repr(value)
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text


def render_repro(config: Config, ops: Sequence[Op], finding: Finding | None = None, *, note: str = "") -> str:
    """Render a standalone SQL script: schema, write sequence, verification.

    The final statement is the FTS5 ``integrity-check`` with ``rank=1``. It
    raises an FTS5 integrity error (for example ``database disk image is
    malformed`` or ``fts5: checksum mismatch``) on a drifted index, so the
    script itself is an executable regression test.
    """
    explicit_ops = ensure_initial_pragma(ops)
    count = sum(op.statement_count() for op in explicit_ops)
    header = [
        "-- TriggerTrail standalone reproduction",
        f"-- config: {config.id}",
        f"-- title: {config.title}",
    ]
    if config.role != "target":
        header.append(f"-- role: {config.role}")
    if config.category:
        header.append(f"-- category: {config.category}")
    if config.attribution:
        header.append(f"-- attribution: {config.attribution}")
    header.append(f"-- write-sequence statements: {count}")
    if finding is not None:
        header.append(f"-- first divergence: {finding.kind} at step {finding.op_index}: {finding.sql}")
        if finding.integrity_error:
            header.append(f"-- integrity-check(rank=1) error: {finding.integrity_error}")
        for diff in finding.query_diffs[:4]:
            label = f"snippet({diff.column})" if diff.kind == "snippet" else "rows"
            header.append(
                f"-- {label} for MATCH {diff.query!r}: expected {_compact(diff.expected)}, "
                f"actual {_compact(diff.actual)}"
            )
    if note:
        header.append(f"-- note: {note}")
    header.extend(
        [
            "-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5",
            "-- run: python -m triggertrail reproduce --repro <this file>",
            "",
        ]
    )
    verification = (
        f"INSERT INTO {quote_ident(config.fts_table)} ({quote_ident(config.fts_table)}, rank) "
        "VALUES ('integrity-check', 1);"
    )
    parts = [
        "\n".join(header),
        config.schema_sql.strip(),
        "",
        "-- write sequence",
        sequence_to_sql(explicit_ops),
        "",
        "-- verification (expects an error when the index has drifted)",
        verification,
        "",
    ]
    return "\n".join(parts)


def render_ops(ops: Iterable[Op]) -> list[str]:
    """One readable SQL line per op (multi-line for transaction blocks)."""
    return [op.sql() for op in ops]


def split_sql(script: str) -> list[str]:
    """Split a SQL script into complete statements.

    Uses ``sqlite3.complete_statement`` so semicolons inside trigger bodies
    (``BEGIN ... END``) and inside string literals are handled correctly.
    Line comments and blank statements are skipped.
    """
    statements: list[str] = []
    buffer = ""
    for line in script.splitlines(keepends=True):
        stripped = line.strip()
        if not buffer and (not stripped or stripped.startswith("--")):
            continue
        buffer += line
        if sqlite3.complete_statement(buffer):
            stmt = buffer.strip()
            buffer = ""
            if stmt and not all(part.strip().startswith("--") or not part.strip() for part in stmt.splitlines()):
                statements.append(stmt)
    if buffer.strip():
        raise ValueError(f"incomplete SQL statement at end of script: {buffer.strip()[:80]!r}")
    return statements


def fts_integrity_check_sql(config: Config, rank: int = 1) -> str:
    fts = quote_ident(config.fts_table)
    return f"INSERT INTO {fts} ({fts}, rank) VALUES ('integrity-check', {rank})"


__all__ = [
    "ensure_initial_pragma",
    "effective_initial_pragma",
    "fts_integrity_check_sql",
    "quote_ident",
    "render_ops",
    "render_repro",
    "repro_statement_count",
    "split_sql",
    "sql_literal",
    "terminate",
]
