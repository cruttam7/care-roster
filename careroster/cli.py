from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import cover, demo, model, report, rules, solver
from .cost import summarise


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="careroster", description="Roster building and shift cover for care teams"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("demo", help="write a made-up care home to try things on")
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=30)
    p.add_argument("--seed", type=int, default=1)

    p = commands.add_parser("solve", help="build a roster")
    p.add_argument("problem", type=Path)
    p.add_argument("-o", "--output", type=Path, help="save the roster as JSON")
    p.add_argument("--html", type=Path, help="save a page you can print")
    p.add_argument("--steps", type=int, default=60_000)
    p.add_argument("--seed", type=int, default=0)

    p = commands.add_parser("check", help="list every rule a roster breaks")
    p.add_argument("problem", type=Path)
    p.add_argument("roster", type=Path)

    p = commands.add_parser("cover", help="who can take this shift?")
    p.add_argument("problem", type=Path)
    p.add_argument("roster", type=Path)
    p.add_argument("shift")
    p.add_argument("--top", type=int, default=5)

    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            args.output.write_text(
                json.dumps(demo.build(args.workers, seed=args.seed), indent=1) + "\n",
                encoding="utf-8",
            )
            print(f"wrote {args.output}")
            return 0
        problem = model.load(args.problem)
        if args.command == "solve":
            return _solve(problem, args)
        roster = _load_roster(problem, args.roster)
        if args.command == "check":
            return _check(problem, roster)
        return _cover(problem, roster, args.shift, args.top)
    except (model.InputError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _load_roster(problem: model.Problem, path: Path) -> model.Roster:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise model.InputError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(raw, dict):
        raise model.InputError(f"{path} should map shift ids to worker ids")
    for shift_id, worker_id in raw.items():
        if shift_id not in problem.shift_by_id:
            raise model.InputError(f"unknown shift {shift_id!r} in {path}")
        if worker_id not in problem.worker_by_id:
            raise model.InputError(f"unknown worker {worker_id!r} in {path}")
    return raw


def _solve(problem: model.Problem, args: argparse.Namespace) -> int:
    result = solver.solve(problem, args.steps, args.seed)
    s = summarise(problem, result.roster)
    print(f"filled {s.filled} of {len(problem.shifts)} shifts in {result.seconds:.1f} s")
    print(f"wages ${s.wages:,.0f}, disliked shifts {s.disliked}, rules broken 0")
    print(f"score {result.score:,.0f} (first draft was {result.greedy_score:,.0f})")
    for shift, why in cover.explain_unfilled(problem, result.roster):
        reasons = ", ".join(f"{n} {r}" for r, n in why.items())
        print(f"  UNFILLED {shift.id} {problem.label(shift)} {shift.skill}: {reasons}")
    if args.output:
        args.output.write_text(json.dumps(result.roster, indent=1) + "\n", encoding="utf-8")
    if args.html:
        args.html.write_text(report.render(problem, result.roster), encoding="utf-8")
    return 0 if not s.unfilled else 1


def _check(problem: model.Problem, roster: model.Roster) -> int:
    broken = rules.check(problem, roster)
    print("\n".join(broken) if broken else "no rules broken")
    return 1 if broken else 0


def _cover(problem: model.Problem, roster: model.Roster, shift_id: str, top: int) -> int:
    if shift_id not in problem.shift_by_id:
        raise model.InputError(f"unknown shift {shift_id!r}")
    found = cover.find(problem, roster, shift_id)
    shift = found.shift
    print(f"{shift.id}: {problem.label(shift)}, {shift.skill} {shift.area}".rstrip())
    away = roster.get(shift_id)
    if away:
        print(f"now: {problem.worker_by_id[away].name}")
    print(f"\n{len(found.options)} can cover")
    for n, o in enumerate(found.options[:top], 1):
        print(f"  {n}. {o.worker.name:<10} ${o.wage:>6.0f}  {'; '.join(o.notes)}".rstrip())
    print(f"\n{len(found.ruled_out)} cannot")
    for worker, reasons in found.ruled_out:
        print(f"  {worker.name:<10} {'; '.join(reasons)}")
    return 0 if found.options else 1


if __name__ == "__main__":
    raise SystemExit(main())
