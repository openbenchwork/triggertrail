from __future__ import annotations

import csv
import json
from pathlib import Path

from triggertrail.report import (
    CSV_COLUMNS,
    csv_rows,
    render_findings_markdown,
    render_scan_markdown,
    write_scan_reports,
)
from triggertrail.runner import summarize


def _classification(impact: str) -> dict:
    return {
        "class": "integrity-check-failed",
        "integrity_error": "database disk image is malformed",
        "search_impact": impact,
        "query_diffs": 2,
        "row_diffs": 1,
        "snippet_diffs": 1,
        "query_error_diffs": 0,
        "dangling_row_errors": 0,
        "visible_wrong_answers": impact in ("stale-or-missing-results", "query-error"),
        "probe_queries": ["alpha"],
    }


def _defect_result(config_id: str, category: str, impact: str, statements: int, within: bool = True) -> dict:
    classification = _classification(impact)
    sequence_sql = 'PRAGMA recursive_triggers = OFF;\nINSERT INTO "docs" ("id") VALUES (1);\nUPDATE "docs" SET "body" = \'x\' WHERE "id" = 1;'
    repro_sql = "-- repro\n" + sequence_sql + "\nINSERT INTO docs_fts(docs_fts, rank) VALUES('integrity-check', 1);\n"
    return {
        "id": config_id,
        "title": config_id,
        "role": "defect",
        "category": category,
        "description": "desc",
        "attribution": "someone",
        "mirrors": None,
        "detected": True,
        "sequences_run": 24,
        "sequences_flagged": 3,
        "blocked_sequences": 0,
        "ops_checked": 250,
        "checks_run": 220,
        "flagged_examples": [],
        "first_divergence": {
            "kind": "integrity",
            "op_index": 2,
            "sql": 'UPDATE "docs" SET "body" = \'x\' WHERE "id" = 1;',
            "integrity_error": "database disk image is malformed",
            "query_diffs": [],
            "classification": classification,
            "seed": 3,
            "recursive_triggers": 0,
            "ops_up_to_divergence": 3,
            "statements_up_to_divergence": statements,
            "sequence_sql": sequence_sql,
        },
        "minimized": {
            "ops": [],
            "op_count": 2,
            "statements": statements,
            "original_op_count": 3,
            "original_statements": statements + 2,
            "within_budget": within,
            "budget": 10,
            "minimizer_checks": 7,
            "reproduced": True,
            "same_finding_kind": True,
            "finding_kind": "integrity",
            "integrity_error": "database disk image is malformed",
            "classification": classification,
            "query_diff_count": 2,
            "sequence_sql": sequence_sql,
            "repro_sql": repro_sql,
        },
    }


def _control_result(config_id: str, mirrors: str) -> dict:
    return {
        "id": config_id,
        "title": config_id,
        "role": "control",
        "category": None,
        "description": "control",
        "attribution": "",
        "mirrors": mirrors,
        "detected": False,
        "sequences_run": 24,
        "sequences_flagged": 0,
        "blocked_sequences": 0,
        "ops_checked": 250,
        "checks_run": 220,
        "flagged_examples": [],
        "first_divergence": None,
        "minimized": None,
    }


def _doc() -> dict:
    meta = {
        "tool": "triggertrail",
        "version": "0.1.0",
        "seeds": 12,
        "length": 10,
        "budget": 10,
        "minimize": True,
        "environment": {"python_version": "3.12.0", "sqlite_version": "3.53.0", "fts5_enabled": True},
        "integrity_check_probe": {
            "sqlite_version": "3.53.0",
            "fts5_enabled": True,
            "clean_rank0_ok": True,
            "clean_rank1_ok": True,
            "drifted_rank0_ok": True,
            "drifted_rank1_error": "database disk image is malformed",
            "drifted_match_rowids": [[1]],
        },
    }
    results = [
        _defect_result("humemdb_243_replacement_pattern", "conflict-resolution", "stale-or-missing-results", 3),
        _defect_result("other_defect", "null-handling", "query-error", 12, within=False),
        _control_result("control__humemdb_243_replacement_pattern", "humemdb_243_replacement_pattern"),
        _control_result("control__other_defect", "other_defect"),
    ]
    return {"meta": meta, "summary": summarize(results, meta), "results": results}


def test_summarize_counts_and_rates() -> None:
    doc = _doc()
    s = doc["summary"]
    assert s["defects_total"] == 2 and s["defects_detected"] == 2
    assert s["controls_total"] == 2 and s["controls_clean"] == 2 and s["controls_flagged"] == []
    assert s["minimized_total"] == 2 and s["minimized_within_budget"] == 1
    assert s["minimized_statements_min"] == 3 and s["minimized_statements_max"] == 12
    assert s["minimized_statements_median"] == 7.5
    assert s["statement_histogram"] == {"12": 1, "3": 1}
    assert s["search_impacts"] == {"query-error": 1, "stale-or-missing-results": 1}
    assert s["finding_kinds"] == {"integrity": 2}
    assert s["categories"]["conflict-resolution"]["detected"] == 1
    assert s["categories"]["null-handling"]["ids"] == ["other_defect"]
    assert s["sequences_run_total"] == 96
    assert s["checks_run_total"] == 880


def test_csv_rows_have_stable_columns() -> None:
    doc = _doc()
    rows = csv_rows(doc)
    assert len(rows) == 4
    assert list(rows[0].keys()) == CSV_COLUMNS
    by_id = {row["config_id"]: row for row in rows}
    assert by_id["humemdb_243_replacement_pattern"]["minimized_statements"] == 3
    assert by_id["humemdb_243_replacement_pattern"]["minimized_within_budget"] is True
    assert by_id["other_defect"]["minimized_within_budget"] is False
    assert by_id["control__other_defect"]["detected"] is False
    assert by_id["humemdb_243_replacement_pattern"]["search_impact"] == "stale-or-missing-results"
    assert by_id["humemdb_243_replacement_pattern"]["mirrors"] is None


def test_markdown_renderers_include_ids_and_numbers() -> None:
    doc = _doc()
    scan_md = render_scan_markdown(doc)
    assert "# TriggerTrail scan report" in scan_md
    for config_id in ("humemdb_243_replacement_pattern", "control__other_defect", "other_defect"):
        assert config_id in scan_md
    findings = render_findings_markdown(doc)
    assert "HumemDB #243" in findings
    assert "Detected 2/2" in findings
    assert "1/2" in findings  # minimized within budget
    assert "sqlite-fts5-check" in findings
    assert "No real public application schemas were scanned" in findings
    assert "integrity-check(rank=1)" in findings


def test_write_scan_reports_writes_files_and_removes_stale_repros(tmp_path: Path) -> None:
    doc = _doc()
    repro_dir = tmp_path / "repros"
    repro_dir.mkdir()
    (repro_dir / "stale.sql").write_text("SELECT 1;", encoding="utf-8")
    written = write_scan_reports(doc, tmp_path, findings_narrative=True)
    names = {p.name for p in written}
    assert {"scan.json", "scan.csv", "scan.md", "findings.md", "humemdb_243_replacement_pattern.sql", "other_defect.sql"} <= names
    assert not (repro_dir / "stale.sql").exists()
    loaded = json.loads((tmp_path / "scan.json").read_text(encoding="utf-8"))
    assert loaded["summary"]["defects_detected"] == 2
    with (tmp_path / "scan.csv").open(newline="", encoding="utf-8") as handle:
        csv_rows_read = list(csv.DictReader(handle))
    assert len(csv_rows_read) == 4
    assert csv_rows_read[0]["config_id"] == "humemdb_243_replacement_pattern"
    assert (repro_dir / "humemdb_243_replacement_pattern.sql").read_text(encoding="utf-8").startswith("-- repro")
