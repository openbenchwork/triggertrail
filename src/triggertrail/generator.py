"""Deterministic generator of application write sequences.

The generator keeps a small Python model of the main table so every emitted
statement is valid for that table: unique keys are respected, REPLACE and
UPSERT conflicts are deliberate, and rollback transactions are simulated on a
copy of the state. It knows nothing about the FTS index or triggers.
"""

from __future__ import annotations

import hashlib
import random
from typing import Any

from .config import Config, ConfigError
from .model import Op
from .sqlgen import quote_ident, sql_literal
from .tokens import VOCAB

NULL_PROBABILITY = 0.14
KEY_POOL: tuple[str, ...] = ("k1", "k2", "k3", "k4", "k5", "k6")
ROWID_POOL: tuple[int, ...] = tuple(range(1, 13))
DEFAULT_LENGTH = 10

# (op kind, weight)
WEIGHTS: tuple[tuple[str, int], ...] = (
    ("insert", 22),
    ("update", 18),
    ("update_rowid", 8),
    ("delete", 10),
    ("replace", 14),
    ("upsert", 12),
    ("txn_rollback", 8),
    ("txn_commit", 8),
)


def stable_seed(config_id: str, seed: int, recursive_triggers: int) -> int:
    """Seed derivation independent of PYTHONHASHSEED."""
    digest = hashlib.sha256(f"{config_id}:{seed}:{recursive_triggers}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


class SequenceGenerator:
    def __init__(self, config: Config, seed: int, recursive_triggers: int, length: int = DEFAULT_LENGTH) -> None:
        if length < 1:
            raise ValueError("length must be >= 1")
        if recursive_triggers not in (0, 1):
            raise ValueError("recursive_triggers must be 0 or 1")
        if not config.tokenized_columns or not config.writable_columns:
            raise ConfigError(f"{config.id}: config needs writable and tokenized columns")
        for key in config.unique_keys:
            if len(key) != 1:
                raise ConfigError(f"{config.id}: composite unique keys are not supported in v0.1.0")
        unique_cols = config.unique_columns()
        for col in config.writable_columns:
            if col not in config.tokenized_columns and col not in unique_cols:
                raise ConfigError(f"{config.id}: writable column {col!r} needs a single-column unique key")
        for col in unique_cols:
            if col not in config.writable_columns:
                raise ConfigError(f"{config.id}: unique key column {col!r} is not writable")
        self.config = config
        self.seed = seed
        self.recursive_triggers = recursive_triggers
        self.length = length
        self.rng = random.Random(stable_seed(config.id, seed, recursive_triggers))
        self.tokenized = config.tokenized_columns
        self.unique_cols = unique_cols
        self.nullable = set(config.nullable_tokenized())
        self.table = config.main_table
        self.rowid_col = config.rowid_column
        self.state: dict[int, dict[str, Any]] = {}

    # ------------------------------------------------------------------ values
    def _phrase(self) -> str:
        count = self.rng.choices((1, 2, 3), weights=(5, 3, 2))[0]
        return " ".join(self.rng.choice(VOCAB) for _ in range(count))

    def _token_value(self, column: str) -> str | None:
        if column in self.nullable and self.rng.random() < NULL_PROBABILITY:
            return None
        return self._phrase()

    def _free_rowid(self, state: dict[int, dict[str, Any]]) -> int:
        candidates = [r for r in ROWID_POOL if r not in state]
        if candidates:
            return self.rng.choice(candidates)
        while True:
            candidate = self.rng.randint(13, 999)
            if candidate not in state:
                return candidate

    def _free_unique(self, state: dict[int, dict[str, Any]], column: str) -> str:
        used = {row[column] for row in state.values()}
        candidates = [k for k in KEY_POOL if k not in used]
        if candidates:
            return self.rng.choice(candidates)
        while True:
            candidate = f"k{self.rng.randint(7, 999)}"
            if candidate not in used:
                return candidate

    def _token_values(self) -> dict[str, str | None]:
        return {col: self._token_value(col) for col in self.tokenized}

    # ------------------------------------------------------------------- SQL
    def _insert_sql(self, prefix: str, rowid: int, values: dict[str, Any]) -> str:
        cols = (self.rowid_col, *self.config.writable_columns)
        lits = [sql_literal(rowid), *(sql_literal(values[c]) for c in self.config.writable_columns)]
        col_sql = ", ".join(quote_ident(c) for c in cols)
        return f"{prefix} INTO {quote_ident(self.table)} ({col_sql}) VALUES ({', '.join(lits)})"

    def _upsert_sql(self, rowid: int, values: dict[str, Any], conflict_col: str) -> str:
        cols = (self.rowid_col, *self.config.writable_columns)
        lits = [sql_literal(rowid), *(sql_literal(values[c]) for c in self.config.writable_columns)]
        col_sql = ", ".join(quote_ident(c) for c in cols)
        assignments = ", ".join(f"{quote_ident(c)} = excluded.{quote_ident(c)}" for c in self.tokenized)
        return (
            f"INSERT INTO {quote_ident(self.table)} ({col_sql}) VALUES ({', '.join(lits)}) "
            f"ON CONFLICT({quote_ident(conflict_col)}) DO UPDATE SET {assignments}"
        )

    # ------------------------------------------------------------------ state
    @staticmethod
    def _apply_plain_insert(state: dict[int, dict[str, Any]], rowid: int, values: dict[str, Any]) -> None:
        state[rowid] = dict(values)

    def _apply_replace(self, state: dict[int, dict[str, Any]], rowid: int, values: dict[str, Any]) -> None:
        for rid in list(state):
            row = state[rid]
            if rid == rowid or any(row[c] == values[c] for c in self.unique_cols):
                del state[rid]
        state[rowid] = dict(values)

    # ------------------------------------------------------------- primitives
    def _op_insert(self, state: dict[int, dict[str, Any]]) -> Op:
        rowid = self._free_rowid(state)
        values: dict[str, Any] = self._token_values()
        for col in self.unique_cols:
            values[col] = self._free_unique(state, col)
        self._apply_plain_insert(state, rowid, values)
        return Op("sql", (self._insert_sql("INSERT", rowid, values),))

    def _op_replace(self, state: dict[int, dict[str, Any]]) -> Op:
        if state and self.rng.random() < 0.65:
            rowid = self.rng.choice(sorted(state))
        else:
            rowid = self._free_rowid(state)
        values: dict[str, Any] = self._token_values()
        for col in self.unique_cols:
            in_use = sorted({row[col] for row in state.values()})
            if in_use and self.rng.random() < 0.5:
                values[col] = self.rng.choice(in_use)
            else:
                values[col] = self._free_unique(state, col)
        self._apply_replace(state, rowid, values)
        return Op("sql", (self._insert_sql("INSERT OR REPLACE", rowid, values),))

    def _op_upsert(self, state: dict[int, dict[str, Any]]) -> Op:
        keys = ["__rowid__", *self.unique_cols]
        target_key = self.rng.choice(keys)
        target_rid = self.rng.choice(sorted(state))
        target = state[target_rid]
        values: dict[str, Any] = dict(target)
        values.update(self._token_values())
        if target_key == "__rowid__":
            rowid = target_rid
            conflict_col = self.rowid_col
        else:
            rowid = self._free_rowid(state)
            conflict_col = target_key
        stmt = self._upsert_sql(rowid, values, conflict_col)
        # DO UPDATE only touches tokenized columns; the target row keeps its rowid.
        state[target_rid].update({c: values[c] for c in self.tokenized})
        return Op("sql", (stmt,))

    def _op_update(self, state: dict[int, dict[str, Any]]) -> Op:
        rowid = self.rng.choice(sorted(state))
        count = self.rng.randint(1, len(self.tokenized))
        cols = self.rng.sample(self.tokenized, count)
        updates = {col: self._token_value(col) for col in cols}
        assignments = ", ".join(f"{quote_ident(c)} = {sql_literal(updates[c])}" for c in cols)
        stmt = f"UPDATE {quote_ident(self.table)} SET {assignments} WHERE {quote_ident(self.rowid_col)} = {rowid}"
        state[rowid].update(updates)
        return Op("sql", (stmt,))

    def _op_update_rowid(self, state: dict[int, dict[str, Any]]) -> Op:
        old = self.rng.choice(sorted(state))
        new = self._free_rowid(state)
        stmt = (
            f"UPDATE {quote_ident(self.table)} SET {quote_ident(self.rowid_col)} = {new} "
            f"WHERE {quote_ident(self.rowid_col)} = {old}"
        )
        state[new] = state.pop(old)
        return Op("sql", (stmt,))

    def _op_delete(self, state: dict[int, dict[str, Any]]) -> Op:
        rowid = self.rng.choice(sorted(state))
        stmt = f"DELETE FROM {quote_ident(self.table)} WHERE {quote_ident(self.rowid_col)} = {rowid}"
        del state[rowid]
        return Op("sql", (stmt,))

    def _choose_kind(self, allow_txn: bool) -> str:
        items = [(k, w) for k, w in WEIGHTS if allow_txn or not k.startswith("txn_")]
        pick = self.rng.randrange(sum(w for _, w in items))
        for kind, weight in items:
            if pick < weight:
                return kind
            pick -= weight
        raise AssertionError("unreachable")

    def _mutate_once(self, state: dict[int, dict[str, Any]], *, allow_txn: bool) -> Op:
        kind = self._choose_kind(allow_txn)
        if not state and kind in ("update", "update_rowid", "delete", "upsert"):
            kind = "insert"
        if kind == "insert":
            return self._op_insert(state)
        if kind == "replace":
            return self._op_replace(state)
        if kind == "upsert":
            return self._op_upsert(state)
        if kind == "update":
            return self._op_update(state)
        if kind == "update_rowid":
            return self._op_update_rowid(state)
        if kind == "delete":
            return self._op_delete(state)
        if kind == "txn_rollback":
            working = {rid: dict(row) for rid, row in state.items()}
            stmts: list[str] = []
            for _ in range(self.rng.randint(2, 3)):
                inner = self._mutate_once(working, allow_txn=False)
                stmts.extend(inner.statements)
            return Op("txn", tuple(stmts), rollback=True)
        if kind == "txn_commit":
            stmts = []
            for _ in range(self.rng.randint(2, 3)):
                inner = self._mutate_once(state, allow_txn=False)
                stmts.extend(inner.statements)
            return Op("txn", tuple(stmts), rollback=False)
        raise AssertionError(f"unhandled op kind {kind}")

    # --------------------------------------------------------------- sequence
    def generate(self) -> tuple[Op, ...]:
        ops: list[Op] = [
            Op("pragma", (f"PRAGMA recursive_triggers = {'ON' if self.recursive_triggers else 'OFF'}",)),
        ]
        flip_at: int | None = None
        if self.length > 1 and self.rng.random() < 0.18:
            flip_at = self.rng.randrange(1, self.length + 1)
        flip_state = 1 - self.recursive_triggers
        data_ops = 0
        while data_ops < self.length:
            if flip_at is not None and data_ops == flip_at:
                ops.append(Op("pragma", (f"PRAGMA recursive_triggers = {'ON' if flip_state else 'OFF'}",)))
                flip_at = None
            ops.append(self._mutate_once(self.state, allow_txn=True))
            data_ops += 1
        return tuple(ops)


def generate_sequence(config: Config, seed: int, recursive_triggers: int, length: int = DEFAULT_LENGTH) -> tuple[Op, ...]:
    """Deterministic sequence for ``(config.id, seed, recursive_triggers, length)``."""
    return SequenceGenerator(config, seed, recursive_triggers, length).generate()
