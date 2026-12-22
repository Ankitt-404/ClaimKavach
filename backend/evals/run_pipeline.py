import os
from datetime import date
from decimal import Decimal

from dotenv import find_dotenv, load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agents.orchestrator import RepairEstimate, run_claim_pipeline
from app.agents.policy_loader import load_policy_context
from app.claim_details import save_claim_detail
from app.identity import start_claim
from app.llm.client import build_default_client
from app.tools.calculation import PartLine

load_dotenv(find_dotenv(usecwd=True))
os.environ["LLM_MODE"] = "live"

POLICY_ID = "MOT-2026-0001"
DETAILS = {
    "incident_date": "2026-12-21",
    "incident_type": "accident",
    "location": "Ring Road, Delhi",
    "claimed_amount": "40000",
    "driver_licence_valid": "true",
    "third_party_injury": "false",
}
ESTIMATE = RepairEstimate(
    parts=(PartLine("front bumper", "fibre_plastic", Decimal("25000")),),
    labour_cost=Decimal("15000"),
)

with Session(create_engine(os.environ["TEST_DATABASE_URL"])) as database_session:
    started_claim = start_claim(
        database_session, POLICY_ID, "DL-01-AB-1234", "Rahul Verma",
        reported_on=date(2026, 12, 22),
    )
    claim_id = getattr(started_claim, "claim_id", getattr(started_claim, "id", started_claim))
    for field_name, field_value in DETAILS.items():
        save_claim_detail(
            database_session, claim_id, field_name, field_value, "system", "run_pipeline script"
        )

    result = run_claim_pipeline(
        database_session,
        build_default_client(),
        claim_id,
        load_policy_context(database_session, POLICY_ID, claim_id),
        ["I hit a divider on Ring Road yesterday"],
        ESTIMATE,
    )
    database_session.commit()

print("claim:", claim_id, "| outcome:", result["outcome"])
if result.get("report_result"):
    print("payable:", result["calculation"].payable_amount)
    for line in result["report_result"].lines:
        print(line.source_ids, line.text)
    print("rejected:", result["report_result"].rejected_lines)