"""Reviewable typed field reports with atomic provenance, evaluation and receipts."""

import re
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import select

from app.models.operations import Case, DraftOwner
from app.models.types import utc_now
from app.models.records import (
    ChannelEvent,
    EvidenceAssociation,
    FieldDraft,
    Milestone,
    Project,
    SourceEvidence,
)
from app.repositories.register import MilestoneRepository
from app.repositories.evidence import HistoricalConflict
from app.schemas.intelligence import GuidedDraft, Intake, Submit
from app.schemas.operations import ProposedFields
from app.services.case_policy import CasePolicy, MESSAGES, current_events
from app.services.field_intake import FORMS, file_in_session, save_draft, translate
from app.services.job_service import JobError
from app.services.officer_access import authorize_project

FORM = {
    "Progress Update": "S01",
    "Structural QA": "S01",
    "Utility Shifting": "S11",
    "Heritage NOC": "S11",
    "Budget Overrun": "S12",
}
ROMAN = {"bijli": "Utility Shifting", "taar": "Utility Shifting", "bajat": "Budget Overrun"}
REQUIRED = ("form", "category", "signal", "milestone", "effective")
QUESTIONS = {
    "form": ("Which form are you filing?", "कौन सा प्रपत्र भरना है?", "कउन फारम भरे क बा?"),
    "category": ("What issue are you reporting?", "किस समस्या की रिपोर्ट है?", "कउन दिक्कत क रपट बा?"),
    "signal": (
        "Is work progressing, blocked or cleared?",
        "काम चल रहा है, रुका है या बाधा दूर हो गई है?",
        "काम चलत बा, रुका बा कि बाधा दूर होइ गइ?",
    ),
    "milestone": (
        "Which milestone does this concern?",
        "यह किस माइलस्टोन से संबंधित है?",
        "ई कउन माइलस्टोन क रपट बा?",
    ),
    "effective": ("On what date was this observed?", "यह किस तारीख को देखा गया?", "ई कउन तारीख का देखा गवा?"),
}


def reported_rupees(text):
    """Suggest a single explicitly prefixed whole-rupee amount within the JSON safe integer range."""
    labels = list(re.finditer(r"₹|\bINR\b", text, re.I))
    if len(labels) != 1:
        return None
    tail = text[labels[0].end() :].lstrip()
    number = re.match(r"\d+(?:[,.]\d+)*", tail)
    if not number or re.match(
        r"\w|\s*(?:lakh|lac|crore|million|thousand|hundred|लाख|करोड़|हजार|हज़ार|[-–—]\s*\d|to\s+\d)",
        tail[number.end() :],
        re.I,
    ):
        return None
    value = number.group()
    if not re.fullmatch(r"\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}", value):
        return None
    amount = int(value.replace(",", ""))
    return amount if amount <= 9007199254740991 else None


ISSUE_LABELS = {
    "hi": {
        "Utility Shifting": "बिजली या पाइपलाइन का स्थानांतरण",
        "Structural QA": "संरचनात्मक गुणवत्ता जाँच",
        "Heritage NOC": "पुरातत्व की एनओसी",
        "Budget Overrun": "बजट से अधिक खर्च",
    },
    "awa": {
        "Utility Shifting": "तार या पाइप हटावै क काम",
        "Structural QA": "ढाँचा क गुणवत्ता जाँच",
        "Heritage NOC": "पुरातत्व क एनओसी",
        "Budget Overrun": "बजट से जियादा खरचा",
    },
}


def assertion(category, signal):
    return {
        "PROGRESS": "Work is progressing.",
        "OPEN_BLOCKER": f"{category} blocks handover.",
        "RESOLVED": f"{category} blocker was cleared.",
    }[signal]


def review_statement(category, signal, language):
    statement = assertion(category, signal)
    translated, available = translate(statement, language)
    if available or language == "en":
        return translated
    endings = {
        "hi": {"RESOLVED": "बाधा दूर हुई।", "OPEN_BLOCKER": "हस्तांतरण में बाधा है।"},
        "awa": {"RESOLVED": "बाधा दूर होइ गइ।", "OPEN_BLOCKER": "हस्तांतरण मा बाधा बा।"},
    }
    return ISSUE_LABELS[language][category] + " · " + endings[language][signal]


def view(session, row):
    saved = session.get(FieldDraft, row.draft_id)
    language = saved.draft["detected_language"]
    missing = [k for k in REQUIRED if not row.fields.get(k)]
    statement = (
        review_statement(row.fields["category"], row.fields["signal"], language) if not missing else None
    )
    return dict(
        draft_id=row.draft_id,
        project=session.get(Project, row.project_id).external_id,
        revision=row.revision,
        original=saved.request["raw_text"],
        received_at=saved.request.get("received_at"),
        original_proposal=saved.request.get("original_proposal"),
        reviewed_statement=statement,
        source_language=saved.request["source_language"],
        language=language,
        fields=row.fields,
        missing=missing,
        clarifications={k: QUESTIONS[k][("en", "hi", "awa").index(language)] for k in missing},
        message=MESSAGES[language][2 if row.case_id else 1 if missing else 0],
        case_id=row.case_id,
        receipt=saved.filing,
    )


def owned(session, actor, key):
    row = session.get(DraftOwner, key)
    if not row or row.officer_id != actor.id:
        raise JobError("DRAFT_NOT_FOUND", 404)
    authorize_project(session, actor, row.project_id)
    return row


def check_fields(session, project, fields, day, *, complete):
    if complete and any(getattr(fields, k) is None for k in REQUIRED):
        raise JobError("INCOMPLETE_FORM", 422)
    if fields.category and fields.form and FORM[fields.category] != fields.form:
        raise JobError("FORM_CATEGORY_MISMATCH", 422)
    if (
        fields.category
        and fields.signal
        and (fields.category == "Progress Update") != (fields.signal == "PROGRESS")
    ):
        raise JobError("INVALID_STATUS_SIGNAL", 422)
    if fields.effective and fields.effective > day:
        raise JobError("FUTURE_EFFECTIVE_DATE", 422)
    milestone = None
    if fields.milestone:
        milestone = session.scalar(
            select(Milestone).filter_by(project_id=project.id, external_id=fields.milestone)
        )
        if milestone is None:
            raise JobError("MILESTONE_OUTSIDE_SCOPE", 422)
        if complete:
            try:
                snapshot = MilestoneRepository(session).as_of(milestone.id, fields.effective)
            except HistoricalConflict:
                snapshot = None
            if not snapshot:
                raise JobError("REGISTER_SNAPSHOT_REQUIRED", 422)
    if fields.evidence_ids:
        if milestone is None or not fields.effective:
            raise JobError("EVIDENCE_SCOPE_REQUIRED", 422)
        scoped = session.scalars(
            select(SourceEvidence.id)
            .join(EvidenceAssociation)
            .where(
                EvidenceAssociation.project_id == project.id,
                EvidenceAssociation.milestone_id == milestone.id,
                EvidenceAssociation.status == "VERIFIED",
                SourceEvidence.validation_status == "VERIFIED",
                SourceEvidence.source_date <= fields.effective,
                SourceEvidence.id.in_(fields.evidence_ids),
            )
        )
        if set(fields.evidence_ids) != set(scoped):
            raise JobError("EVIDENCE_OUTSIDE_SCOPE", 422)
    return milestone


def propose(session, actor, body, read, channel="web"):
    pid = session.scalar(select(Project.id).filter_by(external_id=body.project))
    if pid is None:
        raise JobError("PROJECT_OUTSIDE_ASSIGNMENT", 403)
    project = authorize_project(session, actor, pid)
    if body.submission_key:
        replay_key = sha256((actor.id + "\0" + body.submission_key).encode()).hexdigest()
        fingerprint = sha256(body.model_dump_json().encode()).hexdigest()
        prior = session.scalar(
            select(ChannelEvent).filter_by(channel=channel, simulated=False, external_event_id=replay_key)
        )
        if prior:
            if prior.reply.get("fingerprint") != fingerprint:
                raise JobError("SUBMISSION_KEY_CONFLICT", 409)
            return view(session, owned(session, actor, prior.draft_id))
    intake = Intake(
        raw_text=body.text, source_language=body.language, reporter_name=actor.id, channel=channel
    )
    draft = save_draft(session, intake, read.day)
    saved = session.get(FieldDraft, draft.draft_id)
    saved.request = {
        **saved.request,
        "language_hint": body.language,
        "source_language": draft.detected_language,
    }
    fields = body.fields
    if fields is None:
        valid = draft.matched_project_id == project.external_id and draft.matched_milestone_id
        fields = ProposedFields(
            form=draft.recommended_form.code if valid else None,
            category=draft.detected_issue_type if valid else None,
            signal=draft.prefilled_fields.status_signal if valid else None,
            milestone=draft.matched_milestone_id if valid else None,
            effective=draft.prefilled_fields.effective_date,
            reported_amount_rupees=reported_rupees(body.text),
        )
        # An interrogative is not an attestation that a blocker opened or cleared.
        if "?" in body.text or "？" in body.text:
            fields.signal = None
        if not valid:
            tokens = body.text.casefold().split()
            categories = {category for word, category in ROMAN.items() if word in tokens}
            if len(categories) == 1:
                fields.category = categories.pop()
                fields.form = FORM[fields.category]
    check_fields(session, project, fields, read.day, complete=False)
    saved.request = {
        **saved.request,
        "received_at": utc_now().isoformat(),
        "original_proposal": fields.model_dump(mode="json"),
    }
    row = DraftOwner(
        draft_id=draft.draft_id, project_id=pid, officer_id=actor.id, fields=fields.model_dump(mode="json")
    )
    session.add(row)
    session.flush()
    if body.submission_key:
        session.add(
            ChannelEvent(
                id=uuid4().hex,
                channel=channel,
                simulated=False,
                external_event_id=replay_key,
                review_date=read.day,
                reply={"fingerprint": fingerprint},
                draft_id=row.draft_id,
            )
        )
    if body.urgent_verification or re.search(r"\burgent\b|तुरंत|फौरन|तुरन्त", body.text, re.I):
        policy = CasePolicy(session, read.settings)
        case = policy.condition("draft/" + row.draft_id, pid, None, fields.category or "Verification")
        policy.decide(
            case,
            None,
            read.day,
            actor.id,
            "VERIFY",
            dict(draft=row.draft_id, channel=channel, source_status="UNCONFIRMED"),
            ["draft", row.draft_id],
        )
    return view(session, row)


def correct(session, row, body):
    if row.case_id or row.revision != body.revision:
        raise JobError("DRAFT_REVISION_CONFLICT", 409)
    saved = session.get(FieldDraft, row.draft_id)
    check_fields(
        session, session.get(Project, row.project_id), body.fields, saved.review_date, complete=False
    )
    row.fields = body.fields.model_dump(mode="json")
    row.revision += 1
    saved.draft = {**saved.draft, "detected_language": body.language}
    return view(session, row)


def confirm(session, actor, row, revision, read):
    saved = session.get(FieldDraft, row.draft_id)
    if revision != row.revision:
        raise JobError("DRAFT_REVISION_CONFLICT", 409)
    if row.case_id:
        return view(session, row)
    project = authorize_project(session, actor, row.project_id)
    fields = ProposedFields.model_validate(row.fields)
    milestone = check_fields(session, project, fields, saved.review_date, complete=True)
    # The officer explicitly confirms a closed structured assertion. The original is preserved verbatim.
    sentence = assertion(fields.category, fields.signal)
    draft = GuidedDraft.model_validate(saved.draft)
    draft.matched_project_id, draft.matched_milestone_id = project.external_id, milestone.external_id
    draft.english_canonical = sentence
    draft.detected_issue_type = fields.category
    draft.recommended_form.code, draft.recommended_form.name = fields.form, FORMS[fields.form]
    draft.prefilled_fields.status_signal, draft.prefilled_fields.effective_date = (
        fields.signal,
        fields.effective,
    )
    saved.draft = draft.model_dump(mode="json")
    evaluations = []
    filing = file_in_session(
        session,
        read,
        Submit(draft=draft, confirm_ingest=True),
        reviewed=True,
        reported_amount_rupees=fields.reported_amount_rupees,
        evaluations=evaluations,
    )
    policy = CasePolicy(session, read.settings)
    eid = filing["evidence_id"]
    receipt_inputs = dict(
        draft=row.draft_id,
        revision=revision,
        evidence_id=eid,
        reviewed_evidence=fields.evidence_ids,
        reported_amount_rupees=fields.reported_amount_rupees,
        form=fields.form,
        language=draft.detected_language,
        channel=saved.request["channel"],
    )
    # Historical filing must also establish a dated operational timeline before current re-evaluation.
    if fields.effective < read.day:
        earlier = policy.evaluate(fields.effective, [project.id], actor.id)
    else:
        earlier = {}
    mapped = policy.evaluate(read.day, [project.id], actor.id, evaluations[0])
    case = mapped.get(eid) or earlier.get(eid)
    if case is None:
        case = policy.condition("filing/" + row.draft_id, project.id, milestone.id, fields.category)
        state = "RECOMMEND" if fields.signal == "PROGRESS" else "VERIFY"
        policy.decide(case, None, fields.effective, actor.id, state, receipt_inputs, ["filing", eid])
    row.case_id = case.id
    prior = current_events(session, [project.id], fields.effective).get(case.id)
    if prior:
        policy.record(
            case,
            fields.effective,
            actor.id,
            "CONFIRMED",
            prior.state,
            {**prior.facts, "filing": receipt_inputs},
            prior.recipient,
            notify=False,
        )
    provisional = session.scalar(select(Case).filter_by(condition="draft/" + row.draft_id))
    if provisional:
        policy.record(
            provisional,
            read.day,
            actor.id,
            "VERIFICATION_COMPLETED",
            "RESOLVED",
            {"policy": "officer-review/1", "confirmed_case": case.id},
        )
    return view(session, row)
