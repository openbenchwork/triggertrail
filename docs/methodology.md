# TriggerTrail methodology

This document describes exactly what v0.1.0 does, how the corpus and reports were produced, and which questions the experiment does **not** answer.

## 1. Scope and inputs

TriggerTrail accepts:

1. **Schema SQL** containing a main table, an external-content FTS5 virtual table (`content='<main_table>'`, `content_rowid='<rowid_column>'`) and the triggers the application uses to keep the FTS index synchronized.
2. **A small JSON configuration** (`Config` in `src/triggertrail/config.py`): `main_table`, `fts_table`, `rowid_column`, `writable_columns`, `tokenized_columns`, optional `unique_keys`, `queries`, `nullable_columns`, plus bookkeeping fields (`id`, `title`, `description`, `attribution`, `role`).

`validate_config` executes the schema in an in-memory SQLite database and checks the metadata against it before any sequence runs. The following shapes are rejected as `UnsupportedConfigError` and are never turned into findings:

- contentless (`content=''`) or ordinary FTS5 tables, `content` pointing at another table, `content_rowid` not matching `rowid_column`;
- custom `tokenize=` or `prefix=` FTS5 options (the reference index uses the default tokenizer);
- `WITHOUT ROWID` main tables, non-`INTEGER PRIMARY KEY` rowid aliases, composite primary keys;
- composite unique keys and unique keys on tokenized columns;
- `NOT NULL` tokenized columns unless the config sets `nullable_columns` to exclude them.

`ConfigError` is raised for inconsistent metadata (missing table, FTS columns not matching `tokenized_columns`, unique key not backed by a SQLite UNIQUE constraint or index, non-tokenized writable column without a unique key). Both error types abort scanning; neither produces a `detected` result.

## 2. Write-sequence generation

`SequenceGenerator` (`src/triggertrail/generator.py`) maintains a Python model of the main table (rowid -> column values) and emits only statements that are valid for that table. Seeds are derived as `int.from_bytes(sha256(f"{config_id}:{seed}:{rt}")[:8], "big")`, so generation is deterministic across processes and independent of `PYTHONHASHSEED`.

Each sequence begins with an explicit `PRAGMA recursive_triggers = ON|OFF` operation. With probability 0.18 a second pragma flips the setting at a random point between data operations. The remaining `length` operations are drawn with fixed weights:

| Operation | Weight | Details |
|---|---|---|
| plain `INSERT` | 22 | free rowid from 1..12 (or a random larger value when full); unique columns get free values from `k1..k6` |
| `UPDATE` | 18 | random row, random non-empty subset of tokenized columns, new values (NULL with probability 0.14 per column) |
| rowid `UPDATE` | 8 | `UPDATE t SET <rowid> = new WHERE <rowid> = old` to a free rowid |
| `DELETE` | 10 | by rowid |
| `INSERT OR REPLACE` | 14 | 65% an existing rowid when rows exist; each unique column is taken from a live row with probability 0.5 to provoke conflicts |
| `INSERT ... ON CONFLICT(...) DO UPDATE` | 12 | target is the rowid or a secondary unique column; updates tokenized columns from `excluded` |
| rollback transaction | 8 | `BEGIN; <2-3 valid mutating statements>; ROLLBACK;`, simulated on a copy of the state |
| commit transaction | 8 | `BEGIN; <2-3 valid mutating statements>; COMMIT;` |

Ops that need existing rows fall back to `INSERT` on an empty state. When no rows are available, upserts/updates/deletes are never emitted.

Values for tokenized columns are 1-3 tokens sampled **with replacement** from `alpha, alpine, alphabet, beta, betamax, gamma, delta` (so `alpha alpha` and `alpha alpine` occur), or SQL NULL. The vocabulary deliberately includes prefix-overlapping families (`alpha`/`alpine`/`alphabet`, `beta`/`betamax`). Non-tokenized writable columns (secondary unique keys such as `slug`) receive short key values (`k1`..`k6`, then random `k<n>` values if exhausted).

## 3. Oracle: detecting divergence

`run_sequence` (`src/triggertrail/oracle.py`) opens a fresh in-memory SQLite database, executes the schema, then executes operations one by one with `isolation_level=None` (explicit transaction control):

- `sql` / `pragma` ops execute one statement; `txn` ops execute `BEGIN`, the statements, then `COMMIT` or `ROLLBACK` (on error, `ROLLBACK`).
- Any SQL error raised by an application statement or trigger is returned as `blocked_error` with its op index. The run stops; it is **not** a detection.
- After every committed statement/transaction and after every rollback, `check_state` runs.

### 3.1 FTS5 `integrity-check` with `rank=1`

The exact statement is:

```sql
INSERT INTO "<fts_table>" ("<fts_table>", rank) VALUES ('integrity-check', 1);
```

This syntax was verified empirically on SQLite 3.53.1 (and 3.46.1) using `probe_integrity_check_semantics`, which builds a tiny external-content table, then deletes a row without its delete trigger. Results on 3.53.1:

- clean index: `rank=0` ok, `rank=1` ok;
- drifted index: `rank=0` (the default when the rank argument is omitted) returns **no error**; `rank=1` raises `database disk image is malformed`; `MATCH 'apple'` still returns rowid 1.

In the corpus, `integrity-check(rank=1)` raised either `database disk image is malformed` or `fts5: checksum mismatch for table "<fts_table>"`. The oracle treats any exception from the statement as an integrity finding and records its message.

### 3.2 Reference index comparison

`ReferenceIndex` keeps a separate in-memory FTS5 table `ref` (not external-content) with the same tokenized columns. Before each comparison it deletes all rows and re-inserts `(rowid, tokenized columns...)` from the current main table, ordered by rowid. This is the "freshly rebuilt reference FTS index".

Probe queries default to the seven vocabulary tokens plus `alp*`, `bet*`, `"alpha beta"` and `"alpha alpha"` (or `config.queries`). For each query the oracle compares:

- `SELECT rowid FROM <fts> WHERE <fts> MATCH ? ORDER BY rowid` against the reference;
- for each tokenized column index `i`: `SELECT rowid, snippet(<fts>, i, '[', ']', '...', 8) ... ORDER BY rowid` against the reference.

Any exception from a query on the application index is recorded as `{"error": message}` for that side, which compares unequal to the reference's list. Dangling postings whose content row is gone therefore show up both as a query error (`database disk image is malformed` or `fts5: missing row ...`) and as an integrity-check failure.

A finding needs either the integrity-check error or at least one query difference. `Finding.kind` is `"integrity"` when the rank=1 check raised (even if queries also differ) and `"query"` when only query results differ.

## 4. Classification

`classify_finding` (`src/triggertrail/classify.py`) maps a finding to:

- class: `integrity-check-failed` or `query-mismatch-without-integrity-error`;
- `search_impact`: `query-error` (a MATCH or snippet call raised), `stale-or-missing-results` (rowid lists differ), `snippet-mismatch` (rowids agree, snippets differ), or `structural-only` (rank=1 failed but all probe queries agreed);
- counters: total/row/snippet/query-error diffs, dangling-row (`fts5: missing row`) errors, `visible_wrong_answers` (`query-error` or `stale-or-missing-results`).

## 5. Minimization and standalone repro

For each config, the scan runs `seeds` x 2 sequences (seeds `1..seeds`, `rt in {0,1}`), stopping each sequence at its first finding. When several sequences flag, the representative is chosen by: (1) a finding with a visible wrong answer preferred over structural-only, (2) fewer statements up to and including the divergent operation, (3) fewer operations, (4) lower seed, (5) lower `rt`. This preference produced, for example, a HumemDB #243 repro where an old token is actually still returned by `MATCH`.

The chosen prefix is minimized with Zeller's ddmin over whole `Op` objects plus a final greedy single-operation removal pass:

1. Committed transactions are first flattened to individual `sql` ops (a committed `BEGIN...COMMIT` block is equivalent to its statements). Rolled-back transactions remain atomic because their statements must stay wrapped in `BEGIN...ROLLBACK`.
2. A candidate is *interesting* iff executing it raises no `blocked_error` and the oracle reports a finding of the same `kind` (`integrity` or `query`) as the original. The finding may occur at a different step, with a different error message or query diff.
3. Result size is 1-minimal: removing any single remaining op makes the predicate false.

The standalone repro (`render_repro` in `sqlgen.py`) contains:

- a header with config id/title, role, category, attribution, write-sequence statement count, first divergence SQL, integrity error, and the first four query diffs;
- the full schema DDL;
- the minimized write sequence. If the sequence does not start with a `PRAGMA recursive_triggers` op, `PRAGMA recursive_triggers = OFF;` is prepended explicitly so the script is self-contained and independent of connection defaults;
- a final `INSERT INTO "<fts>" ("<fts>", rank) VALUES ('integrity-check', 1);`.

Statement counts reported for minimization include the explicit initial pragma, each non-transaction statement, and `BEGIN`/`COMMIT`/`ROLLBACK` for surviving transactions. Schema DDL statements and the final verification statement are not counted toward the 10-statement budget. `repro_statement_count` adds the explicit initial pragma when missing; the minimizer's greedy pass may drop an `OFF` pragma (because default is OFF), and the renderer re-adds it, so counts can stay the same between candidate and rendered script (e.g. 2 ops -> 3 statements including pragma).

`reproduce --repro FILE` splits the script with `sqlite3.complete_statement` (so semicolons inside trigger bodies are respected), executes every setup statement, and expects the final verification statement to raise an FTS5 error. Exit code 0 means reproduced, 1 means all statements succeeded, 2 means an earlier script error.

## 6. Built-in corpus

`src/triggertrail/corpus.py` constructs 39 defective configs and their 39 controls from five schema families:

| Family | Main table | FTS table | Rowid alias | FTS columns | Extra |
|---|---|---|---|---|---|
| `single` | `doc` | `doc_fts` | `id` | `body` | — |
| `two` | `docs` | `docs_fts` | `id` | `title`, `body` | — |
| `three` | `articles` | `articles_fts` | `id` | `headline`, `summary`, `body` | — |
| `slug` | `docs` | `docs_fts` | `id` | `title`, `body` | `slug TEXT UNIQUE` |
| `renamed` | `notes` | `notes_fts` | `note_id` | `title`, `body` | — |

Defects were authored by hand as specific trigger bugs in ten categories: `missing-trigger` (4), `missing-operation` (1), `wrong-values` (3), `column-mapping` (12), `duplicate-operation` (1), `operation-order` (1), `event-or-guard` (5), `null-handling` (4), `wrong-rowid` (5), `conflict-resolution` (3). Six defects use `NULL`-dependent guards/paths (`update_guard_neq_null`, `insert_trigger_when_body_not_null`, `delete_trigger_when_old_title_not_null`, `notes_update_guard_neq_null` and NULL inserts in general) and several only manifest on rowid-changing `UPDATE`s; the generator includes both.

### 6.1 Documented replacement pattern (HumemDB #243)

`humemdb_243_replacement_pattern` uses the canonical trigger pattern on the `single` family. Attribution in the config: *HumemDB issue #243 (https://github.com/humemai/humemdb/issues/243): INSERT OR REPLACE left the old text searchable when recursive_triggers was off. Trigger SQL here was written independently for TriggerTrail.* No HumemDB code was copied; the trigger SQL follows the widely used FTS5 external-content pattern and was written for this repository.

Mechanism: `INSERT OR REPLACE` deleting a conflicting row fires DELETE triggers only when `recursive_triggers` is ON. With the default OFF, the delete trigger does not fire; the AFTER INSERT trigger adds new postings and leaves old postings in place. The same mechanism produces the `insert_or_replace_fts_in_insert_trigger` and `replace_unique_conflict_canonical` variants (the latter conflicting on a secondary `UNIQUE` column and leaving a ghost row).

### 6.2 Controls

Each defect has a `control__<defect_id>` config with the same main table and FTS table and a hardened trigger set (`hardened_triggers`):

- a stash table (`<main>_fts_stash`) keyed by the rowid alias, holding the tokenized columns;
- `BEFORE INSERT`: clear the stash, then copy any current row that a REPLACE could delete (`rowid = new.rowid` or a secondary unique column matching `new.<col>`);
- `AFTER INSERT`: issue a `'delete'` command driven by `SELECT ... FROM stash`, clear the stash, then insert `new`;
- `AFTER DELETE`: canonical `'delete'` command plus `DELETE FROM stash WHERE <rowid> = old.<rowid>`;
- `AFTER UPDATE`: canonical delete-old then insert-new.

Under `recursive_triggers=ON` the REPLACE delete fires `AFTER DELETE` (which removes postings and the stash row) and `AFTER INSERT` then deletes nothing from the stash. Under `OFF`, the stash row survives until `AFTER INSERT` deletes its postings. Both paths keep the index in sync. Controls are expected to be clean under every generated sequence, including `INSERT OR REPLACE` under both pragma settings.

### 6.3 Why these controls are legitimate

A control cannot be the naive canonical trigger set, because that set is itself vulnerable to the documented REPLACE hazard under `recursive_triggers=OFF`; scanning it with the same generator would (correctly) flag it. The control therefore represents a *corrected* implementation with identical table/query semantics, and the scanner validates it over the same write space. All 39 controls were clean across 936 sequences in the v0.1.0 snapshot.

### 6.4 Prior-art discrepancy check

While collecting prior art, the README of `sqlite-fts5-check` (accessed 2026-12-27) was found to state that `INSERT OR REPLACE` with both insert and delete triggers keeps the index in sync. We tested a canonical single-column external-content setup on SQLite 3.46.1 and 3.53.1 with `recursive_triggers=OFF` and observed the opposite (the delete trigger did not fire, old text stayed searchable), consistent with HumemDB #243 on SQLite 3.54.1; with `recursive_triggers=ON` the delete trigger fired and the index stayed in sync. This is recorded as a version-specific observation about one claim, not a code review of that tool. Its README also documents omitted-column and update-statement-order failure modes, which our dynamic scan rediscovers from an empty schema (`insert_omits_body`, `update_insert_before_delete`).

## 7. Scan protocol, determinism and reports

The checked-in reports are produced by:

```sh
uv run python experiments/run_scan.py
```

with fixed parameters: seeds `1..12` per `recursive_triggers` setting, sequence length 10 data operations, minimize budget 10 statements. The v0.1.0 snapshot (Python 3.12.13, SQLite 3.53.1) recorded 78 configs, 1,872 sequences, 15,402 operations executed, 13,339 post-commit checks, 39/39 defects detected, 39/39 controls clean, 39/39 minimized findings reproduced within budget (9 configs at 2 statements, 30 at 3). 79 sequences ended early due to SQL errors raised by damaged indexes in defective configs; they are reported as `blocked_sequences` and are not counted as detections. Detection counts every config that produced at least one integrity/query finding in a cleanly committed sequence.

`experiments/run_scan.py --check` reruns the scan, normalizes environment-dependent fields (`meta.environment`, `meta.integrity_check_probe`, `summary.environment`), and compares `scan.json`, `scan.csv` and every `repros/*.sql` byte-for-byte; Markdown files are compared byte-for-byte only when the Python/SQLite environment matches the committed report.

Reports contain no timestamps. Ordering is deterministic: configs in `defect_configs() + control_configs()` order; seeds ascending, `rt` 0 then 1; flagged examples in scan order; diffs in query/column order.

## 8. Threats to validity and limitations

- **Authored corpus.** Defects were designed to exercise classes the author already knew (including classes described in SQLite docs and sqlite-fts5-check's README). Detection rates on this corpus do not estimate real-world coverage or prevalence. Controls are simplified single-table schemas; real applications have foreign keys, multiple FTS tables, application-side writes that bypass triggers, etc.
- **Bounded search.** 12 seeds x 2 pragma settings x 10 operations is a small sample of write histories. A clean result is evidence, not proof. The generator's distribution (weights, 0.14 NULL rate, vocabulary of 7 tokens) determines which bugs are reachable within the budget.
- **Oracle dependence on SQLite's rank=1 check.** Findings are triggered primarily by SQLite's own `integrity-check(rank=1)`; TriggerTrail adds sequence search and minimization, not a new invariant checker. Query/snippet comparison against the adapted reference exists to record visible symptoms and would also catch query-only drift, but produced no standalone findings in the snapshot.
- **Schema/tokenizer scope** as listed in §1. Custom tokenizers, prefix indexes, contentless tables, composite unique keys and non-integer rowids are rejected, not tested.
- **Minimization is 1-minimal over ops**, not a globally shortest statement proof; rolled-back transactions stay atomic. A minimized sequence preserves the finding kind, not necessarily the exact message or query diff. A candidate where an earlier statement errors is rejected, even if the error might be a legitimate "loud" defect.
- **SQLite version differences.** The snapshot was generated on SQLite 3.53.1. CI runs the tests on a different bundled SQLite (whatever `setup-uv` Python provides on `ubuntu-latest`); `integrity-check` error strings and trigger behavior could differ on older releases. The live tests assert only observed error classes (`database disk image is malformed` or `fts5: checksum mismatch`).
- **No real-schema scan** was performed, and no head-to-head comparison with `sqlite-fts5-check` or `sqlite-utils` was run. The wedge claim (pre-deployment discovery + minimization) is an argument, not a measured benchmark.
- **No upstream contact.** HumemDB #243 is reproduced from its public description; our trigger SQL is independent. Nothing was filed upstream.

## 9. Test strategy

- **Offline** (`pytest -m "not live"`, 44 tests): token vocabulary/queries, config parsing/round-trips/errors, generator determinism/operation coverage/SQL shape, ddmin on synthetic predicates, transaction flattening and pragma accounting, `split_sql`, finding classification on synthetic findings, report rendering/CSV/JSON, CLI argument validation and corpus export.
- **Live** (`pytest -m live`, 154 tests): FTS5 and rank=1 semantics probes, real trigger execution and blocked-error handling, transaction rollback/commit, schema-validation rejection tests, a session-scoped full corpus scan (39 per-defect detection tests, 39 per-control clean tests), per-defect standalone repro execution tests that check every setup statement succeeds and the final verification statement raises an FTS5 error, and CLI round-trips. CI runs both jobs.
