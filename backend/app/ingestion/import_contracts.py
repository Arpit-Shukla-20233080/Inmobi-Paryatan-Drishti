from pydantic import BaseModel, Field

from app.models.types import ProcessingStatus


class ImportIssue(BaseModel):
    row: int | None = None
    field: str | None = None
    code: str
    message: str


class SourceImportResult(BaseModel):
    status: ProcessingStatus
    filename: str
    file_checksum: str | None = None
    import_id: int | None = None
    document_id: int | None = None
    duplicate_of: int | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[ImportIssue] = Field(default_factory=list)
    duration_ms: int = 0


def issue(code, message, row=None, field=None):
    return ImportIssue(code=code, message=message, row=row, field=field)
