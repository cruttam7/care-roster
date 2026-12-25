"""How far is the solver from the best possible roster?

Writes the same problem as a mixed-integer program and lets HiGHS (through SciPy)
prove the optimum, then compares. Needs scipy: ``pip install -e .[dev]``.

    python benchmarks/exact.py
"""

from __future__ import annotations

import argparse
import time

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array

from careroster import cost, demo, model, rules, solver


def optimum(p: model.Problem, limit: float = 300) -> tuple[float, float]:
    """(best score found, proven lower bound)."""
    objective: list[float] = []
    integer: list[int] = []
    upper: list[float] = []

    def var(price: float, whole: bool, top: float = 1.0) -> int:
        objective.append(price)
        integer.append(int(whole))
        upper.append(top)
        return len(objective) - 1

    rows: list[tuple[dict[int, float], float, float]] = []
    x = {
        (s.id, w.id): var(cost.shift_score(p, w, s) - p.weights.unfilled_shift, True)
        for s in p.shifts
        for w in p.workers
        if rules.allowed(p, w, s, ())
    }
    for s in p.shifts:
        rows.append(({x[s.id, w.id]: 1 for w in p.workers if (s.id, w.id) in x}, 0, 1))

    rest = p.rules.min_rest_minutes
    ordered = sorted(p.shifts, key=lambda s: s.start)
    for w in p.workers:
        mine = [s for s in ordered if (s.id, w.id) in x]
        # Shifts that all clash with each other: at most one of them.
        for s in mine:
            clique = [t for t in mine if t.start <= s.start < t.end + rest]
            rows.append(({x[t.id, w.id]: 1 for t in clique}, 0, 1))
        minutes = {x[s.id, w.id]: float(s.paid_minutes) for s in mine}
        rows.append((minutes, 0, w.max_minutes))

        short = var(p.weights.contract_shortfall_per_hour / 60, False, np.inf)
        rows.append(({**minutes, short: 1}, w.contract_minutes, np.inf))

        # n squared = 1 + 3 + 5 + ... so each extra weekend shift costs more.
        weekend = [s for s in mine if p.is_weekend(s)]
        steps = {
            var(p.weights.weekend_imbalance * (2 * k + 1), False): -1.0 for k in range(len(weekend))
        }
        if weekend:
            rows.append(({**{x[s.id, w.id]: 1.0 for s in weekend}, **steps}, -np.inf, 0))

        worked = {d: var(0, True) for d in range(p.days)}
        for s in mine:
            rows.append(({x[s.id, w.id]: 1, worked[s.day]: -1}, -np.inf, 0))
        run = p.rules.max_days_in_row
        for d in range(p.days - run):
            rows.append(({worked[d + k]: 1 for k in range(run + 1)}, 0, run))

    entries = [(r, c, v) for r, (row, _, _) in enumerate(rows) for c, v in row.items()]
    r, c, v = zip(*entries, strict=True)
    matrix = coo_array((v, (r, c)), shape=(len(rows), len(objective))).tocsr()
    result = milp(
        objective,
        integrality=integer,
        bounds=Bounds(0, upper),
        constraints=LinearConstraint(matrix, [a for _, a, _ in rows], [b for _, _, b in rows]),
        options={"time_limit": limit, "mip_rel_gap": 1e-6},
    )
    if result.x is None:
        raise RuntimeError(result.message)
    fixed = len(p.shifts) * p.weights.unfilled_shift
    return result.fun + fixed, result.mip_dual_bound + fixed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", type=int, nargs="+", default=[10, 20, 30, 45, 60])
    parser.add_argument("--steps", type=int, default=60_000)
    parser.add_argument("--limit", type=float, default=120)
    args = parser.parse_args()
    print("| Workers | Shifts | Greedy | Solver | Solver time | Best possible | Gap |")
    print("| ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for size in args.sizes:
        p = model.parse(demo.build(size))
        ours = solver.solve(p, args.steps)
        began = time.perf_counter()
        _, bound = optimum(p, args.limit)
        print(
            f"| {size} | {len(p.shifts)} | {ours.greedy_score:,.0f} | {ours.score:,.0f}"
            f" | {ours.seconds:.1f} s | {bound:,.0f} | {(ours.score / bound - 1):.2%} |"
            f" <!-- exact took {time.perf_counter() - began:.0f} s -->",
            flush=True,
        )


if __name__ == "__main__":
    main()
