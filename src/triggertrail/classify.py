"""Classification of oracle findings for reports and tests."""

from __future__ import annotations

from typing import Any

from .model import Finding

# Error messages FTS5 integrity-check(rank=1) has been observed to raise when the
# index and the external content table disagree (SQLite 3.46-3.53).
INTEGRITY_ERROR_MARKERS: tuple[str, ...] = ("database disk image is malformed", "fts5: checksum mismatch")


def is_error_value(value: Any) -> bool:
    return isinstance(value, dict) and "error" in value


def is_integrity_check_error(message: str | None) -> bool:
    """True for the FTS5 integrity-check error strings observed in this project."""
    if not message:
        return False
    lowered = message.lower()
    return any(marker in lowered for marker in INTEGRITY_ERROR_MARKERS)


def classify_finding(finding: Finding) -> dict[str, Any]:
    """Summarise a finding into a class, search impact and diff counters.

    ``class`` is one of:

    - ``integrity-check-failed``: FTS5 ``integrity-check`` with ``rank=1`` raised.
    - ``query-mismatch-without-integrity-error``: integrity-check passed but
      ``MATCH`` or ``snippet()`` output differs from the rebuilt reference.

    ``search_impact`` is the strongest user-visible symptom observed:

    - ``query-error``: a MATCH/snippet query itself raised (e.g. dangling rowid).
    - ``stale-or-missing-results``: rowid results differ from the reference.
    - ``snippet-mismatch``: rowids agree but snippet text differs.
    - ``structural-only``: integrity-check failed but probe queries agreed.
    """
    diffs = finding.query_diffs
    row_diffs = [d for d in diffs if d.kind == "rows"]
    snippet_diffs = [d for d in diffs if d.kind == "snippet"]
    query_errors = [d for d in diffs if is_error_value(d.actual)]
    dangling_errors = [
        d for d in query_errors if isinstance(d.actual, dict) and "missing row" in str(d.actual.get("error", ""))
    ]
    if finding.kind == "integrity":
        finding_class = "integrity-check-failed"
        if query_errors:
            impact = "query-error"
        elif row_diffs:
            impact = "stale-or-missing-results"
        elif snippet_diffs:
            impact = "snippet-mismatch"
        else:
            impact = "structural-only"
    else:
        finding_class = "query-mismatch-without-integrity-error"
        if query_errors:
            impact = "query-error"
        elif row_diffs:
            impact = "stale-or-missing-results"
        else:
            impact = "snippet-mismatch"
    return {
        "class": finding_class,
        "integrity_error": finding.integrity_error,
        "search_impact": impact,
        "query_diffs": len(diffs),
        "row_diffs": len(row_diffs),
        "snippet_diffs": len(snippet_diffs),
        "query_error_diffs": len(query_errors),
        "dangling_row_errors": len(dangling_errors),
        "visible_wrong_answers": bool(query_errors or row_diffs),
        "probe_queries": sorted({d.query for d in diffs}),
    }
