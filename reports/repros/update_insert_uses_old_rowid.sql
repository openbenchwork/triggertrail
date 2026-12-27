-- TriggerTrail standalone reproduction
-- config: update_insert_uses_old_rowid
-- title: Update insert reuses old rowid
-- role: defect
-- category: wrong-rowid
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "id" = 10 WHERE "id" = 4;
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'beta': expected [[10]], actual [[4]]
-- snippet(title) for MATCH 'beta': expected [[10, 'gamma [beta]']], actual {'error': 'database disk image is malformed'}
-- snippet(body) for MATCH 'beta': expected [[10, 'gamma']], actual {'error': 'database disk image is malformed'}
-- rows for MATCH 'gamma': expected [[10]], actual [[4]]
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
  INSERT INTO docs_fts (rowid, title, body) VALUES (old.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (4, 'gamma beta', 'gamma');
UPDATE "docs" SET "id" = 10 WHERE "id" = 4;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
