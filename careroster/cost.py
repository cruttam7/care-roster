"""Pay and the overall score the solver tries to lower."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from .model import Problem, Roster, Shift, Worker, kind


def wage(problem: Problem, worker: Worker, shift: Shift) -> float:
    """Base pay plus one shift loading: the weekend one, or else afternoon/night."""
    pay = problem.pay
    weekday = problem.weekday(shift.start)
    if weekday == 5:
        loading = pay.saturday
    elif weekday == 6:
        loading = pay.sunday
    else:
        loading = {"afternoon": pay.afternoon, "night": pay.night}.get(kind(shift), 0.0)
    if worker.casual:
        loading += pay.casual
    return shift.paid_minutes / 60 * worker.hourly_rate * (1 + loading)


def shift_score(problem: Problem, worker: Worker, shift: Shift) -> float:
    """Wage plus the penalties that depend only on this one pairing."""
    w = problem.weights
    score = wage(problem, worker, shift)
    if kind(shift) in worker.dislikes:
        score += w.disliked_shift
    if "weekend" in worker.dislikes and problem.is_weekend(shift):
        score += w.disliked_shift
    if shift.area and worker.areas and shift.area not in worker.areas:
        score += w.unfamiliar_area
    return score


def load_score(problem: Problem, worker: Worker, minutes: int, weekends: int) -> float:
    """Penalties that depend on a worker's whole load.

    Squaring the weekend count makes 2 + 2 weekend shifts cheaper than 4 + 0.
    """
    w = problem.weights
    short = max(0, worker.contract_minutes - minutes) / 60
    return short * w.contract_shortfall_per_hour + weekends**2 * w.weekend_imbalance


def worker_score(problem: Problem, worker: Worker, held: Collection[Shift]) -> float:
    return sum(shift_score(problem, worker, s) for s in held) + load_score(
        problem,
        worker,
        sum(s.paid_minutes for s in held),
        sum(problem.is_weekend(s) for s in held),
    )


@dataclass(frozen=True, slots=True)
class Summary:
    score: float
    wages: float
    filled: int
    unfilled: int
    disliked: int
    unfamiliar: int
    contract_shortfall_hours: float
    most_weekend_shifts: int


def summarise(problem: Problem, roster: Roster) -> Summary:
    held: dict[str, list[Shift]] = {w.id: [] for w in problem.workers}
    for shift_id, worker_id in roster.items():
        held[worker_id].append(problem.shift_by_id[shift_id])
    pairs = [(w, s) for w in problem.workers for s in held[w.id]]
    unfilled = len(problem.shifts) - len(roster)
    return Summary(
        score=sum(worker_score(problem, w, held[w.id]) for w in problem.workers)
        + unfilled * problem.weights.unfilled_shift,
        wages=sum(wage(problem, w, s) for w, s in pairs),
        filled=len(roster),
        unfilled=unfilled,
        disliked=sum(
            kind(s) in w.dislikes or ("weekend" in w.dislikes and problem.is_weekend(s))
            for w, s in pairs
        ),
        unfamiliar=sum(bool(s.area and w.areas and s.area not in w.areas) for w, s in pairs),
        contract_shortfall_hours=sum(
            max(0, w.contract_minutes - sum(s.paid_minutes for s in held[w.id])) / 60
            for w in problem.workers
        ),
        most_weekend_shifts=max(
            (sum(problem.is_weekend(s) for s in held[w.id]) for w in problem.workers), default=0
        ),
    )
