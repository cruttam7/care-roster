"""Hard rules. A roster that breaks one of these must never be published.

``blockers`` answers "why can't this person do this shift?" in plain words. The
solver, the checker and the cover finder all call it, so they cannot disagree.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from .model import DAY, Problem, Roster, Shift, Worker


def blockers(
    problem: Problem, worker: Worker, shift: Shift, held: Iterable[Shift]
) -> Iterator[str]:
    """Every reason ``worker`` cannot take ``shift`` on top of ``held``."""
    held = [s for s in held if s.id != shift.id]
    rules = problem.rules

    if shift.skill not in worker.skills:
        yield f"not qualified as {shift.skill}"
    if any(a < shift.end and shift.start < b for a, b in worker.unavailable):
        yield "not available"

    for other in held:
        if other.start < shift.end and shift.start < other.end:
            yield f"already working {problem.label(other)}"
            continue
        gap = shift.start - other.end if other.end <= shift.start else other.start - shift.end
        if gap < rules.min_rest_minutes:
            yield (
                f"only {gap / 60:g} h rest from {problem.label(other)}"
                f" (needs {rules.min_rest_minutes / 60:g} h)"
            )

    total = shift.paid_minutes + sum(s.paid_minutes for s in held)
    if total > worker.max_minutes:
        yield f"would reach {total / 60:g} h (limit {worker.max_minutes / 60:g} h)"

    run = _run_length({s.day for s in held} | {shift.day}, shift.day)
    if run > rules.max_days_in_row:
        yield f"would work {run} days in a row (limit {rules.max_days_in_row})"


def allowed(problem: Problem, worker: Worker, shift: Shift, held: Iterable[Shift]) -> bool:
    """Fast yes/no version of ``blockers`` for the solver's inner loop."""
    start, end = shift.start, shift.end
    rest = problem.rules.min_rest_minutes
    total = shift.paid_minutes
    days = {start // DAY}
    for s in held:
        if s.id == shift.id:
            continue
        if s.start < end + rest and start < s.end + rest:
            return False
        total += s.paid_minutes
        days.add(s.start // DAY)
    return (
        total <= worker.max_minutes
        and shift.skill in worker.skills
        and _run_length(days, shift.day) <= problem.rules.max_days_in_row
        and not any(a < end and start < b for a, b in worker.unavailable)
    )


def _run_length(days: set[int], around: int) -> int:
    first = last = around
    while first - 1 in days:
        first -= 1
    while last + 1 in days:
        last += 1
    return last - first + 1


def check(problem: Problem, roster: Roster) -> list[str]:
    """Every broken rule in a finished roster. Empty means safe to publish."""
    found = []
    for worker in problem.workers:
        held = [problem.shift_by_id[s] for s, w in roster.items() if w == worker.id]
        for shift in sorted(held, key=lambda s: s.start):
            for reason in blockers(problem, worker, shift, held):
                found.append(f"{worker.name}, {problem.label(shift)}: {reason}")
    return found
