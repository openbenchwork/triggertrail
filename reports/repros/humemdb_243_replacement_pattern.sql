-- TriggerTrail standalone reproduction
-- config: humemdb_243_replacement_pattern
-- title: Canonical single-column triggers with INSERT OR REPLACE (HumemDB #243)
-- role: defect
-- category: conflict-resolution
-- attribution: HumemDB issue #243 (https://github.com/humemai/humemdb/issues/243): INSERT OR REPLACE left the old text searchable when recursive_triggers was off. Trigger SQL here was written independently for TriggerTrail.
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (11, 'betamax delta beta');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpine': expected [], actual [[11]]
-- snippet(body) for MATCH 'alpine': expected [], actual [[11, '[betamax] delta beta']]
-- rows for MATCH 'alp*': expected [], actual [[11]]
-- snippet(body) for MATCH 'alp*': expected [], actual [[11, '[betamax] delta beta']]
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE doc (
  id INTEGER PRIMARY KEY,
  body TEXT
);
CREATE VIRTUAL TABLE doc_fts USING fts5(body, content='doc', content_rowid='id');
CREATE TRIGGER doc_ai AFTER INSERT ON doc BEGIN
  INSERT INTO doc_fts (rowid, body) VALUES (new.id, new.body);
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
INSERT INTO "doc" ("id", "body") VALUES (11, 'alpine beta betamax');
INSERT OR REPLACE INTO "doc" ("id", "body") VALUES (11, 'betamax delta beta');

-- verification (expects an error when the index has drifted)
INSERT INTO "doc_fts" ("doc_fts", rank) VALUES ('integrity-check', 1);
