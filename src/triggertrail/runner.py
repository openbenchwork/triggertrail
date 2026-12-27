"""Corpus scanning: generate sequences, run the oracle, minimize, summarize."""

from __future__ import annotations

import statistics
from collections import Counter
from typing import Any, Sequence

from .classify import classify_finding
from .config import Config, validate_config
from .generator import DEFAULT_LENGTH, generate_sequence
from .minimize import DEFAULT_BUDGET, minimize_sequence
from .model import Finding
from .oracle import environment_info, probe_integrity_check_semantics, run_sequence
from .sqlgen import ensure_initial_pragma, render_repro, repro_statement_count, sequence_to_sql

DEFAULT_SEEDS = 12


def finding_summary(finding: Finding) -> dict[str, Any]:
    data = finding.to_dict()
    data["classification"] = classify_finding(finding)
    return data


def scan_config(
    config: Config,
    *,
    seeds: int = DEFAULT_SEEDS,
    length: int = DEFAULT_LENGTH,
    minimize: bool = True,
    budget: int = DEFAULT_BUDGET,
) -> dict[str, Any]:
    """Scan one config with ``seeds`` seeds under both recursive_triggers settings."""
    if seeds < 1:
        raise ValueError("seeds must be >= 1")
    validate_config(config)
    sequences_run = 0
    blocked_sequences = 0
    ops_checked = 0
    checks_run = 0
    flagged: list[tuple[tuple[Any, ...], Finding, int, int]] = []
    flagged_examples: list[dict[str, Any]] = []
    blocked_examples: list[dict[str, Any]] = []
    for rt in (0, 1):
        for seed in range(1, seeds + 1):
            ops = generate_sequence(config, seed, rt, length)
            result = run_sequence(config, ops)
            sequences_run += 1
            ops_checked += result.ops_executed
            checks_run += result.checks_run
            if result.blocked_error is not None:
                blocked_sequences += 1
                if len(blocked_examples) < 3:
                    blocked_examples.append(
                        {
                            "seed": seed,
                            "recursive_triggers": rt,
                            "op_index": result.blocked_op_index,
                            "error": result.blocked_error,
                        }
                    )
            if result.finding is not None:
                upto = ops[: result.finding.op_index + 1]
                flagged.append((upto, result.finding, seed, rt))
                if len(flagged_examples) < 8:
                    flagged_examples.append(
                        {
                            "seed": seed,
                            "recursive_triggers": rt,
                            "step": result.finding.op_index,
                            "kind": result.finding.kind,
                            "integrity_error": result.finding.integrity_error,
                            "ops_up_to_step": len(upto),
                            "sql_at_step": result.finding.sql,
                        }
                    )
    record: dict[str, Any] = {
        "id": config.id,
        "title": config.title,
        "role": config.role,
        "category": config.category,
        "description": config.description,
        "attribution": config.attribution,
        "mirrors": config.mirrors,
        "schema": {
            "main_table": config.main_table,
            "fts_table": config.fts_table,
            "rowid_column": config.rowid_column,
            "writable_columns": list(config.writable_columns),
            "tokenized_columns": list(config.tokenized_columns),
            "unique_keys": [list(k) for k in config.unique_keys],
        },
        "detected": bool(flagged),
        "sequences_run": sequences_run,
        "sequences_flagged": len(flagged),
        "blocked_sequences": blocked_sequences,
        "ops_checked": ops_checked,
        "checks_run": checks_run,
        "flagged_examples": flagged_examples,
        "first_divergence": None,
        "minimized": None,
    }
    if blocked_examples:
        record["blocked_examples"] = blocked_examples
    if flagged:

        def _rank(item: tuple[tuple[Any, ...], Finding, int, int]) -> tuple[Any, ...]:
            # Prefer a representative divergence with a visible wrong answer
            # (stale/missing rows or a query error) over a structural-only one.
            visible = classify_finding(item[1])["visible_wrong_answers"]
            return (0 if visible else 1, repro_statement_count(item[0]), len(item[0]), item[2], item[3])

        flagged.sort(key=_rank)
        upto, finding, seed, rt = flagged[0]
        divergence = finding_summary(finding)
        divergence.update(
            {
                "seed": seed,
                "recursive_triggers": rt,
                "ops_up_to_divergence": len(upto),
                "statements_up_to_divergence": repro_statement_count(upto),
                "sequence_sql": sequence_to_sql(upto),
            }
        )
        record["first_divergence"] = divergence
        if minimize:
            mres = minimize_sequence(config, upto, budget=budget)
            final_run = run_sequence(config, mres.minimized_ops)
            final_finding = final_run.finding
            record["minimized"] = {
                "ops": [op.to_dict() for op in mres.minimized_ops],
                "op_count": len(mres.minimized_ops),
                "statements": mres.minimized_statements,
                "original_op_count": mres.original_ops,
                "original_statements": mres.original_statements,
                "within_budget": mres.within_budget,
                "budget": mres.budget,
                "minimizer_checks": mres.checks,
                "reproduced": final_finding is not None,
                "same_finding_kind": bool(final_finding is not None and final_finding.kind == finding.kind),
                "finding_kind": final_finding.kind if final_finding else None,
                "integrity_error": final_finding.integrity_error if final_finding else None,
                "classification": classify_finding(final_finding) if final_finding else None,
                "query_diff_count": len(final_finding.query_diffs) if final_finding else 0,
                "sequence_sql": sequence_to_sql(ensure_initial_pragma(mres.minimized_ops)),
                "repro_sql": render_repro(config, mres.minimized_ops, final_finding),
            }
    return record


def summarize(results: Sequence[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    defects = [r for r in results if r["role"] == "defect"]
    controls = [r for r in results if r["role"] == "control"]
    targets = [r for r in results if r["role"] == "target"]
    detected_defects = [r for r in defects if r["detected"]]
    minimized = [r["minimized"] for r in detected_defects if r.get("minimized")]
    within = [m for m in minimized if m["within_budget"] and m["reproduced"] and m["same_finding_kind"]]
    statements = sorted(m["statements"] for m in minimized)
    impacts = Counter(
        r["first_divergence"]["classification"]["search_impact"]
        for r in detected_defects
        if r.get("first_divergence")
    )
    kinds = Counter(
        r["first_divergence"]["kind"] for r in detected_defects if r.get("first_divergence")
    )
    categories: dict[str, dict[str, Any]] = {}
    for r in defects:
        cat = r["category"] or "uncategorized"
        entry = categories.setdefault(cat, {"total": 0, "detected": 0, "ids": [], "detected_ids": []})
        entry["total"] += 1
        entry["ids"].append(r["id"])
        if r["detected"]:
            entry["detected"] += 1
            entry["detected_ids"].append(r["id"])
    flagged_controls = [r["id"] for r in controls if r["detected"]]
    summary: dict[str, Any] = {
        "seeds_per_rt": meta["seeds"],
        "length": meta["length"],
        "budget": meta["budget"],
        "total_configs": len(results),
        "defects_total": len(defects),
        "controls_total": len(controls),
        "targets_total": len(targets),
        "targets_detected": sum(1 for r in targets if r["detected"]),
        "defects_detected": len(detected_defects),
        "defects_not_detected": [r["id"] for r in defects if not r["detected"]],
        "controls_clean": len(controls) - len(flagged_controls),
        "controls_flagged": flagged_controls,
        "sequences_run_total": sum(r["sequences_run"] for r in results),
        "sequences_flagged_total": sum(r["sequences_flagged"] for r in results),
        "defect_sequences_flagged": sum(r["sequences_flagged"] for r in defects),
        "control_sequences_flagged": sum(r["sequences_flagged"] for r in controls),
        "blocked_sequences_total": sum(r["blocked_sequences"] for r in results),
        "ops_checked_total": sum(r["ops_checked"] for r in results),
        "checks_run_total": sum(r["checks_run"] for r in results),
        "minimized_total": len(minimized),
        "minimized_within_budget": len(within),
        "minimized_reproduced": sum(1 for m in minimized if m["reproduced"] and m["same_finding_kind"]),
        "minimized_statements_min": statements[0] if statements else None,
        "minimized_statements_median": statistics.median(statements) if statements else None,
        "minimized_statements_max": statements[-1] if statements else None,
        "statement_histogram": {str(k): v for k, v in sorted(Counter(statements).items())},
        "finding_kinds": dict(sorted(kinds.items())),
        "search_impacts": dict(sorted(impacts.items())),
        "categories": {k: categories[k] for k in sorted(categories)},
        "environment": meta.get("environment", {}),
    }
    return summary


def scan_corpus(
    configs: Sequence[Config],
    *,
    seeds: int = DEFAULT_SEEDS,
    length: int = DEFAULT_LENGTH,
    minimize: bool = True,
    budget: int = DEFAULT_BUDGET,
    include_probe: bool = True,
) -> dict[str, Any]:
    """Scan every config and return a JSON-serializable report document."""
    meta = {
        "tool": "triggertrail",
        "version": "0.1.0",
        "seeds": seeds,
        "length": length,
        "budget": budget,
        "minimize": minimize,
        "recursive_triggers": [0, 1],
        "environment": environment_info(),
    }
    if include_probe:
        meta["integrity_check_probe"] = probe_integrity_check_semantics()
    results = [
        scan_config(config, seeds=seeds, length=length, minimize=minimize, budget=budget) for config in configs
    ]
    return {"meta": meta, "summary": summarize(results, meta), "results": results}


def scan_document_as_text(doc: dict[str, Any]) -> str:
    s = doc["summary"]
    return (
        f"configs={s['total_configs']} defects_detected={s['defects_detected']}/{s['defects_total']} "
        f"controls_clean={s['controls_clean']}/{s['controls_total']} "
        f"minimized_within_budget={s['minimized_within_budget']}/{s['minimized_total']} "
        f"sequences={s['sequences_run_total']} checks={s['checks_run_total']}"
    )
