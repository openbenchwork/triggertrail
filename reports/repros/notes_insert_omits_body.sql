-- TriggerTrail standalone reproduction
-- config: notes_insert_omits_body
-- title: Insert trigger omits body on note_id rowid alias
-- role: defect
-- category: column-mapping
-- write-sequence statements: 2
-- first divergence: integrity at step 0: INSERT OR REPLACE INTO "notes" ("note_id", "title", "body") VALUES (7, NULL, 'alpha');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpha': expected [[7]], actual []
-- snippet(title) for MATCH 'alpha': expected [[7, None]], actual []
-- snippet(body) for MATCH 'alpha': expected [[7, '[alpha]']], actual []
-- rows for MATCH 'alp*': expected [[7]], actual []
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE notes (
  note_id INTEGER PRIMARY KEY,
  title TEXT,
  body TEXT
);
CREATE VIRTUAL TABLE notes_fts USING fts5(title, body, content='notes', content_rowid='note_id');
CREATE TRIGGER notes_ai AFTER INSERT ON notes BEGIN
  INSERT INTO notes_fts (rowid, title) VALUES (new.note_id, new.title);
END;
CREATE TRIGGER notes_ad AFTER DELETE ON notes BEGIN
  INSERT INTO notes_fts (notes_fts, rowid, title, body) VALUES ('delete', old.note_id, old.title, old.body);
END;
CREATE TRIGGER notes_au AFTER UPDATE ON notes BEGIN
  INSERT INTO notes_fts (notes_fts, rowid, title, body) VALUES ('delete', old.note_id, old.title, old.body);
  INSERT INTO notes_fts (rowid, title, body) VALUES (new.note_id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT OR REPLACE INTO "notes" ("note_id", "title", "body") VALUES (7, NULL, 'alpha');

-- verification (expects an error when the index has drifted)
INSERT INTO "notes_fts" ("notes_fts", rank) VALUES ('integrity-check', 1);
