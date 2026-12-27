-- TriggerTrail standalone reproduction
-- config: insert_omits_rowid_column
-- title: Insert trigger omits rowid
-- role: defect
-- category: wrong-rowid
-- write-sequence statements: 2
-- first divergence: integrity at step 0: INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'delta delta', NULL);
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'delta': expected [[12]], actual [[1]]
-- snippet(title) for MATCH 'delta': expected [[12, '[delta] [delta]']], actual {'error': 'database disk image is malformed'}
-- snippet(body) for MATCH 'delta': expected [[12, None]], actual {'error': 'database disk image is malformed'}
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE docs (
  id INTEGER PRIMARY KEY,
  title TEXT,
  body TEXT
);
CREATE VIRTUAL TABLE docs_fts USING fts5(title, body, content='docs', content_rowid='id');
CREATE TRIGGER docs_ai AFTER INSERT ON docs BEGIN
  INSERT INTO docs_fts (title, body) VALUES (new.title, new.body);
END;
CREATE TRIGGER docs_ad AFTER DELETE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
END;
CREATE TRIGGER docs_au AFTER UPDATE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'delta delta', NULL);

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
