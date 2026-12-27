-- TriggerTrail standalone reproduction
-- config: insert_or_replace_fts_in_insert_trigger
-- title: Insert trigger uses INSERT OR REPLACE INTO the FTS table
-- role: defect
-- category: conflict-resolution
-- attribution: Variant of the replacement pattern discussed in HumemDB issue #243 (https://github.com/humemai/humemdb/issues/243); trigger SQL written independently for TriggerTrail.
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (5, 'alpha');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alphabet': expected [], actual [[5]]
-- snippet(body) for MATCH 'alphabet': expected [], actual [[5, '[alpha]']]
-- rows for MATCH 'gamma': expected [], actual [[5]]
-- snippet(body) for MATCH 'gamma': expected [], actual {'error': 'database disk image is malformed'}
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE doc (
  id INTEGER PRIMARY KEY,
  body TEXT
);
CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id');
CREATE TRIGGER doc_ai AFTER INSERT ON doc BEGIN
  INSERT OR REPLACE INTO doc_fts (rowid, body) VALUES (new.id, new.body);
END;
CREATE TRIGGER doc_ad AFTER DELETE ON doc BEGIN
  INSERT INTO doc_fts (doc_fts, rowid, body) VALUES ('delete', old.id, old.body);
END;
CREATE TRIGGER doc_au AFTER UPDATE ON doc BEGIN
  INSERT INTO doc_fts (doc_fts, rowid, body) VALUES ('delete', old.id, old.body);
  INSERT INTO doc_fts (rowid, body) VALUES (new.id, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "doc" ("id", "body") VALUES (5, 'alphabet alpha gamma');
INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (5, 'alpha');

-- verification (expects an error when the index has drifted)
INSERT INTO "doc_fts" ("doc_fts", rank) VALUES ('integrity-check', 1);
