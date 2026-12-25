"""Someone called in sick. Who can cover, and who is the best choice?"""

from __future__ import annotations

from dataclasses import dataclass

from .cost import shift_score, wage
from .model import Problem, Roster, Shift, Worker, kind
from .rules import blockers


@dataclass(frozen=True, slots=True)
class Option:
    worker: Worker
    wage: float
    score: float
    notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Cover:
    shift: Shift
    options: list[Option]
    ruled_out: list[tuple[Worker, list[str]]]


def find(problem: Problem, roster: Roster, shift_id: str) -> Cover:
    """Rank everyone except the person now on the shift. Best choice first."""
    shift = problem.shift_by_id[shift_id]
    away = roster.get(shift_id)
    options, ruled_out = [], []
    for worker in problem.workers:
        if worker.id == away:
            continue
        held = [problem.shift_by_id[s] for s, w in roster.items() if w == worker.id]
        reasons = list(blockers(problem, worker, shift, held))
        if reasons:
            ruled_out.append((worker, reasons))
            continue

        hours = sum(s.paid_minutes for s in held)
        short = min(max(0, worker.contract_minutes - hours), shift.paid_minutes) / 60
        notes = []
        score = shift_score(problem, worker, shift)
        if short:
            score -= short * problem.weights.contract_shortfall_per_hour
            notes.append(f"still owed {short:g} contract hours")
        if shift.area and shift.area in worker.areas:
            notes.append(f"knows {shift.area}")
        elif shift.area and worker.areas:
            notes.append(f"new to {shift.area}")
        if kind(shift) in worker.dislikes:
            notes.append(f"prefers not to do {kind(shift)}s")
        if "weekend" in worker.dislikes and problem.is_weekend(shift):
            notes.append("prefers not to do weekends")
        if any(s.day == shift.day for s in held):
            notes.append("second shift that day")
        options.append(Option(worker, wage(problem, worker, shift), score, tuple(notes)))
    options.sort(key=lambda o: (o.score, o.worker.name))
    return Cover(shift, options, ruled_out)


def explain_unfilled(problem: Problem, roster: Roster) -> list[tuple[Shift, dict[str, int]]]:
    """For each empty shift, how many people each kind of reason rules out."""
    out = []
    for shift in problem.shifts:
        if shift.id in roster:
            continue
        tally: dict[str, int] = {}
        for _, reasons in find(problem, roster, shift.id).ruled_out:
            tally[_short(reasons[0])] = tally.get(_short(reasons[0]), 0) + 1
        out.append((shift, dict(sorted(tally.items(), key=lambda kv: -kv[1]))))
    return out


def _short(reason: str) -> str:
    for start, label in (
        ("not qualified", "not qualified"),
        ("not available", "not available"),
        ("already working", "already working"),
        ("only", "too little rest"),
        ("would reach", "at hours limit"),
        ("would work", "too many days in a row"),
    ):
        if reason.startswith(start):
            return label
    return reason
