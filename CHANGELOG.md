# Changelog

All notable changes to TriggerTrail are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-27

First public release.

### Added

- `triggertrail` Python package (stdlib only at runtime: `sqlite3`, `argparse`,
  `json`, `csv`, `hashlib`, `random`, `re`, `dataclasses`, `pathlib`) and CLI
  with `info`, `scan`, `minimize`, `reproduce` and `export-corpus` commands.
- JSON config + schema SQL input: writable columns, tokenized FTS columns,
  `INTEGER PRIMARY KEY` rowid alias, single-column secondary unique keys,
  nullable column declaration, optional probe queries. Schema validation
  rejects out-of-scope shapes (contentless/ordinary FTS5, custom
  tokenizer/prefix, `WITHOUT ROWID`, composite/tokenized unique keys,
  non-integer rowids) as unsupported rather than counting them as findings.
- Deterministic write-sequence generator covering `INSERT`, `UPDATE`,
  rowid-changing `UPDATE`, `DELETE`, `INSERT OR REPLACE`, `ON CONFLICT DO
  UPDATE`, rowid conflicts, repeated/overlapping tokens, NULLs, commit and
  rollback transactions, explicit `PRAGMA recursive_triggers` settings and
  occasional mid-sequence pragma flips.
- Oracle using real SQLite FTS5 `INSERT INTO <fts>(<fts>, rank)
  VALUES('integrity-check', 1)` after every committed operation, plus
  `MATCH` rowid and `snippet()` comparison against a rebuilt in-memory
  reference FTS5 index. `info` / `probe_integrity_check_semantics` empirically
  verifies the syntax and shows that rank 0 misses content drift.
- Finding classification (`integrity-check-failed`,
  `query-mismatch-without-integrity-error`; search impacts `query-error`,
  `stale-or-missing-results`, `snippet-mismatch`, `structural-only`).
- ddmin + greedy minimizer over operations (committed transactions flattened,
  rollbacks kept atomic) with standalone SQL repro export ending in a failing
  `integrity-check(rank=1)` statement, plus explicit initial
  `PRAGMA recursive_triggers`.
- Built-in corpus: 39 authored defective trigger configurations across 5 schema
  families and 10 categories, each paired 1:1 with a replace-safe hardened
  control (stash trigger pattern) — 78 configs total. Includes the documented
  HumemDB #243 `INSERT OR REPLACE` replacement pattern (independent trigger
  implementation with attribution), its `INSERT OR REPLACE INTO` FTS variant
  and a secondary-`UNIQUE` conflict variant.
- Deterministic reports under `reports/`: `scan.json`, `scan.csv`, `scan.md`,
  `findings.md`, and 39 standalone `repros/*.sql`, regenerable with
  `uv run python experiments/run_scan.py` and verifiable with `--check`.
- Tests: 198 total — 44 offline unit tests and 154 live tests against real
  SQLite FTS5 (probe semantics, oracle, validation, full corpus scan,
  per-defect repro execution, CLI round-trips).
- Documentation: `README.md`, `docs/methodology.md`, `AGENTS.md`, example input
  under `examples/humemdb243/`, CI workflow (offline + live jobs).

### Findings snapshot (Python 3.12.13, SQLite 3.53.1)

- 39/39 defective configurations detected; all via silent
  `integrity-check(rank=1)` failures (14 query-error, 23 stale/missing
  results, 1 snippet mismatch, 1 structural-only).
- 39/39 hardened controls clean across 936 sequences (0 flagged).
- 39/39 findings reproduced after minimization; all 39 within the 10-statement
  budget (min 2, median 3, max 3; 9 at 2 statements, 30 at 3).
- 1,872 sequences, 15,402 operations executed, 13,339 post-commit checks; 79
  sequences in defective configs terminated by SQL errors and were excluded
  from detections.
- HumemDB #243 reproduced with a 3-statement repro (seed 3,
  `recursive_triggers=OFF`); the same writes stay in sync with
  `recursive_triggers=ON` or the hardened control.

### Known limitations

- Corpus is authored by the project, not sampled from real applications; no
  real public application schemas were scanned in this release.
- Bounded search (12 seeds x 2 pragma settings x 10 data operations per
  config); a clean result is not a proof of correctness.
- External-content FTS5 with default tokenizer, integer rowid alias,
  single-column secondary unique keys only; trigger side effects beyond the
  FTS table, foreign keys, multiple connections and shadow-table tampering are
  not modeled.
- Minimization is 1-minimal over operations and preserves the finding kind, not
  necessarily the exact error message or query diff.
- No head-to-head benchmark against `sqlite-fts5-check` / `sqlite-utils`; no
  upstream report was filed.

[0.1.0]: https://github.com/openbenchwork/triggertrail/releases/tag/v0.1.0
