
from datetime import date

from sqlalchemy import text
from app.identity import start_claim

from app.agents.conversation import handle_claimant_message
from app.llm.client import LlmClient


TODAY = date(2026, 12, 22)

import pytest

@pytest.fixture
def verified_claim_id(database_session):
    return start_claim(
        database_session,
        "MOT-2026-0001",
        "DL-01-AB-1234",
        "Rahul Verma",
        reported_on=TODAY,
    )
def test_recorded_fire_claim_conversation_replays(
    database_session,
    verified_claim_id,
):
    llm_client = LlmClient(
        redis_client=None,
        model="cassette-replay",
        mode="replay",
    )

    first_turn = handle_claimant_message(
        database_session,
        llm_client,
        verified_claim_id,
        "my car caught fire yesterday",
        today=TODAY,
    )

    assert {"incident_date", "incident_type"}.issubset(
        set(first_turn.saved_fields)
    )
    assert "police_report_number" in first_turn.missing_fields

    second_turn = handle_claimant_message(
        database_session,
        llm_client,
        verified_claim_id,
        "is police report number required?",
        today=TODAY,
    )

    assert second_turn.citation_clause_number == "4.3"
    assert not second_turn.used_fallback

    third_turn = handle_claimant_message(
        database_session,
        llm_client,
        verified_claim_id,
        "The police report number is FIR-2026-12345.",
        today=TODAY,
    )

    assert "police_report_number" in third_turn.saved_fields
    assert "police_report_number" not in third_turn.missing_fields

    model_calls = database_session.execute(
        text(
            """
            SELECT payload->>'from_cassette' AS from_cassette
            FROM claim_events
            WHERE claim_id = :claim_id
              AND event_type = 'model_call'
            ORDER BY id
            """
        ),
        {"claim_id": verified_claim_id},
    ).scalars().all()

    assert len(model_calls) == 3
    assert all(value == "true" for value in model_calls)
