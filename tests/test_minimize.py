from __future__ import annotations

from triggertrail.minimize import ddmin, expand_commit_txns
from triggertrail.model import Op, sequence_to_sql
from triggertrail.sqlgen import (
    effective_initial_pragma,
    ensure_initial_pragma,
    repro_statement_count,
    split_sql,
)


def _op(tag: str) -> Op:
    return Op("sql", (f"SELECT '{tag}'",))


def test_ddmin_drops_irrelevant_prefix_and_suffix() -> None:
    ops = [_op(t) for t in ["x", "a", "need1", "b", "need2", "c", "y"]]
    calls = 0

    def interesting(candidate: list[Op]) -> bool:
        nonlocal calls
        calls += 1
        tags = [c.statements[0] for c in candidate]
        return "SELECT 'need1'" in tags and "SELECT 'need2'" in tags

    result, count = ddmin(ops, interesting)
    assert [op.statements[0] for op in result] == ["SELECT 'need1'", "SELECT 'need2'"]
    assert count == calls and calls > 0


def test_ddmin_preserves_relative_order_for_ordered_predicate() -> None:
    ops = [_op(t) for t in ["b", "x", "a", "y", "c"]]

    def interesting(candidate: list[Op]) -> bool:
        tags = [c.statements[0] for c in candidate]
        return "SELECT 'a'" in tags and "SELECT 'c'" in tags and tags.index("SELECT 'a'") < tags.index("SELECT 'c'")

    result, _ = ddmin(ops, interesting)
    assert [op.statements[0] for op in result] == ["SELECT 'a'", "SELECT 'c'"]


def test_ddmin_handles_duplicate_operations_by_index() -> None:
    ops = [_op("x"), _op("y"), _op("x"), _op("z"), _op("x")]

    def interesting(candidate: list[Op]) -> bool:
        return sum(1 for c in candidate if c.statements[0] == "SELECT 'x'") >= 2

    result, _ = ddmin(ops, interesting)
    assert [op.statements[0] for op in result] == ["SELECT 'x'", "SELECT 'x'"]


def test_ddmin_keeps_whole_sequence_when_only_full_set_is_interesting() -> None:
    ops = [_op(t) for t in ["1", "2", "3", "4"]]
    result, _ = ddmin(ops, lambda candidate: len(candidate) >= 4)
    assert len(result) == 4
    assert sequence_to_sql(result) == sequence_to_sql(ops)


def test_ddmin_is_1_minimal_for_pairwise_predicate() -> None:
    ops = [_op(t) for t in ["p", "q", "r", "s", "t"]]
    needed = {("SELECT 'p'", "SELECT 't'"), ("SELECT 'q'", "SELECT 'r'")}

    def interesting(candidate: list[Op]) -> bool:
        tags = {c.statements[0] for c in candidate}
        return any(a in tags and b in tags for a, b in needed)

    result, _ = ddmin(ops, interesting)
    assert 2 <= len(result) <= 3
    tag_set = {op.statements[0] for op in result}
    assert any(a in tag_set and b in tag_set for a, b in needed)
    assert len(result) == 2


def test_expand_commit_txns_splits_commits_but_not_rollbacks() -> None:
    commit = Op("txn", ("INSERT INTO t VALUES (1)", "DELETE FROM t WHERE id = 1"), rollback=False)
    rollback = Op("txn", ("INSERT INTO t VALUES (2)", "DELETE FROM t WHERE id = 2"), rollback=True)
    pragma = Op("pragma", ("PRAGMA recursive_triggers = OFF",))
    single = _op("x")
    expanded = expand_commit_txns([pragma, commit, rollback, single])
    assert expanded == [
        pragma,
        Op("sql", ("INSERT INTO t VALUES (1)",)),
        Op("sql", ("DELETE FROM t WHERE id = 1",)),
        rollback,
        single,
    ]


def test_initial_pragma_is_made_explicit_and_counted() -> None:
    plain = [_op("a"), _op("b")]
    assert effective_initial_pragma(plain) is None
    explicit = ensure_initial_pragma(plain)
    assert explicit[0] == Op("pragma", ("PRAGMA recursive_triggers = OFF",))
    assert repro_statement_count(plain) == 3
    assert repro_statement_count(plain) == repro_statement_count(explicit)

    on = [Op("pragma", ("PRAGMA recursive_triggers = ON",)), _op("a")]
    assert effective_initial_pragma(on) == ("ON", 1)
    assert ensure_initial_pragma(on) == tuple(on)
    assert repro_statement_count(on) == 2

    # a pragma that only appears after data ops does not set the initial state
    late = [_op("a"), Op("pragma", ("PRAGMA recursive_triggers = ON",))]
    assert effective_initial_pragma(late) is None
    assert repro_statement_count(late) == 3

    commit = [Op("txn", ("INSERT INTO t VALUES (1)", "DELETE FROM t WHERE id = 1"), rollback=False)]
    assert commit[0].statement_count() == 4
    assert commit[0].sql().startswith("BEGIN;\n") and commit[0].sql().endswith("\nCOMMIT;")


def test_split_sql_handles_trigger_bodies_and_comments() -> None:
    script = """
    -- a comment
    CREATE TABLE docs(id INTEGER PRIMARY KEY, body TEXT);

    CREATE TRIGGER docs_ai AFTER INSERT ON docs BEGIN
      INSERT INTO docs_fts(rowid, body) VALUES (new.id, new.body);
      UPDATE docs SET body = new.body WHERE id = new.id;
    END;

    -- write sequence
    INSERT INTO docs(id, body) VALUES (1, 'alpha; beta');

    INSERT INTO docs_fts(docs_fts, rank) VALUES('integrity-check', 1);
    """
    statements = split_sql(script)
    assert len(statements) == 4
    assert statements[1].startswith("CREATE TRIGGER docs_ai")
    assert statements[1].rstrip().endswith("END;")
    assert "'alpha; beta'" in statements[2]
    assert "integrity-check" in statements[3]
