"""Native weekly briefs with explicit, revision-bound approval and export."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.dependencies import ERRORS, Number, PagingParams, Reading, validate_filters
from app.api.processing import operator, operator_header
from app.schemas.business import Envelope, Page
from app.schemas.reports import Approve, Artifact, Configure, Revise, Revision, RevisionSummary
from app.services.job_service import JobError
from app.services.report_workflow import Reports


def local(request: Request):
    origin = request.headers.get("origin")
    if (not request.client or request.client.host not in {"127.0.0.1","::1"} or
            origin and origin not in request.app.state.settings.cors_origins):
        raise JobError("LOCAL_REPORT_ACCESS_REQUIRED",403)


def write_access(request: Request,token: str | None=Depends(operator_header)):
    if request.app.state.settings.local_operator_token:
        operator(request,token)


router = APIRouter(responses=ERRORS,dependencies=[Depends(validate_filters),Depends(local)])
write = [Depends(write_access)]


def service(read):
    return Reports(read.app,read.request.state.request_id)


def dated(read,result):
    read.day = result.review_date
    return read.respond(result)


@router.post("/reports",status_code=201,response_model=Envelope[Revision],dependencies=write)
def create(configuration: Configure,read: Reading):
    return dated(read,service(read).create(configuration))


@router.get("/reports",response_model=Envelope[Page[RevisionSummary]])
def list_reports(read: Reading,paging: PagingParams,approved_only: bool=False):
    with Session(read.app.reader) as session,session.begin():
        items,total = service(read).list(session,paging.offset,paging.limit,approved_only=approved_only)
    return read.respond(paging.pack(items,total))


@router.get("/reports/{report_id}",response_model=Envelope[RevisionSummary])
def get_report(report_id: Number,read: Reading):
    with Session(read.app.reader) as session,session.begin():
        reports = service(read)
        row = reports.latest(session,report_id)
        if row is None:
            raise JobError("REPORT_NOT_FOUND",404)
        return dated(read,reports.summary(session,row))


@router.get("/reports/{report_id}/revisions",response_model=Envelope[Page[RevisionSummary]])
def history(report_id: Number,read: Reading,paging: PagingParams):
    with Session(read.app.reader) as session,session.begin():
        items,total = service(read).list(session,paging.offset,paging.limit,report_id=report_id)
    return read.respond(paging.pack(items,total))


@router.get("/reports/{report_id}/revisions/{revision_id}",response_model=Envelope[Revision])
def revision(report_id: Number,revision_id: Number,read: Reading):
    with Session(read.app.reader) as session,session.begin():
        reports = service(read)
        return dated(read,reports.view(session,reports.row(session,report_id,revision_id)))


@router.post("/reports/{report_id}/revisions/{revision_id}/revise",status_code=201,
             response_model=Envelope[Revision],dependencies=write)
def revise(report_id: Number,revision_id: Number,request: Revise,read: Reading):
    return dated(read,service(read).revise(report_id,revision_id,request,False))


@router.post("/reports/{report_id}/revisions/{revision_id}/refresh",status_code=201,
             response_model=Envelope[Revision],dependencies=write)
def refresh(report_id: Number,revision_id: Number,request: Revise,read: Reading):
    return dated(read,service(read).revise(report_id,revision_id,request,True))


@router.post("/reports/{report_id}/revisions/{revision_id}/approve",response_model=Envelope[Revision],dependencies=write)
def approve(report_id: Number,revision_id: Number,request: Approve,read: Reading):
    return dated(read,service(read).approve(report_id,revision_id,request))


@router.post("/reports/{report_id}/revisions/{revision_id}/pdf",response_model=Envelope[Artifact],dependencies=write)
def generate(report_id: Number,revision_id: Number,read: Reading):
    return dated(read,service(read).generate_pdf(report_id,revision_id))


PDF = {200:{"content":{"application/pdf":{}}}}


def pdf_response(data,row,inline):
    name = f"weekly-brief-{row.report_id}-v{row.version}.pdf"
    disposition = "inline" if inline else "attachment"
    return Response(data,media_type="application/pdf",headers={"Cache-Control":"no-store",
        "X-Content-Type-Options":"nosniff","Content-Disposition":f'{disposition}; filename="{name}"'})


@router.get("/reports/{report_id}/revisions/{revision_id}/preview",response_class=Response,responses=PDF)
def preview(report_id: Number,revision_id: Number,read: Reading):
    with Session(read.app.reader) as session,session.begin():
        reports = service(read)
        row = reports.row(session,report_id,revision_id)
        return pdf_response(reports.preview(session,row),row,True)


@router.get("/reports/{report_id}/revisions/{revision_id}/pdf",response_class=Response,responses=PDF)
def download(report_id: Number,revision_id: Number,read: Reading):
    with Session(read.app.reader) as session,session.begin():
        reports = service(read)
        row = reports.row(session,report_id,revision_id)
        return pdf_response(reports.artifact_bytes(row),row,False)
