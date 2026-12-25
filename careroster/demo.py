"""A made-up aged care home. Every name and number here is invented."""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from typing import Any

FIRST = [
    "Aisha",
    "Ben",
    "Carla",
    "Dev",
    "Elena",
    "Farid",
    "Grace",
    "Hugo",
    "Imani",
    "Jonah",
    "Kavya",
    "Liam",
    "Mei",
    "Noah",
    "Olive",
    "Pavel",
    "Quinn",
    "Rosa",
    "Sam",
    "Tara",
    "Umar",
    "Vera",
    "Will",
    "Xin",
    "Yara",
    "Zane",
    "Anya",
    "Bram",
    "Chloe",
    "Dina",
    "Eli",
    "Freya",
    "Gita",
    "Hana",
    "Ivan",
    "Jade",
    "Kofi",
    "Lena",
    "Marco",
    "Nadia",
]
TIMES = {"morning": (7, 15), "afternoon": (15, 23), "night": (23, 31)}


def build(workers: int = 30, days: int = 14, seed: int = 1) -> dict[str, Any]:
    """A two-wing home. Staffing scales with the number of workers."""
    rng = random.Random(seed)
    start = date(2027, 2, 1)  # a Monday
    midnight = datetime.combine(start, datetime.min.time())
    wings = ["Banksia", "Wattle"]

    def at(day: int, hour: int) -> str:
        return (midnight + timedelta(days=day, hours=hour)).isoformat(timespec="minutes")

    people = []
    for i in range(workers):
        nurse, casual = i % 5 == 0, i % 4 == 3
        hours = 0 if casual else rng.choice([38, 45, 60])
        blocks = []
        for day in rng.sample(range(days), k=rng.randint(1, 3)):
            blocks.append([at(day, 0), at(day, 24)])
        name = FIRST[i % len(FIRST)] + ("" if i < len(FIRST) else f" {i // len(FIRST) + 1}")
        people.append(
            {
                "id": f"w{i + 1:02}",
                "name": name,
                "skills": ["RN", "carer"] if nurse else ["carer"],
                "hourly_rate": 48.0 if nurse else rng.choice([31.0, 32.5, 34.0]),
                "casual": casual,
                "contract_hours": hours,
                "max_hours": 76,
                "unavailable": blocks,
                "dislikes": rng.sample(["afternoon", "night", "weekend"], k=rng.randint(0, 2)),
                "areas": [rng.choice(wings)] if i % 6 else wings,
            }
        )

    # About 60% of everyone's possible hours, so it is tight but can be done.
    per_wing = max(1, round(workers / 15))
    shifts = []
    for day in range(days):
        for name, (begin, end) in TIMES.items():
            jobs = [("RN", "")]
            for wing in wings:
                carers = per_wing if name != "night" else max(1, per_wing - 1)
                jobs += [("carer", wing)] * carers
            for n, (skill, area) in enumerate(jobs, 1):
                shifts.append(
                    {
                        "id": f"d{day + 1:02}-{name}-{n}",
                        "start": at(day, begin),
                        "end": at(day, end),
                        "skill": skill,
                        "area": area,
                    }
                )
    return {"start": start.isoformat(), "days": days, "workers": people, "shifts": shifts}
