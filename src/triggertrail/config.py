"""Schema configuration model and validation for TriggerTrail."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


class ConfigError(ValueError):
    """The configuration is malformed or does not match its schema."""


class UnsupportedConfigError(ConfigError):
    """The schema uses a feature deliberately outside the v0.1.0 scope."""


ROLES = ("defect", "control", "target")


@dataclass(frozen=True)
class Config:
    """A schema plus the small amount of metadata the generator needs.

    ``schema_sql`` contains the main table, the external-content FTS5 table and
    whatever synchronization triggers the application ships.
    """

    id: str
    title: str
    schema_sql: str
    main_table: str
    fts_table: str
    rowid_column: str
    writable_columns: tuple[str, ...]
    tokenized_columns: tuple[str, ...]
    unique_keys: tuple[tuple[str, ...], ...] = ()
    queries: tuple[str, ...] = ()
    nullable_columns: tuple[str, ...] | None = None
    role: str = "target"
    category: str | None = None
    description: str = ""
    attribution: str = ""
    mirrors: str | None = None

    def nullable_tokenized(self) -> tuple[str, ...]:
        """Tokenized columns that may be assigned SQL NULL by the generator."""
        if self.nullable_columns is None:
            return self.tokenized_columns
        return tuple(c for c in self.nullable_columns if c in self.tokenized_columns)

    def unique_columns(self) -> tuple[str, ...]:
        """Secondary unique-key columns (non-rowid) in first-seen order."""
        seen: list[str] = []
        for key in self.unique_keys:
            for col in key:
                if col not in seen:
                    seen.append(col)
        return tuple(seen)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "role": self.role,
            "category": self.category,
            "attribution": self.attribution,
            "mirrors": self.mirrors,
            "schema_sql": self.schema_sql,
            "main_table": self.main_table,
            "fts_table": self.fts_table,
            "rowid_column": self.rowid_column,
            "writable_columns": list(self.writable_columns),
            "tokenized_columns": list(self.tokenized_columns),
            "unique_keys": [list(k) for k in self.unique_keys],
            "queries": list(self.queries),
            "nullable_columns": None if self.nullable_columns is None else list(self.nullable_columns),
        }


def _require(data: Mapping[str, Any], key: str, kind: type | tuple[type, ...]) -> Any:
    if key not in data:
        raise ConfigError(f"missing required config field: {key!r}")
    value = data[key]
    if not isinstance(value, kind):
        raise ConfigError(f"config field {key!r} has wrong type: {type(value).__name__}")
    return value


def _tuple_of_strings(data: Mapping[str, Any], key: str, *, required: bool = True) -> tuple[str, ...]:
    if key not in data or data[key] is None:
        if required:
            raise ConfigError(f"missing required config field: {key!r}")
        return ()
    raw = data[key]
    if not isinstance(raw, (list, tuple)) or not all(isinstance(x, str) and x for x in raw):
        raise ConfigError(f"config field {key!r} must be a list of non-empty strings")
    return tuple(raw)


def config_from_dict(data: Mapping[str, Any], *, base_dir: Path | None = None) -> Config:
    """Build a :class:`Config` from a decoded JSON mapping.

    ``base_dir`` is used to resolve an optional ``schema_file`` path.
    """
    if not isinstance(data, Mapping):
        raise ConfigError("config must be a JSON object")
    config_id = _require(data, "id", str).strip()
    if not config_id:
        raise ConfigError("config field 'id' must not be empty")

    if "schema_sql" in data and "schema_file" in data:
        raise ConfigError("provide either 'schema_sql' or 'schema_file', not both")
    if "schema_sql" in data:
        schema_sql = _require(data, "schema_sql", str)
    elif "schema_file" in data:
        schema_file = Path(_require(data, "schema_file", str))
        if not schema_file.is_absolute() and base_dir is not None:
            schema_file = base_dir / schema_file
        try:
            schema_sql = schema_file.read_text(encoding="utf-8")
        except OSError as exc:
            raise ConfigError(f"cannot read schema_file {schema_file}: {exc}") from exc
    else:
        raise ConfigError("config needs 'schema_sql' or 'schema_file'")
    if not schema_sql.strip():
        raise ConfigError("schema SQL is empty")

    role = data.get("role", "target")
    if role not in ROLES:
        raise ConfigError(f"config field 'role' must be one of {ROLES}, got {role!r}")

    category = data.get("category")
    if category is not None and not isinstance(category, str):
        raise ConfigError("config field 'category' must be a string or null")

    nullable_raw = data.get("nullable_columns")
    nullable_columns: tuple[str, ...] | None
    if nullable_raw is None:
        nullable_columns = None
    else:
        nullable_columns = _tuple_of_strings(data, "nullable_columns")

    unique_raw = data.get("unique_keys", [])
    if not isinstance(unique_raw, (list, tuple)):
        raise ConfigError("config field 'unique_keys' must be a list of column lists")
    unique_keys: list[tuple[str, ...]] = []
    for key in unique_raw:
        if not isinstance(key, (list, tuple)) or not key or not all(isinstance(c, str) and c for c in key):
            raise ConfigError("each entry in 'unique_keys' must be a non-empty list of column names")
        unique_keys.append(tuple(key))

    def _optional_str(name: str) -> str:
        value = data.get(name, "")
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ConfigError(f"config field {name!r} must be a string")
        return value

    mirrors = data.get("mirrors")
    if mirrors is not None and not isinstance(mirrors, str):
        raise ConfigError("config field 'mirrors' must be a string or null")

    return Config(
        id=config_id,
        title=_optional_str("title") or config_id,
        schema_sql=schema_sql,
        main_table=_require(data, "main_table", str),
        fts_table=_require(data, "fts_table", str),
        rowid_column=_require(data, "rowid_column", str),
        writable_columns=_tuple_of_strings(data, "writable_columns"),
        tokenized_columns=_tuple_of_strings(data, "tokenized_columns"),
        unique_keys=tuple(unique_keys),
        queries=_tuple_of_strings(data, "queries", required=False),
        nullable_columns=nullable_columns,
        role=role,
        category=category,
        description=_optional_str("description"),
        attribution=_optional_str("attribution"),
        mirrors=mirrors,
    )


def load_config_file(path: str | Path) -> Config:
    """Load a JSON config file (resolving ``schema_file`` next to it)."""
    config_path = Path(path)
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"cannot read config {config_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {config_path}: {exc}") from exc
    return config_from_dict(raw, base_dir=config_path.parent)


_CONTENT_RE = re.compile(
    r"""\bcontent\s*=\s*(?:'([^']*)'|"([^"]*)"|([A-Za-z_][A-Za-z0-9_]*))""",
    re.IGNORECASE,
)
_CONTENT_ROWID_RE = re.compile(
    r"""\bcontent_rowid\s*=\s*(?:'([^']*)'|"([^"]*)"|([A-Za-z_][A-Za-z0-9_]*))""",
    re.IGNORECASE,
)
_TOKENIZE_RE = re.compile(r"\b(tokenize|prefix)\s*=", re.IGNORECASE)


def _first_group(match: re.Match[str] | None) -> str | None:
    if match is None:
        return None
    for group in match.groups():
        if group is not None:
            return group
    return None


def validate_config(config: Config) -> dict[str, Any]:
    """Execute the schema in memory and check the config metadata against it.

    Raises :class:`UnsupportedConfigError` for schema shapes outside the
    documented v0.1.0 scope (contentless FTS5, non-rowid-alias keys, composite
    or tokenized unique keys, custom tokenizers) and :class:`ConfigError` for
    inconsistent metadata. Returns a small metadata dict on success.
    """
    try:
        conn = sqlite3.connect(":memory:", isolation_level=None)
        conn.executescript(config.schema_sql)
    except sqlite3.Error as exc:
        raise ConfigError(f"{config.id}: schema SQL failed: {exc}") from exc
    try:
        master: dict[str, tuple[str, str | None]] = {}
        for name, obj_type, sql in conn.execute("SELECT name, type, sql FROM sqlite_master"):
            master[name] = (obj_type, sql)

        if config.main_table not in master or master[config.main_table][0] != "table":
            raise ConfigError(f"{config.id}: main table {config.main_table!r} not found")
        main_sql = master[config.main_table][1] or ""
        if re.search(r"\bWITHOUT\s+ROWID\b", main_sql, re.IGNORECASE):
            raise UnsupportedConfigError(f"{config.id}: WITHOUT ROWID tables are not supported")

        if config.fts_table not in master or master[config.fts_table][0] != "table":
            raise ConfigError(f"{config.id}: FTS table {config.fts_table!r} not found")
        fts_sql = master[config.fts_table][1] or ""
        if not re.search(r"\bUSING\s+fts5\b", fts_sql, re.IGNORECASE):
            raise UnsupportedConfigError(f"{config.id}: {config.fts_table!r} is not an FTS5 virtual table")
        content = _first_group(_CONTENT_RE.search(fts_sql))
        if not content:
            raise UnsupportedConfigError(
                f"{config.id}: only external-content FTS5 tables (content='<table>') are supported; "
                "contentless and ordinary FTS5 tables are out of scope"
            )
        if content != config.main_table:
            raise UnsupportedConfigError(
                f"{config.id}: FTS content table {content!r} does not match main_table {config.main_table!r}"
            )
        content_rowid = _first_group(_CONTENT_ROWID_RE.search(fts_sql)) or "rowid"
        if content_rowid != config.rowid_column:
            raise UnsupportedConfigError(
                f"{config.id}: FTS content_rowid {content_rowid!r} does not match rowid_column {config.rowid_column!r}"
            )
        if _TOKENIZE_RE.search(fts_sql):
            raise UnsupportedConfigError(
                f"{config.id}: custom tokenize/prefix options are not supported; the reference index uses the "
                "default unicode61 tokenizer"
            )

        main_cols = {row[1]: row for row in conn.execute(f'PRAGMA table_info("{config.main_table}")')}
        rowid_info = main_cols.get(config.rowid_column)
        if rowid_info is None:
            raise ConfigError(f"{config.id}: rowid column {config.rowid_column!r} not found in {config.main_table!r}")
        declared_type, pk = str(rowid_info[2]).upper(), rowid_info[5]
        if declared_type != "INTEGER" or pk != 1:
            raise UnsupportedConfigError(
                f"{config.id}: rowid_column {config.rowid_column!r} must be an INTEGER PRIMARY KEY rowid alias"
            )
        pk_columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{config.main_table}")') if row[5]]
        if pk_columns != [config.rowid_column]:
            raise UnsupportedConfigError(
                f"{config.id}: {config.main_table!r} must have exactly one primary key column (the rowid alias)"
            )

        fts_cols = tuple(row[1] for row in conn.execute(f'PRAGMA table_info("{config.fts_table}")'))
        if fts_cols != config.tokenized_columns:
            raise ConfigError(
                f"{config.id}: FTS columns {list(fts_cols)} do not match tokenized_columns {list(config.tokenized_columns)}"
            )

        writable = config.writable_columns
        if len(set(writable)) != len(writable) or not writable:
            raise ConfigError(f"{config.id}: writable_columns must be a non-empty list without duplicates")
        for col in writable:
            if col not in main_cols:
                raise ConfigError(f"{config.id}: writable column {col!r} not found in {config.main_table!r}")
            if col == config.rowid_column:
                raise ConfigError(f"{config.id}: rowid column {col!r} must not be listed in writable_columns")
        if not config.tokenized_columns:
            raise ConfigError(f"{config.id}: tokenized_columns must not be empty")
        if not set(config.tokenized_columns) <= set(writable):
            raise ConfigError(f"{config.id}: tokenized_columns must be a subset of writable_columns")

        for col in config.nullable_tokenized():
            if main_cols[col][3]:
                raise ConfigError(
                    f"{config.id}: column {col!r} is NOT NULL; remove it from nullable_columns or set "
                    "'nullable_columns' explicitly"
                )

        unique_cols = config.unique_columns()
        for key in config.unique_keys:
            if len(key) != 1:
                raise UnsupportedConfigError(f"{config.id}: composite unique key {list(key)} is not supported in v0.1.0")
            col = key[0]
            if col not in writable:
                raise ConfigError(f"{config.id}: unique key column {col!r} must be in writable_columns")
            if col in config.tokenized_columns:
                raise UnsupportedConfigError(
                    f"{config.id}: unique key on tokenized column {col!r} is not supported in v0.1.0"
                )
        untracked = [c for c in writable if c not in config.tokenized_columns and c not in unique_cols]
        if untracked:
            raise ConfigError(
                f"{config.id}: non-tokenized writable columns need a single-column unique key: {untracked}"
            )
        unique_indexes: dict[str, tuple[str, ...]] = {}
        for idx in conn.execute(f'PRAGMA index_list("{config.main_table}")'):
            # (seq, name, unique, origin, partial)
            if idx[2] and not idx[4]:
                info = conn.execute(f'PRAGMA index_info("{idx[1]}")').fetchall()
                cols = tuple(r[2] for r in sorted(info, key=lambda r: r[0]) if r[2] is not None)
                unique_indexes[idx[1]] = cols
        for key in config.unique_keys:
            if key not in unique_indexes.values():
                raise ConfigError(
                    f"{config.id}: unique key {list(key)} is not backed by a SQLite UNIQUE constraint or index"
                )
        return {
            "main_columns": list(main_cols),
            "fts_columns": list(fts_cols),
            "unique_indexes": {name: list(cols) for name, cols in unique_indexes.items()},
        }
    finally:
        conn.close()
