-- TriggerTrail standalone reproduction
-- config: notes_update_guard_neq_null
-- title: NULL-unsafe update guard on note_id rowid alias
-- role: defect
-- category: null-handling
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "notes" SET "title" = 'alpha' WHERE "note_id" = 5;
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpha': expected [[5]], actual []
-- snippet(title) for MATCH 'alpha': expected [[5, '[alpha]']], actual []
-- snippet(body) for MATCH 'alpha': expected [[5, 'alphabet']], actual []
-- snippet(title) for MATCH 'alp*': expected [[5, '[alpha]']], actual [[5, 'alpha']]
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE notes (
  note_id INTEGER PRIMARY KEY,
  title TEXT,
  body TEXT
);
CREATE VIRTUAL TABLE notes_fts USING fts5(title, body, content='notes', content_rowid='note_id');
CREATE TRIGGER notes_ai AFTER INSERT ON notes BEGIN
  INSERT INTO notes_fts (rowid, title, body) VALUES (new.note_id, new.title, new.body);
END;
CREATE TRIGGER notes_ad AFTER DELETE ON notes BEGIN
  INSERT INTO notes_fts (notes_fts, rowid, title, body) VALUES ('delete', old.note_id, old.title, old.body);
END;
CREATE TRIGGER notes_au AFTER UPDATE ON notes WHEN old.title <> new.title OR old.body <> new.body BEGIN
  INSERT INTO notes_fts (notes_fts, rowid, title, body) VALUES ('delete', old.note_id, old.title, old.body);
  INSERT INTO notes_fts (rowid, title, body) VALUES (new.note_id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "notes" ("note_id", "title", "body") VALUES (5, NULL, 'alphabet');
UPDATE "notes" SET "title" = 'alpha' WHERE "note_id" = 5;

-- verification (expects an error when the index has drifted)
INSERT INTO "notes_fts" ("notes_fts", rank) VALUES ('integrity-check', 1);
