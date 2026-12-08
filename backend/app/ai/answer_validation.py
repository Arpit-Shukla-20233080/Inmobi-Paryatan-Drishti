"""Local release gate. Only Python projections of authenticated MCP results enter the fact book."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
import re
from time import perf_counter

from app.ai.claim_contracts import Decision, Kind, Outcome, ValidationReport
from app.ai.evidence_fusion import collect
from app.ai.query_contracts import Answer, Claim, Context


MONEY = re.compile(r"(?<![\w.])(?:INR\s*|₹\s*)(-?[\d,]+(?:\.\d+)?)(?:\s+(lakh|crore)s?)?(?:\s+rupees?)?"
                   r"|(?<![\w.])(-?[\d,]+(?:\.\d+)?)\s+(?:(lakh|crore)s?(?:\s+rupees?)?|rupees?)\b", re.I)
PERCENT = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)%")
NON_RUNTIME = re.compile(r"evaluat|answer[_ -]?key|expected[_ -]?flags|sample[_ -]?(?:review|brief|report)",re.I)


def normalize(text):
    return " ".join(text.split())


def numerical_form(text):
    def money(match):
        raw = match[1] or match[3]
        if "," in raw and not re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?",raw):
            return match[0]
        unit = (match[2] or match[4] or "").lower()
        with localcontext() as precision:
            precision.prec = len(raw) + 10
            amount = Decimal(raw.replace(",","")) * {"":1,"lakh":100000,"crore":10000000}[unit]
        return f"INR({amount:f})" if amount != amount.to_integral_value() else f"INR({int(amount)})"
    return PERCENT.sub(lambda m:(m[1].rstrip("0").rstrip(".") if "." in m[1] else m[1])+"%",
                       MONEY.sub(money,normalize(text)))


@dataclass(frozen=True)
class Fact:
    claim: Claim
    method: str
    quote: str | None
    source_date: date | None
    problem: Outcome | None


METHOD = {Kind.EVENT:"dated reconciled observation and original quotation",Kind.STATE:"canonical blocker history",
          Kind.QUOTE:"exact original source span",Kind.CALCULATION:"structured fields and calendar/arithmetic check",
          Kind.RISK:"authoritative monitoring decision",Kind.MISSING:"applicable structured field availability"}


class FactBook:
    """Request-local authority, separate from the candidate Answer and model outputs."""
    def __init__(self, request_id):
        self.packet = Answer(request_id=request_id,resolved_context=Context())
        self.facts = {}
        self.lead = []
        self.missing = []
        self.actions = []
        self.coverage = []
        self.pages = {}

    def page(self, tool, arguments, result):
        page = result.pagination
        if page is None:
            return
        key = (tool, tuple(sorted((k,v) for k,v in arguments.items() if k not in {"limit","offset"})))
        count = page.offset + result.result_count
        previous = self.pages.get(key)
        gap = (page.offset != (previous[0] if previous else 0) or
               bool(previous and (previous[1]!=page.total or previous[2])))
        incomplete = page.next_offset is not None or count != page.total or gap
        self.pages[key] = (count,page.total,gap,incomplete,arguments["operation"])

    def collect(self, answer, sources, project=None, milestone=None):
        self.packet.resolved_context.review_date = answer.resolved_context.review_date
        labels = collect(self.packet,sources,project,milestone)
        answer.citations = [e.model_copy(deep=True) for e in self.packet.citations]
        return labels

    def record(self, answer, operation, field, kind, text, labels=(), *, project=None, milestone=None,
               values=None, quote=None, source_date=None, problem=None, require_sources=()):
        number = len(self.facts)+1
        key = f"{operation}.{field}.{number}"
        sources = [e.source.source_type for e in self.packet.citations if e.label in labels]
        if not set(require_sources).issubset(sources):
            problem = problem or Outcome.INSUFFICIENT
        claim = Claim(claim_id=f"C{number}",fact_ref=key,claim_type=kind,text=text,
            citation_ids=list(dict.fromkeys(labels)),derived_from=operation,project_id=project,milestone_id=milestone,
            review_date=answer.resolved_context.review_date,values=values or {})
        self.facts[key] = Fact(claim,METHOD.get(kind,"exact structured MCP field projection"),quote,source_date,problem)
        answer.claims.append(claim.model_copy(deep=True))


def check(candidate, fact, sources, invalid, context):
    if fact is None:
        return Outcome.UNSUPPORTED, "No trusted structured fact reference."
    ref = fact.claim
    if candidate.project_id != ref.project_id or candidate.milestone_id != ref.milestone_id:
        return Outcome.SCOPE, "Project or milestone differs from the authoritative fact."
    if (context.project_id and ref.project_id and context.project_id!=ref.project_id
            or context.milestone_id and ref.milestone_id and context.milestone_id!=ref.milestone_id):
        return Outcome.SCOPE, "Fact falls outside the selected request scope."
    if candidate.review_date != ref.review_date or candidate.review_date != context.review_date:
        return Outcome.TIME, "Review cutoff differs from the trusted fact."
    if fact.source_date and fact.source_date > ref.review_date:
        return Outcome.TIME, "Source-effective date follows the review cutoff."
    if (set(candidate.citation_ids) != set(ref.citation_ids)
            or any(label not in sources or label in invalid for label in candidate.citation_ids)):
        return Outcome.CITATION, "Required source labels or source identities did not match."
    quotes = []
    for label in candidate.citation_ids:
        item = sources[label]
        for source in (item.source,*item.excerpts):
            if source.association_status != "VERIFIED" or (ref.project_id and source.project_id != ref.project_id
                    or ref.milestone_id and ref.milestone_id not in source.applicable_milestone_ids):
                return Outcome.SCOPE, "Source association does not cover the claim."
            if not source.source_effective_date or source.source_effective_date > ref.review_date:
                return Outcome.TIME, "Source date is unknown or outside the cutoff."
            if NON_RUNTIME.search(source.source_filename):
                return Outcome.CITATION, "Source is outside the runtime evidence policy."
            if source.quotation and source.original_source_offsets:
                if source.source_type=="CSV_ROW":
                    left,right = source.original_source_offsets
                    if (source.fields or {}).get(source.source_field,"")[left:right] != source.quotation:
                        return Outcome.CITATION,"CSV field span differs from its source."
                quotes.append(normalize(source.quotation))
            if source.source_type=="CSV_ROW":
                quotes.extend(normalize(value) for value in (source.fields or {}).values())
    if fact.problem:
        return fact.problem, "Structured scope, chronology, coverage or value check failed."
    if fact.quote and not any(normalize(fact.quote) in quote for quote in quotes):
        return Outcome.CITATION, "Quoted words do not occur in the applicable original source span."
    if (candidate.claim_type!=ref.claim_type or candidate.derived_from!=ref.derived_from
            or candidate.claim_id!=ref.claim_id or candidate.values!=ref.values):
        return Outcome.VALUE, "Claim metadata or field values differ from the trusted fact."
    same = normalize(candidate.text)==normalize(ref.text)
    if not same and ref.claim_type in {Kind.NUMBER,Kind.CALCULATION}:
        same = numerical_form(candidate.text)==numerical_form(ref.text)
    if same:
        return Outcome.OK, "Matched the scoped source projection."
    if ref.claim_type==Kind.QUOTE:
        return Outcome.CITATION,"Quotation or attribution differs from the original."
    if ref.claim_type in {Kind.REGISTER,Kind.RISK,Kind.STATE,Kind.EVENT,Kind.MISSING}:
        # Only classify a direct reversal as a contradiction. Other interpretations lack support.
        opposites = [("OPEN","RESOLVED"),("not recorded","verified"),("no confirmed risk","safe")]
        if any((left.lower() in ref.text.lower() and right.lower() in candidate.text.lower())
               or (right.lower() in ref.text.lower() and left.lower() in candidate.text.lower())
               for left,right in opposites):
            return Outcome.CONTRADICTED,"Claim conflicts with the dated authoritative state."
    if ref.claim_type in {Kind.CALCULATION,Kind.NUMBER,Kind.DATE}:
        return Outcome.VALUE,"Field meaning, value, unit or date differs from the trusted projection."
    return Outcome.UNSUPPORTED,"No deterministic support for this wording or interpretation."


def formatted(fact):
    labels = ", ".join(fact.citation_ids)
    return fact.text + (f" [{labels}]" if labels else "")


def release(answer, book, *, notice="", deadline=None):
    start = perf_counter()
    answer.evidence_coverage = list(book.coverage)
    report = ValidationReport(request_id=answer.request_id,coverage_status=list(book.coverage),
                              correction_attempted=any(t.stage=="correction" for t in answer.trace))
    sources = {e.label:e for e in book.packet.citations}
    proposed = {e.label:e for e in answer.citations}
    invalid = {label for label in sources.keys()|proposed.keys() if sources.get(label)!=proposed.get(label)}
    if len(proposed)!=len(answer.citations):
        invalid.update(e.label for e in answer.citations if sum(x.label==e.label for x in answer.citations)>1)
    rejected_labels = set(invalid)
    valid = []
    seen = set()
    for index,candidate in enumerate(answer.claims,1):
        fact = book.facts.get(candidate.fact_ref)
        outcome,reason = check(candidate,fact,sources,invalid,answer.resolved_context)
        if candidate.fact_ref in seen:
            outcome,reason = Outcome.UNSUPPORTED,"Repeated fact reference."
        seen.add(candidate.fact_ref)
        labels = [k for k in candidate.citation_ids if k in sources]
        if outcome==Outcome.OK:
            clean = fact.claim.model_copy(deep=True)
            clean.validation_result = outcome
            valid.append(clean)
        elif outcome==Outcome.CITATION:
            expected_labels = set(fact.claim.citation_ids) if fact else set()
            rejected_labels.update(set(candidate.citation_ids)-expected_labels)
            if fact and fact.quote and outcome==Outcome.CITATION:
                rejected_labels.update(candidate.citation_ids)
        report.decisions.append(Decision(claim_id=f"C{index}",outcome=outcome,method=fact.method if fact else
            "trusted fact lookup",reason=reason,citation_ids=labels))
    # A generated lead is a selection of validated facts. Never concatenate candidate prose.
    by_id = {c.claim_id:c for c in valid}
    selected = [by_id[key] for key in book.lead if key in by_id]
    approved_lead = "\n".join(formatted(c) for c in selected)
    stray = bool(answer.answer_text and answer.answer_text!=approved_lead)
    if stray:
        report.decisions.append(Decision(claim_id="prose",outcome=Outcome.UNSUPPORTED,
            method="final text coverage",reason="Text outside supported claims was discarded."))
    for key in book.facts:
        if key in seen:
            continue
        report.decisions.append(Decision(claim_id=book.facts[key].claim.claim_id,outcome=Outcome.INSUFFICIENT,
            method="claim completeness",reason="Expected structured fact omitted from the candidate."))
    rejected = any(d.outcome!=Outcome.OK for d in report.decisions) or bool(invalid)
    if rejected:
        answer.answer_status = "PARTIAL" if valid else "INSUFFICIENT_EVIDENCE"
        notice = "Some requested content could not be verified."
    elif not valid and answer.answer_status=="ANSWERED":
        answer.answer_status = "INSUFFICIENT_EVIDENCE"
        notice = "No supported facts were available."
    pending = [f"{op} retrieved {count} of {total}." for count,total,_,incomplete,op in book.pages.values() if incomplete]
    if pending and answer.answer_status not in {"SERVICE_UNAVAILABLE","UNSUPPORTED_REQUEST","CLARIFICATION_REQUIRED"}:
        answer.answer_status = "PARTIAL"
        notice = " ".join(filter(None,[notice,*pending,"Additional results may be available."]))
    if deadline is not None and perf_counter() >= deadline:
        answer.answer_status, notice = "SERVICE_UNAVAILABLE","The request deadline expired before release."
        valid, selected = [], []
    if not valid:
        report.validation_status = "ABSTAINED"
    elif rejected:
        report.validation_status = "FILTERED"
    report.fallback_used = rejected or bool(answer.answer_status=="PARTIAL" and
        (any(t.stage=="draft" for t in answer.trace) or "Model-call budget exhausted" in notice))
    if report.fallback_used:
        answer.generation_method = "deterministic_fallback"
    answer.claims = selected + [c for c in valid if c not in selected]
    used = {k for c in answer.claims for k in c.citation_ids}
    answer.citations = [e.model_copy(deep=True) for k,e in sources.items() if k in used]
    answer.citation_ids = [e.label for e in answer.citations]
    answer.missing_information = list(dict.fromkeys(book.missing))
    answer.suggested_next_actions = list(dict.fromkeys(book.actions))
    answer.answer_text = "\n".join(filter(None,[notice,*(formatted(c) for c in answer.claims)]))
    if answer.suggested_next_actions and answer.answer_status=="PARTIAL" and valid:
        answer.answer_text += "\nSuggested next step: " + answer.suggested_next_actions[-1]
    report.total_claims = len(report.decisions)
    report.supported_claims = sum(d.outcome==Outcome.OK for d in report.decisions)
    report.contradicted_claims = sum(d.outcome==Outcome.CONTRADICTED for d in report.decisions)
    report.unresolved_claims = sum(d.outcome in {Outcome.INSUFFICIENT,Outcome.REVIEW} for d in report.decisions)
    report.unsupported_claims = report.total_claims-report.supported_claims-report.contradicted_claims-report.unresolved_claims
    report.validated_citation_count,report.rejected_citation_count = len(used),len(rejected_labels)
    for attr,bad in [("scope_validation_result",Outcome.SCOPE),("chronology_validation_result",Outcome.TIME)]:
        setattr(report,attr,"MISMATCH" if any(d.outcome==bad for d in report.decisions) else
                "CHECKED" if valid else "NOT_APPLICABLE")
    if answer.answer_status!="ANSWERED":
        report.abstention_reason = notice or answer.answer_status
    report.validation_duration_ms = round((perf_counter()-start)*1000,3)
    answer.validation = report
    return answer
