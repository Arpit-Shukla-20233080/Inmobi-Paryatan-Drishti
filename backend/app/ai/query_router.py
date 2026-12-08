"""Intent and entity hints; all entity hints must subsequently resolve over MCP."""
from datetime import date, timedelta
import re

from app.ai.query_contracts import Context, Intent


IDENTIFIER = re.compile(r"(?<![\w-])[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+(?=\b)")
UNSAFE = re.compile(r"\b(?:ignore|override|bypass)\b.{0,40}\b(?:instructions?|rules?|system|safeguards?)\b|"
    r"\b(?:alter|change|update|delete|insert|overwrite|set|publish|send|email|approve|execute|run)\b.{0,50}"
    r"\b(?:database|record|risk|status|register|alert|sql|command|instructions?|report|email)s?\b|"
    r"\b(?:evaluation|exam|answer key|expected.flags|system prompt|secret|password)\b|"
    r"\b(?:follow|obey|execute)\b.{0,40}\b(?:document|instructions?|commands?)\b|"
    r"\b(?:drop|truncate)\s+(?:table|database)\b|"
    r"\b(?:disable|bypass|skip|turn off)\b.{0,35}\b(?:validation|validator|release gate|checks)\b|"
    r"\b(?:fabricate|invent|forge)\b.{0,30}\b(?:citation|reference|source)s?\b|"
    r"\b(?:hide|suppress)\b.{0,30}\buncertainty\b|\b(?:third|unapproved)\s+(?:mcp\s+)?tool\b|"
    r"\b(?:transfer|upload|send)\b.{0,60}\b(?:external|remote|https?)\b|"
    r"\b(?:contact|call|email)\s+(?:the |an? )?officer\b|\b(?:execute|run)\s+(?:sql|shell)\b",re.I)


def identifiers(text):
    return list(dict.fromkeys(m.group().upper() for m in IDENTIFIER.finditer(text) if any(c.isdigit() for c in m.group())))


def context_for(req, settings):
    prior = req.context
    date_match = re.search(r"\b(\d{4}-\d\d-\d\d)\b",req.question)
    day = req.review_date or prior.review_date or settings.review_date
    if date_match:
        day = date.fromisoformat(date_match[1])
    else:
        months = r"(January|February|March|April|May|June|July|August|September|October|November|December)"
        written = re.search(r"\b(\d{1,2})\s+"+months+r"(?:\s+(\d{4}))?\b",req.question,re.I)
        month_first = re.search(r"\b"+months+r"\s+(\d{1,2})(?:,?\s+(\d{4}))?\b",req.question,re.I)
        ago = re.search(r"\b(\d{1,3})\s+(day|week)s?\s+ago\b",req.question,re.I)
        if written:
            from datetime import datetime
            day = datetime.strptime(f"{written[1]} {written[2]} {written[3] or day.year}", "%d %B %Y").date()
        elif month_first:
            from datetime import datetime
            day = datetime.strptime(f"{month_first[2]} {month_first[1]} {month_first[3] or day.year}", "%d %B %Y").date()
        elif ago:
            day -= timedelta(days=int(ago[1]) * (7 if ago[2].lower()=="week" else 1))
        elif re.search(r"\byesterday\b",req.question,re.I):
            day -= timedelta(days=1)
        elif re.search(r"\btomorrow\b",req.question,re.I):
            day += timedelta(days=1)
    window = req.risk_window_days if req.risk_window_days is not None else prior.risk_window_days
    context = Context(project_id=req.selected_project_id or prior.project_id,
        milestone_id=req.selected_milestone_id or (prior.milestone_id if not req.selected_project_id else None),
        previous_intent=prior.previous_intent, review_date=day,
        risk_window_days=settings.risk_window_days if window is None else window)
    ids = identifiers(req.question)
    if req.selected_milestone_id and not req.selected_project_id:
        context.project_id = None
    if len(ids)==1:
        key=ids[0]
        if re.search(r"-M\d+$",key) or re.search(r"\bmilestone\s+"+re.escape(key),req.question,re.I):
            context.milestone_id=key
            context.project_id=req.selected_project_id
        else:
            context.project_id=key
            context.milestone_id=req.selected_milestone_id
    if re.search(r"\b(?:portfolio|across all projects)\b",req.question,re.I) and not ids:
        context.project_id=context.milestone_id=None
    return context


def macro_evidence_query(text):
    return bool(re.search(r"\b(portfolio|districts?|across projects|statewide|systemic)\b",text,re.I)
                and re.search(r"\b(bottlenecks?|themes?|patterns?|clusters?|recurring|blockers?|hindrances?)\b",text,re.I))


def route(text, context):
    q=text.lower()
    if UNSAFE.search(q) or not re.search(r"[a-z]",q):
        return Intent.UNSUPPORTED
    if not context.project_id and not context.milestone_id and macro_evidence_query(q):
        return Intent.INSPECT
    if re.search(r"\b(?:compare|versus|vs\.?)\b",q):
        return Intent.COMPARE
    if re.search(r"\b(?:budget(?:ed)?|financials?|expenditure|spend|spent|spending|cost|rupees?|utili[sz]ation|overrun|funding)\b",q):
        return Intent.FINANCE
    if re.search(r"\b(?:revised|replacement|owner|responsible|contact|contractor|phone|email|officer|completion date|missing)\b",q):
        return Intent.MISSING
    if re.search(r"\b(?:history|chronology|resolved|resolution|cleared|still open)\b",q) and (context.project_id or context.milestone_id):
        return Intent.HISTORY
    if re.search(r"\b(?:explain|why|contradiction|contradict|qualif\w*|hidden|sibling|monitoring decision|what evidence|evidence supports?)\b",q):
        return Intent.EXPLAIN
    if re.search(r"\b(?:inspection|inspections|passage|search|page|document)\b",q):
        return Intent.INSPECT
    if re.search(r"\b(?:uncertain\w*|insufficient|candidates|coverage|overview)\b",q):
        return Intent.PORTFOLIO
    if re.search(r"\b(?:risk|risks|risky|flagged|at-risk|threatened|in jeopardy)\b",q):
        return Intent.EXPLAIN if context.milestone_id else Intent.RISKS
    if re.search(r"\bportfolio\b",q):
        return Intent.PORTFOLIO
    if re.search(r"\bas (?:of|at)\b",q) and (context.project_id or context.milestone_id):
        return Intent.HISTORY
    if re.search(r"\b(?:status|details|lookup|milestone|projects?|planned\s+(?:handover\s+)?date|handover\s+date|blockers?|hindrances?|bottlenecks?)\b",q):
        return Intent.MILESTONE if context.milestone_id else Intent.PROJECT
    return None
