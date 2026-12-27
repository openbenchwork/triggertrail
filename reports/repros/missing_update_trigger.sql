-- TriggerTrail standalone reproduction
-- config: missing_update_trigger
-- title: No AFTER UPDATE trigger
-- role: defect
-- category: missing-trigger
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT INTO "docs" ("id", "title", "body") VALUES (7, NULL, 'betamax gamma') ON CONFLICT("id") DO UPDATE SET "title" = excluded."title", "body" = excluded."body";
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'beta': expected [], actual [[7]]
-- snippet(title) for MATCH 'beta': expected [], actual [[7, None]]
-- snippet(body) for MATCH 'beta': expected [], actual [[7, 'betamax gamma']]
-- rows for MATCH 'betamax': expected [[7]], actual []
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

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (7, 'beta', NULL);
INSERT INTO "docs" ("id", "title", "body") VALUES (7, NULL, 'betamax gamma') ON CONFLICT("id") DO UPDATE SET "title" = excluded."title", "body" = excluded."body";

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
