-- Single-column external-content FTS5 schema with the canonical sync triggers.
-- Trigger SQL written independently for TriggerTrail from the public description
-- of HumemDB issue #243 (https://github.com/humemai/humemdb/issues/243).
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
