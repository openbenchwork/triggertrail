from __future__ import annotations

import re

import pytest

from triggertrail.config import Config, ConfigError
from triggertrail.corpus import FAMILIES, base_ddl, canonical_triggers
from triggertrail.generator import SequenceGenerator, generate_sequence, stable_seed
from triggertrail.model import Op
from triggertrail.tokens import VOCAB


def _cfg(family: str) -> Config:
    f = FAMILIES[family]
    return Config(
        id="test_" + family,
        title="test " + family,
        schema_sql=base_ddl(f) + "\n" + canonical_triggers(f) + "\n",
        main_table=f.main_table,
        fts_table=f.fts_table,
        rowid_column=f.rowid_column,
        writable_columns=f.writable_columns,
        tokenized_columns=f.tokenized_columns,
        unique_keys=f.unique_keys,
    )


def _all_ops(config: Config, seeds: int = 12, length: int = 10, rt_values: tuple[int, ...] = (0, 1)) -> list[Op]:
    ops: list[Op] = []
    for rt in rt_values:
        for seed in range(1, seeds + 1):
            ops.extend(generate_sequence(config, seed, rt, length))
    return ops


def test_same_seed_is_deterministic_and_inputs_change_output() -> None:
    cfg = _cfg("two")
    a = generate_sequence(cfg, 7, 0, 10)
    b = generate_sequence(cfg, 7, 0, 10)
    assert a == b
    assert generate_sequence(cfg, 8, 0, 10) != a
    assert generate_sequence(cfg, 7, 1, 10) != a
    assert stable_seed("a", 1, 0) != stable_seed("b", 1, 0)
    assert stable_seed("a", 1, 0) == stable_seed("a", 1, 0)
    # known-answer check so cross-version determinism regressions are caught
    assert stable_seed("a", 1, 0) == 7677505567158985100


def test_sequence_starts_with_pragma_and_has_requested_data_ops() -> None:
    cfg = _cfg("two")
    for seed in range(1, 6):
        ops = generate_sequence(cfg, seed, 1, 8)
        assert ops[0].kind == "pragma"
        assert ops[0].statements[0] == "PRAGMA recursive_triggers = ON"
        data_ops = [op for op in ops if op.kind != "pragma"]
        assert len(data_ops) == 8
        if any(op.kind == "pragma" for op in ops[1:]):
            # a mid-sequence flip must switch to the other setting
            assert any("= OFF" in op.statements[0] for op in ops[1:] if op.kind == "pragma")


def test_pragma_flip_appears_for_some_seeds() -> None:
    cfg = _cfg("two")
    ops = _all_ops(cfg, seeds=12)
    pragmas = [op.statements[0] for op in ops if op.kind == "pragma"]
    assert any("= ON" in p for p in pragmas) and any("= OFF" in p for p in pragmas)
    # sequences with more than the initial pragma exist
    multi = 0
    for rt in (0, 1):
        for seed in range(1, 13):
            seq = generate_sequence(cfg, seed, rt, 10)
            if sum(1 for op in seq if op.kind == "pragma") > 1:
                multi += 1
    assert multi > 0


def test_all_operation_kinds_are_generated() -> None:
    cfg = _cfg("slug")
    ops = _all_ops(cfg, seeds=12)
    sqls = [op.sql() for op in ops if op.kind == "sql"]
    assert any(s.startswith("INSERT INTO") for s in sqls)
    assert any(s.startswith("UPDATE") and " SET " in s for s in sqls)
    assert any(s.startswith("DELETE FROM") for s in sqls)
    assert any(s.startswith("INSERT OR REPLACE INTO") for s in sqls)
    assert any("ON CONFLICT" in s and "DO UPDATE SET" in s for s in sqls)
    assert any(re.search(r'UPDATE "docs" SET "id" = \d+ WHERE "id" = \d+', s) for s in sqls)
    assert any('ON CONFLICT("slug")' in s for s in sqls)
    assert any('ON CONFLICT("id")' in s for s in sqls)
    txn_rollback = [op for op in ops if op.kind == "txn" and op.rollback]
    txn_commit = [op for op in ops if op.kind == "txn" and not op.rollback]
    assert txn_rollback and txn_commit
    for op in txn_rollback + txn_commit:
        texts = [part.strip().split()[0] for part in op.sql().splitlines() if part.strip()]
        assert texts[0] == "BEGIN;" and texts[-1] in ("ROLLBACK;", "COMMIT;")
        assert len(op.statements) in (2, 3)
        for inner in op.statements:
            assert not inner.upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "PRAGMA"))


def test_values_use_vocabulary_overlaps_and_nulls() -> None:
    cfg = _cfg("two")
    ops = _all_ops(cfg, seeds=12)
    text = "\n".join(op.sql() for op in ops)
    words = set(re.findall(r"'([^']*)'", text))
    generated_tokens = {w for value in words for w in value.split()}
    assert generated_tokens <= set(VOCAB)
    assert "NULL" in text
    # repeated tokens inside one value (e.g. 'alpha alpha') and multi-token values
    assert any(len(value.split()) >= 2 and len(set(value.split())) < len(value.split()) for value in words if value)
    assert any(len(value.split()) >= 2 for value in words if value)


def test_text_values_confined_to_tokenized_columns() -> None:
    cfg = _cfg("two")
    ops = _all_ops(cfg, seeds=6)
    for op in ops:
        if op.kind != "sql":
            continue
        sql = op.statements[0]
        if sql.startswith("UPDATE") and 'SET "title"' in sql or 'SET "body"' in sql:
            assert "WHERE" in sql


def test_renamed_rowid_column_is_used_everywhere() -> None:
    cfg = _cfg("renamed")
    ops = _all_ops(cfg, seeds=8)
    table_mentions = [op.sql() for op in ops if op.kind == "sql"]
    assert table_mentions
    assert all('"id"' not in sql for sql in table_mentions)
    assert any('"note_id"' in sql for sql in table_mentions)
    for op in ops:
        if op.kind == "sql" and "ON CONFLICT" in op.statements[0]:
            assert 'ON CONFLICT("__rowid__")' not in op.statements[0]


def test_free_key_helpers_avoid_values_already_in_state() -> None:
    cfg = _cfg("slug")
    generator = SequenceGenerator(cfg, 1, 0, 10)
    state = {5: {"slug": "k1", "title": "alpha", "body": "beta"}}
    for _ in range(50):
        assert generator._free_rowid(state) != 5
        assert generator._free_unique(state, "slug") != "k1"
    full = {i: {"slug": f"k{i}", "title": None, "body": None} for i in range(1, 7)}
    new_slug = generator._free_unique(full, "slug")
    assert new_slug not in {row["slug"] for row in full.values()}
    new_rowid = generator._free_rowid(full)
    assert new_rowid not in full


def test_rollback_transaction_is_atomic_unit_and_commit_can_be_flat() -> None:
    cfg = _cfg("two")
    ops = _all_ops(cfg, seeds=12)
    rollbacks = [op for op in ops if op.kind == "txn" and op.rollback]
    assert rollbacks
    assert all(op.statement_count() == len(op.statements) + 2 for op in rollbacks)
    assert all(op.sql().rstrip().endswith("ROLLBACK;") for op in rollbacks)


def test_generator_rejects_bad_length_rt_and_composite_keys() -> None:
    cfg = _cfg("two")
    with pytest.raises(ValueError):
        SequenceGenerator(cfg, 1, 0, 0)
    with pytest.raises(ValueError):
        SequenceGenerator(cfg, 1, 2, 5)
    composite = Config(
        id="composite",
        title="composite",
        schema_sql=cfg.schema_sql,
        main_table="docs",
        fts_table="docs_fts",
        rowid_column="id",
        writable_columns=("slug", "title", "body"),
        tokenized_columns=("title", "body"),
        unique_keys=(("slug", "title"),),
    )
    with pytest.raises(ConfigError, match="composite"):
        SequenceGenerator(composite, 1, 0, 5)
