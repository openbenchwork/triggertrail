from __future__ import annotations

import json
from pathlib import Path

from triggertrail.cli import main
from triggertrail.config import load_config_file
from triggertrail.corpus import builtin_configs
from triggertrail.sqlgen import split_sql


def test_export_corpus_writes_roundtrippable_json_and_sql(tmp_path: Path, capsys) -> None:
    out = tmp_path / "corpus"
    assert main(["export-corpus", "--out", str(out)]) == 0
    configs = builtin_configs()
    assert len(list(out.glob("*.json"))) == len(configs)
    assert len(list(out.glob("*.sql"))) == len(configs)
    by_id = {c.id: c for c in configs}
    for config_id in ("humemdb_243_replacement_pattern", "control__humemdb_243_replacement_pattern"):
        loaded = load_config_file(out / f"{config_id}.json")
        assert loaded == by_id[config_id]
        assert (out / f"{config_id}.sql").read_text(encoding="utf-8") == by_id[config_id].schema_sql
    assert "exported" in capsys.readouterr().out


def test_export_corpus_role_filter(tmp_path: Path) -> None:
    out = tmp_path / "defects"
    assert main(["export-corpus", "--out", str(out), "--role", "defect"]) == 0
    files = sorted(out.glob("*.json"))
    assert len(files) == sum(1 for c in builtin_configs() if c.role == "defect")
    assert all(json.loads(p.read_text(encoding="utf-8"))["role"] == "defect" for p in files)


def test_scan_with_missing_config_returns_2(tmp_path: Path, capsys) -> None:
    code = main(["scan", "--config", str(tmp_path / "nope.json"), "--out", str(tmp_path / "out")])
    assert code == 2
    assert "error:" in capsys.readouterr().err


def test_reproduce_argument_validation(tmp_path: Path, capsys) -> None:
    assert main(["reproduce"]) == 2
    assert "provide --repro" in capsys.readouterr().err
    assert main(["reproduce", "--repro", str(tmp_path / "missing.sql")]) == 2
    assert "cannot read repro" in capsys.readouterr().err
    assert main(["reproduce", "--repro", "a.sql", "--config", "b.json"]) == 2
    assert "either --repro or --config" in capsys.readouterr().err
    assert main(["reproduce", "--config", "b.json"]) == 2
    assert "--seed" in capsys.readouterr().err


def test_split_sql_rejects_incomplete_statement() -> None:
    try:
        split_sql("CREATE TABLE t(id INTEGER);\nSELECT 1")
    except ValueError as exc:
        assert "incomplete SQL statement" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ValueError")
