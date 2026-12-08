"""Filter and project a single dated monitoring preview into directory rows."""
from collections import defaultdict

from sqlalchemy import select

from app.models.records import Project
from app.schemas.intelligence import DirectoryRow


def register_city(decisions):
    cities = {ref["fields"]["city"].strip() for row in decisions for ref in row.get("citations", [])
              if ref["role"] == "REGISTER_STATUS" and (ref.get("fields") or {}).get("city", "").strip()}
    return next(iter(cities)) if len(cities) == 1 else None


def directory_rows(session, preview, window, *, district, search, register_status, decision_status, city=None):
    decisions = preview["decisions"]
    grouped = defaultdict(list)
    for decision in decisions:
        grouped[decision["project_id"]].append(decision)
    financials = {row["project_id"]: row for row in preview["projects"]}
    categories = defaultdict(set)
    for alert in preview["alerts"]:
        categories[alert["project_id"]].add(alert["classification"])
    severity = ("HIDDEN_HANDOVER_RISK", "OTHER_HANDOVER_RISK", "FINANCIAL_ANOMALY",
                "OVERDUE_MILESTONE", "UNVERIFIED_EVIDENCE")

    def directory_row(project, locality):
        rows = grouped[project.external_id]
        money = financials[project.external_id]
        return DirectoryRow(project_id=project.external_id, name=project.name, district=project.district,
            city=locality, milestone_count=len(rows), register_statuses=sorted({r["original_register_status"] for r in rows
                if r["original_register_status"]}), monitoring_category=next((c for c in severity
                if c in categories[project.id]), None), open_blockers_count=len({b["blocker_id"] for r in rows
                for b in r["blockers"] if b["state"] == "OPEN"}), upcoming_handovers_count=sum(
                r["handover"] is True and r["completion"] != "VERIFIED_COMPLETE" and r["days_remaining"] is not None
                and 0 <= r["days_remaining"] <= window for r in rows),
            approved_rupees=money["approved_rupees"], spent_rupees=money["spent_rupees"],
            utilization_pct=money["utilization_pct"])

    eligible = {d["project_id"] for d in decisions if (not register_status or d["original_register_status"]==register_status)
                and (not decision_status or d["decision_status"]==decision_status)}
    localities = {key: register_city(rows) for key, rows in grouped.items()}
    return [directory_row(p, localities.get(p.external_id))
             for p in session.scalars(select(Project).order_by(Project.external_id))
             if (not district or (p.district or "").casefold()==district.casefold()) and
             (not city or (localities.get(p.external_id) or "").casefold() == city.casefold()) and
             (not search or search.casefold() in f"{p.external_id} {p.name}".casefold()) and
             (not (register_status or decision_status) or p.external_id in eligible)]
