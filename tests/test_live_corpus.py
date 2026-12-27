from __future__ import annotations

import pytest
from conftest import result_for

from triggertrail.classify import is_integrity_check_error
from triggertrail.corpus import builtin_configs, control_ids, defect_ids
from triggertrail.model import Op
from triggertrail.oracle import run_sequence

pytestmark = pytest.mark.live

DEFECT_IDS = defect_ids()
CONTROL_IDS = control_ids()


def test_scan_meta_records_environment_and_probe(corpus_scan: dict) -> None:
    meta = corpus_scan["meta"]
    assert meta["seeds"] == 12 and meta["length"] == 10 and meta["budget"] == 10
    env = meta["environment"]
    assert env["fts5_enabled"] is True
    assert str(env["sqlite_version"]).startswith("3.")
    probe = meta["integrity_check_probe"]
    assert probe["drifted_rank0_ok"] is True
    assert probe["drifted_rank1_error"] == "database disk image is malformed"


def test_summary_meets_success_criteria(corpus_scan: dict) -> None:
    summary = corpus_scan["summary"]
    assert summary["defects_total"] >= 30
    assert summary["controls_total"] == summary["defects_total"]
    assert summary["defects_detected"] >= 27
    assert summary["defects_not_detected"] == []
    assert summary["controls_flagged"] == []
    assert summary["controls_clean"] == summary["controls_total"]
    assert summary["minimized_total"] == summary["defects_detected"]
    assert summary["minimized_reproduced"] == summary["minimized_total"]
    assert summary["minimized_within_budget"] == summary["minimized_total"]
    assert summary["minimized_statements_max"] <= 10
    assert summary["finding_kinds"] == {"integrity": summary["defects_detected"]}
    assert summary["control_sequences_flagged"] == 0
    assert summary["blocked_sequences_total"] == sum(r["blocked_sequences"] for r in corpus_scan["results"])
    # all defect configs are covered by the authored taxonomy
    assert len(summary["categories"]) >= 8
    assert all(cat["detected"] == cat["total"] for cat in summary["categories"].values())


@pytest.mark.parametrize("config_id", DEFECT_IDS)
def test_defect_is_detected_and_minimized(corpus_scan: dict, config_id: str) -> None:
    result = result_for(corpus_scan, config_id)
    assert result["role"] == "defect"
    assert result["detected"] is True
    assert result["sequences_flagged"] >= 1
    divergence = result["first_divergence"]
    assert divergence["kind"] == "integrity"
    assert is_integrity_check_error(divergence["integrity_error"])
    assert divergence["classification"]["class"] == "integrity-check-failed"
    assert divergence["sql"]
    minimized = result["minimized"]
    assert minimized["reproduced"] is True
    assert minimized["same_finding_kind"] is True
    assert minimized["within_budget"] is True
    assert 1 <= minimized["statements"] <= 10
    assert minimized["statements"] <= minimized["original_statements"]
    assert minimized["op_count"] >= 1
    assert is_integrity_check_error(minimized["integrity_error"])
    assert "INSERT INTO" in minimized["repro_sql"] and "integrity-check" in minimized["repro_sql"]
    assert any(
        ex["kind"] == "integrity" and is_integrity_check_error(ex["integrity_error"])
        for ex in result["flagged_examples"]
    )


@pytest.mark.parametrize("config_id", CONTROL_IDS)
def test_control_stays_clean(corpus_scan: dict, config_id: str) -> None:
    result = result_for(corpus_scan, config_id)
    assert result["role"] == "control"
    assert result["detected"] is False
    assert result["sequences_flagged"] == 0
    assert result["blocked_sequences"] == 0
    assert result["first_divergence"] is None and result["minimized"] is None
    assert result["sequences_run"] == 24
    assert result["ops_checked"] >= 240  # 24 sequences x 10 data ops (+ pragmas)
    assert result["checks_run"] >= 240
    assert not result["mirrors"].startswith("control__")
    assert result_for(corpus_scan, result["mirrors"])["role"] == "defect"


def test_humemdb_243_replacement_pattern_is_reproduced(corpus_scan: dict) -> None:
    result = result_for(corpus_scan, "humemdb_243_replacement_pattern")
    assert result["detected"] is True and result["role"] == "defect"
    assert result["category"] == "conflict-resolution"
    assert "HumemDB issue #243" in result["attribution"]
    assert "https://github.com/humemai/humemdb/issues/243" in result["attribution"]
    divergence = result["first_divergence"]
    assert divergence["recursive_triggers"] == 0
    assert divergence["classification"]["visible_wrong_answers"] is True
    assert any(
        d["kind"] == "rows" and isinstance(d["expected"], list) and isinstance(d["actual"], list) and d["expected"] != d["actual"]
        for d in divergence["query_diffs"]
    )
    minimized = result["minimized"]
    assert minimized["statements"] <= 3
    assert "PRAGMA recursive_triggers = OFF" in minimized["sequence_sql"]
    assert "INSERT OR REPLACE INTO" in minimized["sequence_sql"]
    assert minimized["within_budget"] is True
    assert result_for(corpus_scan, "control__humemdb_243_replacement_pattern")["detected"] is False


def test_conflict_resolution_defects_require_recursive_triggers_off(corpus_scan: dict) -> None:
    configs = {c.id: c for c in builtin_configs()}
    for config_id in (
        "humemdb_243_replacement_pattern",
        "insert_or_replace_fts_in_insert_trigger",
        "replace_unique_conflict_canonical",
    ):
        result = result_for(corpus_scan, config_id)
        assert result["flagged_examples"], config_id
        assert "PRAGMA recursive_triggers = OFF" in result["minimized"]["sequence_sql"]
        ops = [
            Op(kind=op["kind"], statements=tuple(op["statements"]), rollback=op["rollback"])
            for op in result["minimized"]["ops"]
        ]
        assert all(op.kind != "pragma" for op in ops)
        forced_on = [Op("pragma", ("PRAGMA recursive_triggers = ON",)), *ops]
        rerun = run_sequence(configs[config_id], forced_on)
        # With recursive triggers enabled the implicit REPLACE delete fires the
        # delete trigger, so the same writes stay in sync.
        assert rerun.finding is None and rerun.blocked_error is None, config_id
