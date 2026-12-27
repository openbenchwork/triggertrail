-- TriggerTrail standalone reproduction
-- config: articles_update_swaps_summary_body
-- title: Three-column update trigger swaps summary and body
-- role: defect
-- category: column-mapping
-- write-sequence statements: 3
-- first divergence: integrity at step 1: INSERT OR REPLACE INTO "articles" ("id", "headline", "summary", "body") VALUES (8, 'betamax beta', 'betamax betamax delta', NULL);
-- integrity-check(rank=1) error: database disk image is malformed
-- rows for MATCH 'alphabet': expected [], actual [[8]]
-- snippet(headline) for MATCH 'alphabet': expected [], actual [[8, 'betamax [beta]']]
-- snippet(summary) for MATCH 'alphabet': expected [], actual [[8, 'betamax betamax delta']]
-- snippet(body) for MATCH 'alphabet': expected [], actual [[8, None]]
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
  INSERT INTO articles_fts (rowid, headline, summary, body) VALUES (new.id, new.headline, new.summary, new.body);
END;
CREATE TRIGGER articles_ad AFTER DELETE ON articles BEGIN
  INSERT INTO articles_fts (articles_fts, rowid, headline, summary, body) VALUES ('delete', old.id, old.headline, old.summary, old.body);
END;
CREATE TRIGGER articles_au AFTER UPDATE ON articles BEGIN
  INSERT INTO articles_fts (articles_fts, rowid, headline, summary, body) VALUES ('delete', old.id, old.headline, old.body, old.summary);
  INSERT INTO articles_fts (rowid, headline, summary, body) VALUES (new.id, new.headline, new.body, new.summary);
END;

-- write sequence
PRAGMA recursive_triggers = OFF;
INSERT INTO "articles" ("id", "headline", "summary", "body") VALUES (8, 'delta alphabet', 'beta', NULL);
INSERT OR REPLACE INTO "articles" ("id", "headline", "summary", "body") VALUES (8, 'betamax beta', 'betamax betamax delta', NULL);

-- verification (expects an error when the index has drifted)
INSERT INTO "articles_fts" ("articles_fts", rank) VALUES ('integrity-check', 1);
