from __future__ import annotations

import pytest

from triggertrail.corpus import builtin_configs
from triggertrail.runner import scan_corpus


@pytest.fixture(scope="session")
def corpus_scan() -> dict:
    """One full deterministic scan of the built-in corpus shared by live tests."""
    return scan_corpus(builtin_configs(), seeds=12, length=10, minimize=True, budget=10)


def result_for(doc: dict, config_id: str) -> dict:
    for result in doc["results"]:
        if result["id"] == config_id:
            return result
    raise KeyError(config_id)
