-- TriggerTrail standalone reproduction
-- config: update_delete_mixes_new_body
-- title: Update delete mixes old title and new body
-- role: defect
-- category: wrong-values
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "body" = 'betamax' WHERE "id" = 7;
-- integrity-check(rank=1) error: fts5: checksum mismatch for table "docs_fts"
-- rows for MATCH 'alpine': expected [], actual [[7]]
-- snippet(title) for MATCH 'alpine': expected [], actual [[7, 'alphabet']]
-- snippet(body) for MATCH 'alpine': expected [], actual [[7, '[betamax]']]
-- snippet(body) for MATCH 'alp*': expected [[7, 'betamax']], actual [[7, '[betamax]']]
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
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, new.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (7, 'alphabet', 'alpine');
UPDATE "docs" SET "body" = 'betamax' WHERE "id" = 7;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
