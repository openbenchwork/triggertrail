from __future__ import annotations

import sqlite3

import pytest

from triggertrail.classify import classify_finding
from triggertrail.config import Config
from triggertrail.corpus import builtin_configs
from triggertrail.generator import generate_sequence
from triggertrail.model import Op
from triggertrail.oracle import (
    ReferenceIndex,
    check_state,
    integrity_check,
    probe_integrity_check_semantics,
    run_sequence,
)

pytestmark = pytest.mark.live


def _by_id(config_id: str) -> Config:
    return {c.id: c for c in builtin_configs()}[config_id]


def _pragma(value: str) -> Op:
    return Op("pragma", (f"PRAGMA recursive_triggers = {value}",))


def _sql(statement: str) -> Op:
    return Op("sql", (statement,))


def test_fts5_integrity_check_rank1_semantics_on_real_sqlite() -> None:
    probe = probe_integrity_check_semantics()
    assert probe["fts5_enabled"] is True
    assert probe["clean_rank0_ok"] is True
    assert probe["clean_rank1_ok"] is True
    # rank=0 (default) does not compare external content against the content table
    assert probe["drifted_rank0_ok"] is True
    assert probe["drifted_rank1_error"] == "database disk image is malformed"
    assert probe["drifted_match_rowids"] == [[1]]
    assert str(probe["sqlite_version"]).startswith("3.")


def test_rank0_passes_but_rank1_fails_on_replaced_row() -> None:
    cfg = _by_id("humemdb_243_replacement_pattern")
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.executescript(cfg.schema_sql)
        conn.execute("PRAGMA recursive_triggers = OFF")
        conn.execute("INSERT INTO doc (id, body) VALUES (4, 'apple')")
        conn.execute("INSERT OR REPLACE INTO doc (id, body) VALUES (4, 'banana')")
        assert conn.execute("SELECT body FROM doc WHERE id = 4").fetchall() == [("banana",)]
        assert integrity_check(conn, cfg, rank=0) is None
        assert integrity_check(conn, cfg, rank=1) == "database disk image is malformed"
        assert conn.execute("SELECT rowid FROM doc_fts WHERE doc_fts MATCH 'apple'").fetchall() == [(4,)]
    finally:
        conn.close()


def test_oracle_reproduces_humemdb_243_with_query_diff() -> None:
    cfg = _by_id("humemdb_243_replacement_pattern")
    result = run_sequence(cfg, generate_sequence(cfg, 3, 0, 10))
    assert result.ok is False and result.blocked_error is None
    finding = result.finding
    assert finding is not None and finding.kind == "integrity"
    assert finding.integrity_error == "database disk image is malformed"
    summary = classify_finding(finding)
    assert summary["visible_wrong_answers"] is True
    stale = [d for d in finding.query_diffs if d.kind == "rows" and d.query == "alpine"]
    assert stale and stale[0].expected == [] and stale[0].actual == [[11]]
    assert all(d.expected != d.actual for d in finding.query_diffs)


def test_recursive_triggers_on_keeps_canonical_triggers_in_sync() -> None:
    cfg = _by_id("humemdb_243_replacement_pattern")
    ops = [
        _pragma("ON"),
        _sql("INSERT INTO doc (id, body) VALUES (11, 'alpine beta')"),
        _sql("INSERT OR REPLACE INTO doc (id, body) VALUES (11, 'delta gamma')"),
    ]
    result = run_sequence(cfg, ops)
    assert result.ok is True and result.finding is None and result.blocked_error is None
    # the same writes with recursive_triggers OFF diverge
    off = [_pragma("OFF"), *ops[1:]]
    assert run_sequence(cfg, off).finding is not None


def test_hardened_controls_stay_clean_under_replace_upsert_and_null() -> None:
    for config_id in ("control__humemdb_243_replacement_pattern", "control__replace_unique_conflict_canonical"):
        cfg = _by_id(config_id)
        for rt in (0, 1):
            for seed in range(1, 5):
                result = run_sequence(cfg, generate_sequence(cfg, seed, rt, 10))
                assert result.ok is True, (config_id, rt, seed, result.finding, result.blocked_error)
                assert result.finding is None and result.blocked_error is None
                assert result.checks_run >= 10


def test_trigger_error_is_reported_as_blocked_not_as_finding() -> None:
    cfg = Config(
        id="boom",
        title="boom",
        schema_sql="""
        CREATE TABLE doc (id INTEGER PRIMARY KEY, body TEXT);
        CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id');
        CREATE TRIGGER doc_ai AFTER INSERT ON doc BEGIN SELECT RAISE(ABORT, 'boom'); END;
        """,
        main_table="doc",
        fts_table="doc_fts",
        rowid_column="id",
        writable_columns=("body",),
        tokenized_columns=("body",),
    )
    result = run_sequence(cfg, [_pragma("OFF"), _sql("INSERT INTO doc (id, body) VALUES (1, 'alpha')")])
    assert result.ok is False
    assert result.finding is None
    assert result.blocked_error is not None and "boom" in result.blocked_error
    assert result.blocked_op_index == 1


def test_state_check_reports_dangling_row_query_error() -> None:
    cfg = _by_id("missing_delete_trigger")
    conn = sqlite3.connect(":memory:", isolation_level=None)
    ref = ReferenceIndex(cfg)
    try:
        conn.executescript(cfg.schema_sql)
        conn.execute("INSERT INTO docs (id, title, body) VALUES (1, 'alpha', 'beta')")
        assert check_state(conn, ref, cfg, 0, "INSERT") is None
        conn.execute("DELETE FROM docs WHERE id = 1")  # no delete trigger fires
        finding = check_state(conn, ref, cfg, 1, "DELETE FROM docs WHERE id = 1")
        assert finding is not None and finding.kind == "integrity"
        info = classify_finding(finding)
        assert info["search_impact"] == "query-error"
        assert info["query_error_diffs"] >= 1
    finally:
        ref.close()
        conn.close()


def test_rollback_transaction_keeps_index_clean_but_commit_diverges() -> None:
    cfg = _by_id("humemdb_243_replacement_pattern")
    replace_stmt = "INSERT OR REPLACE INTO doc (id, body) VALUES (4, 'delta')"
    setup = [_pragma("OFF"), _sql("INSERT INTO doc (id, body) VALUES (4, 'alpha')")]
    rolled_back = [*setup, Op("txn", (replace_stmt,), rollback=True)]
    committed = [*setup, Op("txn", (replace_stmt,), rollback=False)]
    rb = run_sequence(cfg, rolled_back)
    assert rb.ok is True and rb.finding is None and rb.checks_run == 2
    cm = run_sequence(cfg, committed)
    assert cm.finding is not None and cm.finding.kind == "integrity"


def test_transaction_with_failing_statement_is_rolled_back_and_blocked() -> None:
    cfg = _by_id("control__humemdb_243_replacement_pattern")
    ops = [
        _sql("INSERT INTO doc (id, body) VALUES (4, 'alpha')"),
        Op(
            "txn",
            (
                "INSERT INTO doc (id, body) VALUES (4, 'gamma')",
                "INSERT INTO doc (id, body) VALUES (4, 'delta')",  # UNIQUE conflict
            ),
            rollback=False,
        ),
    ]
    result = run_sequence(cfg, ops)
    assert result.blocked_error is not None and "UNIQUE" in result.blocked_error
    assert result.finding is None and result.blocked_op_index == 1
    assert result.checks_run == 1
