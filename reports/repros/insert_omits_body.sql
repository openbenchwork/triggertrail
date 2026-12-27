-- TriggerTrail standalone reproduction
-- config: insert_omits_body
-- title: Insert trigger omits body
-- role: defect
-- category: column-mapping
-- write-sequence statements: 2
-- first divergence: integrity at step 0: INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'alpine betamax', 'beta gamma');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'beta': expected [[12]], actual []
-- snippet(title) for MATCH 'beta': expected [[12, 'alpine betamax']], actual []
-- snippet(body) for MATCH 'beta': expected [[12, '[beta] gamma']], actual []
-- rows for MATCH 'gamma': expected [[12]], actual []
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE docs (
  id INTEGER PRIMARY KEY,
  title TEXT,
  body TEXT
);
CREATE VIRTUAL TABLE docs_fts USING fts5(title, body, content='docs', content_rowid='id');
CREATE TRIGGER docs_ai AFTER INSERT ON docs BEGIN
  INSERT INTO docs_fts (rowid, title) VALUES (new.id, new.title);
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
INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'alpine betamax', 'beta gamma');

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
