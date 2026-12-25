"""Builds a roster in two steps.

1. Greedy: fill the shift with the fewest possible people first, so the hard ones
   are not left until everyone who could do them is busy.
2. Simulated annealing: keep making small changes. Better ones stay; worse ones
   sometimes stay early on, which lets it climb out of dead ends.

Every change is checked against the hard rules first, so the roster is legal at
every moment and the search can be stopped at any time.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from .cost import load_score, shift_score
from .model import Problem, Roster, Shift
from .rules import allowed

TEMPS = (1500.0, 150.0, 20.0)
"""Starting temperature of each round, in dollars. Each round begins from the best
roster so far. Hot rounds can cross big barriers; the last one tidies up."""

END_TEMP = 0.5


@dataclass(frozen=True, slots=True)
class Result:
    roster: Roster
    score: float
    greedy_score: float
    steps: int
    seconds: float


class _State:
    """A roster with running totals, so a change is scored without a full recount."""

    def __init__(self, problem: Problem) -> None:
        self.p = problem
        self.shifts = problem.shifts
        self.workers = problem.workers
        self.owner: list[int | None] = [None] * len(self.shifts)
        self.held: list[dict[int, Shift]] = [{} for _ in self.workers]
        self.minutes = [0] * len(self.workers)
        self.weekends = [0] * len(self.workers)
        self.is_weekend = [problem.is_weekend(s) for s in self.shifts]
        self.able = [
            [w for w, worker in enumerate(self.workers) if allowed(problem, worker, s, ())]
            for s in self.shifts
        ]
        self.pair = [
            {w: shift_score(problem, self.workers[w], s) for w in able}
            for s, able in zip(self.shifts, self.able, strict=True)
        ]
        self.score = len(self.shifts) * problem.weights.unfilled_shift + sum(
            self._load(w) for w in range(len(self.workers))
        )

    def _load(self, w: int) -> float:
        return load_score(self.p, self.workers[w], self.minutes[w], self.weekends[w])

    def can(self, s: int, w: int) -> bool:
        return allowed(self.p, self.workers[w], self.shifts[s], self.held[w].values())

    def add(self, s: int, w: int) -> None:
        before = self._load(w)
        self.owner[s] = w
        self.held[w][s] = self.shifts[s]
        self.minutes[w] += self.shifts[s].paid_minutes
        self.weekends[w] += self.is_weekend[s]
        self.score += self._load(w) - before + self.pair[s][w] - self.p.weights.unfilled_shift

    def remove(self, s: int) -> int | None:
        w = self.owner[s]
        if w is None:
            return None
        before = self._load(w)
        self.owner[s] = None
        del self.held[w][s]
        self.minutes[w] -= self.shifts[s].paid_minutes
        self.weekends[w] -= self.is_weekend[s]
        self.score += self._load(w) - before - self.pair[s][w] + self.p.weights.unfilled_shift
        return w

    def restore(self, owners: dict[int, int | None]) -> None:
        for s in owners:
            self.remove(s)
        for s, w in owners.items():
            if w is not None:
                self.add(s, w)


def _greedy(state: _State) -> None:
    waiting = set(range(len(state.shifts)))
    while waiting:
        options = {s: [w for w in state.able[s] if state.can(s, w)] for s in waiting}
        s = min(waiting, key=lambda i: (len(options[i]), state.shifts[i].start, i))
        waiting.remove(s)
        best, best_score = None, math.inf
        for w in options[s]:
            state.add(s, w)
            if state.score < best_score:
                best, best_score = w, state.score
            state.remove(s)
        if best is not None:
            state.add(s, best)


def _give(state: _State, rng: random.Random) -> dict[int, int | None] | None:
    """Give one shift to someone else, dropping whatever of theirs clashes."""
    s = rng.randrange(len(state.shifts))
    if not state.able[s]:
        return None
    w = rng.choice(state.able[s])
    if state.owner[s] == w:
        return None
    undo: dict[int, int | None] = {s: state.owner[s]}
    state.remove(s)
    if not state.can(s, w):
        shift, rest = state.shifts[s], state.p.rules.min_rest_minutes
        for other, held in list(state.held[w].items()):
            if held.start < shift.end + rest and shift.start < held.end + rest:
                undo[other] = w
                state.remove(other)
        # Still blocked by hours or days in a row: free up one more shift.
        if not state.can(s, w) and state.held[w]:
            other = rng.choice(list(state.held[w]))
            undo[other] = w
            state.remove(other)
        if not state.can(s, w):
            state.restore(undo)
            return None
    state.add(s, w)
    # Offer each dropped shift to whoever can take it most cheaply.
    for other in undo:
        if other == s:
            continue
        takers = [c for c in state.able[other] if state.can(other, c)]
        if takers:
            state.add(other, min(takers, key=lambda c: state.pair[other][c]))
    return undo


def _swap(state: _State, rng: random.Random) -> dict[int, int | None] | None:
    """Two people trade a shift."""
    if len(state.shifts) < 2:
        return None
    a, b = rng.sample(range(len(state.shifts)), 2)
    wa, wb = state.owner[a], state.owner[b]
    if wa is None or wb is None or wa == wb:
        return None
    if wb not in state.pair[a] or wa not in state.pair[b]:
        return None
    undo: dict[int, int | None] = {a: wa, b: wb}
    state.remove(a)
    state.remove(b)
    if not (state.can(a, wb) and state.can(b, wa)):
        state.restore(undo)
        return None
    state.add(a, wb)
    state.add(b, wa)
    return undo


def solve(
    problem: Problem, steps: int = 60_000, seed: int = 0, temps: tuple[float, ...] = TEMPS
) -> Result:
    """Same input and seed always give the same roster."""
    began = time.perf_counter()
    rng = random.Random(seed)
    state = _State(problem)
    _greedy(state)
    greedy_score = state.score
    best, best_owner = state.score, list(state.owner)

    per_round = max(1, steps // len(temps))
    for step in range(steps if state.shifts else 0):
        done, into = divmod(step, per_round)
        if into == 0 and step:
            state.restore(dict(enumerate(best_owner)))
        hot = temps[min(done, len(temps) - 1)]
        temp = hot * (END_TEMP / hot) ** (into / per_round)
        before = state.score
        undo = (_give if rng.random() < 0.6 else _swap)(state, rng)
        if undo is None:
            continue
        change = state.score - before
        if change > 0 and rng.random() >= math.exp(-change / temp):
            state.restore(undo)
        elif state.score < best - 1e-9:
            best, best_owner = state.score, list(state.owner)

    roster = {
        problem.shifts[s].id: problem.workers[w].id
        for s, w in enumerate(best_owner)
        if w is not None
    }
    return Result(roster, best, greedy_score, steps, time.perf_counter() - began)
