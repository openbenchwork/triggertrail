-- TriggerTrail standalone reproduction
-- config: update_insert_omits_body
-- title: Update insert omits body
-- role: defect
-- category: column-mapping
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "id" = 9 WHERE "id" = 2;
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpha': expected [[9]], actual []
-- snippet(title) for MATCH 'alpha': expected [[9, 'beta alphabet alpine']], actual []
-- snippet(body) for MATCH 'alpha': expected [[9, '[alpha] delta']], actual []
-- rows for MATCH 'delta': expected [[9]], actual []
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
CREATE TRIGGER docs_au AFTER UPDATE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title) VALUES (new.id, new.title);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (2, 'beta alphabet alpine', 'alpha delta');
UPDATE "docs" SET "id" = 9 WHERE "id" = 2;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
