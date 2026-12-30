import os
from datetime import date

from dotenv import find_dotenv, load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agents.estimate_reader import draft_estimate_from_pdf_text
from app.identity import start_claim
from app.llm.client import build_default_client
from app.pdf_text import extract_pdf_text
from evals.sample_estimate import build_sample_estimate_pdf

load_dotenv(find_dotenv(usecwd=True))
os.environ["LLM_MODE"] = "record"

TODAY = date(2026, 12, 30)

llm_client = build_default_client()
pdf_text = extract_pdf_text(build_sample_estimate_pdf())

with Session(create_engine(os.environ["TEST_DATABASE_URL"])) as database_session:
    claim_id = start_claim(
        database_session, "MOT-2026-0001", "DL-01-AB-1234", "Rahul Verma", reported_on=TODAY
    )
    draft = draft_estimate_from_pdf_text(database_session, llm_client, claim_id, pdf_text)

print("parts:")
for part in draft.parts:
    print(f"  {part.description} | {part.part_type} | {part.cost}")
print("labour:", draft.labour_cost)
print("rejected lines:", draft.rejected_line_count) 