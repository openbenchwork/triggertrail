-- TriggerTrail standalone reproduction
-- config: notes_missing_delete_trigger
-- title: No AFTER DELETE trigger on note_id rowid alias
-- role: defect
-- category: missing-trigger
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "notes" ("note_id", "title", "body") VALUES (11, 'delta delta', 'beta');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpine': expected [], actual [[11]]
-- snippet(title) for MATCH 'alpine': expected [], actual [[11, '[delta] delta']]
-- snippet(body) for MATCH 'alpine': expected [], actual [[11, 'beta']]
-- rows for MATCH 'betamax': expected [], actual [[11]]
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
CREATE TRIGGER notes_au AFTER UPDATE ON notes BEGIN
  INSERT INTO notes_fts (notes_fts, rowid, title, body) VALUES ('delete', old.note_id, old.title, old.body);
  INSERT INTO notes_fts (rowid, title, body) VALUES (new.note_id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "notes" ("note_id", "title", "body") VALUES (11, 'alpine', 'betamax');
INSERT OR REPLACE INTO "notes" ("note_id", "title", "body") VALUES (11, 'delta delta', 'beta');

-- verification (expects an error when the index has drifted)
INSERT INTO "notes_fts" ("notes_fts", rank) VALUES ('integrity-check', 1);
