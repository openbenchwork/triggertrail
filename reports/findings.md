# TriggerTrail v0.1.0 findings

## What was run

This is a bounded, fully generated experiment over the built-in fixture corpus: **39 authored defective trigger configurations** and **39 paired hardened controls** (78 schema configurations in total). For every configuration the scanner generated 12 seeds x 2 `recursive_triggers` settings = **24 deterministic write sequences** of 10 data operations each (INSERT, UPDATE, DELETE, INSERT OR REPLACE, ON CONFLICT DO UPDATE, rowid changes, repeated/overlapping tokens, NULLs, rollback and commit transactions, mid-sequence `recursive_triggers` flips). That is **1872 sequences**, **15402 executed operations**, and **13339 post-commit checks**. After every committed operation the oracle ran FTS5 `integrity-check` with `rank=1` and compared `MATCH` rowids and `snippet()` output against a fresh in-memory FTS5 reference index rebuilt from the main table. All of this ran on SQLite 3.53.1 / Python 3.12.13 with feature detection for FTS5; CI re-runs the unit and live suites on its own bundled SQLite.

Nothing in the corpus was sampled from real applications. The defects were written by the project author to span failure classes (see `docs/methodology.md`); the numbers below measure detector/minimizer behavior on that authored corpus, not defect prevalence in the wild.

## Headline results

- **Detected 39/39 defective trigger configurations** within the fixed budget; undetected: none.
- **Controls: 39/39 clean** (0 flagged control sequences, expected 0). Controls share the main table and FTS table of their paired defect and use a replace-safe stash trigger pattern.
- **All detections are silent index drift**: finding kinds {"integrity": 39}; search impacts {"query-error": 14, "snippet-mismatch": 1, "stale-or-missing-results": 23, "structural-only": 1}. Blocked sequences (a generated statement raised a SQL error, e.g. FTS5 rejecting an already-damaged index on a later write) among defect configs: 79; they stop the sequence early and are not counted as detections, and every defective config still had at least one cleanly committed sequence that failed silently.
- **Minimization**: 39/39 findings reproduced after minimization with the same finding kind; **39/39 minimized to a standalone SQL repro of at most 10 write-sequence statements** (min 2, median 3, max 3; statement counts include the explicit initial `PRAGMA recursive_triggers` line).
- Documented replacement failure **HumemDB #243 reproduced** by the `humemdb_243_replacement_pattern` configuration: detected (`reports/repros/humemdb_243_replacement_pattern.sql`).

## Documented replacement failure (HumemDB #243)

HumemDB issue #243 reports that after `INSERT OR REPLACE` replaces a row, a full-text search still returns the row for its old text, with no error, while the table already holds the new text. We reproduced that mechanism with a single-column schema (`doc(id INTEGER PRIMARY KEY, body TEXT)`), an external-content FTS5 table and the canonical trigger pattern written independently for this project. Attribution: HumemDB issue #243 (https://github.com/humemai/humemdb/issues/243): INSERT OR REPLACE left the old text searchable when recursive_triggers was off. Trigger SQL here was written independently for TriggerTrail. No HumemDB code was copied and no upstream report was filed.

Mechanism: `INSERT OR REPLACE` resolving a rowid conflict deletes the conflicting row first. SQLite fires DELETE triggers for that implicit delete only when `recursive_triggers` is ON (default is OFF). With the setting off, the delete trigger never runs, the AFTER INSERT trigger adds the new row's postings, and the old postings stay in the FTS index. FTS5's `integrity-check` with `rank=1` then raises `database disk image is malformed`, and `MATCH` for an old word still returns the rowid while the table shows the new text. With `recursive_triggers=ON` the same statement stays in sync; the hardened control does so under both settings.

- First divergence in scan: seed 3, recursive_triggers=0, step 2; minimized to 3 statements (2 operations).
- Confidence: reproduction of a public, maintainer-authored issue report; not a new disclosure, not maintainer-confirmed by us.

```sql
PRAGMA recursive_triggers = OFF;
INSERT INTO "doc" ("id", "body") VALUES (11, 'alpine beta betamax');
INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (11, 'betamax delta beta');
```

The standalone script (schema + the above + verification) is in `reports/repros/humemdb_243_replacement_pattern.sql`.

## Failure taxonomy observed

| Category | Defects | Detected | Detected ids |
|---|---|---|---|
| column-mapping | 12 | 12 | update_delete_omits_values, update_delete_column_order_swapped, insert_column_order_swapped, insert_omits_body, insert_omits_title, update_insert_omits_body, delete_column_order_swapped, delete_omits_values, delete_omits_body_value, articles_insert_omits_summary, articles_update_swaps_summary_body, notes_insert_omits_body |
| conflict-resolution | 3 | 3 | humemdb_243_replacement_pattern, insert_or_replace_fts_in_insert_trigger, replace_unique_conflict_canonical |
| duplicate-operation | 1 | 1 | insert_duplicates_row |
| event-or-guard | 5 | 5 | update_trigger_of_title_only, update_trigger_of_body_only, update_trigger_omits_rowid_column, update_guard_old_id_equals_new_id, update_when_title_only |
| missing-operation | 1 | 1 | update_never_deletes_old |
| missing-trigger | 4 | 4 | missing_delete_trigger, missing_update_trigger, missing_insert_trigger, notes_missing_delete_trigger |
| null-handling | 4 | 4 | update_guard_neq_null, insert_trigger_when_body_not_null, delete_trigger_when_old_title_not_null, notes_update_guard_neq_null |
| operation-order | 1 | 1 | update_insert_before_delete |
| wrong-rowid | 5 | 5 | insert_omits_rowid_column, update_insert_omits_rowid_column, update_insert_uses_old_rowid, update_delete_uses_new_rowid, delete_wrong_rowid |
| wrong-values | 3 | 3 | update_delete_uses_new_values, update_insert_uses_old_values, update_delete_mixes_new_body |

Representative minimized sequences (full standalone scripts in `reports/repros/`):

| Config | Category | Stmts | Minimized write sequence |
|---|---|---|---|
| missing_delete_trigger | missing-trigger | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'alpine', 'alpha'); DELETE FROM "docs" WHERE "id" = 9; |
| missing_update_trigger | missing-trigger | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (7, 'beta', NULL); INSERT INTO "docs" ("id", "title", "body") VA... |
| missing_insert_trigger | missing-trigger | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (4, 'alpha alphabet', 'delta alphabet'); |
| notes_missing_delete_trigger | missing-trigger | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "notes" ("note_id", "title", "body") VALUES (11, 'alpine', 'betamax'); INSERT OR REPLACE INTO "notes" ... |
| update_never_deletes_old | missing-operation | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'betamax', 'delta'); UPDATE "docs" SET "id" = 7 WHERE "id" = 9; |
| update_delete_uses_new_values | wrong-values | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (7, 'beta alpine delta', 'alpha'); UPDATE "docs" SET ... |
| update_insert_uses_old_values | wrong-values | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'delta', 'delta'); UPDATE "docs" SET "title" = 'betamax' WHE... |
| update_delete_mixes_new_body | wrong-values | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (7, 'alphabet', 'alpine'); UPDATE "docs" SET "body" = 'betamax' ... |
| update_delete_omits_values | column-mapping | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (10, 'beta beta', 'alpha gamma'); INSERT OR REPLACE INTO "docs" ... |
| update_delete_column_order_swapped | column-mapping | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (5, NULL, 'beta alphabet alpha') ON CONFLICT("id") DO UPDATE SET... |
| insert_column_order_swapped | column-mapping | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (6, 'beta alpine alpha', 'alphabet'); |
| insert_omits_body | column-mapping | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'alpine betamax', 'beta gamma'); |

## Minimization

The minimizer is Zeller's ddmin over whole operations plus a final greedy single-operation pass. A candidate counts as interesting only if no application statement is blocked by a SQL error and the oracle reports the same finding kind (`integrity` or `query`). Each input sequence is already truncated at its first divergent operation, then minimized.

| Minimized statements | Configs |
|---|---|
| 2 | 9 |
| 3 | 30 |

## Controls: replace-safe trigger pattern

Canonical synchronisation triggers are not safe under `INSERT OR REPLACE` with `recursive_triggers=OFF` (that is the HumemDB #243 hazard), so a canonical trigger set cannot serve as a control for the full generated write space. Each control instead uses the same main table and FTS table with a hardened pattern: a BEFORE INSERT trigger stashes any row that a REPLACE might delete (matching rowid or the secondary UNIQUE column); AFTER INSERT deletes the stashed rows' postings before inserting the new row; AFTER DELETE clears the matching stash row so nothing is deleted twice when recursive triggers are ON. All controls passed every generated sequence under both `recursive_triggers` settings, including REPLACE, UPSERT, rowid changes and NULLs. The pattern is exported with the corpus (`triggertrail export-corpus`).

## FTS5 `integrity-check(rank=1)` semantics verified

Exact syntax used: `INSERT INTO <fts>(<fts>, rank) VALUES('integrity-check', 1)`. Empirically probed on SQLite 3.53.1:

| Probe | Result |
|---|---|
| FTS5 enabled | yes |
| clean index, integrity-check(rank=0) | yes |
| clean index, integrity-check(rank=1) | yes |
| drifted index, integrity-check(rank=0) raises no error | yes |
| drifted index, integrity-check(rank=1) error | database disk image is malformed |
| drifted index, MATCH still returns rowids | [[1]] |

Plain `integrity-check` (rank 0, the default) checks the index's internal structure only and did not notice content-table drift in this probe; `rank=1` is what compares the index with the external content table. The oracle still compares `MATCH` and `snippet()` results with a rebuilt reference index so that user-visible wrong answers are recorded separately from the structural check.

## Prior art and positioning

- **SQLite FTS5 documentation** (https://sqlite.org/fts5.html) documents external-content tables, the special `'delete'`/`'integrity-check'` commands and `rank=1` content comparison.
- **sqlite-fts5-check** (https://github.com/agentscope-ai-java/sqlite-fts5-check, MIT) checks existing databases for drift (missing/dangling/stale rows), audits trigger definitions with regular expressions, and repairs with `'rebuild'`. Its README also describes trigger failure modes such as omitted columns and wrong statement order inside update triggers. Our scan independently rediscovers those classes (`insert_omits_body`, `update_insert_before_delete`) from an empty schema by executing writes rather than auditing SQL text. We did not run a head-to-head benchmark against it.
- **sqlite-utils** (https://sqlite-utils.datasette.io/en/stable/cli-reference.html) can generate synchronisation triggers; TriggerTrail tests an application's existing triggers instead of generating them.
- **SQLite conflict-resolution documentation** (https://www.sqlite.org/lang_conflict.html) explains that REPLACE deletes conflicting rows and fires delete triggers only when recursive triggers are enabled; this is the root cause behind HumemDB #243 (related: HumemDB #238).
- **Discrepancy noted while reading prior art**: the sqlite-fts5-check README (accessed 2026-12-27) states that `INSERT OR REPLACE` with both insert and delete triggers keeps the index in sync. On SQLite 3.46.1 and 3.53.1 with default `recursive_triggers=OFF` we could not reproduce that claim: the delete trigger did not fire and the old text stayed searchable, agreeing with HumemDB #243 (SQLite 3.54.1). With `recursive_triggers=ON` the delete trigger fires and the index stays in sync. This note is about one documented claim on the SQLite versions we tested, not a review of that tool's code.

**Wedge:** existing tools detect drift in a database that already has it and statically audit trigger text. TriggerTrail starts from a clean schema, searches permitted application write histories for the first divergence, minimizes it to a short standalone SQL regression script, and checks paired hardened controls under the same write space before deployment.

## Limitations and what was not done

- **Authored corpus, bounded search.** The 39 defects were written to cover known failure classes; detection on them is not evidence of real-world coverage. A clean config result only means no finding within this budget (seeds 1..12, length 10, both recursive_triggers settings).
- **SQLite version scope.** Numbers were generated on SQLite 3.53.1 (Python 3.12.13). Trigger and REPLACE semantics are long-standing, but `integrity-check(rank=1)` behavior was only verified on the versions run by local tests and CI.
- **Schema scope.** Only external-content FTS5 tables with an INTEGER PRIMARY KEY rowid alias, default tokenizer, single-column secondary UNIQUE keys and nullable writable columns (or declared `nullable_columns`) are supported. Contentless/ordinary FTS5 tables, custom tokenizers/prefix indexes, WITHOUT ROWID tables, composite or tokenized unique keys are rejected as unsupported before scanning and are never counted as findings.
- **Reference tokenizer.** The reference index is built with the default FTS5 tokenizer; custom tokenizers are out of scope, so position/tokenization mismatches from a custom tokenizer are not modeled.
- **Not modeled:** trigger side effects beyond the mapped FTS table, foreign-key cascades, multiple connections, WAL/locking/crash recovery, FTS5 shadow-table tampering, virtual tables, concurrent writers, or triggers whose logic depends on other tables' rows.
- **No real public application schemas were scanned in v0.1.0.** The proposal's success criterion of finding two behavioral defects in public application schemas was not attempted; the dynamic evidence here comes from the authored corpus plus the HumemDB #243 reproduction.
- **No upstream contact.** No maintainer was contacted and no issue or PR was filed; HumemDB #243 is already a public, maintainer-authored report. Our reproduction is labelled as such.
- **Minimizer limits.** Minimization is 1-minimal over operations (committed transactions are flattened to individual statements first; rolled-back transactions stay atomic), not a globally minimal statement proof, and a minimized sequence is guaranteed only to reproduce the same finding kind, not necessarily the identical error text or query diff.

## Reproducing

```sh
uv sync --extra dev
uv run pytest                      # offline unit tests + live SQLite tests
uv run pytest -m 'not live'        # offline unit tests only
uv run pytest -m live              # real SQLite FTS5 triggers and scan
uv run python experiments/run_scan.py --check   # regenerate/verify checked-in reports
for f in reports/repros/*.sql; do uv run triggertrail reproduce --repro "$f"; done
```

Each `reports/repros/<config>.sql` file contains the full schema, the minimized write sequence (with an explicit initial `PRAGMA recursive_triggers`), and a final `integrity-check(rank=1)` statement that raises an FTS5 integrity error on the vulnerable index (observed across the corpus: `database disk image is malformed` and `fts5: checksum mismatch for table ...`).
