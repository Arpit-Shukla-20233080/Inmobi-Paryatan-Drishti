"""Shared SQLite validation and bounded page assembly for the two tools."""
from hashlib import sha256
import json

from sqlalchemy import select

from app.models.records import Milestone, Project, SourceEvidence, SourceImport
from app.repositories.evidence import SourceRepository
from app.repositories.register import MilestoneRepository, ProjectRepository
from app.mcp.contracts import Citation, Failure, Pagination, ToolError


def resolve_scope(session, args):
    project = ProjectRepository(session).by_external_id(args.project_id) if args.project_id else None
    if args.project_id and project is None:
        raise Failure(ToolError.PROJECT_NOT_FOUND)
    milestone = MilestoneRepository(session).by_external_id(args.milestone_id) if args.milestone_id else None
    if args.milestone_id and milestone is None:
        raise Failure(ToolError.MILESTONE_NOT_FOUND)
    if milestone is not None:
        if project is not None and milestone.project_id != project.id:
            raise Failure(ToolError.SCOPE_CONFLICT)
        project = milestone.project
    return project, milestone


def source_version(session, row, version=None):
    query = select(SourceImport.version).filter_by(document_id=row.document_id, status="SUCCEEDED")
    if version is not None:
        query = query.filter_by(version=version)
    return session.scalar(query.order_by(SourceImport.version).limit(1))


def source_scope(session, row):
    links = [link for link in SourceRepository(session).associations(row.id) if link.status == "VERIFIED"]
    project_ids = {link.project_id for link in links}
    if len(project_ids) != 1:
        return None, []
    project = session.get(Project, next(iter(project_ids)))
    milestones = sorted({session.get(Milestone, link.milestone_id).external_id for link in links if link.milestone_id})
    return project.external_id, milestones


def verify_source(session, row, *, version=None):
    if row is None or row.document.processing_status != "SUCCEEDED" or row.validation_status != "VERIFIED":
        raise Failure(ToolError.EVIDENCE_NOT_FOUND)
    version = source_version(session, row, version)
    if version is None:
        raise Failure(ToolError.EVIDENCE_NOT_FOUND)
    payload = row.page_text if row.row_values is None else json.dumps(row.row_values, ensure_ascii=False, sort_keys=True)
    if row.content_sha256 and sha256(payload.encode()).hexdigest() != row.content_sha256:
        raise Failure(ToolError.INSUFFICIENT_EVIDENCE)
    return version


def citation(session, row, *, version=None, quote=None, offsets=None, field=None, role=None, scoped_milestones=None):
    version = verify_source(session, row, version=version)
    project, milestones = source_scope(session, row)
    if scoped_milestones is not None:
        if not set(scoped_milestones) <= set(milestones):
            raise Failure(ToolError.INSUFFICIENT_EVIDENCE)
        milestones = scoped_milestones
    if offsets is not None:
        text = (row.row_values or {}).get(field) if field else row.page_text
        left, right = offsets
        if text is None or quote is None or not 0 <= left <= right <= len(text) or text[left:right] != quote:
            raise Failure(ToolError.INSUFFICIENT_EVIDENCE)
    return Citation(evidence_id=row.id, document_id=row.document_id, source_filename=row.document.original_filename,
        source_type=row.evidence_type, document_version=version, ordinal=row.ordinal, source_effective_date=row.source_date,
        project_id=project, applicable_milestone_ids=milestones, association_status="VERIFIED" if project else "UNRESOLVED",
        fields=row.row_values, quotation=quote, original_source_offsets=offsets, source_field=field, role=role)


def linked_citation(session, ref):
    row = session.get(SourceEvidence, ref["evidence_id"])
    quote = ref["quotation"] or None
    start = ref["start"]
    value = citation(session, row, version=ref.get("import_version"), quote=quote,
                     offsets=(start, start + len(quote)) if start is not None and quote else None,
                     field=ref.get("source_field"), role=ref.get("role"))
    if (value.document_id, value.ordinal, value.source_type, value.source_filename) != (
            ref["document_id"], ref["ordinal"], ref["source_type"], ref["filename"]):
        raise Failure(ToolError.INSUFFICIENT_EVIDENCE)
    return value


def result_bytes(result):
    # Size the same JSON object FastMCP sends as structuredContent, counting UTF-8 bytes.
    return len(result.model_dump_json(by_alias=True).encode("utf-8"))


def bounded_page(result, items, args, settings, assign):
    limit = args.limit or settings.mcp_default_page_size
    total = len(items)
    page = items[args.offset:args.offset + limit]
    size_trimmed = False
    while True:
        assign(page)
        result.result_count = len(page)
        next_offset = args.offset + len(page)
        result.status = "PARTIAL" if size_trimmed else "SUCCEEDED" if page else "EMPTY"
        result.pagination = Pagination(offset=args.offset, limit=limit, total=total,
            next_offset=next_offset if next_offset < total else None)
        if result_bytes(result) + 24 <= settings.mcp_max_response_bytes:
            return result
        if len(page) <= 1:
            raise Failure(ToolError.RESPONSE_LIMIT_EXCEEDED)
        page = page[:-1]
        size_trimmed = True

