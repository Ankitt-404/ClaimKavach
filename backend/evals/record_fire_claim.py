import os
from datetime import date

from dotenv import find_dotenv, load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agents.conversation import handle_claimant_message
from app.identity import start_claim
from app.llm.client import build_default_client

load_dotenv(find_dotenv(usecwd=True))
os.environ["LLM_MODE"] = "record"

TODAY = date(2026, 12, 22)
CLAIMANT_MESSAGES = [
    "my car caught fire yesterday",
    "is police report number required?",
    "The police report number is FIR-2026-12345.",
]

llm_client = build_default_client()

with Session(create_engine(os.environ["TEST_DATABASE_URL"])) as database_session:
    claim_id = start_claim(
        database_session, "MOT-2026-0001", "DL-01-AB-1234", "Rahul Verma", reported_on=TODAY
    )
    for message_text in CLAIMANT_MESSAGES:
        reply = handle_claimant_message(
            database_session, llm_client, claim_id, message_text, today=TODAY
        )
        print("claimant:", message_text)
        print("agent   :", reply.reply_text)
        print(
            "citation:", reply.citation_clause_number,
            "| fallback:", reply.used_fallback,
            "| reason:", reply.fallback_reason,
        )
        print()
    # the script only exists to write cassettes, so leave no claim behind
    database_session.rollback()