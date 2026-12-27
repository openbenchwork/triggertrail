"""Command line interface: info, scan, minimize, reproduce, export-corpus."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .classify import classify_finding
from .config import ConfigError, load_config_file, validate_config
from .corpus import builtin_configs
from .generator import DEFAULT_LENGTH, generate_sequence
from .minimize import DEFAULT_BUDGET, minimize_sequence
from .oracle import probe_integrity_check_semantics, run_sequence
from .report import write_scan_reports
from .runner import DEFAULT_SEEDS, scan_corpus
from .sqlgen import render_repro, sequence_to_sql, split_sql


def _load_configs(paths: Sequence[str]) -> list:
    return [load_config_file(path) for path in paths]


def _cmd_info(args: argparse.Namespace) -> int:
    probe = probe_integrity_check_semantics()
    if args.json:
        print(json.dumps(probe, indent=2))
    else:
        print(f"triggertrail {__version__}")
        print(f"Python {probe['python_version']}, SQLite {probe['sqlite_version']}, FTS5 enabled: {probe['fts5_enabled']}")
        if probe["fts5_enabled"]:
            print(f"integrity-check syntax: {probe['syntax']}")
            print(f"clean index: rank=0 ok={probe['clean_rank0_ok']}, rank=1 ok={probe['clean_rank1_ok']}")
            print(
                f"drifted index: rank=0 ok={probe['drifted_rank0_ok']} (missed), "
                f"rank=1 error={probe['drifted_rank1_error']!r}"
            )
            print(f"drifted index: MATCH still returns rowids {probe['drifted_match_rowids']}")
    return 0 if probe["fts5_enabled"] else 1


def _cmd_scan(args: argparse.Namespace) -> int:
    try:
        if args.config:
            configs = _load_configs(args.config)
            used_builtin = False
        else:
            configs = builtin_configs()
            used_builtin = True
        doc = scan_corpus(
            configs,
            seeds=args.seeds,
            length=args.length,
            minimize=not args.no_minimize,
            budget=args.budget,
        )
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else Path(".runtime/scan")
    written = write_scan_reports(doc, out, findings_narrative=used_builtin and not args.no_narrative)
    summary = doc["summary"]
    print(
        f"scanned {summary['total_configs']} configs: "
        f"defects {summary['defects_detected']}/{summary['defects_total']}, "
        f"controls clean {summary['controls_clean']}/{summary['controls_total']}, "
        f"minimized <= {doc['meta']['budget']} stmts {summary['minimized_within_budget']}/{summary['minimized_total']}, "
        f"sequences {summary['sequences_run_total']}, checks {summary['checks_run_total']}"
    )
    for result in doc["results"]:
        if result["role"] == "target":
            minimized = result.get("minimized") or {}
            print(
                f"target {result['id']}: detected={result['detected']} flagged_sequences={result['sequences_flagged']} "
                f"minimized_statements={minimized.get('statements')}"
            )
            if result.get("first_divergence"):
                divergence = result["first_divergence"]
                print(f"  first divergence step {divergence['op_index']}: {divergence['sql']}")
                if divergence.get("integrity_error"):
                    print(f"  integrity-check(rank=1): {divergence['integrity_error']}")
    print(f"reports written to {out} ({len(written)} files)")
    if summary["controls_flagged"]:
        print(f"warning: controls flagged: {summary['controls_flagged']}", file=sys.stderr)
        return 1
    return 0


def _cmd_minimize(args: argparse.Namespace) -> int:
    try:
        config = load_config_file(args.config)
        validate_config(config)
        ops = generate_sequence(config, args.seed, args.rt, args.length)
        result = run_sequence(config, ops)
        if result.blocked_error is not None:
            print(f"error: sequence blocked by SQL error at op {result.blocked_op_index}: {result.blocked_error}", file=sys.stderr)
            return 2
        if result.finding is None:
            print(f"no divergence found for seed={args.seed} rt={args.rt} length={args.length}", file=sys.stderr)
            return 1
        minimized = minimize_sequence(config, ops[: result.finding.op_index + 1], budget=args.budget)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    final = run_sequence(config, minimized.minimized_ops)
    repro = render_repro(config, minimized.minimized_ops, final.finding)
    print(
        f"{config.id}: seed={args.seed} rt={args.rt} minimized {minimized.original_ops} ops "
        f"({minimized.original_statements} stmts) -> {len(minimized.minimized_ops)} ops "
        f"({minimized.minimized_statements} stmts, budget {minimized.budget}, within={minimized.within_budget}, "
        f"minimizer checks={minimized.checks})"
    )
    print(sequence_to_sql(minimized.minimized_ops))
    if final.finding is not None:
        print(json.dumps(classify_finding(final.finding), indent=2))
    if args.out:
        Path(args.out).write_text(repro, encoding="utf-8")
        print(f"repro written to {args.out}")
    return 0


def _cmd_reproduce(args: argparse.Namespace) -> int:
    if args.repro and args.config:
        print("error: use either --repro or --config", file=sys.stderr)
        return 2
    if args.repro:
        try:
            statements = split_sql(Path(args.repro).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"error: cannot read repro: {exc}", file=sys.stderr)
            return 2
        if not statements:
            print("error: repro contains no statements", file=sys.stderr)
            return 2
        conn = sqlite3.connect(":memory:", isolation_level=None)
        try:
            for index, statement in enumerate(statements):
                try:
                    conn.execute(statement)
                except sqlite3.Error as exc:
                    message = str(exc)
                    if index == len(statements) - 1 and ("malformed" in message or "fts5" in message.lower()):
                        print(
                            f"reproduced: {len(statements) - 1} setup statements executed; "
                            f"final verification failed with: {message}"
                        )
                        return 0
                    print(f"script error at statement {index + 1}/{len(statements)}: {message}", file=sys.stderr)
                    return 2
        finally:
            conn.close()
        print(
            f"not reproduced: all {len(statements)} statements executed without error "
            "(final verification passed)"
        )
        return 1
    if not args.config:
        print("error: provide --repro FILE or --config FILE --seed N", file=sys.stderr)
        return 2
    if args.seed is None:
        print("error: --config requires --seed", file=sys.stderr)
        return 2
    try:
        config = load_config_file(args.config)
        validate_config(config)
        ops = generate_sequence(config, args.seed, args.rt, args.length)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result = run_sequence(config, ops)
    if result.blocked_error is not None:
        print(f"blocked: op {result.blocked_op_index} raised: {result.blocked_error}", file=sys.stderr)
        return 2
    if result.finding is None:
        print(f"not reproduced: {config.id} seed={args.seed} rt={args.rt} stayed in sync")
        return 1
    info = classify_finding(result.finding)
    print(
        f"reproduced: {config.id} step {result.finding.op_index}: {result.finding.sql} -> {info['class']} "
        f"({info['search_impact']}, {info['query_diffs']} query diffs)"
    )
    if result.finding.integrity_error:
        print(f"integrity-check(rank=1): {result.finding.integrity_error}")
    return 0


def _cmd_export_corpus(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    configs = builtin_configs()
    if args.role != "all":
        configs = [c for c in configs if c.role == args.role]
    for config in configs:
        (out / f"{config.id}.json").write_text(
            json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (out / f"{config.id}.sql").write_text(config.schema_sql, encoding="utf-8")
    print(f"exported {len(configs)} configs to {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="triggertrail",
        description="Generate SQLite write sequences and minimize the shortest one that desynchronizes FTS5 triggers.",
    )
    parser.add_argument("--version", action="version", version=f"triggertrail {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    info = sub.add_parser("info", help="report Python/SQLite versions and probe FTS5 integrity-check semantics")
    info.add_argument("--json", action="store_true", help="print the probe result as JSON")
    info.set_defaults(func=_cmd_info)

    scan = sub.add_parser("scan", help="scan the built-in corpus or user configs")
    scan.add_argument("--config", action="append", help="JSON config file (repeatable); omit to scan the built-in corpus")
    scan.add_argument("--seeds", type=int, default=DEFAULT_SEEDS, help=f"seeds per recursive_triggers setting (default {DEFAULT_SEEDS})")
    scan.add_argument("--length", type=int, default=DEFAULT_LENGTH, help=f"data operations per sequence (default {DEFAULT_LENGTH})")
    scan.add_argument("--budget", type=int, default=DEFAULT_BUDGET, help=f"minimized statement budget (default {DEFAULT_BUDGET})")
    scan.add_argument("--out", help="output directory (default .runtime/scan)")
    scan.add_argument("--no-minimize", action="store_true", help="skip minimization")
    scan.add_argument("--no-narrative", action="store_true", help="do not write findings.md")
    scan.set_defaults(func=_cmd_scan)

    minimize = sub.add_parser("minimize", help="generate one sequence from a seed and minimize its first divergence")
    minimize.add_argument("--config", required=True, help="JSON config file")
    minimize.add_argument("--seed", type=int, required=True)
    minimize.add_argument("--rt", type=int, choices=(0, 1), default=0, help="initial PRAGMA recursive_triggers setting")
    minimize.add_argument("--length", type=int, default=DEFAULT_LENGTH)
    minimize.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
    minimize.add_argument("--out", help="write the standalone SQL repro to this file")
    minimize.set_defaults(func=_cmd_minimize)

    reproduce = sub.add_parser("reproduce", help="reproduce from a standalone SQL repro file or from config+seed")
    reproduce.add_argument("--repro", help="standalone SQL repro file")
    reproduce.add_argument("--config", help="JSON config file (used with --seed)")
    reproduce.add_argument("--seed", type=int)
    reproduce.add_argument("--rt", type=int, choices=(0, 1), default=0)
    reproduce.add_argument("--length", type=int, default=DEFAULT_LENGTH)
    reproduce.set_defaults(func=_cmd_reproduce)

    export = sub.add_parser("export-corpus", help="write the built-in corpus as JSON configs and schema SQL files")
    export.add_argument("--out", required=True)
    export.add_argument("--role", choices=("all", "defect", "control"), default="all")
    export.set_defaults(func=_cmd_export_corpus)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
