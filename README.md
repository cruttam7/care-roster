# care-roster

[![CI](https://github.com/cruttam7/care-roster/actions/workflows/ci.yml/badge.svg)](https://github.com/cruttam7/care-roster/actions/workflows/ci.yml)

Builds rosters for care teams, and answers the 5 am question: **someone called in sick, who can cover?**

![A two-week roster for 30 staff, with morning, afternoon and night shifts in different colours](docs/roster.png)

- Fills a two-week roster of 182 shifts for 30 staff in under two seconds
- Never breaks a hard rule: qualifications, leave, 10 hours' rest, hours limits, days in a row
- Balances wages, promised contract hours, staff preferences and fair weekends
- Lands within 0.3% of the mathematically best roster in the benchmark below
- Explains itself: every "no" comes with a reason in plain words
- Pure Python with no dependencies

All names and numbers in the examples are made up.

## Try it

Needs Python 3.11 or newer.

```bash
git clone https://github.com/cruttam7/care-roster && cd care-roster
pip install -e .

careroster demo home.json                                  # a made-up care home
careroster solve home.json -o roster.json --html roster.html
careroster cover home.json roster.json d06-morning-2       # who can take this shift?
```

The last command prints:

```text
d06-morning-2: Sat 06 Feb 07:00-15:00, carer Banksia
now: Imani

7 can cover
  1. Bram       $   407  knows Banksia
  2. Dev        $   407  knows Banksia
  3. Tara       $   407  knows Banksia; prefers not to do weekends
  4. Hugo       $   427  knows Banksia; prefers not to do weekends

22 cannot
  Aisha      already working Sat 06 Feb 07:00-15:00
  Ben        only 0 h rest from Sat 06 Feb 15:00-23:00 (needs 10 h)
  Carla      only 0 h rest from Fri 05 Feb 23:00-07:00 (needs 10 h); only 8 h rest from Sat 06 Feb 23:00-07:00 (needs 10 h); would reach 82.5 h (limit 76 h)
  Elena      only 0 h rest from Sat 06 Feb 15:00-23:00 (needs 10 h)
  Grace      not available
  Jonah      only 0 h rest from Sat 06 Feb 15:00-23:00 (needs 10 h)
  Kavya      only 8 h rest from Fri 05 Feb 15:00-23:00 (needs 10 h); only 0 h rest from Sat 06 Feb 15:00-23:00 (needs 10 h); would reach 82.5 h (limit 76 h)
  ...
```

## How close to perfect is it?

[`benchmarks/exact.py`](benchmarks/exact.py) writes the same roster as a mixed-integer program and has
the HiGHS solver prove the lowest possible score. Lower is better.

| Staff | Shifts | First draft | care-roster | Time | Best possible | Gap | Exact solver time |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 126 | 193,312 | 165,325 | 0.8 s | 165,049 | 0.17% | 0 s |
| 20 | 126 | 74,812 | 56,886 | 0.8 s | 56,786 | 0.18% | 0 s |
| 30 | 182 | 64,935 | 63,958 | 1.3 s | 63,889 | 0.11% | 1 s |
| 45 | 266 | 93,469 | 91,586 | 2.6 s | 91,406 | 0.20% | 1 s |
| 60 | 350 | 122,485 | 119,711 | 4.5 s | 119,409 | 0.25% | 7 s |

**An honest note:** at these sizes the exact solver is about as fast and gives a perfect answer. The search
here earns its place in other ways. It needs nothing installed, it can be stopped at any moment and still
hand back a legal roster, and a new rule is a few lines of Python instead of new algebra. If you can install
SciPy and your rules fit a linear model, use the exact one.

## How it works

1. **First draft.** Fill the shift that the fewest people can do, then the next, so hard shifts are not
   left until last.
2. **Improve.** Simulated annealing makes thousands of small changes: give a shift to someone else, or
   have two people trade. It keeps improvements, and early on it accepts some worse steps to escape dead ends.
3. **Three rounds, hot to cool.** One round was not enough. A brute-force test found a six-shift roster
   where the search got stuck on second best, so it now restarts from its best roster at different temperatures.

Every change is checked against the hard rules before it is made, so there is never an illegal roster to repair.

| File | Job |
| --- | --- |
| [`model.py`](careroster/model.py) | Staff, shifts, settings, reading JSON |
| [`rules.py`](careroster/rules.py) | Hard rules, and the reason when one is broken |
| [`cost.py`](careroster/cost.py) | Pay and the score |
| [`solver.py`](careroster/solver.py) | First draft and search |
| [`cover.py`](careroster/cover.py) | Ranks people for a sick call, explains empty shifts |
| [`report.py`](careroster/report.py) | The printable page |

## How it is tested

- **Against brute force:** on 12 small rosters, every possible roster is tried, and the solver must match the best.
- **Two rule checkers, one truth:** the fast check the solver uses is compared with the explained check
  people see, on 3,000 random cases.
- **Running totals:** the score kept during the search must equal a count from scratch.

```bash
pip install -e ".[dev]"
pytest && ruff check . && mypy
```

## Limits

- **Pay loadings are examples, not pay advice.** They are simple percentages in [`model.py`](careroster/model.py).
  Real awards also have overtime, broken shifts, allowances and public holidays.
- It covers one roster period and does not look at the last shift of the period before.
- Break times are a fixed 30 minutes unless a shift says otherwise.

## About

A project by [Uttam Dhakal](https://github.com/cruttam7), who works in aged care and has a Bachelor of IT.
The code was written with Claude, an AI assistant.

[MIT licence](LICENSE)
