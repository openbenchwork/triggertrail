from __future__ import annotations

import json
from pathlib import Path

import pytest

from triggertrail.config import (
    Config,
    ConfigError,
    config_from_dict,
    load_config_file,
)
from triggertrail.corpus import builtin_configs


def _base_dict() -> dict:
    return {
        "id": "custom",
        "title": "Custom schema",
        "schema_sql": "CREATE TABLE doc (id INTEGER PRIMARY KEY, body TEXT);",
        "main_table": "doc",
        "fts_table": "doc_fts",
        "rowid_column": "id",
        "writable_columns": ["body"],
        "tokenized_columns": ["body"],
    }


def test_builtin_configs_roundtrip_through_dict() -> None:
    for config in builtin_configs():
        again = config_from_dict(config.to_dict())
        assert again == config
        # Export must stay JSON-serializable.
        json.dumps(config.to_dict())


def test_schema_file_is_resolved_relative_to_config(tmp_path: Path) -> None:
    (tmp_path / "schema.sql").write_text("CREATE TABLE doc(id INTEGER PRIMARY KEY, body TEXT);", encoding="utf-8")
    data = _base_dict()
    del data["schema_sql"]
    data["schema_file"] = "schema.sql"
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_config_file(config_path)
    assert "CREATE TABLE doc" in loaded.schema_sql
    assert loaded.role == "target"
    assert loaded.category is None


def test_missing_required_field_raises_config_error() -> None:
    data = _base_dict()
    del data["main_table"]
    with pytest.raises(ConfigError, match="main_table"):
        config_from_dict(data)


def test_schema_sql_and_schema_file_together_rejected() -> None:
    data = _base_dict()
    data["schema_file"] = "schema.sql"
    with pytest.raises(ConfigError, match="either"):
        config_from_dict(data)


def test_bad_role_and_bad_types_rejected() -> None:
    data = _base_dict()
    data["role"] = "faulty"
    with pytest.raises(ConfigError, match="role"):
        config_from_dict(data)
    data = _base_dict()
    data["tokenized_columns"] = "body"
    with pytest.raises(ConfigError, match="tokenized_columns"):
        config_from_dict(data)
    data = _base_dict()
    data["unique_keys"] = [[]]
    with pytest.raises(ConfigError, match="unique_keys"):
        config_from_dict(data)


def test_invalid_json_file_raises_config_error(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid JSON"):
        load_config_file(bad)
    with pytest.raises(ConfigError, match="cannot read config"):
        load_config_file(tmp_path / "missing.json")


def test_nullable_tokenized_semantics() -> None:
    cfg = config_from_dict(_base_dict())
    assert cfg.nullable_columns is None
    assert cfg.nullable_tokenized() == ("body",)
    explicit = _base_dict()
    explicit["nullable_columns"] = []
    assert config_from_dict(explicit).nullable_tokenized() == ()
    subset = _base_dict()
    subset["tokenized_columns"] = ["title", "body"]
    subset["writable_columns"] = ["title", "body"]
    subset["nullable_columns"] = ["body", "not_a_column"]
    cfg2 = config_from_dict(subset)
    assert cfg2.nullable_tokenized() == ("body",)
    assert cfg2.unique_columns() == ()


def test_unique_columns_preserve_declaration_order() -> None:
    cfg = Config(
        id="u",
        title="U",
        schema_sql="-- schema",
        main_table="docs",
        fts_table="docs_fts",
        rowid_column="id",
        writable_columns=("slug", "title", "body"),
        tokenized_columns=("title", "body"),
        unique_keys=(("slug",),),
    )
    assert cfg.unique_columns() == ("slug",)
