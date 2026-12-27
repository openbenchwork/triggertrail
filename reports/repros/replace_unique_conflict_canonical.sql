-- TriggerTrail standalone reproduction
-- config: replace_unique_conflict_canonical
-- title: Canonical triggers with REPLACE on a second UNIQUE column
-- role: defect
-- category: conflict-resolution
-- attribution: Related to HumemDB issues #243 and #238 (https://github.com/humemai/humemdb/issues/243); trigger SQL written independently for TriggerTrail.
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "docs" ("id", "slug", "title", "body") VALUES (3, 'k1', 'gamma alphabet', 'alpha alpha');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpine': expected [], actual [[3]]
-- snippet(title) for MATCH 'alpine': expected [], actual [[3, '[gamma] [alphabet]']]
-- snippet(body) for MATCH 'alpine': expected [], actual [[3, 'alpha alpha']]
-- snippet(title) for MATCH 'alp*': expected [[3, 'gamma [alphabet]']], actual [[3, '[gamma] [alphabet]']]
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE docs (
  id INTEGER PRIMARY KEY,
  slug TEXT UNIQUE,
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
  INSERT INTO docs_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "docs" ("id", "slug", "title", "body") VALUES (3, 'k1', 'alpine alpine', 'gamma');
INSERT OR REPLACE INTO "docs" ("id", "slug", "title", "body") VALUES (3, 'k1', 'gamma alphabet', 'alpha alpha');

-- verification (expects an error when the index has drifted)
INSERT INTO "docs_fts" ("docs_fts", rank) VALUES ('integrity-check', 1);
