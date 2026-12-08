"""Request-local source references. A label never changes entity or source version."""
from app.ai.query_contracts import Claim, Evidence
from app.mcp.contracts import Citation


def collect(answer, sources, project=None, milestone=None):
    labels = []
    for ref in sources:
        if (ref.association_status != "VERIFIED" or not ref.source_effective_date
                or ref.source_effective_date > answer.resolved_context.review_date
                or project and project != ref.project_id
                or milestone and milestone not in ref.applicable_milestone_ids):
            continue
        source = Citation.model_validate(ref.model_dump(include=set(Citation.model_fields)))
        existing = next((item for item in answer.citations if same_passage(item.source, source)), None)
        if existing is None:
            existing = Evidence(label=f"E{len(answer.citations)+1}", source=source)
            answer.citations.append(existing)
        elif existing.source.quotation != source.quotation:
            smaller, larger = sorted((existing.source, source),key=lambda ref:len(ref.quotation or ""))
            if smaller not in existing.excerpts:
                existing.excerpts.append(smaller)
            existing.source = larger
        if source.role and source.role not in existing.roles:
            existing.roles.append(source.role)
        if existing.label not in labels:
            labels.append(existing.label)
    return labels


def same_passage(a, b):
    if (a.evidence_id, a.document_version, a.source_field, a.applicable_milestone_ids) != (
            b.evidence_id, b.document_version, b.source_field, b.applicable_milestone_ids):
        return False
    if a.quotation == b.quotation:
        return True
    left, right = a.original_source_offsets, b.original_source_offsets
    return bool(left and right and (
        left[0] <= right[0] <= right[1] <= left[1] or right[0] <= left[0] <= left[1] <= right[1]))


def claim(answer, text, labels=(), derived_from=None):
    if not labels and derived_from is None:
        derived_from = next((t.operation for t in reversed(answer.trace) if t.stage=="tool"),None)
    answer.claims.append(Claim(text=text, citation_ids=list(labels),derived_from=derived_from))


def labels_for(answer, *, ids=None, kind=None, roles=()):
    return [item.label for item in answer.citations if (ids is None or item.source.evidence_id in ids)
            and (not kind or item.source.source_type == kind)
            and (not roles or set(roles).intersection(item.roles))]


def valid_draft(draft, facts):
    # Constrain generated prose to verbatim supported clauses. This allows model-directed
    # selection/order without treating lexical similarity as proof of entailment.
    remaining = draft.sentence.strip()
    used = []
    for _ in facts:
        match = next((fact for fact in facts if remaining.startswith(fact.text)
                      and set(fact.citation_ids) <= set(draft.labels) and fact.citation_ids), None)
        if not match:
            return False
        used.extend(match.citation_ids)
        remaining = remaining[len(match.text):].lstrip()
        if not remaining:
            return set(used) == set(draft.labels)
    return False
