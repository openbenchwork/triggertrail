-- TriggerTrail standalone reproduction
-- config: update_insert_uses_old_values
-- title: Update insert uses old values
-- role: defect
-- category: wrong-values
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "title" = 'betamax' WHERE "id" = 9;
-- integrity-check(rank=1) error: fts5: checksum mismatch for table "docs_fts"
-- rows for MATCH 'betamax': expected [[9]], actual []
-- snippet(title) for MATCH 'betamax': expected [[9, '[betamax]']], actual []
-- snippet(body) for MATCH 'betamax': expected [[9, 'delta']], actual []
-- snippet(title) for MATCH 'delta': expected [[9, 'betamax']], actual [[9, '[betamax]']]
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
  INSERT INTO docs_fts (rowid, title, body) VALUES (old.id, old.title, old.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (9, 'delta', 'delta');
UPDATE "docs" SET "title" = 'betamax' WHERE "id" = 9;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
