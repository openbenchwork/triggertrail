"""Small immutable value types shared by the generator, oracle, minimizer and reports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence


def terminate(stmt: str) -> str:
    """Return one SQL statement with exactly one trailing semicolon."""
    return stmt.strip().rstrip(";").rstrip() + ";"


@dataclass(frozen=True)
class Op:
    """One application-level operation in a generated write sequence.

    ``sql`` and ``pragma`` ops hold a single statement. ``txn`` ops hold the
    statements between ``BEGIN`` and ``COMMIT``/``ROLLBACK``. Transactions are
    atomic from the minimizer's point of view.
    """

    kind: str
    statements: tuple[str, ...]
    rollback: bool = False

    def __post_init__(self) -> None:
        if self.kind not in ("sql", "pragma", "txn"):
            raise ValueError(f"unknown op kind: {self.kind!r}")
        if self.kind in ("sql", "pragma") and len(self.statements) != 1:
            raise ValueError(f"{self.kind} op must hold exactly one statement")
        if self.kind == "txn" and not self.statements:
            raise ValueError("txn op must hold at least one statement")

    def sql(self) -> str:
        if self.kind == "txn":
            end = "ROLLBACK" if self.rollback else "COMMIT"
            body = "\n".join(terminate(s) for s in self.statements)
            return f"BEGIN;\n{body}\n{end};"
        return terminate(self.statements[0])

    def statement_count(self) -> int:
        if self.kind == "txn":
            return len(self.statements) + 2
        return 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "rollback": self.rollback,
            "statements": list(self.statements),
            "sql": self.sql(),
            "statement_count": self.statement_count(),
        }


@dataclass(frozen=True)
class QueryDiff:
    """One difference between the application index and the rebuilt reference index."""

    query: str
    kind: str  # "rows" | "snippet"
    column: str | None
    expected: Any
    actual: Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "kind": self.kind,
            "column": self.column,
            "expected": self.expected,
            "actual": self.actual,
        }


@dataclass(frozen=True)
class Finding:
    """First divergence observed after a committed operation."""

    kind: str  # "integrity" | "query"
    op_index: int
    sql: str
    integrity_error: str | None = None
    query_diffs: tuple[QueryDiff, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "op_index": self.op_index,
            "sql": self.sql,
            "integrity_error": self.integrity_error,
            "query_diffs": [d.to_dict() for d in self.query_diffs],
        }


@dataclass(frozen=True)
class RunResult:
    """Outcome of executing one sequence and checking after every committed op."""

    ok: bool
    finding: Finding | None
    blocked_error: str | None
    blocked_op_index: int | None
    ops_executed: int
    checks_run: int
    sqlite_version: str


@dataclass(frozen=True)
class MinimizeResult:
    original_ops: int
    minimized_ops: tuple[Op, ...]
    original_statements: int
    minimized_statements: int
    checks: int
    budget: int

    @property
    def within_budget(self) -> bool:
        return self.minimized_statements <= self.budget


def sequence_statements(ops: Iterable[Op]) -> int:
    return sum(op.statement_count() for op in ops)


def sequence_to_sql(ops: Sequence[Op]) -> str:
    return "\n".join(op.sql() for op in ops)
