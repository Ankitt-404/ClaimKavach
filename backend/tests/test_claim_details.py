from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.claim_details import (
    ClaimDetailError,
    build_claim_facts,
    load_current_details,
    save_claim_detail,
)


def test_latest_value_wins_and_history_is_kept(database_session, new_claim_id):
    save_claim_detail(database_session, new_claim_id, "incident_type", "accident", "chat_message", "message-1")
    save_claim_detail(database_session, new_claim_id, "incident_type", "fire", "chat_message", "message-4")

    current_details = load_current_details(database_session, new_claim_id)
    stored_row_count = database_session.execute(
        text("SELECT COUNT(*) FROM claim_details WHERE claim_id = :claim_id"),
        {"claim_id": new_claim_id},
    ).scalar_one()

    assert current_details["incident_type"].field_value == "fire"
    assert stored_row_count == 2


def test_detail_without_source_is_rejected(database_session, new_claim_id):
    with pytest.raises(ClaimDetailError):
        save_claim_detail(database_session, new_claim_id, "location", "Delhi", "chat_message", "  ")


def test_unknown_field_is_rejected(database_session, new_claim_id):
    with pytest.raises(ClaimDetailError):
        save_claim_detail(database_session, new_claim_id, "favourite_colour", "red", "chat_message", "message-1")


def test_amount_with_three_decimals_is_rejected(database_session, new_claim_id):
    with pytest.raises(ClaimDetailError):
        save_claim_detail(database_session, new_claim_id, "claimed_amount", "100.123", "chat_message", "message-1")


def test_recording_a_detail_writes_an_event(database_session, new_claim_id):
    save_claim_detail(database_session, new_claim_id, "location", "Delhi", "chat_message", "message-2")
    event_count = database_session.execute(
        text(
            "SELECT COUNT(*) FROM claim_events "
            "WHERE claim_id = :claim_id AND event_type = 'detail_recorded'"
        ),
        {"claim_id": new_claim_id},
    ).scalar_one()
    assert event_count == 1


def test_values_are_parsed_into_claim_facts(database_session, new_claim_id):
    for field_name, field_value in [
        ("incident_date", "2026-08-10"),
        ("claimed_amount", "40000.00"),
        ("driver_licence_valid", "true"),
        ("location", "Delhi"),
    ]:
        save_claim_detail(database_session, new_claim_id, field_name, field_value, "chat_message", "message-1")

    claim_facts = build_claim_facts(load_current_details(database_session, new_claim_id))
    assert claim_facts.incident_date == date(2026, 8, 10)
    assert claim_facts.claimed_amount == Decimal("40000.00")
    assert claim_facts.driver_licence_valid is True
    assert claim_facts.vehicle_registration is None  # missing, reported by verification


def test_details_cannot_be_updated(database_session, new_claim_id):
    save_claim_detail(database_session, new_claim_id, "location", "Delhi", "chat_message", "message-2")
    with pytest.raises(DBAPIError, match="append-only"):
        database_session.execute(
            text("UPDATE claim_details SET field_value = 'Mumbai' WHERE claim_id = :claim_id"),
            {"claim_id": new_claim_id},
        )