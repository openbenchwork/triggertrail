-- TriggerTrail standalone reproduction
-- config: update_insert_omits_rowid_column
-- title: Update re-insert omits rowid
-- role: defect
-- category: wrong-rowid
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "title" = 'alpha beta' WHERE "id" = 3;
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpha': expected [[3]], actual [[1]]
-- snippet(title) for MATCH 'alpha': expected [[3, '[alpha] beta']], actual {'error': 'database disk image is malformed'}
-- snippet(body) for MATCH 'alpha': expected [[3, 'betamax alphabet']], actual {'error': 'database disk image is malformed'}
-- rows for MATCH 'alphabet': expected [[3]], actual [[1]]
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
  INSERT INTO docs_fts (title, body) VALUES (new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (3, 'delta beta gamma', 'betamax alphabet');
UPDATE "docs" SET "title" = 'alpha beta' WHERE "id" = 3;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
