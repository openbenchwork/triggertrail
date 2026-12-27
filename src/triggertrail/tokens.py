"""Token vocabulary and probe queries shared by the generator and the oracle."""

from __future__ import annotations

from .config import Config

# Substring/prefix-overlapping tokens: alpha/alpine/alphabet share "alp", beta/betamax share "bet".
VOCAB: tuple[str, ...] = ("alpha", "alpine", "alphabet", "beta", "betamax", "gamma", "delta")

# Single-token queries plus prefix queries plus phrase queries (repeated token included).
DEFAULT_QUERIES: tuple[str, ...] = VOCAB + ("alp*", "bet*", '"alpha beta"', '"alpha alpha"')


def probe_queries(config: Config) -> tuple[str, ...]:
    """Queries compared between the application FTS index and the rebuilt reference."""
    if config.queries:
        return tuple(config.queries)
    return DEFAULT_QUERIES
