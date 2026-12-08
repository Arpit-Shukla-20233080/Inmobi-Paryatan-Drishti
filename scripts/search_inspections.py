"""Search indexed inspection passages with optional verified scope and historical cutoff."""
import argparse
import json

from index_inspections import open_index
from app.ai.embedding_service import EvidenceError
from app.core.config import Settings
from app.services.evidence_retrieval import EvidenceRetrieval, SearchRequest
from pydantic import ValidationError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--project", dest="project_id")
    parser.add_argument("--milestone", dest="milestone_id")
    parser.add_argument("--review-date")
    parser.add_argument("--date-from")
    parser.add_argument("--date-to")
    parser.add_argument("--top-k", type=int)
    parser.add_argument("--scope", dest="evidence_scope", choices=["exact", "project", "sibling", "unresolved", "all"])
    parser.add_argument("--include-undated", action="store_true")
    try:
        filters = SearchRequest(**vars(parser.parse_args()))
        with open_index(Settings()) as index:
            report = EvidenceRetrieval(index).search(filters)
            report["model_load_ms"] = index.encoder.load_ms
    except ValidationError:
        report = {"retrieval_status": "INVALID_QUERY", "results": []}
    except EvidenceError as exc:
        report = {"retrieval_status": str(exc), "results": []}
    print(json.dumps(report, indent=2))
    return int(report["retrieval_status"] not in {"SUCCEEDED", "EMPTY_RESULTS", "NO_ELIGIBLE_EVIDENCE"})


if __name__ == "__main__":
    raise SystemExit(main())

