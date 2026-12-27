-- TriggerTrail standalone reproduction
-- config: update_trigger_of_title_only
-- title: Update trigger fires only for title changes
-- role: defect
-- category: event-or-guard
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "id" = 7 WHERE "id" = 10;
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpine': expected [[7]], actual [[10]]
-- snippet(title) for MATCH 'alpine': expected [[7, 'gamma alphabet']], actual {'error': 'database disk image is malformed'}
-- snippet(body) for MATCH 'alpine': expected [[7, 'gamma beta [alpine]']], actual {'error': 'database disk image is malformed'}
-- rows for MATCH 'alphabet': expected [[7]], actual [[10]]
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
CREATE TRIGGER docs_au AFTER UPDATE OF title ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (10, 'gamma alphabet', 'gamma beta alpine');
UPDATE "docs" SET "id" = 7 WHERE "id" = 10;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
