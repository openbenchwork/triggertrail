"""Delta debugging over generated application operations.

The minimizer works on whole :class:`~triggertrail.model.Op` objects: a
rollback transaction or a single statement is never split.
"""

from __future__ import annotations

from typing import Callable, Sequence

from .config import Config
from .model import MinimizeResult, Op
from .oracle import run_sequence
from .sqlgen import repro_statement_count

DEFAULT_BUDGET = 10


def expand_commit_txns(ops: Sequence[Op]) -> list[Op]:
    """Flatten committed transactions into individual statements before ddmin.

    A committed ``BEGIN ... COMMIT`` block has the same effect as its
    statements executed one by one, so splitting it gives ddmin finer-grained
    candidates (and lets a single statement inside the block survive alone).
    Rolled-back transactions stay atomic because their statements must not be
    separated from their BEGIN/ROLLBACK wrapper.
    """
    expanded: list[Op] = []
    for op in ops:
        if op.kind == "txn" and not op.rollback:
            expanded.extend(Op("sql", (statement,)) for statement in op.statements)
        else:
            expanded.append(op)
    return expanded


def _split(items: Sequence[Op], n: int) -> list[list[Op]]:
    size, extra = divmod(len(items), n)
    chunks: list[list[Op]] = []
    start = 0
    for i in range(n):
        end = start + size + (1 if i < extra else 0)
        chunks.append(list(items[start:end]))
        start = end
    return chunks


def ddmin(ops: Sequence[Op], predicate: Callable[[list[Op]], bool]) -> tuple[list[Op], int]:
    """Zeller's ddmin plus a final greedy single-op pass.

    Returns the 1-minimal subsequence and the number of predicate calls.
    """
    current = list(ops)
    calls = 0

    def test(candidate: list[Op]) -> bool:
        nonlocal calls
        calls += 1
        return predicate(candidate)

    granularity = 2
    while len(current) >= 2:
        chunks = _split(current, granularity)
        reduced = False
        start = 0
        for chunk in chunks:
            complement = current[:start] + current[start + len(chunk) :]
            if complement and test(complement):
                current = complement
                granularity = max(granularity - 1, 2)
                reduced = True
                break
            start += len(chunk)
        if not reduced:
            if granularity >= len(current):
                break
            granularity = min(len(current), granularity * 2)

    # Guarantee 1-minimality even if the chunking strategy skipped a case.
    changed = True
    while changed and len(current) > 1:
        changed = False
        for index in range(len(current)):
            candidate = current[:index] + current[index + 1 :]
            if candidate and test(candidate):
                current = candidate
                changed = True
                break
    return current, calls


def minimize_sequence(
    config: Config,
    ops: Sequence[Op],
    *,
    target_kind: str | None = None,
    budget: int = DEFAULT_BUDGET,
) -> MinimizeResult:
    """Shrink ``ops`` to a shortest subsequence that still reproduces ``target_kind``.

    A candidate only counts as interesting when no application statement is
    blocked by a SQL error and the oracle reports the same finding kind
    (``integrity`` or ``query``) as the original sequence.
    """
    if budget < 1:
        raise ValueError("budget must be >= 1")
    baseline = run_sequence(config, ops)
    if baseline.finding is None:
        detail = f" (blocked by SQL error: {baseline.blocked_error})" if baseline.blocked_error else ""
        raise ValueError(f"{config.id}: sequence does not reproduce a finding{detail}")
    kind = target_kind or baseline.finding.kind

    def predicate(candidate: list[Op]) -> bool:
        result = run_sequence(config, candidate)
        return result.blocked_error is None and result.finding is not None and result.finding.kind == kind

    minimized, calls = ddmin(expand_commit_txns(ops), predicate)
    return MinimizeResult(
        original_ops=len(ops),
        minimized_ops=tuple(minimized),
        original_statements=repro_statement_count(ops),
        minimized_statements=repro_statement_count(minimized),
        checks=calls,
        budget=budget,
    )


__all__ = ["DEFAULT_BUDGET", "ddmin", "expand_commit_txns", "minimize_sequence"]
