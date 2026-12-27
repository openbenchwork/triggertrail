-- TriggerTrail standalone reproduction
-- config: update_when_title_only
-- title: Update guard watches only the title column
-- role: defect
-- category: event-or-guard
-- write-sequence statements: 3
-- first divergence: integrity at step 1: UPDATE "docs" SET "body" = 'beta' WHERE "id" = 11;
-- integrity-check(rank=1) error: fts5: checksum mismatch for table "docs_fts"
-- snippet(body) for MATCH 'beta': expected [[11, '[beta]']], actual [[11, 'beta']]
-- rows for MATCH 'gamma': expected [], actual [[11]]
-- snippet(title) for MATCH 'gamma': expected [], actual [[11, 'beta']]
-- snippet(body) for MATCH 'gamma': expected [], actual [[11, '[beta]']]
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
CREATE TRIGGER docs_au AFTER UPDATE ON docs WHEN old.title IS NOT new.title BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (11, 'beta', 'gamma');
UPDATE "docs" SET "body" = 'beta' WHERE "id" = 11;

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
