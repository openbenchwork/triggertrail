from __future__ import annotations

from triggertrail.config import Config
from triggertrail.tokens import DEFAULT_QUERIES, VOCAB, probe_queries


def _config(**overrides: object) -> Config:
    data: dict[str, object] = {
        "id": "t",
        "title": "T",
        "schema_sql": "-- schema",
        "main_table": "doc",
        "fts_table": "doc_fts",
        "rowid_column": "id",
        "writable_columns": ("body",),
        "tokenized_columns": ("body",),
    }
    data.update(overrides)
    return Config(**data)  # type: ignore[arg-type]


def test_vocab_has_overlapping_prefix_families() -> None:
    alp = [t for t in VOCAB if t.startswith("alp")]
    bet = [t for t in VOCAB if t.startswith("bet")]
    assert alp == ["alpha", "alpine", "alphabet"]
    assert bet == ["beta", "betamax"]
    assert len(set(VOCAB)) == len(VOCAB)


def test_default_queries_cover_tokens_prefixes_and_phrases() -> None:
    for token in VOCAB:
        assert token in DEFAULT_QUERIES
    assert "alp*" in DEFAULT_QUERIES
    assert "bet*" in DEFAULT_QUERIES
    assert '"alpha alpha"' in DEFAULT_QUERIES  # repeated-token phrase
    assert '"alpha beta"' in DEFAULT_QUERIES


def test_config_queries_override_defaults() -> None:
    cfg = _config(queries=("zeta", "zet*"))
    assert probe_queries(cfg) == ("zeta", "zet*")
    assert probe_queries(_config()) == DEFAULT_QUERIES
