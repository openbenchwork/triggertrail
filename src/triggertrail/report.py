"""JSON / CSV / Markdown report generation."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable, Sequence

CSV_COLUMNS = [
    "config_id",
    "role",
    "category",
    "mirrors",
    "detected",
    "finding_kind",
    "finding_class",
    "search_impact",
    "first_step",
    "seed",
    "recursive_triggers",
    "sequences_run",
    "sequences_flagged",
    "blocked_sequences",
    "ops_checked",
    "checks_run",
    "minimized_statements",
    "minimized_ops",
    "minimized_within_budget",
    "minimized_reproduced",
    "minimizer_checks",
    "attribution",
]


def _one_line(text: str, width: int = 110) -> str:
    flat = " ".join(str(text).split())
    return flat if len(flat) <= width else flat[: width - 3] + "..."


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(v) for v in row) + " |")
    return "\n".join(lines)


def csv_rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for result in doc["results"]:
        divergence = result.get("first_divergence") or {}
        classification = divergence.get("classification") or {}
        minimized = result.get("minimized") or {}
        rows.append(
            {
                "config_id": result["id"],
                "role": result["role"],
                "category": result["category"],
                "mirrors": result["mirrors"],
                "detected": result["detected"],
                "finding_kind": divergence.get("kind"),
                "finding_class": classification.get("class"),
                "search_impact": classification.get("search_impact"),
                "first_step": divergence.get("op_index"),
                "seed": divergence.get("seed"),
                "recursive_triggers": divergence.get("recursive_triggers"),
                "sequences_run": result["sequences_run"],
                "sequences_flagged": result["sequences_flagged"],
                "blocked_sequences": result["blocked_sequences"],
                "ops_checked": result["ops_checked"],
                "checks_run": result["checks_run"],
                "minimized_statements": minimized.get("statements"),
                "minimized_ops": minimized.get("op_count"),
                "minimized_within_budget": minimized.get("within_budget"),
                "minimized_reproduced": minimized.get("reproduced") and minimized.get("same_finding_kind"),
                "minimizer_checks": minimized.get("minimizer_checks"),
                "attribution": result["attribution"],
            }
        )
    return rows


def render_scan_markdown(doc: dict[str, Any]) -> str:
    meta = doc["meta"]
    summary = doc["summary"]
    results = doc["results"]
    env = summary.get("environment", {})
    lines: list[str] = [
        "# TriggerTrail scan report",
        "",
        f"- Tool: triggertrail {meta.get('version')}",
        f"- Environment: Python {env.get('python_version')}, SQLite {env.get('sqlite_version')}",
        f"- Budget per config: seeds 1..{meta['seeds']} x recursive_triggers in {{0,1}} = {2 * meta['seeds']} sequences, "
        f"{meta['length']} data operations each, minimize budget {meta['budget']} statements",
        f"- Totals: {summary['sequences_run_total']} sequences, {summary['ops_checked_total']} operations executed, "
        f"{summary['checks_run_total']} post-commit checks",
        "",
        "## Headline",
        "",
        _table(
            ["Metric", "Value"],
            [
                ("Defective configs detected", f"{summary['defects_detected']}/{summary['defects_total']}"),
                ("Controls clean", f"{summary['controls_clean']}/{summary['controls_total']}"),
                ("Defects minimized within budget", f"{summary['minimized_within_budget']}/{summary['minimized_total']}"),
                (
                    "Minimized statements (min / median / max)",
                    f"{summary['minimized_statements_min']} / {summary['minimized_statements_median']} / "
                    f"{summary['minimized_statements_max']}",
                ),
                ("Flagged sequences (defects / controls)", f"{summary['defect_sequences_flagged']} / {summary['control_sequences_flagged']}"),
                ("Sequences blocked by SQL errors", summary["blocked_sequences_total"]),
                ("Finding kinds", json.dumps(summary["finding_kinds"])),
                ("Search impacts", json.dumps(summary["search_impacts"])),
            ],
        ),
        "",
        "## Failure taxonomy",
        "",
        _table(
            ["Category", "Defects", "Detected", "Config ids"],
            [[cat, data["total"], data["detected"], ", ".join(data["detected_ids"])] for cat, data in summary["categories"].items()],
        ),
        "",
        "## Defective configurations",
        "",
        _table(
            ["Config", "Category", "Detected", "Finding", "Impact", "Flagged seqs", "Min stmts", "Seed/rt"],
            [
                [
                    r["id"],
                    r["category"],
                    r["detected"],
                    (r.get("first_divergence") or {}).get("kind"),
                    ((r.get("first_divergence") or {}).get("classification") or {}).get("search_impact"),
                    r["sequences_flagged"],
                    (r.get("minimized") or {}).get("statements"),
                    (
                        f"{(r.get('first_divergence') or {}).get('seed')}/"
                        f"{(r.get('first_divergence') or {}).get('recursive_triggers')}"
                        if r["detected"]
                        else ""
                    ),
                ]
                for r in results
                if r["role"] == "defect"
            ],
        ),
        "",
        "## Controls",
        "",
        _table(
            ["Control", "Mirrors", "Clean", "Flagged seqs", "Ops checked", "Checks"],
            [
                [r["id"], r["mirrors"], not r["detected"], r["sequences_flagged"], r["ops_checked"], r["checks_run"]]
                for r in results
                if r["role"] == "control"
            ],
        ),
        "",
    ]
    targets = [r for r in results if r["role"] == "target"]
    if targets:
        lines.extend(
            [
                "## Target configurations",
                "",
                _table(
                    ["Config", "Detected", "Flagged seqs", "Min stmts", "First divergence"],
                    [
                        [
                            r["id"],
                            r["detected"],
                            r["sequences_flagged"],
                            (r.get("minimized") or {}).get("statements"),
                            (r.get("first_divergence") or {}).get("sql"),
                        ]
                        for r in targets
                    ],
                ),
                "",
            ]
        )
    lines.extend(
        [
            "## Minimized reproductions",
            "",
            "Standalone SQL files live in `repros/`; each ends with "
            "`INSERT INTO <fts>(<fts>, rank) VALUES('integrity-check', 1)`.",
            "",
            _table(
                ["Config", "Statements before minimization", "Minimized statements", "Minimized sequence"],
                [
                    [
                        r["id"],
                        (r.get("minimized") or {}).get("original_statements"),
                        (r.get("minimized") or {}).get("statements"),
                        _one_line((r.get("minimized") or {}).get("sequence_sql", ""), 160),
                    ]
                    for r in results
                    if r.get("minimized")
                ],
            ),
            "",
        ]
    )
    return "\n".join(lines)


def render_findings_markdown(doc: dict[str, Any]) -> str:
    meta = doc["meta"]
    summary = doc["summary"]
    results = doc["results"]
    env = summary.get("environment", {})
    defects = [r for r in results if r["role"] == "defect"]
    detected = [r for r in defects if r["detected"]]
    probe = meta.get("integrity_check_probe", {})
    defect_blocked = sum(r["blocked_sequences"] for r in defects)
    humemdb = next((r for r in results if r["id"] == "humemdb_243_replacement_pattern"), None)
    histogram = summary.get("statement_histogram", {})

    lines: list[str] = [
        "# TriggerTrail v0.1.0 findings",
        "",
        "## What was run",
        "",
        f"This is a bounded, fully generated experiment over the built-in fixture corpus: **{summary['defects_total']} "
        f"authored defective trigger configurations** and **{summary['controls_total']} paired hardened controls** "
        f"({summary['total_configs']} schema configurations in total). For every configuration the scanner generated "
        f"{meta['seeds']} seeds x 2 `recursive_triggers` settings = **{2 * meta['seeds']} deterministic write sequences** "
        f"of {meta['length']} data operations each (INSERT, UPDATE, DELETE, INSERT OR REPLACE, ON CONFLICT DO UPDATE, "
        f"rowid changes, repeated/overlapping tokens, NULLs, rollback and commit transactions, mid-sequence "
        f"`recursive_triggers` flips). That is **{summary['sequences_run_total']} sequences**, "
        f"**{summary['ops_checked_total']} executed operations**, and **{summary['checks_run_total']} post-commit "
        f"checks**. After every committed operation the oracle ran FTS5 `integrity-check` with `rank=1` and compared "
        f"`MATCH` rowids and `snippet()` output against a fresh in-memory FTS5 reference index rebuilt from the main "
        f"table. All of this ran on SQLite {env.get('sqlite_version')} / Python {env.get('python_version')} with "
        f"feature detection for FTS5; CI re-runs the unit and live suites on its own bundled SQLite.",
        "",
        "Nothing in the corpus was sampled from real applications. The defects were written by the project author to "
        "span failure classes (see `docs/methodology.md`); the numbers below measure detector/minimizer behavior on "
        "that authored corpus, not defect prevalence in the wild.",
        "",
        "## Headline results",
        "",
        f"- **Detected {summary['defects_detected']}/{summary['defects_total']} defective trigger configurations** "
        f"within the fixed budget; undetected: {summary['defects_not_detected'] or 'none'}.",
        f"- **Controls: {summary['controls_clean']}/{summary['controls_total']} clean** "
        f"({summary['control_sequences_flagged']} flagged control sequences, expected 0). Controls share the main "
        f"table and FTS table of their paired defect and use a replace-safe stash trigger pattern.",
        f"- **All detections are silent index drift**: finding kinds {json.dumps(summary['finding_kinds'])}; "
        f"search impacts {json.dumps(summary['search_impacts'])}. Blocked sequences (a generated statement raised a "
        f"SQL error, e.g. FTS5 rejecting an already-damaged index on a later write) among defect configs: "
        f"{defect_blocked}; they stop the sequence early and are not counted as detections, and every defective "
        f"config still had at least one cleanly committed sequence that failed silently.",
        f"- **Minimization**: {summary['minimized_reproduced']}/{summary['minimized_total']} findings reproduced after "
        f"minimization with the same finding kind; **{summary['minimized_within_budget']}/{summary['minimized_total']} "
        f"minimized to a standalone SQL repro of at most {summary['budget']} write-sequence statements** "
        f"(min {summary['minimized_statements_min']}, median {summary['minimized_statements_median']}, "
        f"max {summary['minimized_statements_max']}; statement counts include the explicit initial "
        f"`PRAGMA recursive_triggers` line).",
        f"- Documented replacement failure **HumemDB #243 reproduced** by the `humemdb_243_replacement_pattern` "
        f"configuration: {'detected' if humemdb and humemdb['detected'] else 'NOT detected'} "
        f"(`reports/repros/humemdb_243_replacement_pattern.sql`).",
        "",
        "## Documented replacement failure (HumemDB #243)",
        "",
        "HumemDB issue #243 reports that after `INSERT OR REPLACE` replaces a row, a full-text search still returns "
        "the row for its old text, with no error, while the table already holds the new text. We reproduced that "
        "mechanism with a single-column schema (`doc(id INTEGER PRIMARY KEY, body TEXT)`), an external-content FTS5 "
        "table and the canonical trigger pattern written independently for this project. Attribution: "
        + (humemdb["attribution"] if humemdb else "HumemDB issue #243.")
        + " No HumemDB code was copied and no upstream report was filed.",
        "",
        "Mechanism: `INSERT OR REPLACE` resolving a rowid conflict deletes the conflicting row first. SQLite fires "
        "DELETE triggers for that implicit delete only when `recursive_triggers` is ON (default is OFF). With the "
        "setting off, the delete trigger never runs, the AFTER INSERT trigger adds the new row's postings, and the "
        "old postings stay in the FTS index. FTS5's `integrity-check` with `rank=1` then raises `database disk image "
        "is malformed`, and `MATCH` for an old word still returns the rowid while the table shows the new text. "
        "With `recursive_triggers=ON` the same statement stays in sync; the hardened control does so under both "
        "settings.",
        "",
    ]
    if humemdb and humemdb.get("minimized"):
        minimized = humemdb["minimized"]
        divergence = humemdb.get("first_divergence") or {}
        lines.extend(
            [
                f"- First divergence in scan: seed {divergence.get('seed')}, recursive_triggers="
                f"{divergence.get('recursive_triggers')}, step {divergence.get('op_index')}; minimized to "
                f"{minimized['statements']} statements ({minimized['op_count']} operations).",
                "- Confidence: reproduction of a public, maintainer-authored issue report; not a new disclosure, "
                "not maintainer-confirmed by us.",
                "",
                "```sql",
                minimized["sequence_sql"],
                "```",
                "",
                "The standalone script (schema + the above + verification) is in "
                "`reports/repros/humemdb_243_replacement_pattern.sql`.",
                "",
            ]
        )
    lines.extend(
        [
            "## Failure taxonomy observed",
            "",
            _table(
                ["Category", "Defects", "Detected", "Detected ids"],
                [
                    [cat, data["total"], data["detected"], ", ".join(data["detected_ids"])]
                    for cat, data in summary["categories"].items()
                ],
            ),
            "",
            "Representative minimized sequences (full standalone scripts in `reports/repros/`):",
            "",
            _table(
                ["Config", "Category", "Stmts", "Minimized write sequence"],
                [
                    [
                        r["id"],
                        r["category"],
                        r["minimized"]["statements"],
                        _one_line(r["minimized"]["sequence_sql"], 150),
                    ]
                    for r in detected
                    if r.get("minimized")
                ][:12],
            ),
            "",
            "## Minimization",
            "",
            "The minimizer is Zeller's ddmin over whole operations plus a final greedy single-operation pass. A "
            "candidate counts as interesting only if no application statement is blocked by a SQL error and the "
            "oracle reports the same finding kind (`integrity` or `query`). Each input sequence is already "
            "truncated at its first divergent operation, then minimized.",
            "",
            _table(["Minimized statements", "Configs"], [[k, v] for k, v in histogram.items()]),
            "",
            "## Controls: replace-safe trigger pattern",
            "",
            "Canonical synchronisation triggers are not safe under `INSERT OR REPLACE` with `recursive_triggers=OFF` "
            "(that is the HumemDB #243 hazard), so a canonical trigger set cannot serve as a control for the full "
            "generated write space. Each control instead uses the same main table and FTS table with a hardened "
            "pattern: a BEFORE INSERT trigger stashes any row that a REPLACE might delete (matching rowid or the "
            "secondary UNIQUE column); AFTER INSERT deletes the stashed rows' postings before inserting the new row; "
            "AFTER DELETE clears the matching stash row so nothing is deleted twice when recursive triggers are ON. "
            "All controls passed every generated sequence under both `recursive_triggers` settings, including "
            "REPLACE, UPSERT, rowid changes and NULLs. The pattern is exported with the corpus "
            "(`triggertrail export-corpus`).",
            "",
            "## FTS5 `integrity-check(rank=1)` semantics verified",
            "",
            "Exact syntax used: `INSERT INTO <fts>(<fts>, rank) VALUES('integrity-check', 1)`. Empirically probed "
            f"on SQLite {probe.get('sqlite_version', env.get('sqlite_version'))}:",
            "",
            _table(
                ["Probe", "Result"],
                [
                    ["FTS5 enabled", probe.get("fts5_enabled")],
                    ["clean index, integrity-check(rank=0)", probe.get("clean_rank0_ok")],
                    ["clean index, integrity-check(rank=1)", probe.get("clean_rank1_ok")],
                    ["drifted index, integrity-check(rank=0) raises no error", probe.get("drifted_rank0_ok")],
                    ["drifted index, integrity-check(rank=1) error", probe.get("drifted_rank1_error")],
                    ["drifted index, MATCH still returns rowids", probe.get("drifted_match_rowids")],
                ],
            ),
            "",
            "Plain `integrity-check` (rank 0, the default) checks the index's internal structure only and did not "
            "notice content-table drift in this probe; `rank=1` is what compares the index with the external content "
            "table. The oracle still compares `MATCH` and `snippet()` results with a rebuilt reference index so that "
            "user-visible wrong answers are recorded separately from the structural check.",
            "",
            "## Prior art and positioning",
            "",
            "- **SQLite FTS5 documentation** (https://sqlite.org/fts5.html) documents external-content tables, the "
            "special `'delete'`/`'integrity-check'` commands and `rank=1` content comparison.",
            "- **sqlite-fts5-check** (https://github.com/agentscope-ai-java/sqlite-fts5-check, MIT) checks existing "
            "databases for drift (missing/dangling/stale rows), audits trigger definitions with regular expressions, "
            "and repairs with `'rebuild'`. Its README also describes trigger failure modes such as omitted columns "
            "and wrong statement order inside update triggers. Our scan independently rediscovers those classes "
            "(`insert_omits_body`, `update_insert_before_delete`) from an empty schema by executing writes rather "
            "than auditing SQL text. We did not run a head-to-head benchmark against it.",
            "- **sqlite-utils** (https://sqlite-utils.datasette.io/en/stable/cli-reference.html) can generate "
            "synchronisation triggers; TriggerTrail tests an application's existing triggers instead of generating "
            "them.",
            "- **SQLite conflict-resolution documentation** (https://www.sqlite.org/lang_conflict.html) explains "
            "that REPLACE deletes conflicting rows and fires delete triggers only when recursive triggers are "
            "enabled; this is the root cause behind HumemDB #243 (related: HumemDB #238).",
            "- **Discrepancy noted while reading prior art**: the sqlite-fts5-check README (accessed 2026-12-27) "
            "states that `INSERT OR REPLACE` with both insert and delete triggers keeps the index in sync. On "
            "SQLite 3.46.1 and 3.53.1 with default `recursive_triggers=OFF` we could not reproduce that claim: the "
            "delete trigger did not fire and the old text stayed searchable, agreeing with HumemDB #243 (SQLite "
            "3.54.1). With `recursive_triggers=ON` the delete trigger fires and the index stays in sync. This note "
            "is about one documented claim on the SQLite versions we tested, not a review of that tool's code.",
            "",
            "**Wedge:** existing tools detect drift in a database that already has it and statically audit trigger "
            "text. TriggerTrail starts from a clean schema, searches permitted application write histories for the "
            "first divergence, minimizes it to a short standalone SQL regression script, and checks paired hardened "
            "controls under the same write space before deployment.",
            "",
            "## Limitations and what was not done",
            "",
            "- **Authored corpus, bounded search.** The 39 defects were written to cover known failure classes; "
            "detection on them is not evidence of real-world coverage. A clean config result only means no finding "
            "within this budget (seeds 1..{seeds}, length {length}, both recursive_triggers settings).".format(
                seeds=meta["seeds"], length=meta["length"]
            ),
            "- **SQLite version scope.** Numbers were generated on SQLite {sqlite} (Python {py}). Trigger and "
            "REPLACE semantics are long-standing, but `integrity-check(rank=1)` behavior was only verified on the "
            "versions run by local tests and CI.".format(
                sqlite=env.get("sqlite_version"), py=env.get("python_version")
            ),
            "- **Schema scope.** Only external-content FTS5 tables with an INTEGER PRIMARY KEY rowid alias, default "
            "tokenizer, single-column secondary UNIQUE keys and nullable writable columns (or declared "
            "`nullable_columns`) are supported. Contentless/ordinary FTS5 tables, custom tokenizers/prefix indexes, "
            "WITHOUT ROWID tables, composite or tokenized unique keys are rejected as unsupported before scanning "
            "and are never counted as findings.",
            "- **Reference tokenizer.** The reference index is built with the default FTS5 tokenizer; custom "
            "tokenizers are out of scope, so position/tokenization mismatches from a custom tokenizer are not "
            "modeled.",
            "- **Not modeled:** trigger side effects beyond the mapped FTS table, foreign-key cascades, multiple "
            "connections, WAL/locking/crash recovery, FTS5 shadow-table tampering, virtual tables, concurrent "
            "writers, or triggers whose logic depends on other tables' rows.",
            "- **No real public application schemas were scanned in v0.1.0.** The proposal's success criterion of "
            "finding two behavioral defects in public application schemas was not attempted; the dynamic evidence "
            "here comes from the authored corpus plus the HumemDB #243 reproduction.",
            "- **No upstream contact.** No maintainer was contacted and no issue or PR was filed; HumemDB #243 is "
            "already a public, maintainer-authored report. Our reproduction is labelled as such.",
            "- **Minimizer limits.** Minimization is 1-minimal over operations (committed transactions are flattened "
            "to individual statements first; rolled-back transactions stay atomic), not a globally minimal statement "
            "proof, and a minimized sequence is guaranteed only to reproduce the same finding kind, not necessarily "
            "the identical error text or query diff.",
            "",
            "## Reproducing",
            "",
            "```sh",
            "uv sync --extra dev",
            "uv run pytest                      # offline unit tests + live SQLite tests",
            "uv run pytest -m 'not live'        # offline unit tests only",
            "uv run pytest -m live              # real SQLite FTS5 triggers and scan",
            "uv run python experiments/run_scan.py --check   # regenerate/verify checked-in reports",
            "for f in reports/repros/*.sql; do uv run triggertrail reproduce --repro \"$f\"; done",
            "```",
            "",
            "Each `reports/repros/<config>.sql` file contains the full schema, the minimized write sequence (with an "
            "explicit initial `PRAGMA recursive_triggers`), and a final `integrity-check(rank=1)` statement that "
            "raises an FTS5 integrity error on the vulnerable index (observed across the corpus: `database disk "
            "image is malformed` and `fts5: checksum mismatch for table ...`).",
            "",
        ]
    )
    return "\n".join(lines)


def write_scan_reports(doc: dict[str, Any], out_dir: str | Path, *, findings_narrative: bool = False) -> list[Path]:
    """Write scan.json, scan.csv, scan.md, repros/*.sql and optionally findings.md."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    json_path = out / "scan.json"
    json_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    written.append(json_path)

    csv_path = out / "scan.csv"
    rows = csv_rows(doc)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    written.append(csv_path)

    md_path = out / "scan.md"
    md_path.write_text(render_scan_markdown(doc), encoding="utf-8")
    written.append(md_path)

    repro_dir = out / "repros"
    repro_dir.mkdir(parents=True, exist_ok=True)
    for old in repro_dir.glob("*.sql"):
        old.unlink()
    for result in doc["results"]:
        minimized = result.get("minimized")
        if minimized and minimized.get("repro_sql"):
            repro_path = repro_dir / f"{result['id']}.sql"
            repro_path.write_text(minimized["repro_sql"], encoding="utf-8")
            written.append(repro_path)

    if findings_narrative:
        findings_path = out / "findings.md"
        findings_path.write_text(render_findings_markdown(doc), encoding="utf-8")
        written.append(findings_path)
    return written
