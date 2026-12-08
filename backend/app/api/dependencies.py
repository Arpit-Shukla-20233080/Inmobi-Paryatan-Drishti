"""Common HTTP filters, dated read context, envelope and pagination."""
from datetime import date
from threading import Lock
from typing import Annotated

from fastapi import Depends, Path, Query, Request
from sqlalchemy.orm import Session

from app.schemas.business import Envelope, ErrorResponse, Page
from app.services.job_service import JobError
from app.services.risk_service import RiskService

ERRORS = {code:{"model":ErrorResponse} for code in (400,403,404,409,413,415,422,429,503)}


def validate_filters(request: Request):
    pending = [request.scope["route"].dependant]
    allowed = set()
    while pending:
        dependency = pending.pop()
        allowed.update(field.alias for field in dependency.query_params)
        pending.extend(dependency.dependencies)
    if set(request.query_params)-allowed:
        raise JobError("UNKNOWN_QUERY_PARAMETER",400)


Key = Annotated[str, Path(min_length=1,max_length=120,pattern=r"^[\w.-]+$")]
Number = Annotated[int, Path(gt=0,le=2**63-1)]
FilterKey = Annotated[str|None, Query(min_length=1,max_length=120,pattern=r"^[\w.-]+$")]
Search = Annotated[str|None, Query(min_length=1,max_length=120)]


class Read:
    def __init__(self,request: Request,review_date: date | None=None,
                 risk_window_days: Annotated[int|None,Query(ge=0,le=3650)]=None):
        self.request = request
        self.app = request.app.state
        self.settings = self.app.settings
        self.day = review_date or self.settings.review_date
        self.window = self.settings.risk_window_days if risk_window_days is None else risk_window_days
        self.source_start = None

    def meta(self, project=None):
        with Session(self.app.reader) as session:
            return self.app.jobs.freshness(session,project=project,day=self.day)

    def respond(self,data,project=None,*,meta=None,warnings=()):
        fresh = meta or self.meta(project)
        if self.source_start is not None and fresh.source_revision!=self.source_start:
            raise JobError("DATA_REVISION_CHANGED",409,retryable=True)
        return Envelope(request_id=self.request.state.request_id,data=data,review_date=self.day,
                        data_revision=f"{fresh.source_revision}/{fresh.monitoring_revision}/{fresh.retrieval_revision}",
                        freshness_status=fresh.monitoring,meta=fresh,warnings=list(warnings))

    def preview(self,project=None,milestone=None):
        fresh = self.meta(project)
        self.source_start = fresh.source_revision
        cache = getattr(self.app, "preview_cache", None)
        lock = getattr(self.app, "preview_lock", None)
        if cache is None:
            cache = self.app.preview_cache = {}
            lock = self.app.preview_lock = Lock()
        key = (fresh.source_revision, fresh.monitoring_revision, self.day, self.window, project, milestone)
        with lock:
            if key in cache:
                return cache[key]
            try:
                result = RiskService(self.app.reader,self.settings).evaluate(
                    review_date=self.day,window_days=self.window,project_id=project,milestone_id=milestone)
            except ValueError as exc:
                if str(exc) in {"UNKNOWN_PROJECT","UNKNOWN_MILESTONE_IN_SCOPE"}:
                    raise JobError(str(exc),404) from None
                raise
            if len(cache) >= 32:
                cache.clear()
            cache[key] = result
            return result


class Paging:
    def __init__(self,limit: Annotated[int,Query(ge=1,le=50)]=20,offset: Annotated[int,Query(ge=0,le=100000)]=0):
        self.limit,self.offset = limit,offset

    def pack(self, items, total=None):
        if total is None:
            total = len(items)
            items = items[self.offset:self.offset+self.limit]
        end = self.offset+len(items)
        return Page(items=items,total=total,offset=self.offset,limit=self.limit,next_offset=end if end<total else None)


Reading = Annotated[Read,Depends()]
PagingParams = Annotated[Paging,Depends()]
