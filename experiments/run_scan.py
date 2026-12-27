#!/usr/bin/env python3
"""Regenerate the checked-in TriggerTrail reports deterministically.

Usage:
    uv run python experiments/run_scan.py                # write reports/
    uv run python experiments/run_scan.py --out .runtime/reports
    uv run python experiments/run_scan.py --check        # verify reports/ matches code output
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from triggertrail.corpus import builtin_configs  # noqa: E402
from triggertrail.generator import DEFAULT_LENGTH  # noqa: E402
from triggertrail.minimize import DEFAULT_BUDGET  # noqa: E402
from triggertrail.report import write_scan_reports  # noqa: E402
from triggertrail.runner import DEFAULT_SEEDS, scan_corpus  # noqa: E402


def _normalized(doc: dict) -> dict:
    """Drop environment-dependent fields before comparing report documents."""
    out = copy.deepcopy(doc)
    out["meta"].pop("environment", None)
    out["meta"].pop("integrity_check_probe", None)
    out["summary"].pop("environment", None)
    return out


def _check(committed_dir: Path, generated_dir: Path, committed_doc: dict, generated_doc: dict) -> bool:
    ok = True
    if _normalized(committed_doc) != _normalized(generated_doc):
        print("MISMATCH: scan.json (normalized) differs from committed reports/scan.json")
        ok = False
    for name in ("scan.csv",):
        if (committed_dir / name).read_bytes() != (generated_dir / name).read_bytes():
            print(f"MISMATCH: {name} differs")
            ok = False
    committed_repros = {p.name: p.read_bytes() for p in sorted((committed_dir / "repros").glob("*.sql"))}
    generated_repros = {p.name: p.read_bytes() for p in sorted((generated_dir / "repros").glob("*.sql"))}
    if committed_repros != generated_repros:
        only_c = sorted(set(committed_repros) - set(generated_repros))
        only_g = sorted(set(generated_repros) - set(committed_repros))
        changed = sorted(k for k in set(committed_repros) & set(generated_repros) if committed_repros[k] != generated_repros[k])
        print(f"MISMATCH: repros differ (only committed={only_c}, only generated={only_g}, changed={changed})")
        ok = False
    if committed_repros and generated_repros:
        print(f"repros: {len(generated_repros)} files match={not (set(committed_repros.items()) ^ set(generated_repros.items()))}")
    same_env = committed_doc["meta"].get("environment") == generated_doc["meta"].get("environment")
    if same_env:
        for name in ("scan.md", "findings.md"):
            if (committed_dir / name).read_bytes() != (generated_dir / name).read_bytes():
                print(f"MISMATCH: {name} differs")
                ok = False
    else:
        print(
            "note: Python/SQLite environment differs from the committed report "
            f"({generated_doc['meta']['environment']} vs {committed_doc['meta'].get('environment')}); "
            "skipping byte comparison of version-stamped markdown, comparing scan.json/CSV/repros instead"
        )
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "reports"))
    parser.add_argument("--seeds", type=int, default=DEFAULT_SEEDS)
    parser.add_argument("--length", type=int, default=DEFAULT_LENGTH)
    parser.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
    parser.add_argument("--check", action="store_true", help="compare regenerated reports with --out instead of writing")
    args = parser.parse_args(argv)

    started = time.monotonic()
    doc = scan_corpus(builtin_configs(), seeds=args.seeds, length=args.length, budget=args.budget, minimize=True)
    elapsed = time.monotonic() - started
    summary = doc["summary"]
    print(
        f"scan finished in {elapsed:.1f}s: configs={summary['total_configs']} "
        f"defects={summary['defects_detected']}/{summary['defects_total']} "
        f"controls_clean={summary['controls_clean']}/{summary['controls_total']} "
        f"minimized_within_budget={summary['minimized_within_budget']}/{summary['minimized_total']} "
        f"sequences={summary['sequences_run_total']} ops={summary['ops_checked_total']} checks={summary['checks_run_total']}"
    )
    out_dir = Path(args.out)
    if args.check:
        committed_json = out_dir / "scan.json"
        if not committed_json.exists():
            print(f"error: {committed_json} does not exist", file=sys.stderr)
            return 2
        committed_doc = json.loads(committed_json.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="triggertrail-check-") as tmp:
            generated_dir = Path(tmp)
            write_scan_reports(doc, generated_dir, findings_narrative=True)
            ok = _check(out_dir, generated_dir, committed_doc, doc)
        print("check PASSED" if ok else "check FAILED")
        return 0 if ok else 1
    written = write_scan_reports(doc, out_dir, findings_narrative=True)
    print(f"wrote {len(written)} files to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
