import os
from datetime import date

from dotenv import find_dotenv, load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agents.policy_check import check_claim_against_policy
from app.identity import start_claim
from app.llm.client import build_default_client

load_dotenv(find_dotenv(usecwd=True))
os.environ["LLM_MODE"] = "live"

engine = create_engine(os.environ["TEST_DATABASE_URL"])

with Session(engine) as database_session:
    started_claim = start_claim(
        database_session,
        "MOT-2026-0001",
        "DL-01-AB-1234",
        "Rahul Verma",
        reported_on=date(2026, 12, 22),
    )
    claim_id = getattr(started_claim, "claim_id", getattr(started_claim, "id", started_claim))

    result = check_claim_against_policy(
        database_session,
        build_default_client(),
        claim_id,
        "MOT-2026-0001",
        {},
        ["I had a few drinks and then hit a divider"],
    )
    database_session.commit()

print("needs_human:", result.needs_human)
print("failure_reason:", result.failure_reason)
for finding in result.accepted_findings:
    print("ACCEPTED:", finding.clause_number, finding.kind, "|", finding.quote)
for rejected in result.rejected_findings:
    print("REJECTED:", rejected["clause_number"], rejected["rejection_reason"], "|", rejected["quote"])