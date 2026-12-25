"""The things a roster is made of, and how they are read from JSON.

Times are whole minutes from midnight on the first day of the roster. That keeps
overnight shifts and rest gaps as plain subtraction.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any

DAY = 24 * 60


class InputError(ValueError):
    """The roster file is wrong in a way the person can fix."""


@dataclass(frozen=True, slots=True)
class Shift:
    id: str
    start: int
    end: int
    skill: str
    area: str = ""
    break_minutes: int = 30

    @property
    def day(self) -> int:
        return self.start // DAY

    @property
    def paid_minutes(self) -> int:
        return self.end - self.start - self.break_minutes


@dataclass(frozen=True, slots=True)
class Worker:
    id: str
    name: str
    skills: frozenset[str]
    hourly_rate: float
    casual: bool = False
    contract_minutes: int = 0
    """Hours a permanent worker is promised over the roster."""
    max_minutes: int = 76 * 60
    unavailable: tuple[tuple[int, int], ...] = ()
    """Blocks of time this person cannot work."""
    dislikes: frozenset[str] = frozenset()
    """Shift kinds they would rather avoid: morning, afternoon, night, weekend."""
    areas: frozenset[str] = frozenset()
    """Areas where they already know the residents."""


@dataclass(frozen=True, slots=True)
class Rules:
    min_rest_minutes: int = 10 * 60
    max_days_in_row: int = 6


@dataclass(frozen=True, slots=True)
class Pay:
    """Loadings on the base rate. Example values, not legal advice: set your own."""

    afternoon: float = 0.10
    night: float = 0.15
    saturday: float = 0.50
    sunday: float = 0.75
    casual: float = 0.25


@dataclass(frozen=True, slots=True)
class Weights:
    """What one unit of each problem is worth, in dollars."""

    unfilled_shift: float = 5000.0
    contract_shortfall_per_hour: float = 60.0
    disliked_shift: float = 25.0
    unfamiliar_area: float = 15.0
    weekend_imbalance: float = 20.0


@dataclass(frozen=True)
class Problem:
    start: date
    days: int
    workers: tuple[Worker, ...]
    shifts: tuple[Shift, ...]
    rules: Rules = field(default_factory=Rules)
    pay: Pay = field(default_factory=Pay)
    weights: Weights = field(default_factory=Weights)

    @cached_property
    def worker_by_id(self) -> dict[str, Worker]:
        return {w.id: w for w in self.workers}

    @cached_property
    def shift_by_id(self) -> dict[str, Shift]:
        return {s.id: s for s in self.shifts}

    def weekday(self, minute: int) -> int:
        """0 = Monday."""
        return (self.start.weekday() + minute // DAY) % 7

    def is_weekend(self, shift: Shift) -> bool:
        return self.weekday(shift.start) >= 5

    def clock(self, minute: int) -> datetime:
        return datetime.combine(self.start, datetime.min.time()) + timedelta(minutes=minute)

    def label(self, shift: Shift) -> str:
        start, end = self.clock(shift.start), self.clock(shift.end)
        return f"{start:%a %d %b %H:%M}-{end:%H:%M}"


Roster = dict[str, str]
"""Shift id -> worker id. A shift that is missing is unfilled."""


def kind(shift: Shift) -> str:
    """morning, afternoon or night, by when the shift starts and ends."""
    start = shift.start % DAY
    if start >= 18 * 60 or start < 4 * 60:
        return "night"
    # Finishing after 6 pm makes it an afternoon shift.
    return "afternoon" if shift.end - shift.day * DAY > 18 * 60 else "morning"


# ---------- JSON ----------


def load(path: Path) -> Problem:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise InputError(f"{path} is not valid JSON: {error}") from error
    return parse(raw)


def parse(raw: dict[str, Any]) -> Problem:
    try:
        start = date.fromisoformat(raw["start"])
        days = int(raw["days"])
        workers = tuple(_worker(w, start) for w in raw["workers"])
        shifts = tuple(_shift(s, start) for s in raw["shifts"])
        problem = Problem(
            start,
            days,
            workers,
            shifts,
            Rules(**raw.get("rules", {})),
            Pay(**raw.get("pay", {})),
            Weights(**raw.get("weights", {})),
        )
    except KeyError as error:
        raise InputError(f"missing field {error}") from error
    except (TypeError, ValueError) as error:
        raise InputError(str(error)) from error

    for name, ids in (("worker", [w.id for w in workers]), ("shift", [s.id for s in shifts])):
        repeated = {i for i in ids if ids.count(i) > 1}
        if repeated:
            raise InputError(f"{name} id used twice: {', '.join(sorted(repeated))}")
    for s in shifts:
        if not s.start < s.end:
            raise InputError(f"shift {s.id} ends before it starts")
        if not 0 <= s.day < days:
            raise InputError(f"shift {s.id} is outside the roster dates")
    return problem


def _minute(text: str, start: date) -> int:
    moment = datetime.fromisoformat(text)
    return int((moment - datetime.combine(start, datetime.min.time())).total_seconds() // 60)


def _shift(raw: dict[str, Any], start: date) -> Shift:
    return Shift(
        id=str(raw["id"]),
        start=_minute(raw["start"], start),
        end=_minute(raw["end"], start),
        skill=raw["skill"],
        area=raw.get("area", ""),
        break_minutes=int(raw.get("break_minutes", 30)),
    )


def _worker(raw: dict[str, Any], start: date) -> Worker:
    return Worker(
        id=str(raw["id"]),
        name=raw["name"],
        skills=frozenset(raw["skills"]),
        hourly_rate=float(raw["hourly_rate"]),
        casual=bool(raw.get("casual", False)),
        contract_minutes=round(float(raw.get("contract_hours", 0)) * 60),
        max_minutes=round(float(raw.get("max_hours", 76)) * 60),
        unavailable=tuple(
            (_minute(a, start), _minute(b, start)) for a, b in raw.get("unavailable", [])
        ),
        dislikes=frozenset(raw.get("dislikes", [])),
        areas=frozenset(raw.get("areas", [])),
    )
