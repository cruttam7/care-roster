from __future__ import annotations

import itertools
import json
import random
from datetime import date
from pathlib import Path

import pytest

from careroster import cost, cover, demo, model, report, rules, solver
from careroster.cli import main
from careroster.model import DAY, InputError, Problem, Shift, Worker

H = 60


def worker(id: str = "a", **kw: object) -> Worker:
    base: dict[str, object] = {
        "name": id.upper(),
        "skills": frozenset({"carer"}),
        "hourly_rate": 30.0,
    }
    return Worker(id=id, **(base | kw))  # type: ignore[arg-type]


def shift(id: str, day: int, start: int, end: int, skill: str = "carer", **kw: object) -> Shift:
    return Shift(id, day * DAY + start * H, day * DAY + end * H, skill, **kw)  # type: ignore[arg-type]


def problem(workers: list[Worker], shifts: list[Shift], **kw: object) -> Problem:
    return Problem(date(2027, 2, 1), 14, tuple(workers), tuple(shifts), **kw)  # type: ignore[arg-type]


# ---------- rules ----------


def reasons(w: Worker, target: Shift, *held: Shift) -> str:
    return "; ".join(rules.blockers(problem([w], [target, *held]), w, target, held))


def test_rest_between_shifts() -> None:
    late = shift("late", 0, 15, 23)
    assert "only 8 h rest" in reasons(worker(), shift("early", 1, 7, 15), late)
    assert reasons(worker(), shift("ok", 1, 9, 15), late) == ""  # exactly 10 h


def test_overnight_shift_blocks_next_morning() -> None:
    night = shift("night", 0, 23, 31)
    assert "rest" in reasons(worker(), shift("noon", 1, 12, 20), night)


def test_overlap_skill_leave_and_hours() -> None:
    target = shift("t", 0, 7, 15)
    assert "already working" in reasons(worker(), target, shift("o", 0, 9, 17))
    assert "not qualified as RN" in reasons(worker(), shift("t", 0, 7, 15, "RN"))
    assert "not available" in reasons(worker(unavailable=((14 * H, 20 * H),)), target)
    assert reasons(worker(unavailable=((15 * H, 20 * H),)), target) == ""
    assert "limit 7 h" in reasons(worker(max_minutes=7 * H), target)


def test_days_in_a_row_counts_both_sides() -> None:
    held = [shift(str(d), d, 7, 15) for d in (0, 1, 2, 4, 5, 6)]
    assert "7 days in a row" in reasons(worker(), shift("gap", 3, 7, 15), *held)


def test_fast_check_agrees_with_explained_check() -> None:
    """The solver uses ``allowed``; people see ``blockers``. They must never differ."""
    rng = random.Random(3)
    seen = {True: 0, False: 0}
    for _ in range(3000):
        shifts = []
        for i in range(8):
            day, start = rng.randrange(9), rng.choice([7, 9, 15, 23])
            shifts.append(shift(str(i), day, start, start + rng.choice([4, 8])))
        w = worker(max_minutes=rng.choice([20, 40, 76]) * H, unavailable=((DAY, 2 * DAY),))
        p = problem([w], shifts)
        held = rng.sample(shifts, k=rng.randint(0, 7))
        target = rng.choice(shifts)
        fast = rules.allowed(p, w, target, held)
        assert fast == (not list(rules.blockers(p, w, target, held)))
        seen[fast] += 1
    assert min(seen.values()) > 200


# ---------- pay ----------


@pytest.mark.parametrize(
    ("day", "start", "end", "casual", "expected"),
    [
        (0, 7, 15, False, 225.0),  # Monday morning, 7.5 paid hours at $30
        (0, 15, 23, False, 247.5),  # afternoon +10%
        (0, 23, 31, False, 258.75),  # night +15%
        (5, 7, 15, False, 337.5),  # Saturday +50%
        (6, 23, 31, False, 393.75),  # Sunday +75%, not stacked with night
        (6, 7, 15, True, 450.0),  # Sunday +75% and casual +25%
    ],
)
def test_wage(day: int, start: int, end: int, casual: bool, expected: float) -> None:
    w, s = worker(casual=casual), shift("s", day, start, end)
    assert cost.wage(problem([w], [s]), w, s) == pytest.approx(expected)


# ---------- solver ----------


def brute_force(p: Problem) -> float:
    choices = [None, *(w.id for w in p.workers)]
    best = float("inf")
    for owners in itertools.product(choices, repeat=len(p.shifts)):
        roster = {s.id: w for s, w in zip(p.shifts, owners, strict=True) if w}
        if not rules.check(p, roster):
            best = min(best, cost.summarise(p, roster).score)
    return best


@pytest.mark.parametrize("seed", range(12))
def test_finds_the_true_best_on_small_rosters(seed: int) -> None:
    rng = random.Random(seed)
    people = [
        worker(
            n,
            hourly_rate=rng.choice([28.0, 31.0, 36.0]),
            contract_minutes=rng.choice([0, 15 * H]),
            dislikes=frozenset(rng.sample(["night", "weekend", "afternoon"], 1)),
        )
        for n in "abc"
    ]
    shifts = []
    for i in range(6):
        start = rng.choice([7, 15, 23])
        shifts.append(shift(str(i), rng.randint(3, 6), start, start + 8))
    p = problem(people, shifts)
    assert solver.solve(p, 5000).score == pytest.approx(brute_force(p))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_full_size_roster_is_legal_and_scored_correctly(seed: int) -> None:
    p = model.parse(demo.build(20, seed=seed))
    result = solver.solve(p, 8000, seed)
    assert rules.check(p, result.roster) == []
    assert result.score <= result.greedy_score
    # The running total must match a count from scratch.
    assert result.score == pytest.approx(cost.summarise(p, result.roster).score)


def test_same_seed_same_roster() -> None:
    p = model.parse(demo.build(15))
    assert solver.solve(p, 3000, 5).roster == solver.solve(p, 3000, 5).roster


def test_impossible_shift_is_left_empty_and_explained() -> None:
    p = problem([worker("a"), worker("b")], [shift("rn", 0, 7, 15, "RN")])
    result = solver.solve(p, 100)
    assert result.roster == {}
    [(empty, why)] = cover.explain_unfilled(p, result.roster)
    assert (empty.id, why) == ("rn", {"not qualified": 2})


def test_empty_problem() -> None:
    assert solver.solve(problem([worker()], []), 100).roster == {}


# ---------- cover ----------


def test_cover_ranks_and_explains() -> None:
    target = shift("t", 1, 7, 15, area="Banksia")
    p = problem(
        [
            worker("sick"),
            worker("cheap", hourly_rate=28.0, areas=frozenset({"Wattle"})),
            worker("owed", hourly_rate=40.0, contract_minutes=30 * H),
            worker("tired"),
        ],
        [target, shift("late", 0, 15, 23)],
    )
    found = cover.find(p, {"t": "sick", "late": "tired"}, "t")
    # Paying someone hours they are already owed beats a lower rate.
    assert [o.worker.id for o in found.options] == ["owed", "cheap"]
    assert "still owed 7.5 contract hours" in found.options[0].notes
    assert "new to Banksia" in found.options[1].notes
    [(who, why)] = found.ruled_out
    assert who.id == "tired"
    assert "rest" in why[0]


# ---------- files and commands ----------


def test_bad_input_gives_a_clear_message() -> None:
    raw = demo.build(10)
    raw["shifts"][0]["end"] = raw["shifts"][0]["start"]
    with pytest.raises(InputError, match="ends before it starts"):
        model.parse(raw)
    raw = demo.build(10)
    raw["workers"][1]["id"] = raw["workers"][0]["id"]
    with pytest.raises(InputError, match="used twice"):
        model.parse(raw)
    with pytest.raises(InputError, match="missing field 'days'"):
        model.parse({"start": "2027-02-01"})


def test_report_escapes_names() -> None:
    p = problem([worker("a", name="<script>x</script>")], [shift("s", 0, 7, 15)])
    page = report.render(p, {"s": "a"})
    assert "<script>" not in page
    assert "&lt;script&gt;" in page


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    home, out, page = tmp_path / "home.json", tmp_path / "roster.json", tmp_path / "r.html"
    assert main(["demo", str(home), "--workers", "20"]) == 0
    code = main(["solve", str(home), "-o", str(out), "--html", str(page), "--steps", "3000"])
    roster = json.loads(out.read_text())
    assert code == (0 if len(roster) == 126 else 1)
    assert "<table>" in page.read_text()
    assert main(["check", str(home), str(out)]) == 0
    first = next(iter(roster))
    main(["cover", str(home), str(out), first])
    assert "can cover" in capsys.readouterr().out
    assert main(["cover", str(home), str(out), "nope"]) == 2
