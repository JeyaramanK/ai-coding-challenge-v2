"""Excel export: Summary, Scorecards, Token Analytics (with a native chart), Integrity Log."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference, ScatterChart, Series
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import challenges, sessions

_HEAD = PatternFill("solid", fgColor="1F2937")
_HEAD_FONT = Font(bold=True, color="FFFFFF")


def _safe(value: Any) -> Any:
    """Neutralise spreadsheet formula injection in free-text cells (CWE-1236)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _header(ws: Any, cols: list[str], widths: list[int]) -> None:
    ws.append(cols)
    for i, w in enumerate(widths, 1):
        cell = ws.cell(row=1, column=i)
        cell.fill, cell.font = _HEAD, _HEAD_FONT
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def build_workbook(challenge_id: str) -> bytes:
    ch = challenges.get(challenge_id)
    rows = sessions.list_for_challenge(challenge_id)
    details = [sessions.evaluator_detail(r["id"]) for r in rows]
    wb = Workbook()

    ws = wb.active
    ws.title = "Summary"
    _header(ws, ["Rank", "Candidate", "Profile", "Lang", "Total /100", "Prompt Quality /40", "Prompt Improvement /10",
                 "Test Cases /30", "Debug /20", "Tokens used", "% of budget", "Baseline tokens", "Tokens saved",
                 "Prompts", "Duration (min)", "Integrity events", "Overridden"],
            [6, 22, 20, 11, 11, 18, 22, 14, 11, 12, 12, 15, 13, 9, 14, 15, 11])
    for i, r in enumerate(rows, 1):
        ws.append([i, _safe(r["candidate_name"]), _safe(r["persona"] or ("synthetic" if r["synthetic"] else "live")), r["lang"],
                   r["total"], r["prompt_quality"], r["prompt_improvement"], r["test_cases"], r["debug"],
                   r["tokens_used"], round(r["tokens_used"] / ch["token_budget"], 3), r["baseline_tokens"],
                   r["saved_tokens"], r["prompts"], round(r["duration_s"] / 60, 1), r["integrity_events"],
                   "yes" if r["overridden"] else ""])
        ws.cell(row=i + 1, column=11).number_format = "0%"
    if rows:
        n = len(rows) + 1
        ws.conditional_formatting.add(f"E2:E{n}", ColorScaleRule(start_type="num", start_value=0, start_color="F8696B",
                                                                 mid_type="num", mid_value=60, mid_color="FFEB84",
                                                                 end_type="num", end_value=100, end_color="63BE7B"))
        ws.conditional_formatting.add(f"K2:K{n}", ColorScaleRule(start_type="num", start_value=0, start_color="63BE7B",
                                                                 end_type="num", end_value=1, end_color="F8696B"))
        chart = ScatterChart()
        chart.title = "Correctness vs AI usage"
        chart.x_axis.title = "Tokens used"
        chart.y_axis.title = "Total score"
        chart.style = 13
        series = Series(Reference(ws, min_col=5, min_row=2, max_row=n), Reference(ws, min_col=10, min_row=2, max_row=n),
                        title="Candidates")
        series.marker.symbol = "circle"
        series.graphicalProperties.line.noFill = True
        chart.series.append(series)
        chart.height, chart.width = 8, 16
        ws.add_chart(chart, f"B{n + 3}")
    meta = ws.max_row + 20
    ws.cell(row=meta, column=1, value="Challenge").font = Font(bold=True)
    ws.cell(row=meta, column=2, value=_safe(ch["title"]))
    ws.cell(row=meta + 1, column=1, value="Token budget").font = Font(bold=True)
    ws.cell(row=meta + 1, column=2, value=ch["token_budget"])
    ws.cell(row=meta + 2, column=1, value="Exported").font = Font(bold=True)
    ws.cell(row=meta + 2, column=2, value=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))

    sc = wb.create_sheet("Scorecards")
    _header(sc, ["Candidate", "Component", "Sub-score", "Score", "Max", "Reason", "Evidence"], [22, 20, 26, 8, 6, 90, 24])
    for d in details:
        card = d["score"]
        if not card:
            continue
        name = _safe(d["summary"]["candidate_name"])
        sc.append([name, "TOTAL", "", card["total"], 100, f"Override: {d['override']['note']}" if d["override"] else "", ""])
        sc.cell(row=sc.max_row, column=1).font = Font(bold=True)
        for c in card["components"]:
            sc.append([name, c["name"], "", c["score"], c["max"], "", ""])
            for s in c["subs"]:
                sc.append([name, c["name"], s["name"], s["score"], s["max"], _safe(s["reason"]), ", ".join(s["evidence"])])
                sc.cell(row=sc.max_row, column=6).alignment = Alignment(wrap_text=True, vertical="top")
        sc.append([])

    ta = wb.create_sheet("Token Analytics")
    _header(ta, ["Candidate", "Prompt #", "Phase", "Provider", "Input (uncached)", "Cached input", "Output",
                 "Charged to budget", "Naive baseline", "Saved", "Saving %", "Code sent as", "Latency ms", "Hints shown"],
            [22, 9, 8, 10, 15, 13, 9, 17, 14, 9, 10, 13, 11, 40])
    for d in details:
        for p in d["prompts"]:
            ta.append([_safe(d["summary"]["candidate_name"]), p["seq"], p["phase"], p["provider"], p["tokens_in"],
                       p["tokens_cached"], p["tokens_out"], p["total_tokens"], p["baseline_tokens"], p["saved_tokens"],
                       round(p["saved_tokens"] / p["baseline_tokens"], 3) if p["baseline_tokens"] else 0,
                       p["context_parts"]["code_mode"], p["latency_ms"], ", ".join(h["code"] for h in p["hints"])])
            ta.cell(row=ta.max_row, column=11).number_format = "0%"
    per = ta.max_row + 3
    ta.cell(row=per, column=1, value="Per candidate").font = Font(bold=True)
    ta.cell(row=per + 1, column=1, value="Candidate")
    ta.cell(row=per + 1, column=2, value="Tokens used")
    ta.cell(row=per + 1, column=3, value="Naive baseline")
    for i, r in enumerate(rows):
        ta.cell(row=per + 2 + i, column=1, value=_safe(r["candidate_name"]))
        ta.cell(row=per + 2 + i, column=2, value=r["tokens_used"])
        ta.cell(row=per + 2 + i, column=3, value=r["baseline_tokens"])
    if rows:
        bar = BarChart()
        bar.title = "Tokens used vs naive baseline"
        bar.type = "col"
        data = Reference(ta, min_col=2, max_col=3, min_row=per + 1, max_row=per + 1 + len(rows))
        cats = Reference(ta, min_col=1, min_row=per + 2, max_row=per + 1 + len(rows))
        bar.add_data(data, titles_from_data=True)
        bar.set_categories(cats)
        bar.height, bar.width = 8, 18
        ta.add_chart(bar, f"E{per}")

    ig = wb.create_sheet("Integrity Log")
    _header(ig, ["Candidate", "Event", "Detail", "Seconds into session"], [22, 22, 70, 20])
    for d in details:
        started = d["snapshots"][0]["created_at"] if d["snapshots"] else 0
        for e in d["integrity"]:
            ig.append([_safe(d["summary"]["candidate_name"]), e["type"], _safe(e["detail"]), int(e["created_at"] - started)])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
