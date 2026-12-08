"""Exact project arithmetic and source-labelled progress."""
from decimal import Decimal, ROUND_HALF_UP
import re

from app.schemas.risk_contracts import Amounts, PhysicalProgress

PERCENT = Decimal("0.01")
PROGRESS = re.compile(r"\b(?:(project|milestone)[ -]+)?physical[ -]+progress\s*(?:is|of|at|was|:|=)?\s*([+-]?\d+(?:\.\d+)?)\s*%", re.I)


def amounts(approved, spent):
    complete = approved is not None and spent is not None
    remaining = approved - spent if complete else None
    return Amounts(approved_rupees=approved, spent_rupees=spent, remaining_rupees=remaining,
                   overrun_rupees=max(0, -remaining) if complete else None,
                   utilization_pct=(Decimal(spent) * 100 / Decimal(approved)).quantize(PERCENT, rounding=ROUND_HALF_UP)
                   if complete and approved else None)


def physical_progress(description, citation):
    matches = list(PROGRESS.finditer(description))
    if len(matches) != 1:
        return None
    match = matches[0]
    value = Decimal(match[2])
    if not 0 <= value <= 100 or re.search(r"\b(?:target|expected|planned|forecast|at least|less than)\b",
                                          description[max(0,match.start()-20):match.start()], re.I):
        return None
    fields = [name for name, text in citation.fields.items() if text == description]
    if len(fields) != 1 or re.match(r"\s*(?:[-–]|to|or)\s*\d", description[match.end():], re.I):
        return None
    return PhysicalProgress(percent=value, scope="PROJECT" if (match[1] or "").lower() == "project" else "MILESTONE",
        citation=citation.model_copy(update={"quotation": match[0], "source_field": fields[0], "start": match.start()}))


def portfolio_finance(projects):
    complete = [p for p in projects if p.coverage == "COMPLETE"]
    known = amounts(sum(p.approved_rupees for p in complete), sum(p.spent_rupees for p in complete)) if complete else amounts(None, None)
    return dict(total_projects=len(projects), valid_projects=len(complete),
                missing_projects=sum(p.coverage == "MISSING" for p in projects),
                conflicting_projects=sum(p.coverage == "CONFLICT" for p in projects),
                totals_scope="COMPLETE" if len(complete) == len(projects) else "KNOWN_DATA",
                **known.model_dump(mode="json"))

