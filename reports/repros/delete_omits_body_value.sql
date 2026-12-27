-- TriggerTrail standalone reproduction
-- config: delete_omits_body_value
-- title: Delete trigger passes NULL for body
-- role: defect
-- category: column-mapping
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (5, 'betamax alpha betamax', 'alphabet');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'beta': expected [], actual [[5]]
-- snippet(title) for MATCH 'beta': expected [], actual [[5, 'betamax alpha betamax']]
-- snippet(body) for MATCH 'beta': expected [], actual [[5, '[alphabet]']]
-- rows for MATCH 'gamma': expected [], actual [[5]]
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
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, NULL);
END;
CREATE TRIGGER docs_au AFTER UPDATE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (5, 'gamma gamma alpha', 'beta');
INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (5, 'betamax alpha betamax', 'alphabet');

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
