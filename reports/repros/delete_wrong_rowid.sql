-- TriggerTrail standalone reproduction
-- config: delete_wrong_rowid
-- title: Delete trigger removes rowid + 1
-- role: defect
-- category: wrong-rowid
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (12, 'alpine', 'beta');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpha': expected [], actual [[12]]
-- snippet(title) for MATCH 'alpha': expected [], actual [[12, '[alpine]']]
-- snippet(body) for MATCH 'alpha': expected [], actual [[12, 'beta']]
-- rows for MATCH 'betamax': expected [], actual [[12]]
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
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id + 1, old.title, old.body);
END;
CREATE TRIGGER docs_au AFTER UPDATE ON docs BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (12, 'alpha alpha delta', 'betamax alpha beta');
INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (12, 'alpine', 'beta');

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
