from __future__ import annotations

from triggertrail.classify import classify_finding, is_error_value
from triggertrail.model import Finding, QueryDiff


def _diff(
    query: str = "alpha",
    kind: str = "rows",
    expected: object = (),
    actual: object = (),
    column: str | None = None,
) -> QueryDiff:
    return QueryDiff(query=query, kind=kind, column=column, expected=expected, actual=actual)


def test_integrity_only_is_structural_only() -> None:
    result = classify_finding(Finding("integrity", 2, "UPDATE ...", "database disk image is malformed", ()))
    assert result["class"] == "integrity-check-failed"
    assert result["search_impact"] == "structural-only"
    assert result["visible_wrong_answers"] is False
    assert result["query_diffs"] == 0


def test_integrity_with_row_difference_is_stale_or_missing() -> None:
    diffs = (_diff(expected=[], actual=[[11]]), _diff(kind="snippet", column="body", expected=[], actual=[[11, "x"]]))
    result = classify_finding(Finding("integrity", 3, "INSERT ...", "database disk image is malformed", diffs))
    assert result["class"] == "integrity-check-failed"
    assert result["search_impact"] == "stale-or-missing-results"
    assert result["row_diffs"] == 1 and result["snippet_diffs"] == 1
    assert result["visible_wrong_answers"] is True
    assert result["probe_queries"] == ["alpha"]


def test_integrity_with_query_error_is_query_error() -> None:
    error = {"error": "database disk image is malformed"}
    diffs = (_diff(expected=[[1, "x"]], actual=error, kind="snippet", column="title"),)
    result = classify_finding(Finding("integrity", 1, "DELETE ...", "database disk image is malformed", diffs))
    assert result["search_impact"] == "query-error"
    assert result["query_error_diffs"] == 1
    assert result["dangling_row_errors"] == 0
    assert is_error_value(error) and not is_error_value([])


def test_dangling_missing_row_error_is_counted() -> None:
    error = {"error": "fts5: missing row 1 from content table 'main'.'docs'"}
    diffs = (_diff(expected=[[1]], actual=error),)
    result = classify_finding(Finding("integrity", 1, "DELETE ...", "database disk image is malformed", diffs))
    assert result["search_impact"] == "query-error"
    assert result["dangling_row_errors"] == 1


def test_integrity_with_only_snippet_diff_is_snippet_mismatch() -> None:
    diffs = (_diff(kind="snippet", column="body", expected=[[1, "[alpha]"]], actual=[[1, "alpha"]]),)
    result = classify_finding(Finding("integrity", 1, "UPDATE ...", "database disk image is malformed", diffs))
    assert result["search_impact"] == "snippet-mismatch"
    assert result["visible_wrong_answers"] is False


def test_query_kind_without_integrity_error_is_its_own_class() -> None:
    diffs = (_diff(kind="snippet", column="body", expected=[[1, "[alpha]"]], actual=[[1, "alpha"]]),)
    result = classify_finding(Finding("query", 4, "UPDATE ...", None, diffs))
    assert result["class"] == "query-mismatch-without-integrity-error"
    assert result["search_impact"] == "snippet-mismatch"
    assert result["integrity_error"] is None
    error_only = classify_finding(Finding("query", 1, "x", None, (_diff(actual={"error": "boom"}),)))
    assert error_only["search_impact"] == "query-error"
