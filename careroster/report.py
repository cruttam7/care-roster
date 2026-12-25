"""A roster as one self-contained HTML page: no scripts, no downloads, prints well."""

from __future__ import annotations

from datetime import timedelta
from html import escape

from .cost import summarise
from .cover import explain_unfilled
from .model import Problem, Roster, Shift, Worker, kind
from .rules import check

CSS = """
:root{--ink:#1c2a2e;--soft:#5d6d72;--line:#dbe3e2;--paper:#fff;--weekend:#f3f6f4;
--morning:#fbe3a4;--afternoon:#f3b9a0;--night:#bccbe8;--bad:#a32d1c}
*{box-sizing:border-box}
body{margin:0;padding:28px;color:var(--ink);background:var(--paper);
font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
h1{font-size:22px;margin:0 0 2px}h2{font-size:16px;margin:28px 0 8px}
p{margin:0 0 14px;color:var(--soft)}
dl{display:flex;flex-wrap:wrap;gap:10px 34px;margin:18px 0}
dt{color:var(--soft);font-size:12px}dd{margin:0;font-size:20px;font-weight:650;
font-variant-numeric:tabular-nums}
.bad{color:var(--bad)}.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid var(--line);padding:4px 5px;text-align:center;white-space:nowrap}
thead th{font-size:12px;font-weight:600;color:var(--soft)}
th.name{text-align:left;position:sticky;left:0;background:var(--paper);font-weight:600}
th.name small{display:block;font-weight:400;color:var(--soft)}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.we{background:var(--weekend)}
.s{display:block;min-width:46px;border-radius:4px;padding:3px 4px;font-size:12px;font-weight:600}
.s small{display:block;font-weight:400;font-size:10px}
.morning{background:var(--morning)}.afternoon{background:var(--afternoon)}
.night{background:var(--night)}
.key span{display:inline-block;padding:2px 9px;border-radius:4px;margin-right:6px;color:var(--ink)}
li{margin:3px 0}
@media print{body{padding:0}*{print-color-adjust:exact}}
"""


def _cell(problem: Problem, shift: Shift) -> str:
    times = f"{problem.clock(shift.start):%H:%M} to {problem.clock(shift.end):%H:%M}"
    where = shift.area or shift.skill
    title = escape(f"{times}, {shift.skill}{', ' + shift.area if shift.area else ''}", quote=True)
    letter = {"morning": "AM", "afternoon": "PM", "night": "N"}[kind(shift)]
    return (
        f'<span class="s {kind(shift)}" title="{title}">{letter}'
        f"<small>{escape(where)}</small></span>"
    )


def _row(problem: Problem, worker: Worker, held: list[Shift]) -> str:
    cells = []
    for day in range(problem.days):
        inside = "".join(_cell(problem, s) for s in held if s.day == day)
        weekend = ' class="we"' if problem.weekday(day * 1440) >= 5 else ""
        cells.append(f"<td{weekend}>{inside}</td>")
    hours = sum(s.paid_minutes for s in held) / 60
    contract = "casual" if worker.casual else f"{worker.contract_minutes / 60:g} h contract"
    role = "RN" if "RN" in worker.skills else ", ".join(sorted(worker.skills))
    return (
        f'<tr><th class="name" scope="row">{escape(worker.name)}'
        f"<small>{escape(role)}, {contract}</small></th>"
        f'{"".join(cells)}<td class="num">{hours:g}</td></tr>'
    )


def render(problem: Problem, roster: Roster, title: str = "Roster") -> str:
    held: dict[str, list[Shift]] = {w.id: [] for w in problem.workers}
    for shift in sorted(problem.shifts, key=lambda s: s.start):
        if shift.id in roster:
            held[roster[shift.id]].append(shift)

    s = summarise(problem, roster)
    broken = check(problem, roster)
    last = problem.start + timedelta(days=problem.days - 1)
    heads = "".join(
        f"<th{' class=we' if (problem.start + timedelta(days=d)).weekday() >= 5 else ''}>"
        f"{problem.start + timedelta(days=d):%a<br>%d}</th>"
        for d in range(problem.days)
    )
    figures = [
        ("Shifts filled", f"{s.filled} of {len(problem.shifts)}", s.unfilled > 0),
        ("Rules broken", str(len(broken)), bool(broken)),
        ("Wages", f"${s.wages:,.0f}", False),
        ("Contract hours missed", f"{s.contract_shortfall_hours:g}", False),
        ("Disliked shifts", str(s.disliked), False),
        ("Most weekend shifts, one person", str(s.most_weekend_shifts), False),
    ]
    stats = "".join(
        f"<div><dt>{k}</dt><dd{' class=bad' if bad else ''}>{v}</dd></div>" for k, v, bad in figures
    )
    extra = ""
    if s.unfilled:
        items = "".join(
            f"<li><b>{escape(problem.label(shift))}</b>, {escape(shift.skill)} "
            f"{escape(shift.area)}: {escape(_reasons(why))}</li>"
            for shift, why in explain_unfilled(problem, roster)
        )
        extra += f"<h2>Still to fill</h2><ul>{items}</ul>"
    if broken:
        extra += (
            "<h2 class=bad>Rules broken</h2><ul>"
            + "".join(f"<li>{escape(b)}</li>" for b in broken)
            + "</ul>"
        )
    rows = "".join(_row(problem, w, held[w.id]) for w in problem.workers)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title><style>{CSS}</style></head><body>
<h1>{escape(title)}</h1><p>{problem.start:%d %B %Y} to {last:%d %B %Y}</p>
<dl>{stats}</dl>
<p class="key"><span class="morning">AM</span><span class="afternoon">PM</span>\
<span class="night">N</span> Night shifts are shown on the day they start.</p>
<div class="scroll"><table><thead><tr><th class="name">Name</th>{heads}<th>Hours</th></tr></thead>
<tbody>{rows}</tbody></table></div>{extra}</body></html>
"""


def _reasons(tally: dict[str, int]) -> str:
    return ", ".join(f"{n} {reason}" for reason, n in tally.items()) or "nobody on the team"
