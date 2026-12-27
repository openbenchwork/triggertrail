# TriggerTrail

[![CI](https://github.com/openbenchwork/triggertrail/actions/workflows/ci.yml/badge.svg)](https://github.com/openbenchwork/triggertrail/actions/workflows/ci.yml)

**Find the shortest SQLite write sequence that desynchronizes an external-content FTS5 index from its synchronization triggers.**

TriggerTrail takes a schema SQL definition plus a small JSON config (writable columns, rowid alias, unique keys, FTS columns) and, before deployment, generates deterministic application write histories against a clean in-memory database. After every committed operation it runs SQLite's FTS5 `integrity-check` with `rank=1` and compares `MATCH`/`snippet()` results with a freshly rebuilt reference FTS5 index. On the first divergence it records the offending operation, minimizes the sequence with ddmin to at most ten statements, and exports a standalone SQL regression script whose final `integrity-check(rank=1)` statement fails on vulnerable indexes.

> **v0.1.0 snapshot** (generated on Python 3.12.13 / SQLite 3.53.1, see [`reports/findings.md`](reports/findings.md)):
> 39 authored defective trigger configurations + 39 paired hardened controls; **39/39 defects detected**, **39/39 controls clean**; **39/39 minimized to ≤10 statements** (min 2, median 3, max 3); 1,872 sequences, 15,402 operations, 13,339 post-commit checks; 198 tests (44 offline + 154 live), all passing.

## Honest positioning (read this first)

This project sits next to strong prior art:

- [SQLite FTS5 documentation](https://sqlite.org/fts5.html) documents external-content tables and the `integrity-check` command with `rank=1`, which already compares the index with its content table.
- [sqlite-fts5-check](https://github.com/agentscope-ai-java/sqlite-fts5-check) (MIT) detects drift in an existing database (`missing`/`dangling`/`stale` rows), audits trigger definitions with regular expressions, and repairs with `'rebuild'`.
- [sqlite-utils](https://sqlite-utils.datasette.io/en/stable/cli-reference.html) generates synchronization triggers.
- [SQLite conflict-resolution documentation](https://www.sqlite.org/lang_conflict.html) explains why `REPLACE` deletes conflicting rows and fires DELETE triggers only when recursive triggers are enabled.
- [HumemDB issue #243](https://github.com/humemai/humemdb/issues/243) documents a real instance: after `INSERT OR REPLACE`, full-text search still returned a row for its old text. (Related: issue #238.)

**Wedge:** existing tools detect drift in an index that already drifted, or statically audit trigger text. TriggerTrail starts from a clean schema, searches permitted application write histories for the first divergence, minimizes it to a short executable SQL regression script, and checks paired hardened controls under the same write space before deployment. It is not a drift checker for production databases and not a static SQL linter.

Status of the proposal's success criteria:

| Criterion | Status in v0.1.0 |
|---|---|
| Reproduce the documented replacement failure | **Done** — `humemdb_243_replacement_pattern` detected; mechanism and minimized 3-statement repro in [`reports/findings.md`](reports/findings.md) (attributed to HumemDB #243; trigger SQL written independently). |
| Detect at least 27 of 30 defective trigger configurations | **39/39 authored defects detected** (10 categories), all through silent `integrity-check(rank=1)` drift. This measures the detector on an authored corpus, not real-world coverage. |
| Standalone SQL reproduction of ten statements or fewer for most failures | **39/39 within 10 statements** (range 2–3, median 3), each exported under [`reports/repros/`](reports/repros). |
| Identify two behavioral defects in public application schemas that pass initial static inspection | **Not attempted in v0.1.0.** No real public application schemas were scanned; the evidence is the authored corpus plus the HumemDB #243 reproduction. |

Kill criterion honesty: no head-to-head benchmark against `sqlite-fts5-check` was run. Its README already describes several failure classes our scanner rediscovers dynamically (omitted columns, wrong statement order inside `UPDATE` triggers), so the dynamic contribution is sequence search + minimization + executable repro + controls, not discovering previously unknown failure mechanisms.

## Install and quick start

Requires Python ≥ 3.11 with `sqlite3` built with FTS5 (the `uv`-managed Python 3.12 and GitHub's `ubuntu-latest` Python both are). Runtime has **zero third-party dependencies**; dev uses pinned `pytest` and `ruff` through `uv.lock`.

```sh
uv sync --extra dev

# 1. Show Python/SQLite version, FTS5 availability and verify the integrity-check syntax
uv run triggertrail info

# 2. Scan the built-in corpus (39 defects + 39 controls), write JSON/CSV/Markdown + repros
uv run triggertrail scan --out .runtime/scan

# 3. Scan your own schema + config
uv run triggertrail scan --config examples/humemdb243/config.json --out .runtime/example

# 4. Regenerate an exact failure from a seed and minimize it
uv run triggertrail export-corpus --out .runtime/corpus --role defect
uv run triggertrail minimize \
  --config .runtime/corpus/humemdb_243_replacement_pattern.json \
  --seed 3 --rt 0 --out .runtime/humemdb.sql

# 5. Replay the standalone SQL repro (exit 0 = corruption reproduced, 1 = stayed in sync, 2 = script error)
uv run triggertrail reproduce --repro .runtime/humemdb.sql

# 6. Tests and checked-in report regeneration
uv run pytest -m 'not live'          # offline unit tests (44)
uv run pytest -m live                # real SQLite FTS5 triggers + full corpus scan (154)
uv run python experiments/run_scan.py            # regenerate reports/
uv run python experiments/run_scan.py --check    # verify reports/ matches code output
```

Minimal standalone replay of the HumemDB #243 pattern (also see [`reports/repros/humemdb_243_replacement_pattern.sql`](reports/repros/humemdb_243_replacement_pattern.sql)):

```sql
PRAGMA recursive_triggers = OFF;                              -- default, made explicit
INSERT INTO "doc" ("id", "body") VALUES (11, 'alpine beta betamax');
INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (11, 'betamax delta beta');
-- raises an FTS5 integrity error on SQLite 3.53.1; MATCH 'alpine' still returns rowid 11
INSERT INTO "doc_fts" ("doc_fts", rank) VALUES ('integrity-check', 1);
```

## CLI

| Command | Purpose |
|---|---|
| `triggertrail info [--json]` | Print Python/SQLite versions, FTS5 availability, and empirically probe `integrity-check(rank=1)` vs `rank=0` on clean and drifted external-content indexes. |
| `triggertrail scan [--config FILE ...] [--seeds N] [--length L] [--budget B] [--out DIR] [--no-minimize]` | Scan the built-in corpus (no `--config`) or user configs. Writes `scan.json`, `scan.csv`, `scan.md`, `repros/*.sql` (and `findings.md` for the built-in corpus). Defaults: seeds 12 per `recursive_triggers` setting, length 10 data ops, budget 10 statements. |
| `triggertrail minimize --config FILE --seed N [--rt 0\|1] [--length L] [--budget B] [--out FILE.sql]` | Generate one deterministic sequence, require its first divergence, minimize it, print and optionally save the standalone SQL repro. |
| `triggertrail reproduce (--repro FILE.sql \| --config FILE --seed N [--rt 0\|1])` | Execute a standalone repro (exit 0 = reproduced, 1 = stayed in sync, 2 = script error) or replay a config+seed and print the finding class. |
| `triggertrail export-corpus --out DIR [--role all\|defect\|control]` | Export the built-in corpus as JSON configs + schema SQL files. |

## Input format: schema SQL + config

The schema is ordinary SQLite DDL containing the main table, an external-content FTS5 table and whatever triggers the application ships. The config describes the parts the generator needs; `schema_sql` can be inline or `schema_file` is resolved relative to the JSON file. See [`examples/humemdb243/`](examples/humemdb243) and [`docs/methodology.md`](docs/methodology.md).

```json
{
  "id": "example_humemdb243",
  "title": "Single-column external-content FTS5 with canonical triggers",
  "schema_file": "schema.sql",
  "main_table": "doc",
  "fts_table": "doc_fts",
  "rowid_column": "id",
  "writable_columns": ["body"],
  "tokenized_columns": ["body"],
  "unique_keys": [],
  "queries": ["alpine", "betamax", "alp*"],
  "nullable_columns": null,
  "role": "target"
}
```

| Field | Meaning |
|---|---|
| `id`, `title`, `description`, `attribution` | Bookkeeping shown in reports and repro headers. |
| `schema_sql` / `schema_file` | DDL text, or a path resolved relative to the config file. |
| `main_table`, `fts_table`, `rowid_column` | Main table, external-content FTS5 table, and its `INTEGER PRIMARY KEY` rowid alias (must match FTS `content=` / `content_rowid=`). |
| `writable_columns`, `tokenized_columns` | Columns the generator may write, and the subset mapped to FTS columns (order matters; must match the FTS column list). |
| `unique_keys` | Secondary single-column UNIQUE constraints the generator may conflict on (e.g. `[["slug"]]`). Non-tokenized writable columns must be listed here. |
| `queries` | Optional FTS5 MATCH expressions compared against the reference index; defaults to an overlapping token vocabulary, prefix queries and phrases. |
| `nullable_columns` | Tokenized columns allowed to receive NULL. `null` (default) means all tokenized columns; use `[]` or a subset when columns are `NOT NULL`. |
| `role` | `target` (default for user configs), `defect`, or `control`; only affects summary accounting. |

**Deliberately unsupported in v0.1.0** (rejected before scanning with `UnsupportedConfigError`; never counted as findings):

- contentless or ordinary FTS5 tables (no `content='<main_table>'`), or `content_rowid` not matching `rowid_column`;
- custom `tokenize=` / `prefix=` FTS5 options (the reference index uses the default `unicode61` tokenizer);
- `WITHOUT ROWID` tables, non-`INTEGER PRIMARY KEY` or composite primary keys;
- composite unique keys and unique keys on tokenized columns;
- `NOT NULL` tokenized columns without declaring `nullable_columns`.

## Generated write sequences

For each config, each seed (`1..N`) and each initial `recursive_triggers` setting (`0`/`1`), the generator emits a deterministic sequence of 10 data operations drawn from: plain `INSERT`, `UPDATE` (tokenized subset, NULLs allowed), rowid-changing `UPDATE`, `DELETE`, `INSERT OR REPLACE` (rowid and/or unique-key conflicts), `INSERT ... ON CONFLICT(...) DO UPDATE`, `BEGIN ... COMMIT` blocks, `BEGIN ... ROLLBACK` blocks, occasional mid-sequence `PRAGMA recursive_triggers` flips, and the explicit initial pragma. Values come from an overlapping token vocabulary (`alpha`, `alpine`, `alphabet`, `beta`, `betamax`, `gamma`, `delta`) with repeated tokens, multi-token phrases, and NULLs. A small Python model of the main table keeps plain inserts and upserts constraint-valid; REPLACE conflicts are deliberate. Seeding uses SHA-256 of `config_id:seed:rt`, so sequences are reproducible and independent of `PYTHONHASHSEED`. Full details: [`docs/methodology.md`](docs/methodology.md).

## Oracle and classification

After every committed operation (and after every rolled-back transaction) the oracle:

1. Executes `INSERT INTO "<fts>" ("<fts>", rank) VALUES('integrity-check', 1)`. On SQLite 3.53.1 this raises `database disk image is malformed` or `fts5: checksum mismatch for table "..."` when an external-content index disagrees with its table. Plain `integrity-check` (rank 0) did **not** detect content drift in our probe.
2. Rebuilds an in-memory FTS5 reference table from the current main-table rows and compares `SELECT rowid ... WHERE MATCH ?` and `snippet()` for every probe query. Query errors on the application index (for example `fts5: missing row ...`) are captured as differences.

Findings are classified as `integrity-check-failed` (rank=1 raised) or `query-mismatch-without-integrity-error` (rank=1 passed but results differ), with search impact `query-error`, `stale-or-missing-results`, `snippet-mismatch` or `structural-only`. SQL errors raised by a generated statement or trigger (`blocked_error`) terminate that sequence and are **not** counted as detections; they are reported separately (`blocked_sequences`).

## Built-in corpus

39 defective configs across five schema shapes (single-column `doc`, two-column `docs`, three-column `articles`, `docs` with a secondary `UNIQUE slug`, and `notes` with a renamed rowid alias `note_id`) plus 39 paired controls:

| Category | Count | Examples |
|---|---|---|
| `missing-trigger` | 4 | no insert / update / delete trigger |
| `missing-operation` | 1 | update trigger inserts new text but never deletes old postings |
| `wrong-values` | 3 | update delete uses `new.*`, insert uses `old.*`, mixed old/new |
| `column-mapping` | 12 | swapped/omitted columns in insert, update-delete or delete triggers; NULL for one column |
| `duplicate-operation` | 1 | insert trigger inserts the row twice |
| `operation-order` | 1 | update trigger inserts new text before deleting old text |
| `event-or-guard` | 5 | `UPDATE OF title` / `OF body` / `OF title, body`; `WHEN old.id = new.id`; title-only guard |
| `null-handling` | 4 | NULL-unsafe `<>` guard, `WHEN new.body IS NOT NULL`, `WHEN old.title IS NOT NULL` |
| `wrong-rowid` | 5 | omitted rowid on insert/re-insert, old rowid reused, delete uses `new.id`, delete uses `old.id + 1` |
| `conflict-resolution` | 3 | **HumemDB #243 pattern**, `INSERT OR REPLACE INTO` the FTS table inside the insert trigger, REPLACE on a secondary `UNIQUE slug` |

The `conflict-resolution` configs are the documented `INSERT OR REPLACE` / `recursive_triggers=OFF` hazard: with `recursive_triggers=ON` the same minimal sequences stay in sync.

### Controls: replace-safe trigger pattern

Canonical triggers fail under `INSERT OR REPLACE` with `recursive_triggers=OFF`, so each defect's control shares its main and FTS tables but uses a hardened stash pattern (all 39 controls stayed clean across 936 sequences / 0 flagged):

```sql
CREATE TABLE docs_fts_stash (id INTEGER PRIMARY KEY, title TEXT, body TEXT);
CREATE TRIGGER docs_bi BEFORE INSERT ON docs BEGIN
  DELETE FROM docs_fts_stash;
  INSERT INTO docs_fts_stash (id, title, body)
    SELECT id, title, body FROM docs
     WHERE id = new.id OR (new.slug IS NOT NULL AND slug IS NOT NULL AND slug = new.slug);
END;
CREATE TRIGGER docs_ai AFTER INSERT ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) SELECT 'delete', id, title, body FROM docs_fts_stash;
  DELETE FROM docs_fts_stash;
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;
CREATE TRIGGER docs_ad AFTER DELETE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  DELETE FROM docs_fts_stash WHERE id = old.id;
END;
```

With recursive triggers off, the implicit REPLACE delete fires no trigger, so `AFTER INSERT` removes the stashed rows' postings first; with recursive triggers on, `AFTER DELETE` removes them and clears the stash so nothing is deleted twice. Export the exact schemas with `triggertrail export-corpus --out DIR --role control`.

## Reports

Everything under [`reports/`](reports) is generated deterministically by `uv run python experiments/run_scan.py` (no hand-edited numbers):

- [`reports/scan.json`](reports/scan.json) — full scan document: meta (environment, integrity-check probe), summary, per-config first divergence, flagged examples, minimized ops/SQL.
- [`reports/scan.csv`](reports/scan.csv) — one row per config (78 rows).
- [`reports/scan.md`](reports/scan.md) — summary, taxonomy, per-config tables, minimized sequences.
- [`reports/findings.md`](reports/findings.md) — narrative findings, HumemDB #243 reproduction, prior art, limitations.
- [`reports/repros/*.sql`](reports/repros) — 39 standalone repro scripts (schema + minimized sequence + failing verification).

Bounded scope: reports were generated on Python 3.12.13 / SQLite 3.53.1. CI runs its own bundled SQLite and re-runs the offline and live suites; `experiments/run_scan.py --check` compares normalized scan documents, CSV and repro files across SQLite versions and skips byte-comparison of version-stamped Markdown when the environment differs.

## Library API

```python
from triggertrail.config import load_config_file, validate_config
from triggertrail.generator import generate_sequence
from triggertrail.minimize import minimize_sequence
from triggertrail.oracle import run_sequence
from triggertrail.sqlgen import render_repro

cfg = load_config_file("examples/humemdb243/config.json")
validate_config(cfg)
ops = generate_sequence(cfg, seed=3, recursive_triggers=0, length=10)
result = run_sequence(cfg, ops)
assert result.finding is not None  # Finding(kind="integrity", integrity_error=..., query_diffs=...)
minimized = minimize_sequence(cfg, ops[: result.finding.op_index + 1], budget=10)
print(render_repro(cfg, minimized.minimized_ops, run_sequence(cfg, minimized.minimized_ops).finding))
```

Modules: `config.py` (config + schema validation), `model.py` (`Op`, `Finding`, results), `generator.py`, `tokens.py`, `sqlgen.py` (SQL rendering, repro, statement splitting), `oracle.py`, `classify.py`, `minimize.py` (ddmin + greedy), `corpus.py` (built-in fixtures), `runner.py` (scan + summary), `report.py`, `cli.py`.

## Limitations

- **Authored, bounded evidence.** The 39 defects were written by the project author to span failure classes; detection on them is not a prevalence study. A clean scan means "no finding within this budget", not a proof of correctness.
- **Schema scope** is limited to external-content FTS5 tables with an `INTEGER PRIMARY KEY` rowid alias, default tokenizer, single-column secondary unique keys and nullable (or declared-nullable) writable columns. Unsupported shapes are rejected and excluded from findings.
- **Not modeled:** trigger side effects beyond the mapped FTS table, foreign-key cascades, multiple connections, WAL/locking/crash recovery, FTS5 shadow-table tampering, concurrent writers, triggers reading other tables.
- **No real application schemas were scanned** in v0.1.0, so no claim is made about defects in public projects.
- **Minimization is 1-minimal** over operations (committed transactions are flattened first; rolled-back transactions stay atomic), not a proof of global minimality; a minimized sequence preserves the finding kind, not necessarily the exact error text or query diff.
- **Version scope:** local reports use SQLite 3.53.1; the REPLACE/delete-trigger behaviour was also spot-checked on SQLite 3.46.1. `integrity-check(rank=1)` and trigger semantics are verified by live tests on whatever SQLite the CI runner's Python bundles.
- **No upstream filing:** HumemDB #243 is already public and maintainer-authored; nothing was filed or sent upstream.

## Development

```sh
uv sync --extra dev
uv run ruff check .
uv run pytest -q
uv run python experiments/run_scan.py
```

Repo layout: `src/triggertrail/`, `tests/` (offline unit tests unmarked, live SQLite tests marked `live`), `fixtures` are generated in code (`corpus.py`) and exportable via CLI, `examples/`, `experiments/run_scan.py`, `reports/`, `docs/methodology.md`.

## License

Apache-2.0. See [`LICENSE`](LICENSE). HumemDB #243 is cited as a public bug report only; no code from HumemDB or sqlite-fts5-check was copied (trigger SQL and the hardened control pattern were written independently for this project).
