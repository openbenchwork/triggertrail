# TriggerTrail scan report

- Tool: triggertrail 0.1.0
- Environment: Python 3.12.13, SQLite 3.53.1
- Budget per config: seeds 1..12 x recursive_triggers in {0,1} = 24 sequences, 10 data operations each, minimize budget 10 statements
- Totals: 1872 sequences, 15402 operations executed, 13339 post-commit checks

## Headline

| Metric | Value |
|---|---|
| Defective configs detected | 39/39 |
| Controls clean | 39/39 |
| Defects minimized within budget | 39/39 |
| Minimized statements (min / median / max) | 2 / 3 / 3 |
| Flagged sequences (defects / controls) | 731 / 0 |
| Sequences blocked by SQL errors | 79 |
| Finding kinds | {"integrity": 39} |
| Search impacts | {"query-error": 14, "snippet-mismatch": 1, "stale-or-missing-results": 23, "structural-only": 1} |

## Failure taxonomy

| Category | Defects | Detected | Config ids |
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

## Defective configurations

| Config | Category | Detected | Finding | Impact | Flagged seqs | Min stmts | Seed/rt |
|---|---|---|---|---|---|---|---|
| missing_delete_trigger | missing-trigger | yes | integrity | query-error | 23 | 3 | 1/0 |
| missing_update_trigger | missing-trigger | yes | integrity | stale-or-missing-results | 22 | 3 | 4/0 |
| missing_insert_trigger | missing-trigger | yes | integrity | stale-or-missing-results | 18 | 2 | 1/0 |
| notes_missing_delete_trigger | missing-trigger | yes | integrity | stale-or-missing-results | 24 | 3 | 1/1 |
| update_never_deletes_old | missing-operation | yes | integrity | query-error | 24 | 3 | 6/1 |
| update_delete_uses_new_values | wrong-values | yes | integrity | stale-or-missing-results | 11 | 3 | 6/0 |
| update_insert_uses_old_values | wrong-values | yes | integrity | stale-or-missing-results | 24 | 3 | 1/1 |
| update_delete_mixes_new_body | wrong-values | yes | integrity | stale-or-missing-results | 15 | 3 | 1/0 |
| update_delete_omits_values | column-mapping | yes | integrity | stale-or-missing-results | 24 | 3 | 1/0 |
| update_delete_column_order_swapped | column-mapping | yes | integrity | stale-or-missing-results | 12 | 3 | 10/0 |
| insert_column_order_swapped | column-mapping | yes | integrity | snippet-mismatch | 21 | 2 | 1/1 |
| insert_omits_body | column-mapping | yes | integrity | stale-or-missing-results | 23 | 2 | 1/0 |
| insert_omits_title | column-mapping | yes | integrity | stale-or-missing-results | 19 | 2 | 1/1 |
| update_insert_omits_body | column-mapping | yes | integrity | stale-or-missing-results | 20 | 3 | 1/0 |
| delete_column_order_swapped | column-mapping | yes | integrity | stale-or-missing-results | 16 | 3 | 3/0 |
| delete_omits_values | column-mapping | yes | integrity | query-error | 23 | 3 | 2/0 |
| delete_omits_body_value | column-mapping | yes | integrity | stale-or-missing-results | 20 | 3 | 6/1 |
| articles_insert_omits_summary | column-mapping | yes | integrity | stale-or-missing-results | 19 | 2 | 2/1 |
| articles_update_swaps_summary_body | column-mapping | yes | integrity | stale-or-missing-results | 10 | 3 | 1/0 |
| insert_duplicates_row | duplicate-operation | yes | integrity | structural-only | 24 | 2 | 1/0 |
| update_insert_before_delete | operation-order | yes | integrity | query-error | 24 | 3 | 2/1 |
| update_trigger_of_title_only | event-or-guard | yes | integrity | query-error | 20 | 3 | 9/0 |
| update_trigger_of_body_only | event-or-guard | yes | integrity | query-error | 21 | 3 | 1/1 |
| update_trigger_omits_rowid_column | event-or-guard | yes | integrity | query-error | 20 | 3 | 2/1 |
| update_guard_old_id_equals_new_id | event-or-guard | yes | integrity | stale-or-missing-results | 18 | 3 | 5/0 |
| update_when_title_only | event-or-guard | yes | integrity | stale-or-missing-results | 22 | 3 | 5/1 |
| update_guard_neq_null | null-handling | yes | integrity | query-error | 19 | 3 | 10/1 |
| insert_trigger_when_body_not_null | null-handling | yes | integrity | stale-or-missing-results | 15 | 2 | 7/1 |
| delete_trigger_when_old_title_not_null | null-handling | yes | integrity | stale-or-missing-results | 10 | 3 | 4/0 |
| notes_update_guard_neq_null | null-handling | yes | integrity | stale-or-missing-results | 18 | 3 | 3/1 |
| insert_omits_rowid_column | wrong-rowid | yes | integrity | query-error | 24 | 2 | 1/0 |
| update_insert_omits_rowid_column | wrong-rowid | yes | integrity | query-error | 24 | 3 | 1/1 |
| update_insert_uses_old_rowid | wrong-rowid | yes | integrity | query-error | 18 | 3 | 2/1 |
| update_delete_uses_new_rowid | wrong-rowid | yes | integrity | query-error | 22 | 3 | 2/0 |
| delete_wrong_rowid | wrong-rowid | yes | integrity | query-error | 22 | 3 | 2/1 |
| humemdb_243_replacement_pattern | conflict-resolution | yes | integrity | stale-or-missing-results | 3 | 3 | 3/0 |
| insert_or_replace_fts_in_insert_trigger | conflict-resolution | yes | integrity | query-error | 9 | 3 | 1/0 |
| replace_unique_conflict_canonical | conflict-resolution | yes | integrity | stale-or-missing-results | 10 | 3 | 12/0 |
| notes_insert_omits_body | column-mapping | yes | integrity | stale-or-missing-results | 20 | 2 | 1/0 |

## Controls

| Control | Mirrors | Clean | Flagged seqs | Ops checked | Checks |
|---|---|---|---|---|---|
| control__missing_delete_trigger | missing_delete_trigger | yes | 0 | 265 | 240 |
| control__missing_update_trigger | missing_update_trigger | yes | 0 | 265 | 240 |
| control__missing_insert_trigger | missing_insert_trigger | yes | 0 | 268 | 240 |
| control__notes_missing_delete_trigger | notes_missing_delete_trigger | yes | 0 | 269 | 240 |
| control__update_never_deletes_old | update_never_deletes_old | yes | 0 | 268 | 240 |
| control__update_delete_uses_new_values | update_delete_uses_new_values | yes | 0 | 268 | 240 |
| control__update_insert_uses_old_values | update_insert_uses_old_values | yes | 0 | 266 | 240 |
| control__update_delete_mixes_new_body | update_delete_mixes_new_body | yes | 0 | 269 | 240 |
| control__update_delete_omits_values | update_delete_omits_values | yes | 0 | 266 | 240 |
| control__update_delete_column_order_swapped | update_delete_column_order_swapped | yes | 0 | 266 | 240 |
| control__insert_column_order_swapped | insert_column_order_swapped | yes | 0 | 265 | 240 |
| control__insert_omits_body | insert_omits_body | yes | 0 | 266 | 240 |
| control__insert_omits_title | insert_omits_title | yes | 0 | 269 | 240 |
| control__update_insert_omits_body | update_insert_omits_body | yes | 0 | 269 | 240 |
| control__delete_column_order_swapped | delete_column_order_swapped | yes | 0 | 268 | 240 |
| control__delete_omits_values | delete_omits_values | yes | 0 | 269 | 240 |
| control__delete_omits_body_value | delete_omits_body_value | yes | 0 | 267 | 240 |
| control__articles_insert_omits_summary | articles_insert_omits_summary | yes | 0 | 268 | 240 |
| control__articles_update_swaps_summary_body | articles_update_swaps_summary_body | yes | 0 | 268 | 240 |
| control__insert_duplicates_row | insert_duplicates_row | yes | 0 | 265 | 240 |
| control__update_insert_before_delete | update_insert_before_delete | yes | 0 | 270 | 240 |
| control__update_trigger_of_title_only | update_trigger_of_title_only | yes | 0 | 266 | 240 |
| control__update_trigger_of_body_only | update_trigger_of_body_only | yes | 0 | 268 | 240 |
| control__update_trigger_omits_rowid_column | update_trigger_omits_rowid_column | yes | 0 | 265 | 240 |
| control__update_guard_old_id_equals_new_id | update_guard_old_id_equals_new_id | yes | 0 | 268 | 240 |
| control__update_when_title_only | update_when_title_only | yes | 0 | 270 | 240 |
| control__update_guard_neq_null | update_guard_neq_null | yes | 0 | 268 | 240 |
| control__insert_trigger_when_body_not_null | insert_trigger_when_body_not_null | yes | 0 | 270 | 240 |
| control__delete_trigger_when_old_title_not_null | delete_trigger_when_old_title_not_null | yes | 0 | 267 | 240 |
| control__notes_update_guard_neq_null | notes_update_guard_neq_null | yes | 0 | 270 | 240 |
| control__insert_omits_rowid_column | insert_omits_rowid_column | yes | 0 | 270 | 240 |
| control__update_insert_omits_rowid_column | update_insert_omits_rowid_column | yes | 0 | 268 | 240 |
| control__update_insert_uses_old_rowid | update_insert_uses_old_rowid | yes | 0 | 270 | 240 |
| control__update_delete_uses_new_rowid | update_delete_uses_new_rowid | yes | 0 | 265 | 240 |
| control__delete_wrong_rowid | delete_wrong_rowid | yes | 0 | 267 | 240 |
| control__humemdb_243_replacement_pattern | humemdb_243_replacement_pattern | yes | 0 | 265 | 240 |
| control__insert_or_replace_fts_in_insert_trigger | insert_or_replace_fts_in_insert_trigger | yes | 0 | 265 | 240 |
| control__replace_unique_conflict_canonical | replace_unique_conflict_canonical | yes | 0 | 266 | 240 |
| control__notes_insert_omits_body | notes_insert_omits_body | yes | 0 | 270 | 240 |

## Minimized reproductions

Standalone SQL files live in `repros/`; each ends with `INSERT INTO <fts>(<fts>, rank) VALUES('integrity-check', 1)`.

| Config | Statements before minimization | Minimized statements | Minimized sequence |
|---|---|---|---|
| missing_delete_trigger | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'alpine', 'alpha'); DELETE FROM "docs" WHERE "id" = 9; |
| missing_update_trigger | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (7, 'beta', NULL); INSERT INTO "docs" ("id", "title", "body") VALUES (7, N... |
| missing_insert_trigger | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (4, 'alpha alphabet', 'delta alphabet'); |
| notes_missing_delete_trigger | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "notes" ("note_id", "title", "body") VALUES (11, 'alpine', 'betamax'); INSERT OR REPLACE INTO "notes" ("note_id"... |
| update_never_deletes_old | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'betamax', 'delta'); UPDATE "docs" SET "id" = 7 WHERE "id" = 9; |
| update_delete_uses_new_values | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (7, 'beta alpine delta', 'alpha'); UPDATE "docs" SET "title" = ... |
| update_insert_uses_old_values | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'delta', 'delta'); UPDATE "docs" SET "title" = 'betamax' WHERE "id" = 9; |
| update_delete_mixes_new_body | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (7, 'alphabet', 'alpine'); UPDATE "docs" SET "body" = 'betamax' WHERE "id"... |
| update_delete_omits_values | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (10, 'beta beta', 'alpha gamma'); INSERT OR REPLACE INTO "docs" ("id", "ti... |
| update_delete_column_order_swapped | 4 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (5, NULL, 'beta alphabet alpha') ON CONFLICT("id") DO UPDATE SET "title" =... |
| insert_column_order_swapped | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (6, 'beta alpine alpha', 'alphabet'); |
| insert_omits_body | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'alpine betamax', 'beta gamma'); |
| insert_omits_title | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (3, 'alpha delta alphabet', 'alphabet alpine'); |
| update_insert_omits_body | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (2, 'beta alphabet alpine', 'alpha delta'); UPDATE "docs" SET "id" = 9 WHE... |
| delete_column_order_swapped | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (11, 'alpha alphabet', 'alphabet'); INSERT OR REPLACE INTO "doc... |
| delete_omits_values | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (10, 'alpha', 'betamax beta'); DELETE FROM "docs" WHERE "id" = 10; |
| delete_omits_body_value | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (5, 'gamma gamma alpha', 'beta'); INSERT OR REPLACE INTO "docs"... |
| articles_insert_omits_summary | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "articles" ("id", "headline", "summary", "body") VALUES (10, 'gamma alpine', 'alpine alpha', 'alphabet'); |
| articles_update_swaps_summary_body | 4 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "articles" ("id", "headline", "summary", "body") VALUES (8, 'delta alphabet', 'beta', NULL); INSERT OR REPLACE I... |
| insert_duplicates_row | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (11, 'beta', 'gamma'); |
| update_insert_before_delete | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (10, 'delta beta gamma', 'betamax'); UPDATE "docs" SET "body" = 'delta', "... |
| update_trigger_of_title_only | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (10, 'gamma alphabet', 'gamma beta alpine'); UPDATE "docs" SET ... |
| update_trigger_of_body_only | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (6, 'alphabet alphabet', NULL); UPDATE "docs" SET "id" = 4 WHER... |
| update_trigger_omits_rowid_column | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (2, 'alpha', NULL); UPDATE "docs" SET "id" = 11 WHERE "id" = 2; |
| update_guard_old_id_equals_new_id | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (6, 'beta', 'beta'); INSERT OR REPLACE INTO "docs" ("id", "title", "body")... |
| update_when_title_only | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (11, 'beta', 'gamma'); UPDATE "docs" SET "body" = 'beta' WHERE "id" = 11; |
| update_guard_neq_null | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (10, NULL, 'delta delta delta'); UPDATE "docs" SET "id" = 9 WHE... |
| insert_trigger_when_body_not_null | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (5, 'alpha', NULL); |
| delete_trigger_when_old_title_not_null | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (5, NULL, 'beta beta'); INSERT OR REPLACE INTO "docs" ("id", "t... |
| notes_update_guard_neq_null | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "notes" ("note_id", "title", "body") VALUES (5, NULL, 'alphabet'); UPDATE "notes" SET "title" = 'alpha' WHERE "n... |
| insert_omits_rowid_column | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'delta delta', NULL); |
| update_insert_omits_rowid_column | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (3, 'delta beta gamma', 'betamax alphabet'); UPDATE "docs" SET "title" = '... |
| update_insert_uses_old_rowid | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (4, 'gamma beta', 'gamma'); UPDATE "docs" SET "id" = 10 WHERE "id" = 4; |
| update_delete_uses_new_rowid | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'betamax', 'alphabet gamma'); UPDATE "docs" SET "id" = 2 WHERE "id" = 9; |
| delete_wrong_rowid | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'alpha alpha delta', 'betamax alpha beta'); INSERT OR REPLACE INTO "d... |
| humemdb_243_replacement_pattern | 7 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "doc" ("id", "body") VALUES (11, 'alpine beta betamax'); INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (11,... |
| insert_or_replace_fts_in_insert_trigger | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "doc" ("id", "body") VALUES (5, 'alphabet alpha gamma'); INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (5, ... |
| replace_unique_conflict_canonical | 3 | 3 | PRAGMA recursive_triggers = OFF; INSERT INTO "docs" ("id", "slug", "title", "body") VALUES (3, 'k1', 'alpine alpine', 'gamma'); INSERT OR REPLACE INTO "docs"... |
| notes_insert_omits_body | 2 | 2 | PRAGMA recursive_triggers = OFF; INSERT OR REPLACE INTO "notes" ("note_id", "title", "body") VALUES (7, NULL, 'alpha'); |
