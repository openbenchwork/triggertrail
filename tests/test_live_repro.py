from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from conftest import result_for

from triggertrail.cli import main
from triggertrail.corpus import builtin_configs, defect_ids
from triggertrail.sqlgen import split_sql

pytestmark = pytest.mark.live

DEFECT_IDS = defect_ids()


def _by_id() -> dict:
    return {c.id: c for c in builtin_configs()}


@pytest.mark.parametrize("config_id", DEFECT_IDS)
def test_minimized_repro_is_standalone_and_fails_only_at_verification(corpus_scan: dict, config_id: str) -> None:
    result = result_for(corpus_scan, config_id)
    repro_sql = result["minimized"]["repro_sql"]
    statements = split_sql(repro_sql)
    assert len(statements) >= 3
    assert statements[-1].strip().endswith("VALUES ('integrity-check', 1);")
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        # every setup statement (schema + minimized write sequence) succeeds
        for statement in statements[:-1]:
            conn.execute(statement)
        with pytest.raises(sqlite3.DatabaseError, match=r"database disk image is malformed|fts5: checksum mismatch"):
            conn.execute(statements[-1])
    finally:
        conn.close()


def test_repro_executescript_raises_database_error(corpus_scan: dict) -> None:
    result = result_for(corpus_scan, "humemdb_243_replacement_pattern")
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        with pytest.raises(sqlite3.DatabaseError, match=r"database disk image is malformed|fts5: checksum mismatch"):
            conn.executescript(result["minimized"]["repro_sql"])
    finally:
        conn.close()


def test_repro_file_contains_schema_pragma_and_verification(corpus_scan: dict) -> None:
    result = result_for(corpus_scan, "humemdb_243_replacement_pattern")
    repro = result["minimized"]["repro_sql"]
    assert repro.startswith("-- TriggerTrail standalone reproduction\n-- config: humemdb_243_replacement_pattern")
    assert "CREATE TABLE doc" in repro
    assert "CREATE VIRTUAL TABLE doc_fts USING fts5" in repro
    assert "PRAGMA recursive_triggers = OFF;" in repro
    assert "INSERT OR REPLACE INTO" in repro
    assert "INSERT INTO \"doc_fts\" (\"doc_fts\", rank) VALUES ('integrity-check', 1);" in repro
    assert "HumemDB issue #243" in repro


def test_cli_reproduce_accepts_repro_and_rejects_fixed_control_schema(
    corpus_scan: dict, tmp_path: Path, capsys
) -> None:
    result = result_for(corpus_scan, "humemdb_243_replacement_pattern")
    repro_path = tmp_path / "repro.sql"
    repro_path.write_text(result["minimized"]["repro_sql"], encoding="utf-8")
    assert main(["reproduce", "--repro", str(repro_path)]) == 0
    out = capsys.readouterr().out
    assert "reproduced" in out and "database disk image is malformed" in out

    control = _by_id()["control__humemdb_243_replacement_pattern"]
    fixed = (
        "-- same writes against the hardened control schema\n"
        + control.schema_sql
        + "\n"
        + result["minimized"]["sequence_sql"]
        + "\nINSERT INTO doc_fts (doc_fts, rank) VALUES ('integrity-check', 1);\n"
    )
    fixed_path = tmp_path / "fixed.sql"
    fixed_path.write_text(fixed, encoding="utf-8")
    assert main(["reproduce", "--repro", str(fixed_path)]) == 1
    assert "not reproduced" in capsys.readouterr().out


def test_cli_reproduce_reports_script_error_separately(tmp_path: Path, capsys) -> None:
    broken = tmp_path / "broken.sql"
    broken.write_text("CREATE TABLE t(id INTEGER);\nINSERT INTO missing_table VALUES (1);\n", encoding="utf-8")
    assert main(["reproduce", "--repro", str(broken)]) == 2
    assert "script error" in capsys.readouterr().err


def test_cli_minimize_and_reproduce_roundtrip(tmp_path: Path, capsys) -> None:
    corpus = tmp_path / "corpus"
    assert main(["export-corpus", "--out", str(corpus), "--role", "defect"]) == 0
    config_path = corpus / "humemdb_243_replacement_pattern.json"
    repro_path = tmp_path / "out.sql"
    assert main(
        [
            "minimize",
            "--config",
            str(config_path),
            "--seed",
            "3",
            "--rt",
            "0",
            "--length",
            "10",
            "--out",
            str(repro_path),
        ]
    ) == 0
    out = capsys.readouterr().out
    assert "minimized" in out and "within=True" in out
    text = repro_path.read_text(encoding="utf-8")
    assert "INSERT OR REPLACE INTO" in text and "integrity-check" in text
    assert main(["reproduce", "--repro", str(repro_path)]) == 0
    capsys.readouterr()
    assert main(["reproduce", "--config", str(config_path), "--seed", "3", "--rt", "0"]) == 0
    out = capsys.readouterr().out
    assert "reproduced: humemdb_243_replacement_pattern" in out


def test_cli_minimize_clean_control_returns_1(tmp_path: Path, capsys) -> None:
    corpus = tmp_path / "corpus"
    assert main(["export-corpus", "--out", str(corpus), "--role", "control"]) == 0
    capsys.readouterr()
    control_path = corpus / "control__humemdb_243_replacement_pattern.json"
    assert main(["minimize", "--config", str(control_path), "--seed", "3", "--rt", "0"]) == 1
    assert "no divergence" in capsys.readouterr().err


def test_cli_reproduce_config_on_clean_control_returns_1(tmp_path: Path, capsys) -> None:
    corpus = tmp_path / "corpus"
    assert main(["export-corpus", "--out", str(corpus), "--role", "control"]) == 0
    capsys.readouterr()
    control_path = corpus / "control__humemdb_243_replacement_pattern.json"
    assert main(["reproduce", "--config", str(control_path), "--seed", "3", "--rt", "0"]) == 1
    assert "not reproduced" in capsys.readouterr().out


def test_example_config_with_schema_file_scans_and_detects(tmp_path: Path, capsys) -> None:
    import shutil

    source = Path(__file__).resolve().parents[1] / "examples" / "humemdb243"
    example_dir = tmp_path / "example"
    example_dir.mkdir()
    shutil.copy(source / "schema.sql", example_dir / "schema.sql")
    shutil.copy(source / "config.json", example_dir / "config.json")
    out_dir = tmp_path / "out"
    capsys.readouterr()
    code = main(
        ["scan", "--config", str(example_dir / "config.json"), "--seeds", "4", "--length", "8", "--out", str(out_dir)]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert "scanned 1 configs" in stdout
    assert "target example_humemdb243: detected=True" in stdout
    doc = json.loads((out_dir / "scan.json").read_text(encoding="utf-8"))
    result = doc["results"][0]
    assert result["role"] == "target" and result["detected"] is True
    assert doc["summary"]["targets_total"] == 1 and doc["summary"]["targets_detected"] == 1
    assert result["first_divergence"]["kind"] == "integrity"
    assert result["minimized"]["statements"] <= 10
    assert (out_dir / "repros" / "example_humemdb243.sql").exists()


def test_cli_scan_user_configs_writes_reports(tmp_path: Path, capsys) -> None:
    corpus = tmp_path / "corpus"
    assert main(["export-corpus", "--out", str(corpus)]) == 0
    capsys.readouterr()
    defect = corpus / "humemdb_243_replacement_pattern.json"
    control = corpus / "control__humemdb_243_replacement_pattern.json"
    out = tmp_path / "user-scan"
    code = main(
        [
            "scan",
            "--config",
            str(defect),
            "--config",
            str(control),
            "--seeds",
            "3",
            "--length",
            "8",
            "--out",
            str(out),
        ]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert "scanned 2 configs" in stdout
    assert "defects 1/1, controls clean 1/1" in stdout
    doc = json.loads((out / "scan.json").read_text(encoding="utf-8"))
    # exported configs keep their built-in role: one defect, one control
    assert doc["summary"]["defects_total"] == 1 and doc["summary"]["defects_detected"] == 1
    assert doc["summary"]["controls_total"] == 1 and doc["summary"]["controls_clean"] == 1
    assert doc["summary"]["targets_total"] == 0
    assert (out / "scan.csv").exists() and (out / "scan.md").exists()
    assert (out / "repros" / "humemdb_243_replacement_pattern.sql").exists()
    assert not (out / "repros" / "control__humemdb_243_replacement_pattern.sql").exists()
    assert not (out / "findings.md").exists()  # narrative is only for the built-in corpus
