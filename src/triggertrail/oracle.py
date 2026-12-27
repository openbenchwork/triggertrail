"""Execution oracle: run a write sequence against real SQLite and detect FTS5 drift.

After every committed operation (and after every rolled-back transaction) the
oracle

1. runs SQLite's FTS5 ``integrity-check`` with ``rank=1``, which compares an
   external-content index against its content table, and
2. rebuilds a fresh in-memory reference FTS5 index from the current main table
   and compares ``MATCH`` rowids and ``snippet()`` output for probe queries.
"""

from __future__ import annotations

import platform
import sqlite3
from typing import Any, Sequence

from .config import Config
from .model import Finding, Op, QueryDiff, RunResult
from .sqlgen import fts_integrity_check_sql, quote_ident
from .tokens import probe_queries


def _connect() -> sqlite3.Connection:
    return sqlite3.connect(":memory:", isolation_level=None)


def _open_application(config: Config) -> sqlite3.Connection:
    conn = _connect()
    try:
        conn.executescript(config.schema_sql)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


class ReferenceIndex:
    """Fresh in-memory FTS5 index built from the current main table contents."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.conn = _connect()
        cols = ", ".join(quote_ident(c) for c in config.tokenized_columns)
        self.conn.execute(f"CREATE VIRTUAL TABLE ref USING fts5({cols})")
        col_sql = ", ".join(quote_ident(c) for c in config.tokenized_columns)
        placeholders = ", ".join("?" for _ in config.tokenized_columns)
        self._insert_sql = f"INSERT INTO ref (rowid, {col_sql}) VALUES (?, {placeholders})"

    def rebuild(self, rows: Sequence[Sequence[Any]]) -> None:
        """Replace the reference index content with ``rows`` of (rowid, cols...)."""
        self.conn.execute("BEGIN")
        try:
            self.conn.execute("DELETE FROM ref")
            for row in rows:
                self.conn.execute(self._insert_sql, tuple(row))
            self.conn.execute("COMMIT")
        except sqlite3.Error:
            self.conn.execute("ROLLBACK")
            raise

    def close(self) -> None:
        self.conn.close()


def _safe_query(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> Any:
    try:
        return [list(row) for row in conn.execute(sql, tuple(params)).fetchall()]
    except sqlite3.Error as exc:  # user-visible failure of a query on the drifted index
        return {"error": str(exc)}


def integrity_check(conn: sqlite3.Connection, config: Config, rank: int = 1) -> str | None:
    """Run FTS5 ``integrity-check``; return the error message or None."""
    try:
        conn.execute(fts_integrity_check_sql(config, rank))
    except sqlite3.Error as exc:
        return str(exc)
    return None


def compare_queries(
    app_conn: sqlite3.Connection,
    ref_conn: sqlite3.Connection,
    config: Config,
) -> tuple[QueryDiff, ...]:
    """Compare MATCH rowids and snippet() output against the reference index."""
    fts = quote_ident(config.fts_table)
    diffs: list[QueryDiff] = []
    for query in probe_queries(config):
        expected_rows = _safe_query(ref_conn, "SELECT rowid FROM ref WHERE ref MATCH ? ORDER BY rowid", (query,))
        actual_rows = _safe_query(
            app_conn, f"SELECT rowid FROM {fts} WHERE {fts} MATCH ? ORDER BY rowid", (query,)
        )
        if actual_rows != expected_rows:
            diffs.append(QueryDiff(query=query, kind="rows", column=None, expected=expected_rows, actual=actual_rows))
        for index, column in enumerate(config.tokenized_columns):
            expected_snip = _safe_query(
                ref_conn,
                f"SELECT rowid, snippet(ref, {index}, '[', ']', '...', 8) FROM ref WHERE ref MATCH ? ORDER BY rowid",
                (query,),
            )
            actual_snip = _safe_query(
                app_conn,
                f"SELECT rowid, snippet({fts}, {index}, '[', ']', '...', 8) FROM {fts} "
                f"WHERE {fts} MATCH ? ORDER BY rowid",
                (query,),
            )
            if actual_snip != expected_snip:
                diffs.append(
                    QueryDiff(query=query, kind="snippet", column=column, expected=expected_snip, actual=actual_snip)
                )
    return tuple(diffs)


def check_state(
    app_conn: sqlite3.Connection, reference: ReferenceIndex, config: Config, op_index: int, op_sql: str
) -> Finding | None:
    """Run integrity-check(rank=1) and the reference comparison on the current state."""
    integrity_error = integrity_check(app_conn, config, rank=1)
    cols = ", ".join(quote_ident(c) for c in config.tokenized_columns)
    rows = app_conn.execute(
        f"SELECT {quote_ident(config.rowid_column)}, {cols} FROM {quote_ident(config.main_table)} "
        f"ORDER BY {quote_ident(config.rowid_column)}"
    ).fetchall()
    reference.rebuild(rows)
    diffs = compare_queries(app_conn, reference.conn, config)
    if not integrity_error and not diffs:
        return None
    kind = "integrity" if integrity_error else "query"
    return Finding(
        kind=kind,
        op_index=op_index,
        sql=op_sql,
        integrity_error=integrity_error,
        query_diffs=diffs,
    )


def run_sequence(config: Config, ops: Sequence[Op]) -> RunResult:
    """Execute ``ops`` (after the schema SQL) and stop at the first divergence.

    A SQL error raised by an application statement (including a trigger error)
    is reported as ``blocked_error`` and is not treated as a corruption finding.
    """
    app_conn = _open_application(config)
    reference = ReferenceIndex(config)
    ops_executed = 0
    checks_run = 0
    sqlite_version = sqlite3.sqlite_version
    try:
        for index, op in enumerate(ops):
            op_sql = op.sql()
            if op.kind == "pragma":
                try:
                    app_conn.execute(op.statements[0])
                except sqlite3.Error as exc:
                    return RunResult(False, None, str(exc), index, ops_executed, checks_run, sqlite_version)
                ops_executed += 1
                continue
            if op.kind == "sql":
                try:
                    app_conn.execute(op.statements[0])
                except sqlite3.Error as exc:
                    return RunResult(False, None, str(exc), index, ops_executed, checks_run, sqlite_version)
            elif op.kind == "txn":
                try:
                    app_conn.execute("BEGIN")
                    for statement in op.statements:
                        app_conn.execute(statement)
                except sqlite3.Error as exc:
                    try:
                        app_conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    return RunResult(False, None, str(exc), index, ops_executed, checks_run, sqlite_version)
                app_conn.execute("ROLLBACK" if op.rollback else "COMMIT")
            else:  # pragma: no cover - Op validates kinds
                raise ValueError(f"unknown op kind {op.kind!r}")
            ops_executed += 1
            checks_run += 1
            finding = check_state(app_conn, reference, config, index, op_sql)
            if finding is not None:
                return RunResult(False, finding, None, None, ops_executed, checks_run, sqlite_version)
        return RunResult(True, None, None, None, ops_executed, checks_run, sqlite_version)
    finally:
        reference.close()
        app_conn.close()


def probe_integrity_check_semantics() -> dict[str, Any]:
    """Empirically verify the FTS5 integrity-check rank=1 syntax on this SQLite."""
    info: dict[str, Any] = {
        "python_version": platform.python_version(),
        "sqlite_version": sqlite3.sqlite_version,
        "fts5_enabled": False,
        "syntax": "INSERT INTO <fts>(<fts>, rank) VALUES('integrity-check', 1)",
        "clean_rank0_ok": None,
        "clean_rank1_ok": None,
        "drifted_rank0_ok": None,
        "drifted_rank0_error": None,
        "drifted_rank1_error": None,
        "drifted_match_rowids": None,
    }
    conn = _connect()
    try:
        try:
            conn.executescript(
                """
                CREATE TABLE probe_doc(id INTEGER PRIMARY KEY, body TEXT);
                CREATE VIRTUAL TABLE probe_fts USING fts5(body, content='probe_doc', content_rowid='id');
                CREATE TRIGGER probe_ai AFTER INSERT ON probe_doc BEGIN
                  INSERT INTO probe_fts(rowid, body) VALUES (new.id, new.body);
                END;
                """
            )
        except sqlite3.Error as exc:
            info["fts5_error"] = str(exc)
            return info
        info["fts5_enabled"] = True
        try:
            conn.execute("INSERT INTO probe_fts(probe_fts, rank) VALUES('integrity-check', 0)")
            info["clean_rank0_ok"] = True
        except sqlite3.Error as exc:
            info["clean_rank0_ok"] = False
            info["clean_rank0_error"] = str(exc)
        try:
            conn.execute("INSERT INTO probe_fts(probe_fts, rank) VALUES('integrity-check', 1)")
            info["clean_rank1_ok"] = True
        except sqlite3.Error as exc:
            info["clean_rank1_ok"] = False
            info["clean_rank1_error"] = str(exc)
        # Create content drift without the delete trigger (as an app without sync would).
        conn.execute("INSERT INTO probe_doc(id, body) VALUES (1, 'apple')")
        conn.execute("DELETE FROM probe_doc WHERE id = 1")
        try:
            conn.execute("INSERT INTO probe_fts(probe_fts, rank) VALUES('integrity-check', 0)")
            info["drifted_rank0_ok"] = True
        except sqlite3.Error as exc:
            info["drifted_rank0_ok"] = False
            info["drifted_rank0_error"] = str(exc)
        try:
            conn.execute("INSERT INTO probe_fts(probe_fts, rank) VALUES('integrity-check', 1)")
            info["drifted_rank1_error"] = None
        except sqlite3.Error as exc:
            info["drifted_rank1_error"] = str(exc)
        try:
            rows = conn.execute("SELECT rowid FROM probe_fts WHERE probe_fts MATCH 'apple'").fetchall()
            info["drifted_match_rowids"] = [list(r) for r in rows]
        except sqlite3.Error as exc:
            info["drifted_match_error"] = str(exc)
        return info
    finally:
        conn.close()


def environment_info() -> dict[str, Any]:
    return {
        "python_version": platform.python_version(),
        "sqlite_version": sqlite3.sqlite_version,
        "fts5_enabled": True,
    }


__all__ = [
    "ReferenceIndex",
    "check_state",
    "compare_queries",
    "environment_info",
    "integrity_check",
    "probe_integrity_check_semantics",
    "run_sequence",
]
