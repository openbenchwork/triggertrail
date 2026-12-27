-- TriggerTrail standalone reproduction
-- config: update_guard_neq_null
-- title: Update guard uses NULL-unsafe <>
-- role: defect
-- category: null-handling
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "id" = 9 WHERE "id" = 10;
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'delta': expected [[9]], actual [[10]]
-- snippet(title) for MATCH 'delta': expected [[9, None]], actual {'error': 'database disk image is malformed'}
-- snippet(body) for MATCH 'delta': expected [[9, '[delta] [delta] [delta]']], actual {'error': 'database disk image is malformed'}
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE docs (
  id INTEGER PRIMARY KEY,
  title TEXT,
  body TEXT
);
CREATE VIRTUAL TABLE docs_fts USING fts5(title, body, content='docs', content_rowid='id');
CREATE TRIGGER docs_ai AFTER INSERT ON docs BEGIN
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;
CREATE TRIGGER docs_ad AFTER DELETE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
END;
CREATE TRIGGER docs_au AFTER UPDATE ON docs WHEN old.title <> new.title OR old.body <> new.body BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (10, NULL, 'delta delta delta');
UPDATE "docs" SET "id" = 9 WHERE "id" = 10;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
