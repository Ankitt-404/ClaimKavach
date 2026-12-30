from decimal import Decimal

import pytest

from app.agents.estimate_reader import draft_estimate_from_pdf_text
from app.identity import start_claim
from app.llm.client import LlmClient
from app.pdf_text import extract_pdf_text
from evals.sample_estimate import build_sample_estimate_pdf




@pytest.fixture
def collecting_claim_id(database_session):
    return start_claim(database_session, "MOT-2026-0001", "DL-01-AB-1234", "Rahul Verma")


def test_recorded_estimate_reading_replays(database_session, collecting_claim_id):
    llm_client = LlmClient(redis_client=None, model="cassette-replay")
    pdf_text = extract_pdf_text(build_sample_estimate_pdf())

    draft = draft_estimate_from_pdf_text(
        database_session, llm_client, collecting_claim_id, pdf_text
    )

    assert [(part.description, part.cost) for part in draft.parts] == [
        ("Front bumper replacement", Decimal("25000.00")),
        ("Left headlamp assembly", Decimal("8500.00")),
        ("Bonnet panel repair", Decimal("12000.00")),
    ]
    assert draft.labour_cost == Decimal("15000.00")
    assert draft.rejected_line_count == 0