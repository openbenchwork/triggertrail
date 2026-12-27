from __future__ import annotations

import pytest

from triggertrail.config import Config, ConfigError, UnsupportedConfigError, validate_config
from triggertrail.corpus import builtin_configs
from triggertrail.runner import scan_config

pytestmark = pytest.mark.live


def _config(schema_sql: str, **overrides: object) -> Config:
    data: dict[str, object] = {
        "id": "custom",
        "title": "custom",
        "schema_sql": schema_sql,
        "main_table": "doc",
        "fts_table": "doc_fts",
        "rowid_column": "id",
        "writable_columns": ("body",),
        "tokenized_columns": ("body",),
    }
    data.update(overrides)
    return Config(**data)  # type: ignore[arg-type]


def test_all_builtin_configs_validate() -> None:
    for config in builtin_configs():
        meta = validate_config(config)
        assert meta["fts_columns"] == list(config.tokenized_columns)


def test_valid_minimal_config_validates() -> None:
    cfg = _config(
        """
        CREATE TABLE doc (id INTEGER PRIMARY KEY, body TEXT);
        CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id');
        """
    )
    meta = validate_config(cfg)
    assert meta["main_columns"] == ["id", "body"]
    assert meta["fts_columns"] == ["body"]
    # a schema with no triggers is a valid (defective) target: insert is never indexed
    result = scan_config(cfg, seeds=1, length=2, minimize=True)
    assert result["detected"] is True
    assert result["first_divergence"]["kind"] == "integrity"


@pytest.mark.parametrize(
    "name,fts_sql",
    [
        ("contentless", "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='');"),
        ("contentless_no_content", "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='', content_rowid='id');"),
        ("ordinary_fts5", "CREATE VIRTUAL TABLE doc_fts USING fts5(body);"),
        ("custom_tokenizer", "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id', tokenize='porter');"),
        ("prefix_index", "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id', prefix='2');"),
        ("wrong_rowid", "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='rowid');"),
        ("other_content_table", "CREATE TABLE other (id INTEGER PRIMARY KEY, body TEXT); CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='other', content_rowid='id');"),
        ("not_fts5", "CREATE VIRTUAL TABLE doc_fts USING fts4(body);"),
    ],
)
def test_unsupported_fts_shapes_are_rejected_not_findings(name: str, fts_sql: str) -> None:
    schema = "CREATE TABLE doc (id INTEGER PRIMARY KEY, body TEXT);\n" + fts_sql
    cfg = _config(schema)
    with pytest.raises(UnsupportedConfigError):
        validate_config(cfg)
    # scanning refuses the config up front: it never becomes a "detected" result
    with pytest.raises(UnsupportedConfigError):
        scan_config(cfg, seeds=1, length=2, minimize=False)


def test_without_rowid_and_non_integer_pk_rejected() -> None:
    without_rowid = _config(
        "CREATE TABLE doc (id INTEGER PRIMARY KEY, body TEXT) WITHOUT ROWID;"
        "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id');"
    )
    with pytest.raises(UnsupportedConfigError, match="WITHOUT ROWID"):
        validate_config(without_rowid)
    text_pk = _config(
        "CREATE TABLE doc (id TEXT PRIMARY KEY, body TEXT);"
        "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id');"
    )
    with pytest.raises(UnsupportedConfigError, match="INTEGER PRIMARY KEY"):
        validate_config(text_pk)
    int_not_alias = _config(
        "CREATE TABLE doc (id INT PRIMARY KEY, body TEXT);"
        "CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id');"
    )
    with pytest.raises(UnsupportedConfigError, match="INTEGER PRIMARY KEY"):
        validate_config(int_not_alias)


def test_composite_and_tokenized_unique_keys_rejected() -> None:
    composite_schema = (
        "CREATE TABLE docs (id INTEGER PRIMARY KEY, slug TEXT UNIQUE, title TEXT, body TEXT, a TEXT, b TEXT, UNIQUE(a, b));"
        "CREATE VIRTUAL TABLE docs_fts USING fts5(title, body, content='docs', content_rowid='id');"
    )
    composite = Config(
        id="composite",
        title="c",
        schema_sql=composite_schema,
        main_table="docs",
        fts_table="docs_fts",
        rowid_column="id",
        writable_columns=("slug", "title", "body"),
        tokenized_columns=("title", "body"),
        unique_keys=(("slug",), ("a", "b")),
    )
    with pytest.raises(UnsupportedConfigError, match="composite"):
        validate_config(composite)
    tokenized_unique = Config(
        id="tokuniq",
        title="c",
        schema_sql=(
            "CREATE TABLE docs (id INTEGER PRIMARY KEY, slug TEXT UNIQUE, body TEXT);"
            "CREATE VIRTUAL TABLE docs_fts USING fts5(slug, body, content='docs', content_rowid='id');"
        ),
        main_table="docs",
        fts_table="docs_fts",
        rowid_column="id",
        writable_columns=("slug", "body"),
        tokenized_columns=("slug", "body"),
        unique_keys=(("slug",),),
    )
    with pytest.raises(UnsupportedConfigError, match="tokenized column"):
        validate_config(tokenized_unique)


def test_unique_key_must_be_backed_by_unique_constraint() -> None:
    schema = (
        "CREATE TABLE docs (id INTEGER PRIMARY KEY, slug TEXT, title TEXT, body TEXT);"
        "CREATE VIRTUAL TABLE docs_fts USING fts5(title, body, content='docs', content_rowid='id');"
    )
    cfg = Config(
        id="noback",
        title="nb",
        schema_sql=schema,
        main_table="docs",
        fts_table="docs_fts",
        rowid_column="id",
        writable_columns=("slug", "title", "body"),
        tokenized_columns=("title", "body"),
        unique_keys=(("slug",),),
    )
    with pytest.raises(ConfigError, match="not backed"):
        validate_config(cfg)
    untracked = Config(
        id="untracked",
        title="u",
        schema_sql=schema,
        main_table="docs",
        fts_table="docs_fts",
        rowid_column="id",
        writable_columns=("slug", "title", "body"),
        tokenized_columns=("title", "body"),
    )
    with pytest.raises(ConfigError, match="non-tokenized writable columns"):
        validate_config(untracked)


def test_not_null_tokenized_column_requires_nullable_declaration() -> None:
    schema = (
        "CREATE TABLE doc (id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT);"
        "CREATE VIRTUAL TABLE doc_fts USING fts5(title, body, content='doc', content_rowid='id');"
    )
    strict = _config(schema, writable_columns=("title", "body"), tokenized_columns=("title", "body"))
    with pytest.raises(ConfigError, match="NOT NULL"):
        validate_config(strict)
    declared = _config(
        schema,
        writable_columns=("title", "body"),
        tokenized_columns=("title", "body"),
        nullable_columns=("body",),
    )
    assert validate_config(declared)["fts_columns"] == ["title", "body"]
    no_nulls = _config(
        schema,
        writable_columns=("title", "body"),
        tokenized_columns=("title", "body"),
        nullable_columns=(),
    )
    assert validate_config(no_nulls)["fts_columns"] == ["title", "body"]


def test_fts_column_mismatch_and_missing_tables_raise_config_error() -> None:
    schema = (
        "CREATE TABLE docs (id INTEGER PRIMARY KEY, title TEXT, body TEXT);"
        "CREATE VIRTUAL TABLE docs_fts USING fts5(body, title, content='docs', content_rowid='id');"
    )
    cfg = Config(
        id="mismatch",
        title="m",
        schema_sql=schema,
        main_table="docs",
        fts_table="docs_fts",
        rowid_column="id",
        writable_columns=("title", "body"),
        tokenized_columns=("title", "body"),
    )
    with pytest.raises(ConfigError, match="FTS columns"):
        validate_config(cfg)
    missing = _config("CREATE TABLE something_else (x INTEGER);")
    with pytest.raises(ConfigError, match="main table"):
        validate_config(missing)
    bad_sql = _config("CREATE TABLE doc (id INTEGER PRIMARY KEY, body TEXT;")
    with pytest.raises(ConfigError, match="schema SQL failed"):
        validate_config(bad_sql)
