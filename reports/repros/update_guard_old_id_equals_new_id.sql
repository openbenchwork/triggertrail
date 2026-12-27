-- TriggerTrail standalone reproduction
-- config: update_guard_old_id_equals_new_id
-- title: Update guard skips rowid changes
-- role: defect
-- category: event-or-guard
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (6, 'alpine delta', 'betamax betamax betamax');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'beta': expected [], actual [[6]]
-- snippet(title) for MATCH 'beta': expected [], actual [[6, '[alpine] delta']]
-- snippet(body) for MATCH 'beta': expected [], actual [[6, '[betamax] betamax betamax']]
-- snippet(title) for MATCH 'bet*': expected [[6, 'alpine delta']], actual [[6, '[alpine] delta']]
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
CREATE TRIGGER docs_au AFTER UPDATE ON docs WHEN old.id = new.id BEGIN
  INSERT INTO docs_fts (docs_fts, rowid, title, body) VALUES ('delete', old.id, old.title, old.body);
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "title", "body") VALUES (6, 'beta', 'beta');
INSERT OR REPLACE INTO "docs" ("id", "title", "body") VALUES (6, 'alpine delta', 'betamax betamax betamax');

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
