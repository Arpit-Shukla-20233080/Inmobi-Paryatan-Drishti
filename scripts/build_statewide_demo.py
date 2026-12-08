"""Build a synthetic statewide edition from the delivered V2 register and inspections."""
import argparse
import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import random
import shutil
from tempfile import TemporaryDirectory

import pymupdf


# City assignments for the geographically concentrated part of the original demo.
TOWNS = {
    "Ayodhya": ["Ayodhya", "Rudauli", "Ayodhya"],
    "Varanasi": ["Varanasi", "Gangapur", "Varanasi"],
    "Prayagraj": ["Prayagraj", "Phulpur", "Prayagraj"],
    "Mathura": ["Mathura", "Vrindavan", "Govardhan"],
    "Gorakhpur": ["Gorakhpur", "Bansgaon", "Gorakhpur"],
    "Chitrakoot": ["Chitrakoot Dham Karwi", "Rajapur"],
    "Jhansi": ["Jhansi", "Mauranipur"], "Lucknow": ["Lucknow", "Malihabad"],
    "Agra": ["Agra", "Fatehpur Sikri"], "Kushinagar": ["Kushinagar", "Padrauna"],
    "Shravasti": ["Bhinga", "Ikauna"], "Sitapur": ["Sitapur", "Laharpur"],
    "Mirzapur": ["Mirzapur", "Chunar"], "Balrampur": ["Balrampur", "Tulsipur"],
    "Bareilly": ["Bareilly", "Aonla"], "Meerut": ["Meerut", "Sardhana"],
    "Sonbhadra": ["Robertsganj", "Obra"], "Pratapgarh": ["Pratapgarh", "Kunda"],
    "Banda": ["Banda", "Atarra"], "Kaushambi": ["Manjhanpur", "Bharwari"],
}

# Works package, responsible role, inspection finding and next field check.
PACKAGES = {
    "craft": ("Workshop fit-out", "District industries officer", "Visitor partition fixing awaits inspection.",
              "Inspect the partition anchors with the workshop operator."),
    "water": ("Water and sanitation installation", "Water quality engineer", "Water sample certification is pending.",
              "Collect a fresh sample and attach the laboratory certificate."),
    "river": ("Riverside safety works", "Civil works engineer", "Guardrail proof loading is pending.",
              "Witness the load test and record the tested span."),
    "access": ("Accessible route construction", "Municipal engineer", "Ramp gradient requires correction.",
               "Measure the finished gradient and walk the route with an access auditor."),
    "ecology": ("Visitor trail installation", "Range officer", "Erosion protection requires reinstatement.",
                "Check the trail edge and photograph reinstated protection."),
    "heritage": ("Interpretation and visitor works", "District tourism officer", "Interpretive content approval is pending.",
                 "Verify the approved text against the installed panels."),
    "transit": ("Passenger circulation works", "Transport coordinator", "Crossing markings await the traffic inspection.",
                "Walk the transfer route with traffic staff before opening."),
}
AGENCIES = {"craft": "UPSTDC", "water": "Jal Nigam", "river": "PWD", "access": "Municipal engineering division",
            "ecology": "Forest division", "heritage": "UPSTDC", "transit": "PWD"}
AS_OF = date(2026, 11, 20)


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def inspection(folder, row, day, status, observation, action):
    lines = [
        "SYNTHETIC / DUMMY DATA | NOT AN OFFICIAL RECORD", "Stage-wise Site Inspection Note",
        f"Inspection date: {day}", f"Project ID: {row['project_id']}", f"Milestone ID: {row['milestone_id']}",
        f"Project Name: {row['project_name']}", f"District: {row['district']}", f"City: {row['city']}",
        f"Milestone: {row['milestone_name']}", f"Executing Agency: {row['executing_agency']}",
        f"Blocker ID: {row['milestone_id']}-B01", f"Blocker Type: {row['sector']} works inspection",
        f"Blocker Status: {status}", f"Observation: {observation}", f"Owner Role: {row['owner_role']}",
        f"Evidence verified: {'No' if status == 'UNVERIFIED' else 'Yes'}", f"Action: {action}",
    ]
    with pymupdf.open() as doc:
        page = doc.new_page()
        remaining = page.insert_textbox((40, 42, 555, 790), "\n".join(lines), fontsize=10, lineheight=1.45)
        if remaining < 0:
            raise ValueError(f"Inspection page overflow: {row['milestone_id']}")
        doc.save(folder / f"{row['milestone_id']}-E01.pdf", no_new_id=True)


def build(source, output):
    originals = read_rows(source / "milestone_register.csv")
    retained = []
    for row in originals:
        number = int(row["project_id"].removeprefix("SYN-P"))
        if number <= 45:
            retained.append(dict(row, city=TOWNS[row["district"]][(number-1)//20], sector=""))
    rows = list(retained)
    inspections = output / "inspection_pdfs"
    inspections.mkdir()
    original_files = source / "inspection_pdfs"
    for milestone in {r["milestone_id"] for r in retained}:
        files = list(original_files.glob(f"{milestone}-*.pdf"))
        if not files:
            raise ValueError(f"Missing original inspections for {milestone}")
        for pdf in files:
            shutil.copyfile(pdf, inspections / pdf.name)

    for number, case in enumerate(read_rows(Path(__file__).with_name("portfolio_projects.csv")), 46):
        sector = case["sector"]
        work, owner, issue, check = PACKAGES[sector]
        rng = random.Random(number)
        project = f"SYN-P{number:04}"
        # Budget in lakh rupees, apportioned by stage. No project-level double counting.
        budget = rng.randint(22, 95) if sector in {"craft", "heritage", "ecology"} else rng.randint(40, 240)
        mode = number % 7
        for stage, (name, share) in enumerate([("Site survey and layout approval", 12),
                                              (work, 63), ("Joint inspection and handover", 25)], 1):
            offsets = (-100, -30, -4 if mode == 0 else 5 + number % 22)
            due = AS_OF + timedelta(days=offsets[stage-1] + rng.randint(-3, 3))
            state, note, action = "CLEAR", "No blocker was observed during the site inspection.", "File the stage checklist."
            progress, register = 100, "GREEN"
            if stage == 3 and mode != 0:
                progress = rng.randint(52, 94)
                if mode in (1, 2, 3):
                    state, note, action = "OPEN", issue, check
                    register = {1: "GREEN", 2: "AMBER", 3: "RED"}[mode]
                elif mode == 4:
                    state, note, action = "UNVERIFIED", "Site confirmation is outstanding.", check
                    register = "UNKNOWN"
                else:
                    action = "Schedule the joint acceptance walk and record the sign-off."
            approved = Decimal(budget * share) / 100
            spend_pct = 109 if stage == 2 and mode == 5 else min(100, progress + rng.randint(-12, 3))
            spent = approved * Decimal(spend_pct) / 100
            row = dict(project_id=project, milestone_id=f"{project}-M{stage:02}",
                       project_name=f"{case['project']} - {case['city']} (synthetic)", district=case["district"],
                       milestone_name=name, planned_date=due, revised_date=due, handover_date=due,
                       register_date=AS_OF, register_status=register, approved_lakh=approved, spent_lakh=spent,
                       physical_progress_pct=progress, handover_status="Completed" if progress == 100 else "Pending",
                       executing_agency=AGENCIES[sector], owner_role=owner, evidence_verified=int(state != "UNVERIFIED"),
                       city=case["city"], sector=sector)
            rows.append(row)
            inspection(inspections, row, min(due, AS_OF) - timedelta(days=1), state, note, action)

    if len({r["project_id"] for r in rows}) != 100 or len({r["district"] for r in rows}) != 75:
        raise ValueError("Expected 100 distinct projects covering 75 districts")
    with (output / "milestone_register.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Delivered V2 output directory")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the statewide edition")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output directory")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        draft = Path(tmp) / "edition"
        draft.mkdir()
        build(args.source, draft)
        draft.rename(args.output)
