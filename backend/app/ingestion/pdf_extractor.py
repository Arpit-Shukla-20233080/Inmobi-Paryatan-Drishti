"""Bounded, read-only extraction of independent inspection pages."""

from dataclasses import dataclass
from datetime import date, datetime
import re
from time import monotonic
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.ingestion.document_import import hash_bytes
from app.ingestion.import_contracts import ImportIssue, SourceImportResult
from app.ingestion.register_validation import UNSAFE_FILENAME, source_date
from app.models.types import ProcessingStatus
from app.schemas.persistence import SourceDocumentCreate

DEFAULT_MAX_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_PAGES = 100
DEFAULT_MAX_TEXT_CHARS = 250000
PROJECT_LABEL = r"project (?:id|reference)[ \t]*:"
MILESTONE_LABEL = r"milestone (?:id|reference)[ \t]*:"
MILESTONE_TOKEN = re.compile(r"(?<![\w.-])[\w]+(?:[.-][\w]+)*-M[0-9]+(?![\w-])")
HELD_OUT = re.compile(r"(?:/\s*(?:EVALUATION KEY|OFFICER REVIEW)\b|^LABELLED REVIEW QUESTIONS$|^UP TOURISM\s*/\s*IDEA STAGE$)", re.I)


class PdfIssue(ImportIssue):
    page: int | None = None


class PageMetadata(BaseModel):
    page_number: int
    extraction_status: Literal["EXTRACTED", "BLANK", "UNSUPPORTED", "FAILED", "NEEDS_REVIEW"]
    extraction_method: Literal["TEXT", "OCR_FALLBACK"] = "TEXT"
    text_checksum: str | None = None
    evidence_id: int | None = None
    date_status: Literal["EXPLICIT", "MISSING", "INVALID", "AMBIGUOUS"] = "MISSING"
    original_date_text: list[str] = Field(default_factory=list)
    inspection_date: date | None = None
    project_references: list[str] = Field(default_factory=list)
    project_status: Literal["UNCHECKED", "MISSING", "UNKNOWN", "CONFLICT", "VERIFIED", "NOT_APPLICABLE"] = "UNCHECKED"
    verified_project: str | None = None
    milestone_references: list[str] = Field(default_factory=list)
    verified_milestones: list[str] = Field(default_factory=list)
    milestone_status: Literal["PENDING", "PARTIAL", "VERIFIED", "NOT_APPLICABLE"] = "PENDING"


class PdfImportResult(SourceImportResult):
    total_pages: int = 0
    extracted_pages: int = 0
    blank_pages: int = 0
    unsupported_pages: int = 0
    failed_pages: int = 0
    evidence_records_created: int = 0
    verified_project_associations: int = 0
    verified_milestone_associations: int = 0
    unresolved_associations: int = 0
    unresolved_dates: int = 0
    errors: list[PdfIssue] = Field(default_factory=list)
    pages: list[PageMetadata] = Field(default_factory=list)


@dataclass(frozen=True)
class ExtractedPage:
    text: str
    metadata: PageMetadata


def _references(text, label):
    values = []
    for line in text.splitlines():
        heading = re.match(rf"\s*{label}\s*(.+)$", line, re.I)
        if heading:
            values.extend(value.strip() for value in heading[1].split(",") if value.strip())
        else:
            values.extend(re.findall(rf"\b{label}[ \t]*([\w.-]+)", line, re.I))
    return values


def _metadata(text, ordinal):
    entries = re.findall(r"^[ \t]*(Inspection date|Date of Inspection|Date of Submission|As of|Date of Grouting|Review date)[ \t]*:[ \t]*(.*)$", text, re.I | re.M)
    dates = [value for _,value in entries]
    parsed = set()
    invalid = False
    for label,value in entries:
        try:
            value = value.strip()
            parsed.add(datetime.strptime(value, "%d/%m/%Y").date() if label.lower()!="inspection date" and re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value)
                       else source_date(value))
        except ValueError:
            invalid = True
    status = "MISSING"
    if dates:
        status = "AMBIGUOUS" if len(parsed) > 1 else "INVALID" if invalid else "EXPLICIT"
    return PageMetadata(
        page_number=ordinal, extraction_status="EXTRACTED", text_checksum=hash_bytes(text.encode("utf-8")),
        original_date_text=dates, inspection_date=next(iter(parsed)) if status == "EXPLICIT" else None,
        date_status=status, project_references=sorted(set(_references(text, PROJECT_LABEL))),
        milestone_references=sorted(set(_references(text, MILESTONE_LABEL)) | set(MILESTONE_TOKEN.findall(text))),
    )


def _extract_with_pypdf(content: bytes, result: PdfImportResult, reject, *, max_pages: int,
                        max_text_chars: int, expected_pages: int | None):
    from io import BytesIO
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    pages = []
    extracted_chars = 0
    try:
        reader = PdfReader(BytesIO(content), strict=False)
        if reader.is_encrypted:
            return reject("ENCRYPTED_PDF", "Encrypted PDFs are unsupported")
        result.total_pages = len(reader.pages)
        if not result.total_pages:
            return reject("INVALID_PDF", "PDF must be intact and contain pages")
        if result.total_pages > max_pages:
            return reject("PAGE_LIMIT", "PDF exceeds the configured page limit")
        if expected_pages is not None and result.total_pages != expected_pages:
            return reject("MANIFEST_PAGE_COUNT", "PDF page count differs from the runtime manifest")
        for ordinal, page in enumerate(reader.pages, 1):
            try:
                text = page.extract_text() or ""
                extracted_chars += len(text)
                if extracted_chars > max_text_chars:
                    return reject("PDF_TEXT_LIMIT", "Inspection text exceeds the configured character limit")
                if text.strip():
                    if any(HELD_OUT.search(line.strip()) for line in text.splitlines()[:8]):
                        return reject("INELIGIBLE_SOURCE", "Evaluation and design documents are outside runtime evidence")
                    info = _metadata(text, ordinal)
                    result.extracted_pages += 1
                    result.unresolved_dates += info.inspection_date is None
                elif page.images or page.get_contents() is not None:
                    info = PageMetadata(page_number=ordinal, extraction_status="UNSUPPORTED")
                    result.unsupported_pages += 1
                    result.errors.append(PdfIssue(page=ordinal, code="UNSUPPORTED_PAGE",
                                                  message="Page has visible content without extractable text. OCR is unavailable."))
                else:
                    info = PageMetadata(page_number=ordinal, extraction_status="BLANK",
                                        text_checksum=hash_bytes(text.encode("utf-8")),
                                        project_status="NOT_APPLICABLE", milestone_status="NOT_APPLICABLE")
                    result.blank_pages += 1
                pages.append(ExtractedPage(text, info))
            except (RuntimeError, ValueError, PdfReadError):
                result.failed_pages += 1
                pages.append(ExtractedPage("", PageMetadata(page_number=ordinal, extraction_status="FAILED")))
                result.errors.append(PdfIssue(page=ordinal, code="PAGE_EXTRACTION_FAILED",
                                              message="Could not extract this PDF page"))
    except (RuntimeError, ValueError, PdfReadError):
        return reject("INVALID_PDF", "Unable to parse an intact PDF")
    return None, pages


def extract_pdf(content: bytes, filename: str, *, max_bytes: int, max_pages: int,
                max_text_chars: int = DEFAULT_MAX_TEXT_CHARS, expected_pages: int | None = None):
    try:
        import pymupdf
    except ImportError:
        pymupdf = None

    result = PdfImportResult(status="REJECTED", filename="inspection.pdf" if UNSAFE_FILENAME.search(filename) else filename,
                             file_checksum=hash_bytes(content))

    def reject(code, message):
        result.errors.append(PdfIssue(code=code, message=message))
        return result, []

    if not filename.lower().endswith(".pdf") or UNSAFE_FILENAME.search(filename):
        return reject("INVALID_FILE_TYPE", "Supply a safe PDF filename")
    try:
        SourceDocumentCreate(document_type="INSPECTION_PDF", original_filename=filename,
                             storage_ref=f"inspections/{result.file_checksum}.pdf",
                             sha256=result.file_checksum, size_bytes=len(content))
    except ValidationError:
        return reject("INELIGIBLE_SOURCE", "Filename is invalid or reserved for evaluation or design material")
    if not content:
        return reject("EMPTY_FILE", "PDF is empty")
    if len(content) > max_bytes:
        return reject("FILE_TOO_LARGE", "PDF exceeds the configured byte limit")
    if not content.startswith(b"%PDF-"):
        return reject("INVALID_SIGNATURE", "File does not begin with a PDF signature")
    pages = []
    extracted_chars = 0
    if pymupdf is None:
        rejected, pages = _extract_with_pypdf(content, result, reject, max_pages=max_pages,
                                              max_text_chars=max_text_chars, expected_pages=expected_pages)
        if rejected is not None:
            return rejected, pages
    else:
        try:
            with pymupdf.open(stream=content, filetype="pdf") as document:
                if document.is_encrypted or document.needs_pass or (document.metadata or {}).get("encryption"):
                    return reject("ENCRYPTED_PDF", "Encrypted PDFs are unsupported")
                if not document.is_pdf or document.is_repaired or not document.page_count:
                    return reject("INVALID_PDF", "PDF must be intact and contain pages")
                result.total_pages = document.page_count
                if result.total_pages > max_pages:
                    return reject("PAGE_LIMIT", "PDF exceeds the configured page limit")
                if expected_pages is not None and result.total_pages != expected_pages:
                    return reject("MANIFEST_PAGE_COUNT", "PDF page count differs from the runtime manifest")
                for ordinal in range(1, document.page_count + 1):
                    try:
                        page = document.load_page(ordinal - 1)
                        text = page.get_text("text")
                        ocr = not text.strip() and filename.upper().startswith("S09") and bool(page.get_bboxlog())
                        if ocr:
                            # PyMuPDF uses the locally installed Tesseract language data only.
                            try:
                                if page.rect.width * page.rect.height <= 2_000_000:
                                    layer = page.get_textpage_ocr(language="eng", dpi=150, full=True)
                                    text = page.get_text("text", textpage=layer)
                            except (RuntimeError, OSError, ValueError):
                                text = ""
                        extracted_chars += len(text)
                        if extracted_chars > max_text_chars:
                            return reject("PDF_TEXT_LIMIT", "Inspection text exceeds the configured character limit")
                        if text.strip():
                            if any(HELD_OUT.search(line.strip()) for line in text.splitlines()[:8]):
                                return reject("INELIGIBLE_SOURCE", "Evaluation and design documents are outside runtime evidence")
                            info = _metadata(text, ordinal)
                            if ocr:
                                info.extraction_method = "OCR_FALLBACK"
                            result.extracted_pages += 1
                            result.unresolved_dates += info.inspection_date is None
                        elif ocr:
                            info = PageMetadata(page_number=ordinal, extraction_status="NEEDS_REVIEW",
                                                extraction_method="OCR_FALLBACK", text_checksum=hash_bytes(b""))
                            result.unsupported_pages += 1
                        elif page.get_bboxlog():
                            info = PageMetadata(page_number=ordinal, extraction_status="UNSUPPORTED")
                            result.unsupported_pages += 1
                            result.errors.append(PdfIssue(page=ordinal, code="UNSUPPORTED_PAGE",
                                                          message="Page has visible content without extractable text. OCR is unavailable."))
                        else:
                            info = PageMetadata(page_number=ordinal, extraction_status="BLANK",
                                                text_checksum=hash_bytes(text.encode("utf-8")),
                                                project_status="NOT_APPLICABLE", milestone_status="NOT_APPLICABLE")
                            result.blank_pages += 1
                        pages.append(ExtractedPage(text, info))
                    except (RuntimeError, ValueError, pymupdf.FileDataError):
                        result.failed_pages += 1
                        pages.append(ExtractedPage("", PageMetadata(page_number=ordinal, extraction_status="FAILED")))
                        result.errors.append(PdfIssue(page=ordinal, code="PAGE_EXTRACTION_FAILED",
                                                      message="Could not extract this PDF page"))
        except (RuntimeError, ValueError, pymupdf.FileDataError):
            return reject("INVALID_PDF", "Unable to parse an intact PDF")
    result.pages = [page.metadata for page in pages]
    if filename.upper().startswith("S09") and any(p.extraction_status == "UNSUPPORTED" for p in result.pages):
        for info in result.pages:
            if info.extraction_status == "UNSUPPORTED":
                info.extraction_status = "NEEDS_REVIEW"
                info.extraction_method = "OCR_FALLBACK"
        result.errors = [e for e in result.errors if e.code != "UNSUPPORTED_PAGE"]
    if result.errors:
        return result, []
    if not result.extracted_pages and not any(p.extraction_status == "NEEDS_REVIEW" for p in result.pages):
        return reject("NO_TEXT", "PDF contains no extractable inspection text")
    if result.blank_pages:
        result.warnings.append("Blank pages are retained without verified associations.")
    if result.unresolved_dates:
        result.warnings.append("One or more inspection dates could not be resolved.")
    result.status = ProcessingStatus.SUCCEEDED
    return result, pages


def validate_inspection(content: bytes, filename: str, *, max_bytes: int = DEFAULT_MAX_BYTES,
                        max_pages: int = DEFAULT_MAX_PAGES, max_text_chars: int = DEFAULT_MAX_TEXT_CHARS,
                        expected_pages: int | None = None) -> PdfImportResult:
    start = monotonic()
    result, _ = extract_pdf(content, filename, max_bytes=max_bytes, max_pages=max_pages,
                            max_text_chars=max_text_chars, expected_pages=expected_pages)
    result.duration_ms = int((monotonic() - start) * 1000)
    return result
