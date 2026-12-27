-- TriggerTrail standalone reproduction
-- config: articles_insert_omits_summary
-- title: Three-column insert trigger omits summary
-- role: defect
-- category: column-mapping
-- write-sequence statements: 2
-- first divergence: integrity at step 0: INSERT INTO "articles" ("id", "headline", "summary", "body") VALUES (10, 'gamma alpine', 'alpine alpha', 'alphabet');
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alpha': expected [[10]], actual []
-- snippet(headline) for MATCH 'alpha': expected [[10, 'gamma alpine']], actual []
-- snippet(summary) for MATCH 'alpha': expected [[10, 'alpine [alpha]']], actual []
-- snippet(body) for MATCH 'alpha': expected [[10, 'alphabet']], actual []
-- verification: the final statement raises an FTS5 integrity-check error on vulnerable SQLite/FTS5
-- run: python -m triggertrail reproduce --repro <this file>

CREATE TABLE articles (
  id INTEGER PRIMARY KEY,
  headline TEXT,
  summary TEXT,
  body TEXT
);
CREATE VIRTUAL TABLE articles_fts USING fts5(headline, summary, body, content='articles', content_rowid='id');
CREATE TRIGGER articles_ai AFTER INSERT ON articles BEGIN
  INSERT INTO articles_fts (rowid, headline, body) VALUES (new.id, new.headline, new.body);
END;
CREATE TRIGGER articles_ad AFTER DELETE ON articles BEGIN
  INSERT INTO articles_fts (articles_fts, rowid, headline, summary, body) VALUES ('delete', old.id, old.headline, old.summary, old.body);
END;
CREATE TRIGGER articles_au AFTER UPDATE ON articles BEGIN
  INSERT INTO articles_fts (articles_fts, rowid, headline, summary, body) VALUES ('delete', old.id, old.headline, old.summary, old.body);
  INSERT INTO articles_fts (rowid, headline, summary, body) VALUES (new.id, new.headline, new.summary, new.body);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "articles" ("id", "headline", "summary", "body") VALUES (10, 'gamma alpine', 'alpine alpha', 'alphabet');

-- verification (expects an error when the index has drifted)
INSERT INTO "articles_fts" ("articles_fts", rank) VALUES ('integrity-check', 1);
