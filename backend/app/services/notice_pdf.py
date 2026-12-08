"""PDF representation of a staged or approved officer notice."""
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.records import AgentAction
from app.services.job_service import JobError

NAVY = colors.HexColor("#102b35")
TEAL = colors.HexColor("#0f766e")
GRAY = colors.HexColor("#475569")
LINE = colors.HexColor("#cbd5e1")
WASH = colors.HexColor("#f1f5f9")
NOTICE_MAX_BYTES = 512 * 1024
MARGIN = 40
WIDTH = A4[0] - 2 * MARGIN

NOTICE_STYLES = {
    "dept": ParagraphStyle("Dept", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=TEAL, spaceAfter=2),
    "title": ParagraphStyle("Title", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=NAVY, spaceAfter=4),
    "sub": ParagraphStyle("Sub", fontName="Helvetica", fontSize=9.5, leading=13, textColor=GRAY, spaceAfter=8),
    "section": ParagraphStyle("Section", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=TEAL, spaceBefore=10, spaceAfter=4),
    "body": ParagraphStyle("Body", fontName="Helvetica", fontSize=9.5, leading=13.5, textColor=NAVY, spaceAfter=4),
    "mono": ParagraphStyle("Mono", fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=GRAY, spaceAfter=3),
}


def _clean_text(value: Any) -> str:
    text = str(value if value is not None else "")
    normalized = text.replace("\u2014", "-").replace("\u2013", "-").replace("\u20b9", "INR ").replace("₹", "INR ")
    safe = normalized.encode("cp1252", errors="replace").decode("cp1252")
    return escape(safe)


def format_notice_amount(amount: int | None) -> str:
    if amount is None:
        return "Unavailable"
    abs_amt = abs(amount)
    if abs_amt >= 10_000_000:
        return f"INR {amount / 10_000_000:.2f} crore"
    if abs_amt >= 100_000:
        return f"INR {amount / 100_000:.2f} lakh"
    return f"INR {amount:,}"


def render_notice(row: AgentAction) -> bytes:
    payload = dict(row.payload or {})
    result_data = dict(row.result_data or {})
    dispatch_ref = result_data.get("dispatch_reference") or f"DRAFT-PREVIEW-{row.id:04d}"

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=36,
        bottomMargin=32,
        title=f"UP Tourism Escalation Notice {dispatch_ref}",
        author="ParyatanDrishti AI Governance Engine",
    )
    story = [
        Paragraph("GOVERNMENT OF UTTAR PRADESH · DEPARTMENT OF TOURISM", NOTICE_STYLES["dept"]),
        Paragraph(
            f"Official Escalation &amp; Show-Cause Memorandum ({'ISSUED' if row.status == 'EXECUTED' else 'STAGED DRAFT'})",
            NOTICE_STYLES["title"],
        ),
        Paragraph(
            f"Dispatch Ref: <b>{_clean_text(dispatch_ref)}</b> · Review Date: {_clean_text(row.review_date)} · Priority: {_clean_text(row.priority)}",
            NOTICE_STYLES["sub"],
        ),
    ]

    meta_rows = [
        ["Project ID & Name", f"{_clean_text(row.project_id)} - {_clean_text(payload.get('project_name') or '')}"],
        ["District", _clean_text(row.district or "Uttar Pradesh")],
        ["Milestone Scope", _clean_text(row.milestone_id or "Project-wide")],
        ["Addressed To", _clean_text(row.owner_role or "Implementing Agency")],
        ["Effective Deadline", _clean_text(payload.get("effective_due_date") or "Unverified")],
        ["Register / Monitoring", f"{_clean_text(payload.get('register_status') or 'Unrecorded')} / {_clean_text(payload.get('risk_classification') or 'Reviewed')}"],
        ["Approved / Expenditure", f"{format_notice_amount(payload.get('approved_rupees'))} / {format_notice_amount(payload.get('spent_rupees'))}"],
    ]
    table = Table(
        [[Paragraph(f"<b>{k}</b>", NOTICE_STYLES["mono"]), Paragraph(v, NOTICE_STYLES["body"])] for k, v in meta_rows],
        colWidths=[WIDTH * 0.28, WIDTH * 0.72],
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), WASH),
        ("BOX", (0, 0), (-1, -1), 0.75, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([table, Spacer(1, 8)])

    story.append(Paragraph("1. Regulatory &amp; Contract Provisions Cited", NOTICE_STYLES["section"]))
    for clause in payload.get("clauses") or ["UP Tourism Monitoring Protocol"]:
        story.append(Paragraph(f"• {_clean_text(clause)}", NOTICE_STYLES["body"]))

    story.append(Paragraph("2. Grounded Monitoring Finding", NOTICE_STYLES["section"]))
    story.append(Paragraph(_clean_text(payload.get("grounded_reason") or row.summary), NOTICE_STYLES["body"]))

    story.append(Paragraph("3. Directed Corrective Action", NOTICE_STYLES["section"]))
    for line in str(payload.get("directive") or "").splitlines():
        if line.strip():
            story.append(Paragraph(_clean_text(line), NOTICE_STYLES["body"]))

    cites = payload.get("citations") or []
    if cites:
        story.append(Paragraph("4. Verified Documentary Citations", NOTICE_STYLES["section"]))
        for cite in cites[:5]:
            story.append(
                Paragraph(
                    f"[Evidence #{cite.get('evidence_id')}] {_clean_text(cite.get('filename'))} "
                    f"p.{cite.get('ordinal')} ({_clean_text(cite.get('source_date') or 'Undated')}): "
                    f"“{_clean_text(cite.get('excerpt') or '')}”",
                    NOTICE_STYLES["mono"],
                )
            )

    story.append(Spacer(1, 10))
    sig_line = (
        f"Officer Approval: {_clean_text(row.approved_by)} on {_clean_text(row.decided_at)} · SHA256 Digest: {_clean_text(result_data.get('notice_digest') or '-')}"
        if row.status == "EXECUTED"
        else "Status: STAGED FOR OFFICER APPROVAL (Not yet officially dispatched)"
    )
    story.append(Paragraph(sig_line, NOTICE_STYLES["mono"]))
    doc.build(story)
    raw = buffer.getvalue()
    if len(raw) > NOTICE_MAX_BYTES:
        raise JobError("NOTICE_PDF_TOO_LARGE", 422)
    # Validate readability with pypdf (no _mupdf dependency on Windows)
    PdfReader(BytesIO(raw))
    return raw
