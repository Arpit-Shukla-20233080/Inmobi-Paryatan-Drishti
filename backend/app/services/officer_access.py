"""Authenticated demo identities and explicit geographical membership."""

import csv
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe

from sqlalchemy import select

from app.models.operations import Assignment, Officer, ProjectCity
from app.models.records import EvidenceAssociation, Project, SourceEvidence
from app.services.job_service import JobError

LEVELS = ("project", "city", "district", "state")
DEMO_CITIES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_v2_project_cities.csv"


def authenticate(session, authorization):
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not 32 <= len(token) <= 128:
        raise JobError("OFFICER_AUTHENTICATION_REQUIRED", 401)
    actor = session.scalar(
        select(Officer).filter_by(active=True, token_digest=sha256(token.encode()).hexdigest())
    )
    if not actor:
        raise JobError("OFFICER_AUTHENTICATION_REQUIRED", 401)
    return actor


def geography(session):
    rows = session.execute(
        select(Project, ProjectCity).outerjoin(ProjectCity).order_by(Project.external_id)
    )
    return {
        p.id: (
            p,
            {
                "project": p.external_id,
                "city": city.city if city else None,
                "city_mapping": city.source if city else None,
                "district": p.district,
                "state": "UP",
            },
        )
        for p, city in rows
    }


def assignments(session, actor):
    return list(session.scalars(select(Assignment).filter_by(officer_id=actor.id, active=True)))


def permits(grants, geo):
    return any(geo[a.level] == a.jurisdiction for a in grants)


def owns_category(assignment, case, geo):
    return assignment.category in {"*", case.category} and geo[assignment.level] == assignment.jurisdiction


def authorize_project(session, actor, project_id):
    project = session.get(Project, project_id)
    if project:
        city = session.get(ProjectCity, project_id)
        geo = {
            "project": project.external_id,
            "district": project.district,
            "city": city.city if city else None,
            "state": "UP",
        }
        if permits(assignments(session, actor), geo):
            return project
    raise JobError("PROJECT_OUTSIDE_ASSIGNMENT", 403)


def check_references(session, actor, ids, day):
    """Check all associations, including a second project on a shared page."""
    if not ids:
        return
    grants = assignments(session, actor)
    projects = [key for key, (_, place) in geography(session).items() if permits(grants, place)]
    links = session.execute(select(EvidenceAssociation, SourceEvidence.source_date).join(SourceEvidence)
                            .where(EvidenceAssociation.evidence_id.in_(ids)))
    verified = set()
    for link, effective in links:
        if link.project_id not in projects:
            raise JobError("PROJECT_OUTSIDE_ASSIGNMENT", 403)
        if link.status == "VERIFIED" and effective and effective <= day:
            verified.add(link.evidence_id)
    if set(ids) != verified:
        raise JobError("EVIDENCE_NOT_FOUND", 404)


def referenced_ids(value):
    if isinstance(value, dict):
        ids = {value["evidence_id"]} if isinstance(value.get("evidence_id"), int) else set()
        for key, item in value.items():
            if key in {"evidence_ids", "reviewed_evidence"} and isinstance(item, list):
                ids.update(i for i in item if isinstance(i, int))
            elif isinstance(item, (dict, list)):
                ids.update(referenced_ids(item))
        return ids
    return set().union(*(referenced_ids(v) for v in value)) if isinstance(value, list) else set()


def assigned_to_case(session, actor, case, event):
    assignment_id = event.facts.get("routing", {}).get("assignment_id")
    if actor.role != "officer" or actor.id != event.recipient or not assignment_id:
        return False
    assignment = session.get(Assignment, assignment_id)
    if not assignment or not assignment.active or assignment.officer_id != actor.id:
        return False
    project = session.get(Project, case.project_id)
    city = session.get(ProjectCity, project.id)
    return owns_category(
        assignment,
        case,
        {
            "project": project.external_id,
            "city": city.city if city else None,
            "district": project.district,
            "state": "UP",
        },
    )


def territory(session, actor, level, key):
    places = geography(session)
    grants = assignments(session, actor)
    members = {k: v for k, v in places.items() if v[1][level] == key}
    applicable = [a for a in grants if LEVELS.index(a.level) >= LEVELS.index(level)]
    if not members or not all(permits(applicable, geo) for _, geo in members.values()):
        raise JobError("AUDIT_OUTSIDE_ASSIGNMENT", 403)
    return members


def apply_demo_cities(session):
    """Fill missing membership only when both explicit synthetic project and register district match."""
    if session.scalar(select(Project.id).where(~Project.external_id.startswith("SYN-P")).limit(1)):
        raise ValueError("Demo city membership requires a synthetic workspace")
    with DEMO_CITIES.open(encoding="utf-8", newline="") as source:
        mapping = {(r["project_id"], r["district"]): r["city"] for r in csv.DictReader(source)}
    added = 0
    for project, geo in geography(session).values():
        city = mapping.get((project.external_id, project.district))
        if city and geo["city"] is None:
            session.add(ProjectCity(project_id=project.id, city=city, source="synthetic-v2-city/2"))
            added += 1
    session.flush()
    return added


def seed_demo(session):
    places = geography(session)
    if not places or any(not p.external_id.startswith("SYN-P") for p, _ in places.values()):
        raise ValueError("Demo enrollment requires imported synthetic projects")
    if session.scalar(select(Officer.id).limit(1)):
        raise ValueError("Officers already enrolled")
    projects = [p for p, _ in places.values()]
    first = projects[0]
    apply_demo_cities(session)
    first_city = session.get(ProjectCity, first.id)
    result = {}
    for role, level, key, language in (
        ("contractor", "project", first.external_id, "hi"),
        ("project", "project", first.external_id, "awa"),
        ("city", "city", first_city.city if first_city else "DEMO-CITY-1", "hi"),
        ("district", "district", first.district, "hi"),
        ("state", "state", "UP", "en"),
    ):
        token = token_urlsafe(32)
        actor = Officer(
            id="demo-" + role,
            token_digest=sha256(token.encode()).hexdigest(),
            language=language,
            role="contractor" if role == "contractor" else "officer",
        )
        session.add(actor)
        session.flush()
        session.add(Assignment(officer_id=actor.id, level=level, jurisdiction=key, category="*"))
        result[role] = token
    return result
