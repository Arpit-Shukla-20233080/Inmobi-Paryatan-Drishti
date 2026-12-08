"""Render and verify the local one-page A4 weekly brief."""
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

try:
    import pymupdf
except ImportError:
    pymupdf = None
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.platypus.doctemplate import LayoutError

from app.services.job_service import JobError

NAVY = colors.HexColor("#15323d")
TEAL = colors.HexColor("#0f766e")
GRAY = colors.HexColor("#435a62")
LINE = colors.HexColor("#cfdfdf")
WASH = colors.HexColor("#edf5f3")
MAX_PDF_BYTES = 512 * 1024
MARGIN = 38
WIDTH = A4[0] - 2*MARGIN - 12

STYLES = {
    "title":ParagraphStyle("Title",fontName="Helvetica-Bold",fontSize=22,leading=26,textColor=NAVY),
    "brand":ParagraphStyle("Brand",fontName="Helvetica-Bold",fontSize=10,leading=13,textColor=TEAL,spaceAfter=3),
    "section":ParagraphStyle("Section",fontName="Helvetica-Bold",fontSize=11,leading=14,textColor=TEAL,
                             spaceBefore=9,spaceAfter=3,keepWithNext=True),
    "body":ParagraphStyle("Body",fontSize=9.5,leading=12.4,textColor=NAVY,spaceAfter=3),
    "meta":ParagraphStyle("Meta",fontSize=9,leading=11.5,textColor=GRAY,spaceAfter=3),
    "kpi":ParagraphStyle("KPI",fontName="Helvetica-Bold",fontSize=17,leading=19,textColor=NAVY),
}


def plain(value):
    value = str(value)
    try:
        value.encode("cp1252")
    except UnicodeEncodeError:
        raise JobError("REPORT_PDF_UNSUPPORTED_TEXT",422) from None
    return escape(value)


def p(value,style="body"):
    return Paragraph(plain(value),STYLES[style])


def tagged(label,value,style="body"):
    return Paragraph("<b>"+plain(label)+"</b> "+plain(value),STYLES[style])


def money(value):
    if value is None:
        return "Unavailable"
    absolute = abs(value)
    unit,divisor = (("crore",10000000) if absolute>=10000000 else
                    ("lakh",100000) if absolute>=100000 else ("",1))
    number = format((Decimal(value)/divisor).normalize(),"f")
    return f"INR {number} {unit}".strip()


def refs(numbers):
    return " ".join(f"[{number}]" for number in numbers)


def pct(value):
    return format(value.normalize(),"f")+"%" if value is not None else "Unavailable"


def priority(story,snapshot):
    shown = snapshot.facts.findings[:snapshot.configuration.priority_limit]
    story.append(p("Priority handover risks","section"))
    if not shown:
        story.append(p("No confirmed upcoming handover risks in this dated scope. See coverage below."))
    for item in shown:
        label = {"HIDDEN_HANDOVER_RISK":"Hidden GREEN contradiction","OTHER_HANDOVER_RISK":"Confirmed handover risk"}
        action = [a.text for a in item.actions if a.key in snapshot.selected_actions]
        story.append(tagged(f"{item.milestone_id}  |  {label[item.classification]}",
            f"  {refs(item.refs)}"))
        story.append(p(f"Register {item.register_status or 'unverified'} ({item.register_date or 'undated'}). "
            f"Open blocker: {item.issue} (inspection {item.inspection_date or 'undated'}). "
            f"Owner role: {item.owner_role or 'unverified'}."))
        opening = next((s for s in snapshot.facts.sources if s.number in item.refs and s.quotation
                        and "BLOCKER_OPEN" in s.roles and s.source_date==item.inspection_date),None)
        if opening:
            story.append(p(f'“{opening.quotation}” {refs([opening.number])}',"meta"))
        revised = f"Verified revision {item.revised_date}." if item.revised_date else "Revised date unverified."
        story.append(p(f"Planned {item.planned_date or 'unverified'} | Applicable {item.deadline or 'unverified'} | "
                       f"{item.days_remaining} days remaining. {revised}","meta"))
        if action:
            story.append(tagged("Proposed:", " ".join(action[:1])+
                (f" {len(action)-1} further action(s) in the workspace." if len(action)>1 else ""),"meta"))
    remaining = len(snapshot.facts.findings)-len(shown)
    if remaining:
        story.append(p(f"{remaining} additional confirmed blocker finding(s) in the workspace.","meta"))
    return shown


def finance(story,snapshot):
    facts = snapshot.facts
    story.append(p("Financial overview","section"))
    totals = facts.totals
    coverage = "Totals over complete project records." if facts.totals_scope=="KNOWN_DATA" else "All scoped projects."
    story.append(p(f"Approved {money(totals.approved_rupees)} | Spent {money(totals.spent_rupees)} | "
                   f"Remaining {money(totals.remaining_rupees)} | Utilization {pct(totals.utilization_pct)}."))
    story.append(p(coverage+" Complete calculation lineage accompanies the saved brief.","meta"))
    anomalies = [f for f in facts.finances if f.overrun_rupees and f.coverage=="COMPLETE"]
    for f in anomalies[:2]:
        story.append(tagged(f.project_id, f"Overrun {money(f.overrun_rupees)} | Utilization {pct(f.utilization_pct)} | "
                          f"Owner role: {f.owner_role or 'unverified'}. {refs(f.refs)}"))
        if f.progress:
            item = f.progress[0]
            scope = item.milestone_id+" milestone" if item.scope=="MILESTONE" else f.project_id+" project"
            story.append(p(f"{scope} physical progress {pct(item.percent)} {refs([item.ref])}.","meta"))
        if any(a.key in snapshot.selected_actions for a in f.actions):
            story.append(tagged("Proposed:",f.actions[0].text,"meta"))
    if len(anomalies)>2:
        story.append(p(f"{len(anomalies)-2} additional financial anomalies in the workspace.","meta"))
    return anomalies


def coverage(story,snapshot):
    facts = snapshot.facts
    story.append(p("Missing information and updates","section"))
    story.append(p(f"{facts.insufficient} insufficient-evidence milestones. "
                   f"{facts.extraction_candidates} unconfirmed extraction candidates in a separate review queue."
                   + (f" {facts.overdue} overdue milestones." if facts.overdue else ""), "meta"))
    if facts.resolutions:
        recent = facts.resolutions[0]
        story.append(tagged("Latest verified resolution",
            f"{recent.milestone_id} | {recent.issue} | {recent.date} {refs(recent.refs)}","meta"))
    gaps = [special for special in facts.gaps if special.reason!="No verified revised handover date."]
    if gaps:
        first = gaps[0]
        story.append(p(f"{first.milestone_id or first.project_id} | {first.reason} "
                       f"Follow-up role: {first.owner_role or 'unverified'}. {refs(first.refs)}","meta"))
    printed = min(len(gaps),1)
    if len(gaps)>printed or len(facts.resolutions)>1:
        story.append(p(f"{len(gaps)-printed} additional recorded gaps and {max(0,len(facts.resolutions)-1)} "
                       "earlier resolutions are listed in the workspace.","meta"))
    if snapshot.commentary:
        story.append(tagged("Unverified officer commentary",snapshot.commentary,"meta"))
    return gaps[:1]


def render_pdf(snapshot,report_id,version,*,approved_at=None,approver=None,needs_refresh=False):
    story = [p("PARYATANDRISHTI AI  /  UTTAR PRADESH TOURISM","brand"),
             p("Weekly Project Review Brief","title"),
             p(f"Brief {report_id}  /  Revision {version}  |  Scope: {snapshot.facts.scope_label}","meta"),
             p(f"Review {snapshot.review_date}  |  {snapshot.risk_window_days}-day inclusive window  |  "
               f"Generated {snapshot.generated_at:%Y-%m-%d %H:%M UTC}","meta"),
             tagged("Synthetic demonstration data","— fictional records.","meta")]
    if not approved_at:
        story.append(tagged("DRAFT — NOT APPROVED","Refresh required." if needs_refresh else "Officer review pending."))
    if snapshot.officer:
        officer = snapshot.officer
        story.append(p(f"{officer.persona.title()} officer | {officer.jurisdiction} | {officer.key}", "meta"))
        if officer.case_id:
            story.append(p(f"Case {officer.case_id}, event {officer.event_id}: {officer.finding} | "
                           f"{officer.owner or 'Vacant'} | {officer.next_action} | "
                           f"Acknowledge by {officer.ack_due or 'no active deadline'}", "meta"))
            if officer.evidence_ids:
                story.append(p("Case evidence IDs: " + ", ".join(map(str, officer.evidence_ids)), "meta"))
    facts = snapshot.facts
    cards = [(len(facts.project_ids),"Projects"),(facts.milestones,"Milestones"),(facts.upcoming,"Handover risks"),
             (facts.hidden_green,"Hidden GREEN"),(facts.insufficient,"Insufficient evidence")]
    table = Table([[p(value,"kpi") for value,_ in cards],[p(name,"meta") for _,name in cards]],colWidths=[WIDTH/5]*5)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),WASH),("VALIGN",(0,0),(-1,-1),"TOP"),
                              ("TOPPADDING",(0,0),(-1,0),7),("BOTTOMPADDING",(0,1),(-1,1),6)]))
    story.extend([Spacer(1,3),table])
    if snapshot.provenance == "SYSTEM_DEMO":
        totals = facts.totals
        story.append(p("Portfolio financial position","section"))
        story.append(p(f"Approved {money(totals.approved_rupees)} | Spent {money(totals.spent_rupees)} | "
                       f"Remaining {money(totals.remaining_rupees)} | Utilization {pct(totals.utilization_pct)}."))
        complete = sum(f.coverage=="COMPLETE" for f in facts.finances)
        story.append(p(f"{complete} of {len(facts.project_ids)} projects have comparable amounts."))
        shown = facts.findings[:1]
        for finding in shown:
            story.append(tagged("Priority milestone", f"{finding.milestone_id} | {finding.classification}"))
        anomalies, gaps = [], []
    else:
        shown = priority(story,snapshot)
        anomalies = finance(story,snapshot)
        gaps = coverage(story,snapshot)
    story.append(p("Original sources and approval","section"))
    entries = [*shown,*anomalies[:1],*facts.resolutions[:1]]
    if not entries:
        entries = facts.finances[:1]
    highlighted = list(dict.fromkeys(number for item in entries for number in item.refs))
    for anomaly in anomalies[:2]:
        if anomaly.progress and anomaly.progress[0].ref not in highlighted:
            highlighted.append(anomaly.progress[0].ref)
    for gap in gaps:
        highlighted.extend(number for number in gap.refs if number not in highlighted)
    all_sources = {source.number:source for source in facts.sources}
    for number in highlighted[:8]:
        source = all_sources[number]
        location = {"PDF_PAGE":"page","CSV_ROW":"data row","FIELD_TEXT":"field report"}[source.source_type]
        story.append(p(f"[{number}] {source.filename} | {location} {source.ordinal} | v{source.version} | "
                       f"{source.source_date or 'undated'}","meta"))
    story.append(p(f"Brief {report_id} / revision {version} links to all {len(facts.sources)} verified references, "
                   "including portfolio calculation inputs.","meta"))
    revision = snapshot.monitoring_revision
    story.append(p(f"Monitoring revision {revision}  |  Applicable source revision {snapshot.data_revision.split('/',1)[0]}","meta"))
    if approved_at:
        story.append(tagged("Approved in local demo",
            f"{approver} ({'authenticated officer' if snapshot.officer else 'self-declared'}) | {approved_at:%Y-%m-%d %H:%M UTC}.","meta"))
    target = BytesIO()
    try:
        doc = SimpleDocTemplate(target,pagesize=A4,leftMargin=MARGIN,rightMargin=MARGIN,
            topMargin=30,bottomMargin=28,title="Weekly Project Review Brief",author="ParyatanDrishti AI",invariant=1)
        doc.build(story)
    except LayoutError:
        raise JobError("REPORT_ONE_PAGE_LIMIT",422) from None
    data = target.getvalue()
    if pymupdf is not None:
        with pymupdf.open(stream=data,filetype="pdf") as result:
            if (len(result)!=1 or abs(result[0].rect.width-A4[0])>0.1 or abs(result[0].rect.height-A4[1])>0.1
                    or len(data)>MAX_PDF_BYTES):
                raise JobError("REPORT_ONE_PAGE_LIMIT",422)
    else:
        reader = PdfReader(BytesIO(data))
        if (len(reader.pages)!=1 or abs(float(reader.pages[0].mediabox.width)-A4[0])>0.1
                or abs(float(reader.pages[0].mediabox.height)-A4[1])>0.1 or len(data)>MAX_PDF_BYTES):
            raise JobError("REPORT_ONE_PAGE_LIMIT",422)
    return data
