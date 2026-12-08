"""Bounded local operator intake and persistent job polling."""
from hashlib import sha256
import json
import os
from secrets import compare_digest
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Path, Request, UploadFile
from fastapi.security import APIKeyHeader
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import ERRORS, PagingParams, Reading, validate_filters
from app.core.config import ROOT
from app.ingestion.pdf_extractor import DEFAULT_MAX_PAGES, validate_inspection
from app.ingestion.register_importer import validate_register
from app.ingestion.register_validation import ColumnMapping, UNSAFE_FILENAME, load_mapping
from app.schemas.business import Envelope, Job, JobStatus, Page, UploadLimits
from app.services.job_service import JobError

router = APIRouter(responses=ERRORS,dependencies=[Depends(validate_filters)])
JobId = Annotated[str,Path(pattern=r"^[a-f0-9]{32}$")]
operator_header = APIKeyHeader(name="X-Operator-Token",auto_error=False)


def excluded_hashes():
    manifest = json.loads((ROOT/"docs/SUBMISSION_SHA256SUMS.json").read_text(encoding="utf-8"))["files"]
    return frozenset(row["sha256"] for row in manifest if not (
        row["path"]=="submission/02_Sample_Data/register.csv" or
        row["path"].startswith("submission/02_Sample_Data/inspections/")))


def operator(request: Request, received: Annotated[str|None,Depends(operator_header)]):
    token = request.app.state.settings.local_operator_token
    received = received or ""
    if (not token or len(received)>512 or not request.client or request.client.host not in {"127.0.0.1","::1"}
            or not compare_digest(token.get_secret_value().encode(),received.encode())):
        raise JobError("LOCAL_OPERATOR_REQUIRED",403)


def stage_file(upload,folder,n,kind,settings,excluded,mapping):
    filename = upload.filename or ""
    suffix = ".csv" if kind=="REGISTER" else ".pdf"
    if len(filename)>180 or UNSAFE_FILENAME.search(filename):
        raise JobError("UNSAFE_FILENAME",400)
    if not filename.lower().endswith(suffix):
        raise JobError("UNSUPPORTED_FILE_TYPE",415)
    media = (upload.content_type or "").partition(";")[0].strip().lower()
    types = {"text/csv","application/csv","application/vnd.ms-excel","text/plain"} if kind=="REGISTER" else {"application/pdf"}
    if media and media != "application/octet-stream" and media not in types:
        raise JobError("UNSUPPORTED_FILE_TYPE",415)
    part = f"{n}{suffix}"
    path = folder/part
    hash_value = sha256()
    size = 0
    with path.open("xb") as stream:
        while chunk := upload.file.read(64*1024):
            size += len(chunk)
            if size>settings.upload_max_bytes:
                raise JobError("UPLOAD_TOO_LARGE",413)
            hash_value.update(chunk)
            stream.write(chunk)
        stream.flush()
        os.fsync(stream.fileno())
    digest = hash_value.hexdigest()
    if digest in excluded:
        raise JobError("INELIGIBLE_SOURCE",415)
    content = path.read_bytes()
    if kind=="REGISTER":
        result = validate_register(content,filename,mapping=mapping,max_bytes=settings.upload_max_bytes)
    else:
        result = validate_inspection(content,filename,max_bytes=settings.upload_max_bytes,max_pages=DEFAULT_MAX_PAGES,
                                     max_text_chars=settings.pdf_max_text_chars)
    if result.status!="SUCCEEDED":
        raise JobError(result.errors[0].code if result.errors else "INVALID_SOURCE",422)
    return {"filename":filename,"part":part,"size":size,"sha256":digest}


def accept(read,uploads,kind,column_mapping):
    coordinator = read.app.coordinator
    if coordinator.task is None or coordinator.task.done():
        raise JobError("PROCESSING_WORKER_UNAVAILABLE",503,retryable=True)
    if not 1<=len(uploads)<=(1 if kind=="REGISTER" else read.settings.upload_max_pdfs):
        raise JobError("INVALID_FILE_COUNT",400)
    try:
        mapping = load_mapping(column_mapping.encode()) if column_mapping is not None else None
    except (ValueError,TypeError,UnicodeError):
        raise JobError("INVALID_COLUMN_MAPPING",422) from None
    job_id = uuid4().hex
    folder = coordinator.staging/job_id
    created = False
    owns_folder = False
    try:
        if coordinator.staging.resolve()!=coordinator.staging:
            raise OSError("Invalid staging root")
        folder.mkdir(parents=True,exist_ok=False)
        owns_folder = True
        files = [stage_file(upload,folder,i,kind,read.settings,read.app.excluded_sources,mapping)
                 for i,upload in enumerate(uploads)]
        mapped = (mapping or ColumnMapping()).model_dump() if kind=="REGISTER" else None
        if mapped and mapped["financial_scope"] == "project_total":
            del mapped["financial_scope"]  # Keep pre-V2 job fingerprints stable.
        job,created = read.app.jobs.submit(job_id,kind,files,mapped,read.day)
        return job,created
    except (OSError,SQLAlchemyError):
        raise JobError("STAGING_UNAVAILABLE",503,retryable=True) from None
    finally:
        if owns_folder and not created and folder.resolve()==folder and folder.is_dir():
            for path in folder.iterdir():
                path.unlink()
            folder.rmdir()


@router.get("/imports/limits",response_model=Envelope[UploadLimits])
def upload_limits(read: Reading):
    return read.respond(UploadLimits(bytes_per_file=read.settings.upload_max_bytes,
        inspection_files=read.settings.upload_max_pdfs,pages_per_inspection=DEFAULT_MAX_PAGES))


@router.post("/imports/register",status_code=202,response_model=Envelope[Job],dependencies=[Depends(operator)])
async def upload_register(read: Reading,file: Annotated[UploadFile,File()],
                          column_mapping: Annotated[str|None,Form(max_length=4096)]=None):
    job,created = await run_in_threadpool(accept,read,[file],"REGISTER",column_mapping)
    read.app.coordinator.wake.set()
    return await run_in_threadpool(read.respond,job,warnings=[] if created else ["IDENTICAL_JOB_REUSED"])


@router.post("/imports/inspections",status_code=202,response_model=Envelope[Job],dependencies=[Depends(operator)])
async def upload_inspections(read: Reading,files: Annotated[list[UploadFile],File()]):
    job,created = await run_in_threadpool(accept,read,files,"INSPECTIONS",None)
    read.app.coordinator.wake.set()
    return await run_in_threadpool(read.respond,job,warnings=[] if created else ["IDENTICAL_JOB_REUSED"])


@router.get("/jobs",response_model=Envelope[Page[Job]])
def jobs(read: Reading,paging: PagingParams,status: JobStatus|None=None):
    items,total = read.app.jobs.list(paging.offset,paging.limit,status)
    return read.respond(paging.pack(items,total))


@router.get("/jobs/{job_id}",response_model=Envelope[Job])
def job_detail(job_id: JobId,read: Reading):
    return read.respond(read.app.jobs.detail(job_id))


@router.post("/jobs/{job_id}/retry",status_code=202,response_model=Envelope[Job],dependencies=[Depends(operator)])
async def retry_job(job_id: JobId,read: Reading):
    if read.app.coordinator.task is None:
        raise JobError("PROCESSING_WORKER_UNAVAILABLE",503,retryable=True)
    job = await run_in_threadpool(read.app.jobs.retry,job_id)
    read.app.coordinator.wake.set()
    return await run_in_threadpool(read.respond,job)
