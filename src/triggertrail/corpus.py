"""Built-in fixture corpus: deliberately defective trigger sets and controls.

Every defect is paired 1:1 with a control that has the same main table and FTS
table but uses a replace-safe "stash" trigger pattern (see
``hardened_triggers``). Controls are expected to stay clean under every
generated sequence, including ``INSERT OR REPLACE`` with
``recursive_triggers=OFF``.

The HumemDB #243 pattern is implemented independently from the public issue
description (attribution in the config); no HumemDB source code is copied.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Config
from .model import terminate


@dataclass(frozen=True)
class Family:
    key: str
    main_table: str
    fts_table: str
    rowid_column: str
    tokenized_columns: tuple[str, ...]
    unique_column: str | None = None

    @property
    def writable_columns(self) -> tuple[str, ...]:
        if self.unique_column:
            return (self.unique_column, *self.tokenized_columns)
        return self.tokenized_columns

    @property
    def unique_keys(self) -> tuple[tuple[str, ...], ...]:
        if self.unique_column:
            return ((self.unique_column,),)
        return ()


FAMILIES: dict[str, Family] = {
    "single": Family("single", "doc", "doc_fts", "id", ("body",)),
    "two": Family("two", "docs", "docs_fts", "id", ("title", "body")),
    "three": Family("three", "articles", "articles_fts", "id", ("headline", "summary", "body")),
    "slug": Family("slug", "docs", "docs_fts", "id", ("title", "body"), unique_column="slug"),
    "renamed": Family("renamed", "notes", "notes_fts", "note_id", ("title", "body")),
}

HUMEMDB_243_ATTRIBUTION = (
    "HumemDB issue #243 (https://github.com/humemai/humemdb/issues/243): INSERT OR REPLACE left the old text "
    "searchable when recursive_triggers was off. Trigger SQL here was written independently for TriggerTrail."
)


def base_ddl(f: Family) -> str:
    columns = []
    if f.unique_column:
        columns.append(f"{f.unique_column} TEXT UNIQUE")
    columns.extend(f"{c} TEXT" for c in f.tokenized_columns)
    main = (
        f"CREATE TABLE {f.main_table} (\n"
        f"  {f.rowid_column} INTEGER PRIMARY KEY,\n  " + ",\n  ".join(columns) + "\n);"
    )
    fts = (
        f"CREATE VIRTUAL TABLE {f.fts_table} USING fts5("
        f"{', '.join(f.tokenized_columns)}, content='{f.main_table}', content_rowid='{f.rowid_column}');"
    )
    return main + "\n" + fts


def trig(
    f: Family,
    suffix: str,
    event: str,
    stmts: list[str],
    *,
    when: str = "",
    of: tuple[str, ...] = (),
    timing: str = "AFTER",
) -> str:
    head = f"CREATE TRIGGER {f.main_table}_{suffix} {timing} {event}"
    if of:
        head += " OF " + ", ".join(of)
    head += f" ON {f.main_table}"
    if when:
        head += f" WHEN {when}"
    body = "\n  ".join(terminate(s) for s in stmts)
    return f"{head} BEGIN\n  {body}\nEND;"


def insert_values(
    f: Family,
    rowid_expr: str | None,
    value_exprs: list[str],
    *,
    columns: list[str] | None = None,
    conflict: str = "",
) -> str:
    cols = list(f.tokenized_columns if columns is None else columns)
    col_parts = ([] if rowid_expr is None else ["rowid"]) + cols
    val_parts = ([] if rowid_expr is None else [rowid_expr]) + list(value_exprs)
    return f"INSERT {conflict}INTO {f.fts_table} ({', '.join(col_parts)}) VALUES ({', '.join(val_parts)})"


def insert_new(f: Family, *, conflict: str = "") -> str:
    return insert_values(f, f"new.{f.rowid_column}", [f"new.{c}" for c in f.tokenized_columns], conflict=conflict)


def insert_old(f: Family) -> str:
    return insert_values(f, f"old.{f.rowid_column}", [f"old.{c}" for c in f.tokenized_columns])


def delete_cmd(
    f: Family,
    rowid_expr: str,
    value_exprs: list[str] | None,
    *,
    columns: list[str] | None = None,
) -> str:
    if value_exprs is None:
        return f"INSERT INTO {f.fts_table} ({f.fts_table}, rowid) VALUES ('delete', {rowid_expr})"
    cols = list(f.tokenized_columns if columns is None else columns)
    col_parts = [f.fts_table, "rowid", *cols]
    val_parts = ["'delete'", rowid_expr, *value_exprs]
    return f"INSERT INTO {f.fts_table} ({', '.join(col_parts)}) VALUES ({', '.join(val_parts)})"


def delete_old(f: Family) -> str:
    return delete_cmd(f, f"old.{f.rowid_column}", [f"old.{c}" for c in f.tokenized_columns])


def canonical_triggers(f: Family) -> str:
    return "\n".join(
        [
            trig(f, "ai", "INSERT", [insert_new(f)]),
            trig(f, "ad", "DELETE", [delete_old(f)]),
            trig(f, "au", "UPDATE", [delete_old(f), insert_new(f)]),
        ]
    )


def hardened_triggers(f: Family) -> str:
    """Replace-safe trigger pattern that works with recursive_triggers OFF or ON.

    A BEFORE INSERT trigger copies any row that a REPLACE might delete (same
    rowid or same secondary unique key) into a stash table. With recursive
    triggers off, the REPLACE delete triggers never run, so AFTER INSERT
    removes the stashed rows' postings before inserting the new row. With
    recursive triggers on, AFTER DELETE removes the postings and clears the
    matching stash row, so AFTER INSERT does not delete twice.
    """
    rid = f.rowid_column
    mt = f.main_table
    ft = f.fts_table
    cols = f.tokenized_columns
    cols_sql = ", ".join(cols)
    stash = f"{mt}_fts_stash"
    stash_ddl = f"CREATE TABLE {stash} ({rid} INTEGER PRIMARY KEY, " + ", ".join(f"{c} TEXT" for c in cols) + ");"
    where = f"{rid} = new.{rid}"
    if f.unique_column:
        u = f.unique_column
        where += f" OR (new.{u} IS NOT NULL AND {u} IS NOT NULL AND {u} = new.{u})"
    return "\n".join(
        [
            stash_ddl,
            trig(
                f,
                "bi",
                "INSERT",
                [
                    f"DELETE FROM {stash}",
                    f"INSERT INTO {stash} ({rid}, {cols_sql}) SELECT {rid}, {cols_sql} FROM {mt} WHERE {where}",
                ],
                timing="BEFORE",
            ),
            trig(
                f,
                "ai",
                "INSERT",
                [
                    f"INSERT INTO {ft} ({ft}, rowid, {cols_sql}) SELECT 'delete', {rid}, {cols_sql} FROM {stash}",
                    f"DELETE FROM {stash}",
                    insert_new(f),
                ],
            ),
            trig(f, "ad", "DELETE", [delete_old(f), f"DELETE FROM {stash} WHERE {rid} = old.{rid}"]),
            trig(f, "au", "UPDATE", [delete_old(f), insert_new(f)]),
        ]
    )


@dataclass(frozen=True)
class _DefectSpec:
    id: str
    title: str
    family: str
    category: str
    description: str
    triggers: str
    attribution: str = ""


def _specs() -> list[_DefectSpec]:
    two, three, single, slug, renamed = (FAMILIES[k] for k in ("two", "three", "single", "slug", "renamed"))
    specs: list[_DefectSpec] = []

    def canon_ai(f: Family) -> str:
        return trig(f, "ai", "INSERT", [insert_new(f)])

    def canon_ad(f: Family) -> str:
        return trig(f, "ad", "DELETE", [delete_old(f)])

    def canon_au(f: Family, **kwargs: object) -> str:
        return trig(f, "au", "UPDATE", [delete_old(f), insert_new(f)], **kwargs)

    def add(
        cfg_id: str,
        title: str,
        f: Family,
        category: str,
        description: str,
        triggers: list[str],
        attribution: str = "",
    ) -> None:
        specs.append(
            _DefectSpec(cfg_id, title, f.key, category, description, "\n".join(triggers), attribution)
        )

    # --- missing triggers -------------------------------------------------
    add(
        "missing_delete_trigger",
        "No AFTER DELETE trigger",
        two,
        "missing-trigger",
        "Rows deleted from docs keep their postings in docs_fts and stay searchable.",
        [canon_ai(two), canon_au(two)],
    )
    add(
        "missing_update_trigger",
        "No AFTER UPDATE trigger",
        two,
        "missing-trigger",
        "Updated rows keep their old indexed text; none of the new text becomes searchable.",
        [canon_ai(two), canon_ad(two)],
    )
    add(
        "missing_insert_trigger",
        "No AFTER INSERT trigger",
        two,
        "missing-trigger",
        "New rows are never indexed, so inserts are invisible to MATCH.",
        [canon_ad(two), canon_au(two)],
    )
    add(
        "notes_missing_delete_trigger",
        "No AFTER DELETE trigger on note_id rowid alias",
        renamed,
        "missing-trigger",
        "Same omission as missing_delete_trigger on a table whose rowid alias is named note_id.",
        [canon_ai(renamed), canon_au(renamed)],
    )

    # --- missing operation inside update trigger --------------------------
    add(
        "update_never_deletes_old",
        "Update trigger never deletes old postings",
        two,
        "missing-operation",
        "The update trigger inserts the new text but never issues the 'delete' command, so old and new tokens both match.",
        [canon_ai(two), canon_ad(two), trig(two, "au", "UPDATE", [insert_new(two)])],
    )

    # --- old/new value mix-ups --------------------------------------------
    add(
        "update_delete_uses_new_values",
        "Update delete uses new values",
        two,
        "wrong-values",
        "The update trigger's 'delete' command receives new.title/new.body, so old postings are not removed.",
        [
            canon_ai(two),
            canon_ad(two),
            trig(two, "au", "UPDATE", [delete_cmd(two, "old.id", ["new.title", "new.body"]), insert_new(two)]),
        ],
    )
    add(
        "update_insert_uses_old_values",
        "Update insert uses old values",
        two,
        "wrong-values",
        "The update trigger re-inserts old.title/old.body, so the index never learns the new text.",
        [canon_ai(two), canon_ad(two), trig(two, "au", "UPDATE", [delete_old(two), insert_old(two)])],
    )
    add(
        "update_delete_mixes_new_body",
        "Update delete mixes old title and new body",
        two,
        "wrong-values",
        "The 'delete' command receives (old.title, new.body); body tokens are removed with the wrong values.",
        [
            canon_ai(two),
            canon_ad(two),
            trig(two, "au", "UPDATE", [delete_cmd(two, "old.id", ["old.title", "new.body"]), insert_new(two)]),
        ],
    )

    # --- column mapping ---------------------------------------------------
    add(
        "update_delete_omits_values",
        "Update delete omits column values",
        two,
        "column-mapping",
        "The update trigger's 'delete' command passes only the rowid; omitted columns are treated as NULL and old tokens remain.",
        [canon_ai(two), canon_ad(two), trig(two, "au", "UPDATE", [delete_cmd(two, "old.id", None), insert_new(two)])],
    )
    add(
        "update_delete_column_order_swapped",
        "Update delete swaps column values",
        two,
        "column-mapping",
        "The update trigger passes old.body and old.title in the title/body slots of the 'delete' command.",
        [
            canon_ai(two),
            canon_ad(two),
            trig(
                two,
                "au",
                "UPDATE",
                [delete_cmd(two, "old.id", ["old.body", "old.title"]), insert_new(two)],
            ),
        ],
    )
    add(
        "insert_column_order_swapped",
        "Insert trigger swaps title and body",
        two,
        "column-mapping",
        "The insert trigger stores body text in the title column and title text in the body column.",
        [
            trig(two, "ai", "INSERT", [insert_values(two, "new.id", ["new.body", "new.title"])]),
            canon_ad(two),
            canon_au(two),
        ],
    )
    add(
        "insert_omits_body",
        "Insert trigger omits body",
        two,
        "column-mapping",
        "The insert trigger names only the title column, so body text is never indexed.",
        [
            trig(two, "ai", "INSERT", [insert_values(two, "new.id", ["new.title"], columns=["title"])]),
            canon_ad(two),
            canon_au(two),
        ],
    )
    add(
        "insert_omits_title",
        "Insert trigger omits title",
        two,
        "column-mapping",
        "The insert trigger names only the body column, so title text is never indexed.",
        [
            trig(two, "ai", "INSERT", [insert_values(two, "new.id", ["new.body"], columns=["body"])]),
            canon_ad(two),
            canon_au(two),
        ],
    )
    add(
        "update_insert_omits_body",
        "Update insert omits body",
        two,
        "column-mapping",
        "The update trigger re-inserts only the title column after deleting the old row.",
        [
            canon_ai(two),
            canon_ad(two),
            trig(
                two,
                "au",
                "UPDATE",
                [delete_old(two), insert_values(two, "new.id", ["new.title"], columns=["title"])],
            ),
        ],
    )
    add(
        "delete_column_order_swapped",
        "Delete trigger swaps column values",
        two,
        "column-mapping",
        "The delete trigger passes old.body and old.title in swapped slots, leaving the wrong tokens behind.",
        [
            canon_ai(two),
            trig(two, "ad", "DELETE", [delete_cmd(two, "old.id", ["old.body", "old.title"])]),
            canon_au(two),
        ],
    )
    add(
        "delete_omits_values",
        "Delete trigger omits column values",
        two,
        "column-mapping",
        "The delete trigger's 'delete' command passes only old.id; old tokens remain searchable after DELETE.",
        [canon_ai(two), trig(two, "ad", "DELETE", [delete_cmd(two, "old.id", None)]), canon_au(two)],
    )
    add(
        "delete_omits_body_value",
        "Delete trigger passes NULL for body",
        two,
        "column-mapping",
        "The delete trigger passes old.title but NULL for body, so body tokens survive deletion.",
        [
            canon_ai(two),
            trig(
                two,
                "ad",
                "DELETE",
                [delete_cmd(two, "old.id", ["old.title", "NULL"], columns=["title", "body"])],
            ),
            canon_au(two),
        ],
    )
    add(
        "articles_insert_omits_summary",
        "Three-column insert trigger omits summary",
        three,
        "column-mapping",
        "On a three-column FTS table the insert trigger indexes headline and body but omits summary.",
        [
            trig(
                three,
                "ai",
                "INSERT",
                [insert_values(three, "new.id", ["new.headline", "new.body"], columns=["headline", "body"])],
            ),
            canon_ad(three),
            canon_au(three),
        ],
    )
    add(
        "articles_update_swaps_summary_body",
        "Three-column update trigger swaps summary and body",
        three,
        "column-mapping",
        "The update trigger deletes and inserts summary/body in swapped column order.",
        [
            canon_ai(three),
            canon_ad(three),
            trig(
                three,
                "au",
                "UPDATE",
                [
                    delete_cmd(three, "old.id", ["old.headline", "old.body", "old.summary"]),
                    insert_values(three, "new.id", ["new.headline", "new.body", "new.summary"]),
                ],
            ),
        ],
    )

    # --- duplicate / ordered operations -----------------------------------
    add(
        "insert_duplicates_row",
        "Insert trigger inserts the row twice",
        two,
        "duplicate-operation",
        "A duplicated INSERT statement doubles the postings for every new row.",
        [
            trig(two, "ai", "INSERT", [insert_new(two), insert_new(two)]),
            canon_ad(two),
            canon_au(two),
        ],
    )
    add(
        "update_insert_before_delete",
        "Update trigger inserts new text before deleting old text",
        two,
        "operation-order",
        "With the two statements reversed, the later 'delete' removes postings for tokens that the new text still contains.",
        [canon_ai(two), canon_ad(two), trig(two, "au", "UPDATE", [insert_new(two), delete_old(two)])],
    )

    # --- trigger events and guards ----------------------------------------
    add(
        "update_trigger_of_title_only",
        "Update trigger fires only for title changes",
        two,
        "event-or-guard",
        "AFTER UPDATE OF title misses updates that touch only body.",
        [canon_ai(two), canon_ad(two), canon_au(two, of=("title",))],
    )
    add(
        "update_trigger_of_body_only",
        "Update trigger fires only for body changes",
        two,
        "event-or-guard",
        "AFTER UPDATE OF body misses updates that touch only title.",
        [canon_ai(two), canon_ad(two), canon_au(two, of=("body",))],
    )
    add(
        "update_trigger_omits_rowid_column",
        "Update trigger only fires for title/body changes",
        two,
        "event-or-guard",
        "AFTER UPDATE OF title, body does not fire for rowid-changing updates.",
        [canon_ai(two), canon_ad(two), canon_au(two, of=("title", "body"))],
    )
    add(
        "update_guard_old_id_equals_new_id",
        "Update guard skips rowid changes",
        two,
        "event-or-guard",
        "WHEN old.id = new.id keeps content updates in sync but skips every rowid change.",
        [canon_ai(two), canon_ad(two), canon_au(two, when="old.id = new.id")],
    )
    add(
        "update_when_title_only",
        "Update guard watches only the title column",
        two,
        "event-or-guard",
        "WHEN old.title IS NOT new.title skips updates where only body changed.",
        [canon_ai(two), canon_ad(two), canon_au(two, when="old.title IS NOT new.title")],
    )

    # --- NULL handling ----------------------------------------------------
    add(
        "update_guard_neq_null",
        "Update guard uses NULL-unsafe <>",
        two,
        "null-handling",
        "WHEN old.title <> new.title OR old.body <> new.body evaluates to NULL when any old value is NULL, skipping the update.",
        [canon_ai(two), canon_ad(two), canon_au(two, when="old.title <> new.title OR old.body <> new.body")],
    )
    add(
        "insert_trigger_when_body_not_null",
        "Insert trigger skipped when body is NULL",
        two,
        "null-handling",
        "WHEN new.body IS NOT NULL skips indexing rows whose body is NULL, even when title has text.",
        [trig(two, "ai", "INSERT", [insert_new(two)], when="new.body IS NOT NULL"), canon_ad(two), canon_au(two)],
    )
    add(
        "delete_trigger_when_old_title_not_null",
        "Delete trigger skipped when old title is NULL",
        two,
        "null-handling",
        "WHEN old.title IS NOT NULL skips the delete trigger for rows with a NULL title, leaving their postings behind.",
        [canon_ai(two), trig(two, "ad", "DELETE", [delete_old(two)], when="old.title IS NOT NULL"), canon_au(two)],
    )
    add(
        "notes_update_guard_neq_null",
        "NULL-unsafe update guard on note_id rowid alias",
        renamed,
        "null-handling",
        "The NULL-unsafe <> guard on a table whose rowid alias is note_id.",
        [canon_ai(renamed), canon_ad(renamed), canon_au(renamed, when="old.title <> new.title OR old.body <> new.body")],
    )

    # --- rowid handling ---------------------------------------------------
    add(
        "insert_omits_rowid_column",
        "Insert trigger omits rowid",
        two,
        "wrong-rowid",
        "Without rowid in the column list FTS5 assigns its own sequential rowid, which diverges from the main table ids.",
        [
            trig(two, "ai", "INSERT", [insert_values(two, None, ["new.title", "new.body"])]),
            canon_ad(two),
            canon_au(two),
        ],
    )
    add(
        "update_insert_omits_rowid_column",
        "Update re-insert omits rowid",
        two,
        "wrong-rowid",
        "After deleting the old row, the update trigger inserts without rowid and FTS5 picks a new one.",
        [
            canon_ai(two),
            canon_ad(two),
            trig(
                two,
                "au",
                "UPDATE",
                [delete_old(two), insert_values(two, None, ["new.title", "new.body"])],
            ),
        ],
    )
    add(
        "update_insert_uses_old_rowid",
        "Update insert reuses old rowid",
        two,
        "wrong-rowid",
        "The update trigger writes new values under old.id, so updates that change id leave the new row unindexed.",
        [
            canon_ai(two),
            canon_ad(two),
            trig(two, "au", "UPDATE", [delete_old(two), insert_values(two, "old.id", ["new.title", "new.body"])]),
        ],
    )
    add(
        "update_delete_uses_new_rowid",
        "Update delete uses new.id",
        two,
        "wrong-rowid",
        "Content updates work because old.id equals new.id, but rowid-changing updates delete the wrong rowid.",
        [
            canon_ai(two),
            canon_ad(two),
            trig(
                two,
                "au",
                "UPDATE",
                [delete_cmd(two, "new.id", ["old.title", "old.body"]), insert_new(two)],
            ),
        ],
    )
    add(
        "delete_wrong_rowid",
        "Delete trigger removes rowid + 1",
        two,
        "wrong-rowid",
        "The delete trigger passes old.id + 1 to the 'delete' command, leaving the deleted row's postings in the index.",
        [
            canon_ai(two),
            trig(two, "ad", "DELETE", [delete_cmd(two, "old.id + 1", ["old.title", "old.body"])]),
            canon_au(two),
        ],
    )

    # --- conflict resolution / replacement --------------------------------
    add(
        "humemdb_243_replacement_pattern",
        "Canonical single-column triggers with INSERT OR REPLACE (HumemDB #243)",
        single,
        "conflict-resolution",
        "Canonical triggers plus INSERT OR REPLACE: with recursive_triggers=OFF the implicit delete fires no delete "
        "trigger, so old postings stay and the old text keeps matching.",
        [canonical_triggers(single)],
        HUMEMDB_243_ATTRIBUTION,
    )
    add(
        "insert_or_replace_fts_in_insert_trigger",
        "Insert trigger uses INSERT OR REPLACE INTO the FTS table",
        single,
        "conflict-resolution",
        "The insert trigger writes INSERT OR REPLACE INTO the FTS table. With REPLACE on the main table and "
        "recursive_triggers=OFF the old postings are still present, and FTS5 adds the new ones alongside them.",
        [
            trig(single, "ai", "INSERT", [insert_new(single, conflict="OR REPLACE ")]),
            trig(single, "ad", "DELETE", [delete_old(single)]),
            trig(single, "au", "UPDATE", [delete_old(single), insert_new(single)]),
        ],
        "Variant of the replacement pattern discussed in HumemDB issue #243 "
        "(https://github.com/humemai/humemdb/issues/243); trigger SQL written independently for TriggerTrail.",
    )
    add(
        "replace_unique_conflict_canonical",
        "Canonical triggers with REPLACE on a second UNIQUE column",
        slug,
        "conflict-resolution",
        "Canonical triggers on docs(id, slug UNIQUE, title, body): INSERT OR REPLACE that conflicts on slug deletes "
        "the old row without firing its delete trigger when recursive_triggers=OFF, leaving a ghost row.",
        [canonical_triggers(slug)],
        "Related to HumemDB issues #243 and #238 (https://github.com/humemai/humemdb/issues/243); trigger SQL "
        "written independently for TriggerTrail.",
    )

    # --- extra NULL guard on renamed family -------------------------------
    add(
        "notes_insert_omits_body",
        "Insert trigger omits body on note_id rowid alias",
        renamed,
        "column-mapping",
        "On the renamed rowid alias family the insert trigger names only title, so body text is never indexed.",
        [
            trig(renamed, "ai", "INSERT", [insert_values(renamed, "new.note_id", ["new.title"], columns=["title"])]),
            canon_ad(renamed),
            canon_au(renamed),
        ],
    )
    return specs


_SPECS = _specs()


def _make_config(spec: _DefectSpec) -> Config:
    family = FAMILIES[spec.family]
    schema = base_ddl(family) + "\n" + spec.triggers.strip() + "\n"
    return Config(
        id=spec.id,
        title=spec.title,
        schema_sql=schema,
        main_table=family.main_table,
        fts_table=family.fts_table,
        rowid_column=family.rowid_column,
        writable_columns=family.writable_columns,
        tokenized_columns=family.tokenized_columns,
        unique_keys=family.unique_keys,
        role="defect",
        category=spec.category,
        description=spec.description,
        attribution=spec.attribution,
    )


def _make_control(spec: _DefectSpec) -> Config:
    family = FAMILIES[spec.family]
    schema = base_ddl(family) + "\n" + hardened_triggers(family).strip() + "\n"
    return Config(
        id=f"control__{spec.id}",
        title=f"Hardened control for {spec.id}",
        schema_sql=schema,
        main_table=family.main_table,
        fts_table=family.fts_table,
        rowid_column=family.rowid_column,
        writable_columns=family.writable_columns,
        tokenized_columns=family.tokenized_columns,
        unique_keys=family.unique_keys,
        role="control",
        category=None,
        description=(
            "Same main table and FTS table as the paired defect, with replace-safe stash-pattern triggers; "
            "expected to stay in sync under every generated sequence."
        ),
        attribution="",
        mirrors=spec.id,
    )


def defect_configs() -> list[Config]:
    return [_make_config(spec) for spec in _SPECS]


def control_configs() -> list[Config]:
    return [_make_control(spec) for spec in _SPECS]


def builtin_configs() -> list[Config]:
    """All built-in configs: defects first, then their 1:1 hardened controls."""
    return defect_configs() + control_configs()


def defect_ids() -> list[str]:
    return [spec.id for spec in _SPECS]


def control_ids() -> list[str]:
    return [f"control__{spec.id}" for spec in _SPECS]


__all__ = [
    "FAMILIES",
    "Family",
    "HUMEMDB_243_ATTRIBUTION",
    "base_ddl",
    "builtin_configs",
    "canonical_triggers",
    "control_configs",
    "control_ids",
    "defect_configs",
    "defect_ids",
    "delete_cmd",
    "delete_old",
    "hardened_triggers",
    "insert_new",
    "insert_old",
    "insert_values",
    "trig",
]
