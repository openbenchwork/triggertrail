-- TriggerTrail standalone reproduction
-- config: missing_insert_trigger
-- title: No AFTER INSERT trigger
-- role: defect
-- category: missing-trigger
-- write-sequence statements: 2
-- first divergence: integrity at step 0: INSERT INTO "docs" ("id", "title", "body") VALUES (4, 'alpha alphabet', 'delta alphabet');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpha': expected [[4]], actual []
-- snippet(title) for MATCH 'alpha': expected [[4, '[alpha] alphabet']], actual []
-- snippet(body) for MATCH 'alpha': expected [[4, 'delta alphabet']], actual []
-- rows for MATCH 'alphabet': expected [[4]], actual []
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE docs (
  id INTEGER PRIMARY KEY,
  title TEXT,
  body TEXT
);
CREATE VIRTUAL TABLE docs_fts USING fts5(title, body, content='docs', content_rowid='id');
CREATE TRIGGER docs_ad AFTER DELETE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
END;
CREATE TRIGGER docs_au AFTER UPDATE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (4, 'alpha alphabet', 'delta alphabet');

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
